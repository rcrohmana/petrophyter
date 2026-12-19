"""ML service: snapshots, the training and prediction workers, and the writes to the model.

Workers run from detached snapshots and never read the model. The model is written on the GUI
thread only, by :func:`register_model`, :func:`store_output` and the setting helpers, each
called from an explicit user action. Nothing here starts a run: a changed setting changes the
well's parameter hash, and the caller asks for the stale re-check.
"""

from __future__ import annotations

import logging
import os
import threading
import traceback
from typing import Dict, List, Optional, Sequence

import pandas as pd
from PyQt6.QtCore import QObject, QRunnable, QThreadPool, pyqtSignal

from modules.ml import HAS_SKLEARN, RUN_INPUT_TYPES, TARGET_TASKS
from modules.ml.config import PERM_ML_COLUMN, PERM_PRIMARY_ML, ml_defaults, propagation
from modules.ml.dataset import WellInput
from modules.ml.inputs import name_collisions, output_available
from modules.ml.models import Cancelled
from modules.ml.registry import (
    STATUS_NEEDS_RETRAINING, STATUS_STALE, MLSpec, TrainedModel, model_status)
from modules.ml.workflow import (
    ApplyResult, MLRequest, TrainingBlocked, TrainingResult, apply_model, output_prefix, train)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Snapshots (GUI thread)
# ---------------------------------------------------------------------------
def well_input(model, ds) -> Optional[WellInput]:
    """Detached snapshot of one well for a worker, or None without log data."""
    from modules.rock_typing import well_core_input

    data = ds.las_data
    if data is None or "DEPTH" not in data.columns:
        return None
    core = well_core_input(ds)
    labels = None
    if core is not None and getattr(model, "rock_typing_enabled", False) and model.project.rock_types:
        flat: dict = {"rock_types": None, "rock_core": None}
        model._rock_typing_params(ds, flat)
        labels = flat.get("rock_core")
    results = ds.results.copy() if ds.results is not None else None
    zones = results["ZONE"] if results is not None and "ZONE" in results.columns else None
    info = getattr(ds.las_parser, "curve_info", None) or {}
    units = {str(k): str((v or {}).get("unit", "") or "") for k, v in info.items()}
    outputs = getattr(ds, "ml_outputs", None)
    return WellInput(
        key=str(ds.key), display_name=str(ds.display_name or ds.key), data=data.copy(),
        curve_mapping=dict(ds.curve_mapping),
        aux_curves={k: v for k, v in (ds.lrlc_curves or {}).items() if v},
        core=core, core_labels=labels, results=results, zones=zones, units=units,
        ml_outputs=outputs.copy() if outputs is not None else None,
        data_version=ds.data_version, params_hash=model.well_params_hash(ds, include_ml=False))


def well_inputs(model, keys: Optional[Sequence[str]] = None) -> List[WellInput]:
    wells = model.project.wells if keys is None else [model.project.get(k) for k in keys]
    out = (well_input(model, ds) for ds in wells if ds is not None)
    return [w for w in out if w is not None]


# ---------------------------------------------------------------------------
# Model writes (GUI thread, explicit user action only)
# ---------------------------------------------------------------------------
def _ml(model) -> dict:
    project = model.project
    if not isinstance(getattr(project, "ml", None), dict):
        project.ml = ml_defaults()
    project.ml.setdefault("specs", {})
    project.ml.setdefault("settings", ml_defaults()["settings"])
    return project.ml


def spec_of(model, model_id: str) -> Optional[MLSpec]:
    d = (_ml(model).get("specs") or {}).get(model_id)
    return MLSpec.from_dict(d) if d else None


def register_model(model, trained: TrainedModel) -> str:
    """Add a trained model to the project (spec in ``project.ml``, estimator in memory)."""
    ml = _ml(model)
    spec = trained.spec
    old = ml["specs"].get(spec.model_id) or {}
    if old.get("apply") and not spec.apply:
        spec.apply = dict(old["apply"])              # a retrain keeps where it was applied
    ml["specs"][spec.model_id] = spec.to_dict()
    model.project.ml_models[spec.model_id] = trained
    model.mark_dirty()
    return spec.model_id


