"""ML settings of a project: defaults, the tolerant merge used on restore, and the in-use test.

Pure: no Qt and no scikit-learn. ``project.ml`` holds ``{"specs": {model_id: spec dict},
"settings": {"rock_type_propagation": {"mode": "cutoff" | "ml", "model_id": str | None}}}``.
"""

from __future__ import annotations

import copy
from typing import Any, Dict, Optional

PROPAGATION_MODES = ("cutoff", "ml")
PERM_PRIMARY_ML = "ML"
PERM_ML_COLUMN = "PERM_ML"


def ml_defaults() -> Dict[str, Any]:
    return {"specs": {}, "settings": {"rock_type_propagation": {"mode": "cutoff", "model_id": None}}}


def _propagation(stored) -> Dict[str, Any]:
    out = {"mode": "cutoff", "model_id": None}
    if isinstance(stored, dict):
        mode = stored.get("mode")
        model_id = stored.get("model_id")
        if mode in PROPAGATION_MODES:
            out["mode"] = mode
        if isinstance(model_id, str) and model_id:
            out["model_id"] = model_id
    if out["mode"] == "ml" and not out["model_id"]:
        out["mode"] = "cutoff"
    return out


def merge_ml(stored) -> Dict[str, Any]:
    """Defaults overlaid with what a session stored: unknown keys dropped, wrong types fall back.

    ``specs`` may be a list (as written to a session) or a dict keyed by model id; entries that
    are not dicts with a string ``model_id`` are dropped.
    """
    out = ml_defaults()
    if not isinstance(stored, dict):
        return out
    specs = stored.get("specs")
    items = specs.values() if isinstance(specs, dict) else specs if isinstance(specs, list) else []
    for spec in items:
        if isinstance(spec, dict) and isinstance(spec.get("model_id"), str) and spec["model_id"]:
            out["specs"][spec["model_id"]] = copy.deepcopy(spec)
    settings = stored.get("settings")
    if isinstance(settings, dict):
        out["settings"]["rock_type_propagation"] = _propagation(settings.get("rock_type_propagation"))
    return out


def merge_ml_inputs(stored) -> Dict[str, dict]:
    """A well's ``ml_inputs`` as stored: only the run-input types with a string model id."""
    from modules.ml import RUN_INPUT_TYPES

    out: Dict[str, dict] = {}
    if not isinstance(stored, dict):
        return out
    for ctype in RUN_INPUT_TYPES:
        entry = stored.get(ctype)
        if isinstance(entry, dict) and isinstance(entry.get("model_id"), str) and entry["model_id"]:
            out[ctype] = {"model_id": entry["model_id"]}
    return out


def propagation(ml: Optional[dict]) -> Dict[str, Any]:
    return _propagation(((ml or {}).get("settings") or {}).get("rock_type_propagation"))


def ml_in_use(project) -> bool:
    """True when the project holds a model spec, ML propagation is on, or a well uses a fill."""
    ml = getattr(project, "ml", None) or {}
    if ml.get("specs"):
        return True
    if propagation(ml)["mode"] == "ml":
        return True
    return any(getattr(well, "ml_inputs", None) for well in getattr(project, "wells", []))
