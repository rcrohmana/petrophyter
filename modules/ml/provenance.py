"""What an export says about model outputs: provenance lines, LAS descriptions, the model table.

Pure: no Qt, no scikit-learn.
"""

from __future__ import annotations

from typing import Dict, Iterable, List, Optional

import pandas as pd

from modules.ml import SKLEARN_VERSION
from modules.ml.inputs import filled_name, flag_name, ml_name

ML_SHEET = "ML Models"
SYNTHETIC_NOTE = "Synthetic curves, not measurements."
MODEL_COLUMNS = ["Model", "Task", "Target", "Family", "Training wells", "Features", "Validation",
                 "Held-out metrics", "Uses resistivity", "Display only", "scikit-learn", "Date",
                 "Note"]
TASK_LABELS = {"impute": "Log imputation", "perm": "Permeability", "rocktype": "Rock type",
               "property": "Interpreted property"}
_UNITS = {"NPHI": "V/V", "RHOB": "G/CC", "DT": "US/F", "GR": "API", "RT": "OHMM"}


def _short(model_id) -> str:
    return str(model_id or "")[:6]


def ml_provenance(summary: Optional[dict]) -> Dict[str, str]:
    """``ML inputs`` / ``ML rock types`` / ``ML permeability`` lines of a run that consumed ML."""
    ml = (summary or {}).get("ml") if isinstance(summary, dict) else None
    if not isinstance(ml, dict):
        return {}
    out: Dict[str, str] = {}
    parts = []
    for ctype, row in sorted((ml.get("inputs") or {}).items()):
        if row.get("available"):
            parts.append(f"{ctype} gaps filled by model {_short(row.get('model_id'))} on "
                         f"{row.get('n_imputed', 0)} of {row.get('n_total', 0)} samples")
        else:
            parts.append(f"{ctype} fill of model {_short(row.get('model_id'))} not available "
                         "(measured curve used)")
    if parts:
        out["ML inputs"] = "; ".join(parts)
    rt = ml.get("rock_type")
    if isinstance(rt, dict):
        out["ML rock types"] = (
            f"model {_short(rt.get('model_id'))} on {rt.get('n_ml', 0)} samples"
            if rt.get("available") else
            f"model {_short(rt.get('model_id'))} not available (log cutoffs used)")
    perm = ml.get("perm")
    if isinstance(perm, dict) and perm.get("available"):
        out["ML permeability"] = (f"PERM_ML of model {_short(perm.get('model_id'))} on "
                                  f"{perm.get('n_ml', 0)} samples")
    if out:
        out["scikit-learn"] = SKLEARN_VERSION or "not installed"
    return out


def _headline_text(card: dict) -> str:
    parts = []
    for key, row in (card.get("headline") or {}).items():
        if isinstance(row, dict) and row.get("median") is not None:
            parts.append(f"{key} median {float(row['median']):.3g}")
    return ", ".join(parts)


def ml_curve_descriptions(ds, specs: Optional[dict] = None) -> Dict[str, str]:
    """``{column: description}`` for the model columns of a well's export ({} when it has none)."""
    out: Dict[str, str] = {}
    applied = getattr(ds, "ml_applied", None) or {}
    specs = specs or {}
    for prefix, record in applied.items():
        model_id = record.get("model_id")
        card = (specs.get(model_id) or {}).get("card") or {}
        scheme = str(card.get("scheme") or "").upper()
        metric = _headline_text(card)
        tail = f"model {_short(model_id)}" + (f", {scheme} {metric}".rstrip() if metric else "")
        if prefix == "PERM":
            out["PERM_ML"] = f"SYNTHETIC ML-PREDICTED PERMEABILITY ({tail})"
            out["PERM_ML_FLAG"] = "ML FLAG 0 NONE 1 IN DOMAIN 2 OUTSIDE TRAINING RANGE"
        elif prefix == "ROCK_TYPE":
            out["ROCK_TYPE_ML"] = f"SYNTHETIC ML-PREDICTED ROCK TYPE ({tail})"
            out["ROCK_TYPE_ML_P"] = "SCORE OF THE PREDICTED ROCK TYPE (UNCALIBRATED)"
            out["ROCK_TYPE_ML_FLAG"] = "ML FLAG 0 NONE 1 OK 2 LOW SCORE OR OUTSIDE TRAINING RANGE"
        elif record.get("task") == "property":
            out[ml_name(prefix)] = (f"SYNTHETIC ML-PREDICTED {prefix} FROM LOGS, TRAINED ON RUN "
                                    f"RESULTS ({tail})")
            out[flag_name(prefix)] = "ML FLAG 0 NONE 1 IN DOMAIN 2 OUTSIDE TRAINING RANGE"
        else:
            out[ml_name(prefix)] = f"SYNTHETIC ML-PREDICTED {prefix} ({tail})"
            out[flag_name(prefix)] = "ML FLAG 0 NONE 1 IN DOMAIN 2 OUTSIDE TRAINING RANGE"
            out[filled_name(prefix)] = (f"MEASURED {prefix}, GAPS FILLED BY {ml_name(prefix)} "
                                        f"(model {_short(model_id)})")
    if out:
        out["ML_INPUT_FLAG"] = "HIGHEST ML FLAG AMONG THE IMPUTED INPUTS OF THE RUN"
    return out