def status_of(model, model_id: str) -> str:
    spec = spec_of(model, model_id)
    if spec is None:
        return STATUS_NEEDS_RETRAINING
    trained = model_id in model.project.ml_models
    current = model._rock_types_content_hash() if spec.task == "rocktype" else None
    if spec.task == "property":
        # The labels are the training wells' results: a parameter change there makes it stale.
        from modules.ml.registry import content_hash
        wells = {str(ds.key): ds for ds in model.project.wells}
        if all(k in wells for k in spec.training_wells):
            current = content_hash({k: model.well_params_hash(wells[k], include_ml=False)
                                    for k in spec.training_wells})
    return model_status(spec, trained, current)


def apply_refusal(ds, spec: MLSpec) -> Optional[str]:
    """Why ``spec`` cannot be applied to ``ds``, or None."""
    if ds.las_data is None:
        return "no log data"
    if spec.task in TARGET_TASKS:
        clash = name_collisions(ds.las_data.columns, spec.target)
        if clash:
            return (f"the well already has a curve named {', '.join(clash)}; rename it before "
                    "applying the model")
    return None


def store_output(model, ds, result: ApplyResult) -> None:
    """Put one prediction on the well (``ml_outputs`` columns and the ``ml_applied`` record).

    The measured data is not touched and the data version does not change.
    """
    frame = result.frame
    if ds.las_data is None or len(frame) != len(ds.las_data):
        raise ValueError("the prediction does not match the well's samples")
    out = getattr(ds, "ml_outputs", None)
    if out is None or len(out) != len(frame):
        out = pd.DataFrame({"DEPTH": frame["DEPTH"].to_numpy()})
    else:
        out = out.copy()
    for name in frame.columns:
        if name != "DEPTH":
            out[name] = frame[name].to_numpy()
    ds.ml_outputs = out
    applied = dict(getattr(ds, "ml_applied", None) or {})
    applied[result.prefix] = dict(result.record)
    ds.ml_applied = applied
    spec = (_ml(model).get("specs") or {}).get(result.record["model_id"])
    if spec is not None:
        record = spec.setdefault("apply", {})
        wells = [w for w in record.get("wells", []) if w != ds.key] + [ds.key]
        record.update(wells=wells, mode=result.record["options"]["mode"],
                      options=dict(result.record["options"]))
        model.mark_dirty()


def can_feed_run(model, ds, model_id: str, prefix: str) -> bool:
    """True when the well holds a current, non-display output of ``model_id`` under ``prefix``."""
    block_spec = (_ml(model).get("specs") or {}).get(model_id) or {}
    record = (getattr(ds, "ml_applied", None) or {}).get(prefix) or {}
    if block_spec.get("display_only") or record.get("display_only"):
        return False
    return output_available(record, model_id, ds.data_version)


def perm_output_available(model, ds) -> bool:
    """True when ``ds`` holds a current ``PERM_ML`` a run may take as a permeability."""
    record = (getattr(ds, "ml_applied", None) or {}).get("PERM") or {} if ds is not None else {}
    model_id = record.get("model_id")
    return bool(model_id) and can_feed_run(model, ds, model_id, "PERM")


def set_input(model, ds, ctype: str, model_id: Optional[str]) -> None:
    """Use (or stop using, with ``model_id`` None) a filled curve in the analysis of ``ds``."""
    ctype = str(ctype).upper()
    inputs = dict(getattr(ds, "ml_inputs", None) or {})
    if model_id is None:
        if inputs.pop(ctype, None) is None:
            return
    else:
        if ctype not in RUN_INPUT_TYPES:
            raise ValueError(f"{ctype} cannot be used as an analysis input; only "
                             f"{', '.join(RUN_INPUT_TYPES)} can")
        spec = spec_of(model, model_id)
        if spec is None or spec.task != "impute" or spec.target != ctype:
            raise ValueError(f"model {model_id} does not impute {ctype}")
        if spec.display_only:
            raise ValueError("a display model cannot feed the analysis")
        record = (getattr(ds, "ml_applied", None) or {}).get(ctype) or {}
        if record.get("model_id") == model_id and record.get("display_only"):
            raise ValueError("a predict-everywhere output is for QC only; apply the model in "
                             "fill mode to use it in the analysis")
        inputs[ctype] = {"model_id": model_id}
    ds.ml_inputs = inputs
    model.mark_dirty()


