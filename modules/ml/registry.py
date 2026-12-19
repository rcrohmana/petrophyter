"""Model spec (what a session stores), model card and the in-memory trained model.

A spec is plain JSON: configuration, training wells, features, seed, data fingerprint and the
card with its metrics. Weights are never serialised; a model is rebuilt by retraining.
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

import numpy as np

from modules.ml.features import DERIVED_TYPES, Domain, FeatureSpec, is_synthetic

STATUS_TRAINED = "Trained"
STATUS_NEEDS_RETRAINING = "Needs retraining"
STATUS_STALE = "Stale"
STATUS_DISPLAY = "Display only"


def _clean(value: Any) -> Any:
    """Plain JSON types only (numpy scalars and arrays converted, NaN kept as None)."""
    if isinstance(value, dict):
        return {str(k): _clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_clean(v) for v in value]
    if isinstance(value, np.ndarray):
        return [_clean(v) for v in value.tolist()]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        v = float(value)
        return v if np.isfinite(v) else None
    if isinstance(value, (np.bool_,)):
        return bool(value)
    return value


def content_hash(value: Any) -> str:
    return hashlib.sha1(json.dumps(_clean(value), sort_keys=True, default=str).encode("utf-8")).hexdigest()


def rock_types_hash(rock_types: Optional[dict]) -> str:
    """Content hash of the rock-type definitions (not the per-session revision counter)."""
    return content_hash(rock_types) if rock_types else ""


def make_model_id(task, target, feature_spec: dict, features, family, params, random_state,
                  wells, fingerprint, sklearn_version, validation=None) -> str:
    payload = {"task": task, "target": target, "feature_spec": feature_spec,
               "features": list(features), "family": family, "params": params,
               "random_state": random_state, "wells": sorted(str(w) for w in wells),
               "fingerprint": fingerprint, "sklearn": sklearn_version}
    return content_hash(payload)[:12]


@dataclass
class ModelCard:
    scheme: str = ""
    folds: List[str] = field(default_factory=list)
    metrics_by_well: Dict[str, dict] = field(default_factory=dict)
    metrics_pooled: dict = field(default_factory=dict)
    headline: Dict[str, dict] = field(default_factory=dict)
    baselines: Dict[str, dict] = field(default_factory=dict)
    masked_gap: Dict[str, dict] = field(default_factory=dict)
    domain: dict = field(default_factory=dict)
    n_train: int = 0
    rows_by_well: Dict[str, int] = field(default_factory=dict)
    classes: List[int] = field(default_factory=list)
    gr_ranges: Dict[str, List[float]] = field(default_factory=dict)
    excluded: Dict[str, int] = field(default_factory=dict)
    feature_notes: List[str] = field(default_factory=list)
    well_notes: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    n_iter: Optional[int] = None
    clip_counts: Dict[str, int] = field(default_factory=dict)
    refs: List[str] = field(default_factory=list)
    # Blind test: metrics of the final model on wells it was never trained on, by well key.
    blind: Dict[str, dict] = field(default_factory=dict)
    blind_notes: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return _clean(asdict(self))

    @classmethod
    def from_dict(cls, d: Optional[dict]) -> "ModelCard":
        d = d if isinstance(d, dict) else {}
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in d.items() if k in known})


@dataclass
class MLSpec:
    model_id: str
    task: str
    target: str
    family: str
    params: dict = field(default_factory=dict)
    random_state: int = 42
    feature_spec: dict = field(default_factory=dict)
    features: List[str] = field(default_factory=list)       # feature types kept, in order
    uses_rt: bool = False
    display_only: bool = False
    training_wells: List[str] = field(default_factory=list)
    validation: dict = field(default_factory=dict)
    fingerprint: str = ""
    inputs_hash: str = ""
    created: str = ""
    sklearn_version: str = ""
    app_version: str = ""
    apply: dict = field(default_factory=dict)
    card: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return _clean(asdict(self))

    @classmethod
    def from_dict(cls, d: dict) -> "MLSpec":
        known = {f for f in cls.__dataclass_fields__}
        kw = {k: v for k, v in (d or {}).items() if k in known}
        for key in ("model_id", "task", "target", "family"):
            kw.setdefault(key, "")
        return cls(**kw)

    @property
    def feature_spec_obj(self) -> FeatureSpec:
        return FeatureSpec.from_dict(self.feature_spec)

    @property
    def risks(self) -> List[str]:
        """What the user has to know before this model feeds a run (``ML_MODEL_RISK``)."""
        out = []
        if self.task == "impute" and self.target == "GR":
            out.append(RISK_GR)
        if self.task == "impute" and self.target == "RT":
            out.append(RISK_RT)
        if any(f in DERIVED_TYPES for f in self.features):
            out.append(RISK_DERIVED)
        return out

    @property
    def weak_reasons(self) -> List[str]:
        """Why a run that consumes this model should say so (``ML_MODEL_WEAK``)."""
        card = self.card or {}
        out = []
        if card.get("scheme") == "block":
            out.append("validated on a single well")
        out += [w for w in (card.get("warnings") or []) if str(w).startswith("does not beat")]
        out += [w for w in (card.get("warnings") or []) if str(w).startswith(("only ", "fewer than "))]
        return out


def is_display_only(task: str, target: str, features, feature_spec: FeatureSpec) -> bool:
    """A model that can never feed a run: one with a synthetic feature (the output of another
    model), or an imputation of a curve type a run does not take.

    A GR or RT target and a derived feature (VSH, PHIE) may feed a run; what the user has to
    know about them is in ``MLSpec.risks``.
    """
    from modules.ml import RUN_INPUT_TYPES

    if task == "property":          # VSH_ML, PHIE_ML, PHIT_ML, SW_ML: display, QC and export
        return True
    if any(is_synthetic(f) for f in features):
        return True
    return task == "impute" and target not in RUN_INPUT_TYPES


RISK_GR = ("GR is modelled: the shale volume of the filled samples rests on a model, and GR "
           "depends on tool vintage and borehole corrections the data does not carry")
RISK_RT = ("RT is modelled: resistivity depends on the fluid, so a saturation or pay computed "
           "from a modelled RT is not evidence of hydrocarbon")
RISK_DERIVED = ("the model reads VSH or PHIE of the well's last run: its output belongs to the "
                "parameters of that run and is not recomputed when the run then changes")


@dataclass
class TrainedModel:
    """In memory only: the spec with its fitted estimator and training domain."""
    spec: MLSpec
    estimator: object
    domain: Domain


def now_iso() -> str:
    return _dt.datetime.now().replace(microsecond=0).isoformat()


def model_status(spec: MLSpec, trained: bool, current_inputs_hash: Optional[str] = None) -> str:
    if not trained:
        return STATUS_NEEDS_RETRAINING
    if current_inputs_hash is not None and spec.inputs_hash and spec.inputs_hash != current_inputs_hash:
        return STATUS_STALE
    return STATUS_DISPLAY if spec.display_only else STATUS_TRAINED