def ml_units() -> Dict[str, str]:
    """LAS units of the ``<CURVE>_ML`` and ``<CURVE>_FILLED`` columns."""
    from modules.ml import PROPERTY_TARGETS
    out = {"PERM_ML": "MD"}
    for ctype in PROPERTY_TARGETS:
        out[ml_name(ctype)] = "V/V"
    for ctype, unit in _UNITS.items():
        out[ml_name(ctype)] = unit
        out[filled_name(ctype)] = unit
    return out


def ml_models_frame(specs: Optional[dict], model_ids: Optional[Iterable[str]] = None
                    ) -> pd.DataFrame:
    """One row per model (all of ``specs``, or only ``model_ids``), for the ``ML Models`` sheet."""
    rows: List[list] = []
    wanted = None if model_ids is None else {str(m) for m in model_ids}
    for model_id, spec in sorted((specs or {}).items()):
        if wanted is not None and str(model_id) not in wanted:
            continue
        card = spec.get("card") or {}
        rows.append([
            str(model_id), TASK_LABELS.get(spec.get("task"), str(spec.get("task") or "")),
            str(spec.get("target") or ""), str(spec.get("family") or ""),
            ", ".join(str(w) for w in spec.get("training_wells") or []),
            ", ".join(str(f) for f in spec.get("features") or []),
            str(card.get("scheme") or ""), _headline_text(card),
            "yes" if spec.get("uses_rt") else "no",
            "yes" if spec.get("display_only") else "no",
            str(spec.get("sklearn_version") or ""), str(spec.get("created") or ""),
            SYNTHETIC_NOTE])
    return pd.DataFrame(rows, columns=MODEL_COLUMNS)


def consumed_model_ids(wells) -> List[str]:
    """Models whose output a well holds or a run consumed, in a stable order."""
    ids: List[str] = []
    for ds in wells:
        for record in (getattr(ds, "ml_applied", None) or {}).values():
            ids.append(str(record.get("model_id")))
        ml = (getattr(ds, "summary", None) or {}).get("ml") if isinstance(
            getattr(ds, "summary", None), dict) else None
        for row in ((ml or {}).get("inputs") or {}).values():
            ids.append(str(row.get("model_id")))
        for key in ("rock_type", "perm"):
            if isinstance((ml or {}).get(key), dict):
                ids.append(str(ml[key].get("model_id")))
    return list(dict.fromkeys(i for i in ids if i and i != "None"))


def with_property_columns(ds, frame: Optional[pd.DataFrame]) -> Optional[pd.DataFrame]:
    """``frame`` (a well's results) plus its interpreted-property predictions, for display.

    ``VSH_ML``, ``PHIE_ML``, ``PHIT_ML`` and ``SW_ML`` are drawn beside the run's own curves;
    nothing is written to the results. ``frame`` itself comes back when the well has none.
    """
    out = getattr(ds, "ml_outputs", None)
    applied = getattr(ds, "ml_applied", None) or {}
    if out is None or frame is None or len(out) != len(frame):
        return frame
    names = [ml_name(prefix) for prefix, record in applied.items()
             if record.get("task") == "property" and ml_name(prefix) in out.columns
             and ml_name(prefix) not in frame.columns]
    if not names:
        return frame
    result = frame.copy()
    for name in names:
        result[name] = out[name].to_numpy()
    return result


def with_ml_columns(ds, frame: pd.DataFrame, stale: Optional[Iterable[str]] = None
                    ) -> pd.DataFrame:
    """``frame`` plus the well's model columns no run consumed (stale prefixes left out)."""
    out = getattr(ds, "ml_outputs", None)
    if out is None or frame is None or "DEPTH" not in frame.columns or "DEPTH" not in out.columns:
        return frame
    skip = set()
    for prefix in stale or ():
        record = (getattr(ds, "ml_applied", None) or {}).get(prefix) or {}
        skip.update(record.get("columns") or [])
    extra = [c for c in out.columns if c != "DEPTH" and c not in frame.columns and c not in skip]
    if not extra:
        return frame
    aligned = out.set_index("DEPTH")[extra].reindex(frame["DEPTH"].to_numpy())
    result = frame.copy()
    for c in extra:
        result[c] = aligned[c].to_numpy()
    return result