def set_propagation(model, mode: str, model_id: Optional[str] = None) -> None:
    """Rock-type propagation: ``cutoff`` (the log cutoffs) or ``ml`` with a classifier id."""
    if mode == "ml":
        spec = spec_of(model, model_id or "")
        if spec is None or spec.task != "rocktype":
            raise ValueError("ML propagation needs a rock-type classifier")
        if spec.display_only:
            raise ValueError("a display model cannot feed the analysis")
        value = {"mode": "ml", "model_id": model_id}
    else:
        value = {"mode": "cutoff", "model_id": None}
    if propagation(_ml(model)) != value:
        _ml(model)["settings"]["rock_type_propagation"] = value
        model.mark_dirty()


def settings_referring(model, model_id: str) -> List[str]:
    """Texts naming every setting that refers to ``model_id`` (shown before a discard)."""
    out = []
    spec = spec_of(model, model_id)
    for ds in model.project.wells:
        for ctype, entry in (getattr(ds, "ml_inputs", None) or {}).items():
            if (entry or {}).get("model_id") == model_id:
                out.append(f"{ds.display_name or ds.key}: filled {ctype} used in the analysis")
    if propagation(_ml(model)).get("model_id") == model_id:
        out.append("rock-type propagation (ML)")
    if spec is not None and spec.task == "perm":
        others = [k for k, v in _ml(model)["specs"].items()
                  if k != model_id and v.get("task") == "perm" and not v.get("display_only")]
        if not others:
            if getattr(model, "perm_primary", None) == PERM_PRIMARY_ML:
                out.append("primary permeability ML (project)")
            for ds in model.project.wells:
                entry = (ds.overrides or {}).get("perm_primary") or {}
                if entry.get("value") == PERM_PRIMARY_ML:
                    out.append(f"{ds.display_name or ds.key}: primary permeability ML")
            if str((model.project.shf or {}).get("perm_source")) == PERM_ML_COLUMN:
                out.append("saturation-height permeability source PERM_ML")
    return out


def discard_model(model, model_id: str) -> List[str]:
    """Remove a model and reset every setting that refers to it; returns what was reset."""
    reset = settings_referring(model, model_id)
    ml = _ml(model)
    spec = spec_of(model, model_id)
    for ds in model.project.wells:
        inputs = {t: e for t, e in (getattr(ds, "ml_inputs", None) or {}).items()
                  if (e or {}).get("model_id") != model_id}
        if inputs != (getattr(ds, "ml_inputs", None) or {}):
            ds.ml_inputs = inputs
        applied = getattr(ds, "ml_applied", None) or {}
        for prefix in [p for p, r in applied.items() if (r or {}).get("model_id") == model_id]:
            columns = applied[prefix].get("columns") or []
            if ds.ml_outputs is not None:
                ds.ml_outputs = ds.ml_outputs.drop(columns=[c for c in columns
                                                             if c in ds.ml_outputs.columns])
            ds.ml_applied = {p: r for p, r in applied.items() if p != prefix}
            applied = ds.ml_applied
    if propagation(ml).get("model_id") == model_id:
        ml["settings"]["rock_type_propagation"] = {"mode": "cutoff", "model_id": None}
    if spec is not None and spec.task == "perm" and any("permeability" in r for r in reset):
        if getattr(model, "perm_primary", None) == PERM_PRIMARY_ML:
            model.perm_primary = "Timur"
        for ds in model.project.wells:
            entry = (ds.overrides or {}).get("perm_primary") or {}
            if entry.get("value") == PERM_PRIMARY_ML:
                entry["value"] = "Timur"
        if str((model.project.shf or {}).get("perm_source")) == PERM_ML_COLUMN:
            model.project.shf["perm_source"] = "auto"
    ml["specs"].pop(model_id, None)
    model.project.ml_models.pop(model_id, None)
    model.mark_dirty()
    return reset


def stale_outputs(model, ds) -> Dict[str, str]:
    """``{prefix: reason}`` for the well's outputs that are no longer current."""
    out = {}
    specs = _ml(model).get("specs") or {}
    for prefix, record in (getattr(ds, "ml_applied", None) or {}).items():
        model_id = record.get("model_id")
        spec = specs.get(model_id)
        if spec is None:
            out[prefix] = "the model was discarded or retrained to another id"
        elif record.get("data_version") != ds.data_version:
            out[prefix] = "the well's data changed"
        elif spec.get("task") == "rocktype" and spec.get("inputs_hash") and \
                spec.get("inputs_hash") != model._rock_types_content_hash():
            out[prefix] = "the rock-type definitions changed"
        elif (spec.get("feature_spec") or {}).get("derived") and \
                record.get("params_hash") != model.well_params_hash(ds, include_ml=False):
            out[prefix] = "the well's parameters changed"
        else:
            from modules.ml.features import FeatureSpec, resolved_mnemonics
            from types import SimpleNamespace
            shim = SimpleNamespace(
                data=ds.las_data, curve_mapping=ds.curve_mapping, results=ds.results,
                aux_curves={k: v for k, v in (ds.lrlc_curves or {}).items() if v},
                ml_outputs=ds.ml_outputs)
            now = resolved_mnemonics(shim, spec.get("features") or [],
                                     FeatureSpec.from_dict(spec.get("feature_spec")))
            if now != (record.get("mnemonics") or {}):
                out[prefix] = "a feature curve was remapped"
    return out


