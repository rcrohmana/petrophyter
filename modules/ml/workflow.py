"""Train a model from well snapshots and apply it to a well. Qt-free; used by the service workers."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Callable, Dict, List, Optional, Sequence

import numpy as np
import pandas as pd

from modules.ml import FLAG_NONE, FLAG_REDUCED, SKLEARN_VERSION, TARGET_TASKS
from modules.ml.dataset import (
    PROPERTY_NOTE, TrainingSet, WellInput, build_imputation_set, build_perm_set,
    build_property_set, build_rocktype_set,
    check_gates, depth_note)
from modules.ml.features import (
    FeatureSpec, column_name, domain_of_applicability, dominant_out_of_domain, feature_frame,
    resolved_mnemonics)
from modules.ml.inputs import apply_record_hash, flag_name, ml_name
from modules.ml.models import (
    DEFAULT_FAMILY, PROBA_THRESHOLD, Cancelled, fit, is_classifier, make_estimator, n_iter_of,
    predict, resolved_params)
from modules.ml.registry import (
    MLSpec, ModelCard, TrainedModel, content_hash, is_display_only, make_model_id, now_iso,
    rock_types_hash)
from modules.ml.validation import (
    BLIND, DEFAULT_BLOCKS, DEFAULT_GAP_FT, CVResult, Fold, cross_validate, masked_gap_test)

REFS = {"hgb": ["friedman2001"], "rf": ["breiman2001"], "ridge": ["hoerl1970"], "knn": []}
COMMON_REFS = ["pedregosa2011", "roberts2017"]
SUPPORT_NOTE = "a core plug samples about 1 in.; the logs average about 2 ft"
PROBA_NOTE = "the class score is a model score, not a calibrated probability"
DOMAIN_NOTE = ("the training range is a box per feature; it does not detect empty regions "
               "inside the box")
EARLY_STOP_NOTE = "early stopping uses a random split inside the training fold only"


class TrainingBlocked(ValueError):
    """A gate failed; ``reasons`` are shown as they are."""

    def __init__(self, reasons: List[str]):
        super().__init__("; ".join(reasons))
        self.reasons = list(reasons)


@dataclass
class MLRequest:
    task: str
    target: str = ""
    family: str = DEFAULT_FAMILY
    params: dict = field(default_factory=dict)
    random_state: int = 42
    feature_spec: FeatureSpec = field(default_factory=FeatureSpec)
    scheme: Optional[str] = None
    k: int = DEFAULT_BLOCKS
    gap_ft: float = DEFAULT_GAP_FT
    max_dist_ft: float = 2.0
    rock_types: Optional[dict] = None           # Project.rock_types (rocktype task)
    masked_gap: bool = True
    app_version: str = ""
    # With scheme "blind": the test wells. Never trained on, scored once with the final model.
    blind_wells: tuple = ()


@dataclass
class TrainingResult:
    model: TrainedModel
    cv: CVResult
    dataset: TrainingSet
    gate_warnings: List[str]
    # What the model was scored on: ``dataset`` itself, or with the test wells' rows appended
    # and one fold per test well (a blind test).
    validation_set: Optional[TrainingSet] = None
    folds: Optional[list] = None


def build_set(request: MLRequest, wells: Sequence[WellInput]) -> TrainingSet:
    spec = request.feature_spec
    blind = {str(k) for k in request.blind_wells} if request.scheme == BLIND else set()
    wells = sorted((w for w in wells if str(w.key) not in blind),
                   key=lambda w: str(w.key))            # row order must not depend on the caller
    if request.task == "impute":
        return build_imputation_set(wells, request.target, spec.curves, spec)
    if request.task == "property":
        return build_property_set(wells, request.target, spec.curves, spec)
    if request.task == "perm":
        settings = (request.rock_types or {}).get("settings")
        return build_perm_set(wells, spec.curves, spec, request.max_dist_ft, settings)
    if request.task == "rocktype":
        rt_set = ((request.rock_types or {}).get("sets") or {}).get("*")
        return build_rocktype_set(wells, spec.curves, spec, request.max_dist_ft, rt_set)
    raise ValueError(f"unknown task: {request.task}")


NO_TEST_WELL = "choose at least one test well"
NO_TRAIN_WELL = "choose at least one training well besides the test wells"


def blind_validation_set(request: MLRequest, wells: Sequence[WellInput], ts: TrainingSet):
    """The set a blind test is scored on: ``(combined set, folds, notes)``.

    The rows of ``ts`` (the training wells) are followed by the rows of every test well that
    can be scored, assembled with the features the model is trained on. One fold per test
    well: trained on all the training rows, tested on that well. A test well that lacks a
    feature, or has no usable row, is named in the notes and gets no fold.
    """
    from modules.ml.features import DERIVED_TYPES

    by_key = {str(w.key): w for w in wells}
    fs = request.feature_spec
    fixed = replace(fs, curves=tuple(f for f in ts.features if f not in DERIVED_TYPES), extra=(),
                    derived=tuple(f for f in ts.features if f in DERIVED_TYPES))
    one = replace(request, blind_wells=(), feature_spec=fixed)
    notes: List[str] = []
    parts = [ts]
    for key in dict.fromkeys(str(k) for k in request.blind_wells):
        well = by_key.get(key)
        if well is None:
            notes.append(f"test well {key} is not in the project; not scored")
            continue
        bs = build_set(one, [well])
        if tuple(bs.features) != tuple(ts.features):
            missing = [f for f in ts.features if f not in bs.features]
            notes.append(f"test well {well.display_name} cannot be scored: it lacks "
                         f"{', '.join(missing) or 'a feature'}")
        elif len(bs) == 0:
            notes.append(f"test well {well.display_name} cannot be scored: no usable sample")
        else:
            parts.append(bs)
    columns = list(ts.X.columns)
    combined = TrainingSet(
        X=pd.concat([p.X[columns] for p in parts], ignore_index=True),
        y=pd.concat([p.y for p in parts], ignore_index=True).rename(ts.target),
        groups=pd.concat([p.groups for p in parts], ignore_index=True).rename("well"),
        depth=pd.concat([p.depth for p in parts], ignore_index=True).rename("DEPTH"),
        meta=pd.concat([p.meta for p in parts], ignore_index=True),
        excluded=dict(ts.excluded), feature_notes=list(ts.feature_notes),
        well_notes=list(ts.well_notes), fingerprint=ts.fingerprint, features=ts.features,
        task=ts.task, target=ts.target)
    train_rows = np.arange(len(ts))
    folds, start = [], len(ts)
    for part in parts[1:]:
        folds.append(Fold(str(part.groups.iloc[0]), train_rows, np.arange(start, start + len(part))))
        start += len(part)
    return combined, folds, notes


def train(request: MLRequest, wells: Sequence[WellInput],
          cancel: Optional[Callable[[], bool]] = None,
          progress: Optional[Callable[[str, int], None]] = None) -> TrainingResult:
    """Build the set, validate by held-out wells, fit on everything, and write the card."""
    def say(msg, pct):
        if progress is not None:
            progress(msg, pct)

    say("Building the training set...", 3)
    ts = build_set(request, wells)
    blockers, gate_warnings = check_gates(ts, request.rock_types if request.task == "rocktype" else None)
    if blockers:
        raise TrainingBlocked(blockers)
    if cancel is not None and cancel():
        raise Cancelled()
    params = resolved_params(request.family, request.params)
    blind_notes: List[str] = []
    validation_set, folds = ts, None
    if request.scheme == BLIND:
        # The score comes from the test wells alone; the training wells are not cross-validated.
        if not request.blind_wells:
            raise TrainingBlocked([NO_TEST_WELL])
        validation_set, folds, blind_notes = blind_validation_set(request, wells, ts)
        if not folds:
            raise TrainingBlocked(blind_notes or [NO_TEST_WELL])
    cv = cross_validate(validation_set, request.family, params, request.random_state,
                        request.scheme, request.k, request.gap_ft, cancel, progress, folds=folds)
    gaps: Dict[str, dict] = {}
    if request.task == "impute" and request.masked_gap:
        say("Masked-gap test...", 82)
        gaps = masked_gap_test(ts, request.family, params, request.random_state, cancel=cancel)
    say("Fitting the final model...", 90)
    estimator = fit(make_estimator(request.family, request.task, params, request.random_state),
                    ts.X.to_numpy(dtype=float), ts.y.to_numpy(), cancel)
    domain = domain_of_applicability(ts.X)
    spec_dict = request.feature_spec.to_dict()
    wells_used = ts.wells
    target = ts.target
    display = is_display_only(request.task, target, ts.features, request.feature_spec)
    notes = [DOMAIN_NOTE]
    if request.task == "property":
        notes.append(PROPERTY_NOTE)
    elif request.task != "impute":
        from modules.rock_typing import OVERBURDEN_NOTE
        notes += [depth_note([w for w in wells if w.key in wells_used]), SUPPORT_NOTE, OVERBURDEN_NOTE, "core permeability is horizontal"]
    if is_classifier(request.task):
        notes.append(PROBA_NOTE)
    if request.family == "hgb":
        notes.append(EARLY_STOP_NOTE)
    gr_ranges = {}
    if "GR" in ts.X.columns:
        for w in wells_used:
            v = ts.X.loc[(ts.groups == w).to_numpy(), "GR"].to_numpy(dtype=float)
            gr_ranges[str(w)] = [float(np.percentile(v, 5)), float(np.percentile(v, 95))]
    card = ModelCard(
        scheme=cv.scheme, folds=cv.folds, metrics_by_well=cv.metrics_by_fold,
        metrics_pooled=cv.metrics_pooled, headline=cv.headline, baselines=cv.baselines,
        masked_gap=gaps, domain=domain.to_dict(), n_train=len(ts),
        rows_by_well={str(w): int(c) for w, c in ts.groups.value_counts().items()},
        classes=(sorted(int(c) for c in pd.unique(ts.y)) if is_classifier(request.task) else []),
        gr_ranges=gr_ranges, excluded=dict(ts.excluded), feature_notes=list(ts.feature_notes),
        well_notes=list(ts.well_notes), warnings=list(cv.warnings) + list(gate_warnings),
        notes=notes, n_iter=n_iter_of(estimator), blind_notes=blind_notes,
        refs=REFS.get(request.family, []) + COMMON_REFS
        + (["amaefule1993"] if request.task == "rocktype" else []))
    validation = {"scheme": cv.scheme, "k": request.k, "gap_ft": request.gap_ft,
                  "max_dist_ft": request.max_dist_ft}
    if cv.scheme == BLIND:
        validation["blind_wells"] = [str(k) for k in request.blind_wells]
    if request.task == "rocktype":
        inputs_hash = rock_types_hash(request.rock_types)
    elif request.feature_spec.derived or request.task == "property":
        inputs_hash = content_hash({w.key: w.params_hash for w in wells if w.key in wells_used})
    else:
        inputs_hash = ""
    model_id = make_model_id(request.task, target, spec_dict, ts.features, request.family, params,
                             request.random_state, wells_used, ts.fingerprint, SKLEARN_VERSION)
    spec = MLSpec(
        model_id=model_id, task=request.task, target=target, family=request.family, params=params,
        random_state=request.random_state, feature_spec=spec_dict, features=list(ts.features),
        uses_rt="RT" in ts.features, display_only=display, training_wells=[str(w) for w in wells_used],
        validation=validation, fingerprint=ts.fingerprint, inputs_hash=inputs_hash,
        created=now_iso(), sklearn_version=SKLEARN_VERSION, app_version=request.app_version,
        apply={}, card=card.to_dict())
    say("Done", 100)
    return TrainingResult(TrainedModel(spec, estimator, domain), cv, ts, gate_warnings,
                          validation_set, folds)


# ---------------------------------------------------------------------------
# Applying a model to a well
# ---------------------------------------------------------------------------
DEFAULT_APPLY = {"mode": "fill", "allow_missing": False, "proba_threshold": PROBA_THRESHOLD,
                 "median_filter": 0}
PREFIX = {"perm": "PERM", "rocktype": "ROCK_TYPE"}


def output_prefix(spec: MLSpec) -> str:
    return spec.target if spec.task in TARGET_TASKS else PREFIX[spec.task]


def output_columns(spec: MLSpec) -> List[str]:
    if spec.task in TARGET_TASKS:
        return [ml_name(spec.target), flag_name(spec.target)]
    if spec.task == "perm":
        return ["PERM_ML", "PERM_ML_FLAG"]
    return ["ROCK_TYPE_ML", "ROCK_TYPE_ML_P", "ROCK_TYPE_ML_FLAG"]


def apply_options(options: Optional[dict]) -> dict:
    out = dict(DEFAULT_APPLY)
    for key, value in (options or {}).items():
        if key in out and value is not None:
            out[key] = value
    if out["mode"] not in ("fill", "everywhere"):
        out["mode"] = "fill"
    return out


@dataclass
class ApplyResult:
    well_key: str
    prefix: str
    frame: pd.DataFrame            # DEPTH + the output columns, one row per log sample
    record: dict                   # the ds.ml_applied entry
    stats: dict


def _median_filter(labels: np.ndarray, n: int) -> np.ndarray:
    n = int(n)
    if n < 3:
        return labels
    n += (n + 1) % 2
    s = pd.Series(np.where(labels > 0, labels, np.nan).astype(float))
    med = s.rolling(n, center=True, min_periods=1).median()
    return np.where(labels > 0, np.round(med.to_numpy()), 0).astype(int)


def apply_model(model: TrainedModel, well: WellInput, options: Optional[dict] = None) -> ApplyResult:
    """Predict for every log sample of ``well``; the measured data is not touched."""
    from modules.rock_typing import PERM_CLIP

    spec = model.spec
    fs = spec.feature_spec_obj
    opts = apply_options(options)
    X = feature_frame(well, spec.features, fs)
    X = X[[column_name(t, fs) for t in spec.features]]
    r = predict(model.estimator, X.to_numpy(dtype=float), model.domain, spec.family, spec.task,
                bool(opts["allow_missing"]), float(opts["proba_threshold"]))
    value, flag = r["value"], r["flag"]
    depth = pd.to_numeric(well.data["DEPTH"], errors="coerce").to_numpy(dtype=float)
    frame = pd.DataFrame({"DEPTH": depth})
    stats = {"n_total": int(len(depth)), "n_incomplete": int(r["n_incomplete"])}
    if spec.task == "impute":
        name = (well.curve_mapping or {}).get(spec.target)
        if name and name != "None" and name in well.data.columns:
            measured = np.isfinite(pd.to_numeric(well.data[name], errors="coerce").to_numpy(dtype=float))
        else:
            measured = np.zeros(len(depth), dtype=bool)
        if opts["mode"] == "fill":
            value = np.where(measured, np.nan, value)
            flag = np.where(measured, FLAG_NONE, flag)
        else:
            flag = np.where(measured, FLAG_NONE, flag)       # QC: no flag at measured samples
        frame[ml_name(spec.target)] = value
        frame[flag_name(spec.target)] = flag.astype(int)
        stats["n_measured"] = int(measured.sum())
        predicted = np.isfinite(value) & ~measured if opts["mode"] == "fill" else np.isfinite(value)
    elif spec.task == "property":
        # A fraction: kept inside 0..1. Predicted everywhere, beside the run's own curve.
        clipped = np.isfinite(value) & ((value < 0.0) | (value > 1.0))
        frame[ml_name(spec.target)] = np.where(np.isfinite(value), np.clip(value, 0.0, 1.0), np.nan)
        frame[flag_name(spec.target)] = flag.astype(int)
        stats["n_clipped"] = int(clipped.sum())
        predicted = np.isfinite(value)
    elif spec.task == "perm":
        with np.errstate(over="ignore", invalid="ignore"):
            k = np.power(10.0, value)
        low = np.isfinite(k) & (k < PERM_CLIP[0])
        high = np.isfinite(k) & (k > PERM_CLIP[1])
        frame["PERM_ML"] = np.where(np.isfinite(k), np.clip(k, *PERM_CLIP), np.nan)
        frame["PERM_ML_FLAG"] = flag.astype(int)
        stats["clip_low"], stats["clip_high"] = int(low.sum()), int(high.sum())
        predicted = np.isfinite(k)
    else:
        labels = _median_filter(value.astype(int), int(opts["median_filter"] or 0))
        frame["ROCK_TYPE_ML"] = labels
        frame["ROCK_TYPE_ML_P"] = r["proba"]
        frame["ROCK_TYPE_ML_FLAG"] = flag.astype(int)
        predicted = labels > 0
    reduced = predicted & (flag == FLAG_REDUCED)
    stats["n_predicted"] = int(predicted.sum())
    stats["n_reduced"] = int(reduced.sum())
    stats["dominant"] = dominant_out_of_domain(X.to_numpy(dtype=float)[predicted], model.domain) \
        if predicted.any() else None
    stats["share_reduced"] = float(reduced.sum() / predicted.sum()) if predicted.any() else 0.0
    mnemonics = resolved_mnemonics(well, spec.features, fs)
    record = {"model_id": spec.model_id, "apply": apply_record_hash(spec.model_id, opts, mnemonics),
              "options": opts, "mnemonics": mnemonics, "data_version": well.data_version,
              "params_hash": well.params_hash, "date": now_iso(), "task": spec.task,
              "target": spec.target, "columns": output_columns(spec), "stats": stats,
              "display_only": bool(spec.display_only or (spec.task == "impute"
                                                         and opts["mode"] != "fill"))}
    return ApplyResult(well.key, output_prefix(spec), frame, record, stats)