def request_from_spec(model, spec: MLSpec) -> MLRequest:
    """The training request that reproduces ``spec`` (for Retrain)."""
    from version import APP_VERSION

    v = spec.validation or {}
    return MLRequest(
        task=spec.task, target=spec.target if spec.task in TARGET_TASKS else "", family=spec.family,
        params=dict(spec.params), random_state=int(spec.random_state),
        feature_spec=spec.feature_spec_obj, scheme=v.get("scheme"), k=int(v.get("k", 5)),
        gap_ft=float(v.get("gap_ft", 10.0)), max_dist_ft=float(v.get("max_dist_ft", 2.0)),
        rock_types=model.project.rock_types if spec.task not in TARGET_TASKS else None,
        app_version=APP_VERSION, blind_wells=tuple(v.get("blind_wells") or ()))


def missing_wells(model, spec: MLSpec) -> List[str]:
    """Training and test wells of ``spec`` that are not in the project (they block a retrain)."""
    return [w for w in all_wells(spec) if w not in model.project]


def all_wells(spec: MLSpec) -> List[str]:
    """The wells a retrain of ``spec`` reads: its training wells, then its blind test wells."""
    blind = [str(w) for w in (spec.validation or {}).get("blind_wells") or []]
    return list(dict.fromkeys([str(w) for w in spec.training_wells] + blind))


def retrain_diff(old: MLSpec, new: MLSpec) -> dict:
    """What a retrain changed: ``reproduced`` when fingerprint, version and seed are equal."""
    same = (old.fingerprint == new.fingerprint and old.sklearn_version == new.sklearn_version
            and old.random_state == new.random_state)
    return {"reproduced": bool(same and old.model_id == new.model_id),
            "fingerprint_changed": old.fingerprint != new.fingerprint,
            "sklearn_changed": old.sklearn_version != new.sklearn_version,
            "old_id": old.model_id, "new_id": new.model_id,
            "old_headline": (old.card or {}).get("headline") or {},
            "new_headline": (new.card or {}).get("headline") or {}}


def adopt_retrained(model, old_id: str, trained: TrainedModel) -> str:
    """Register a retrained model in place of ``old_id`` and move the settings to the new id."""
    old = spec_of(model, old_id)
    new_id = trained.spec.model_id
    if old is not None and not trained.spec.apply:
        trained.spec.apply = dict(old.apply or {})
    register_model(model, trained)
    if new_id != old_id:
        for ds in model.project.wells:
            inputs = getattr(ds, "ml_inputs", None) or {}
            for entry in inputs.values():
                if (entry or {}).get("model_id") == old_id:
                    entry["model_id"] = new_id
        prop = propagation(_ml(model))
        if prop.get("model_id") == old_id:
            _ml(model)["settings"]["rock_type_propagation"] = {"mode": "ml", "model_id": new_id}
        _ml(model)["specs"].pop(old_id, None)
        model.project.ml_models.pop(old_id, None)
    return new_id


# ---------------------------------------------------------------------------
# Workers
# ---------------------------------------------------------------------------
class MLSignals(QObject):
    started = pyqtSignal(str)                 # task id
    progress = pyqtSignal(str, int)           # message, percent
    finished = pyqtSignal(str, object)        # task id, TrainingResult | list of ApplyResult
    failed = pyqtSignal(str, str)             # task id, message
    cancelled = pyqtSignal(str)


def _thread_limit():
    """Limit OpenMP and BLAS threads inside a worker (leaves one core for the GUI)."""
    try:
        from threadpoolctl import threadpool_limits
        return threadpool_limits(limits=max(1, (os.cpu_count() or 2) - 1))
    except Exception:              # threadpoolctl missing: run unlimited
        import contextlib
        return contextlib.nullcontext()


class MLTrainWorker(QRunnable):
    """Build the set, validate fold by fold, fit the final model. Never reads the model."""

    def __init__(self, task_id: str, request: MLRequest, wells: Sequence[WellInput]):
        super().__init__()
        self.task_id, self.request, self.wells = task_id, request, list(wells)
        self.signals = MLSignals()
        self._cancel = threading.Event()

    def cancel(self) -> None:
        self._cancel.set()

    def run(self) -> None:
        try:
            self.signals.started.emit(self.task_id)
            with _thread_limit():
                result = train(self.request, self.wells, cancel=self._cancel.is_set,
                               progress=self.signals.progress.emit)
            if self._cancel.is_set():
                self.signals.cancelled.emit(self.task_id)
                return
            self.signals.finished.emit(self.task_id, result)
        except Cancelled:
            self.signals.cancelled.emit(self.task_id)
        except TrainingBlocked as exc:
            self.signals.failed.emit(self.task_id, "; ".join(exc.reasons))
        except Exception as exc:
            logger.error("ML training failed: %s\n%s", exc, traceback.format_exc())
            self.signals.failed.emit(self.task_id, f"Training failed: {exc}")


class MLPredictWorker(QRunnable):
    """Apply a trained model to well snapshots; returns one ``ApplyResult`` per well."""

    def __init__(self, task_id: str, trained: TrainedModel, wells: Sequence[WellInput],
                 options: Optional[dict] = None):
        super().__init__()
        self.task_id, self.trained, self.wells = task_id, trained, list(wells)
        self.options = dict(options or {})
        self.signals = MLSignals()
        self._cancel = threading.Event()

    def cancel(self) -> None:
        self._cancel.set()

    def run(self) -> None:
        try:
            self.signals.started.emit(self.task_id)
            out = []
            with _thread_limit():
                for i, well in enumerate(self.wells):
                    if self._cancel.is_set():
                        self.signals.cancelled.emit(self.task_id)
                        return
                    self.signals.progress.emit(f"Predicting {well.display_name}...",
                                               int(100 * i / max(1, len(self.wells))))
                    out.append(apply_model(self.trained, well, self.options))
            self.signals.finished.emit(self.task_id, out)
        except Exception as exc:
            logger.error("ML prediction failed: %s\n%s", exc, traceback.format_exc())
            self.signals.failed.emit(self.task_id, f"Prediction failed: {exc}")


class MLService(QObject):
    """One ML task at a time on a pool of its own, so it never starves the analysis runs."""

    started = pyqtSignal(str)
    progress = pyqtSignal(str, int)
    trained = pyqtSignal(str, object)         # task id, TrainingResult (not registered yet)
    predicted = pyqtSignal(str, object)       # task id, list of ApplyResult (not stored yet)
    failed = pyqtSignal(str, str)
    cancelled = pyqtSignal(str)
    busy_changed = pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._worker = None
        self._count = 0

    @property
    def available(self) -> bool:
        return HAS_SKLEARN

    def is_busy(self) -> bool:
        return self._worker is not None

    def _start(self, worker, done_signal) -> str:
        if self._worker is not None:
            raise RuntimeError("an ML task is already running")
        self._worker = worker
        s = worker.signals
        s.started.connect(self.started.emit)
        s.progress.connect(self.progress.emit)
        s.finished.connect(lambda tid, obj: self._done(done_signal, tid, obj))
        s.failed.connect(lambda tid, msg: self._done(self.failed, tid, msg))
        s.cancelled.connect(lambda tid: self._done(self.cancelled, tid))
        self.busy_changed.emit(True)
        self._pool.start(worker)
        return worker.task_id

    def _done(self, signal, *args) -> None:
        self._worker = None
        self.busy_changed.emit(False)
        signal.emit(*args)

    def _next_id(self, kind: str) -> str:
        self._count += 1
        return f"{kind}-{self._count}"

    def train(self, request: MLRequest, wells: Sequence[WellInput]) -> str:
        return self._start(MLTrainWorker(self._next_id("train"), request, wells), self.trained)

    def predict(self, trained: TrainedModel, wells: Sequence[WellInput],
                options: Optional[dict] = None) -> str:
        return self._start(MLPredictWorker(self._next_id("predict"), trained, wells, options),
                           self.predicted)

    def cancel(self) -> None:
        if self._worker is not None:
            self._worker.cancel()

    def wait(self, msecs: int = 30000) -> bool:
        return self._pool.waitForDone(msecs)
