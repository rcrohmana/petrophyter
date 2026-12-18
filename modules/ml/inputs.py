"""What a run consumes from the ML tools, and which samples of a run rest on a modelled input.

Pure: no Qt, no scikit-learn. A run is told what to use by ``flat["ml"]`` (strings and booleans
only, so it hashes) and receives the arrays through :func:`run_inputs`. With no ``ml`` key the
data and mapping come back as given, so a well without ML keeps its present code path.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Dict, Iterable, Optional, Sequence

import numpy as np
import pandas as pd

from modules.ml import RUN_INPUT_TYPES

ROCK_TYPE_COLUMNS = ("ROCK_TYPE_ML", "ROCK_TYPE_ML_P", "ROCK_TYPE_ML_FLAG")
PERM_COLUMNS = ("PERM_ML", "PERM_ML_FLAG")
ML_INPUT_FLAG = "ML_INPUT_FLAG"
# Apply options that change the consumed columns (part of the apply record).
APPLY_OPTION_KEYS = ("mode", "allow_missing", "proba_threshold", "median_filter")


def ml_name(ctype: str) -> str:
    return f"{ctype}_ML"


def flag_name(ctype: str) -> str:
    return f"{ctype}_ML_FLAG"


def filled_name(ctype: str) -> str:
    return f"{ctype}_FILLED"


def reserved_names(ctype: str) -> tuple:
    return (ml_name(ctype), flag_name(ctype), filled_name(ctype))


def apply_record_hash(model_id: str, options: Optional[dict], mnemonics: Optional[dict]) -> str:
    """Hash of the model, the apply options that change its output and the resolved mnemonics."""
    opts = {k: (options or {}).get(k) for k in APPLY_OPTION_KEYS}
    payload = json.dumps({"model_id": model_id, "options": opts, "mnemonics": mnemonics or {}},
                         sort_keys=True, default=str)
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:12]


def output_available(entry: Optional[dict], model_id: Optional[str], data_version,
                     mnemonics_now: Optional[dict] = None) -> bool:
    """True when ``entry`` (one ``ds.ml_applied`` record) is a current output of ``model_id``."""
    if not entry or not model_id or entry.get("model_id") != model_id:
        return False
    if entry.get("data_version") != data_version:
        return False
    if mnemonics_now is not None and (entry.get("mnemonics") or {}) != mnemonics_now:
        return False
    return True


@dataclass
class RunInputs:
    data: Optional[pd.DataFrame]
    curve_mapping: Dict[str, str]
    ml: Optional[pd.DataFrame]


def _block(flat) -> dict:
    block = (flat or {}).get("ml")
    return block if isinstance(block, dict) else {}


def active_inputs(flat) -> Dict[str, dict]:
    """The fills a run may use: run-input types whose output is available."""
    inputs = _block(flat).get("inputs") or {}
    return {t: e for t, e in inputs.items()
            if t in RUN_INPUT_TYPES and isinstance(e, dict) and e.get("available")}


def run_inputs(data: Optional[pd.DataFrame], ml_outputs: Optional[pd.DataFrame], flat) -> RunInputs:
    """The data, mapping and ML frame a calculation reads for one well.

    For each available fill, ``data`` gains ``<TYPE>_ML``, ``<TYPE>_ML_FLAG`` and
    ``<TYPE>_FILLED`` (measured where finite, else the model) and the mapping points the type at
    the filled column. ``ml`` holds the rock-type and permeability columns the run was told to
    use. Without an ``ml`` key, ``data`` and the mapping are returned as given and ``ml`` is None.
    """
    mapping = dict((flat or {}).get("curve_mapping") or {})
    block = _block(flat)
    if not block or data is None:
        return RunInputs(data, mapping, None)
    out = data
    if ml_outputs is not None and len(ml_outputs) == len(data):
        aligned = ml_outputs.reset_index(drop=True)
        copied = False
        for ctype in active_inputs(flat):
            ml_col, flag_col = ml_name(ctype), flag_name(ctype)
            if ml_col not in aligned.columns or flag_col not in aligned.columns:
                continue
            if any(name in data.columns for name in reserved_names(ctype)):
                continue                      # a LAS curve of that name: refused at Apply
            if not copied:
                out, copied = data.copy(), True
            pred = aligned[ml_col].to_numpy(dtype=float)
            flag = aligned[flag_col].to_numpy(dtype=float)
            measured_name = mapping.get(ctype)
            if measured_name and measured_name != "None" and measured_name in data.columns:
                measured = pd.to_numeric(data[measured_name], errors="coerce").to_numpy(dtype=float)
            else:
                measured = np.full(len(data), np.nan)
            use = ~np.isfinite(measured) & np.isfinite(pred) & (flag > 0)
            out[ml_col] = np.where(use, pred, np.nan)
            out[flag_col] = np.where(use, flag, 0).astype(int)
            out[filled_name(ctype)] = np.where(use, pred, measured)
            mapping[ctype] = filled_name(ctype)
        wanted = []
        if (block.get("rock_type") or {}).get("available"):
            wanted += [c for c in ROCK_TYPE_COLUMNS if c in aligned.columns]
        if (block.get("perm") or {}).get("available"):
            wanted += [c for c in PERM_COLUMNS if c in aligned.columns]
        ml = None
        if wanted:
            ml = aligned[wanted].copy()
            ml.index = data.index
        return RunInputs(out, mapping, ml)
    return RunInputs(out, mapping, None)


def filled_types(data: Optional[pd.DataFrame], p) -> list:
    """Run-input types whose filled column is in ``data`` and mapped (a fill really in use)."""
    if data is None:
        return []
    mapping = (p or {}).get("curve_mapping") or {}
    return [t for t in active_inputs(p)
            if mapping.get(t) == filled_name(t) and flag_name(t) in data.columns]


def imputed_mask(data: Optional[pd.DataFrame], p, types: Optional[Iterable[str]] = None
                 ) -> Optional[np.ndarray]:
    """True per row of ``data`` where one of ``types`` is modelled; None when the run has no fill.

    ``types`` defaults to every fill in use. None (not an all-False array) keeps every call site
    on its present code path for a run without ML inputs.
    """
    used = filled_types(data, p)
    if types is not None:
        wanted = {str(t).upper() for t in types}
        used = [t for t in used if t in wanted]
    if not used:
        return None
    mask = np.zeros(len(data), dtype=bool)
    for t in used:
        mask |= pd.to_numeric(data[flag_name(t)], errors="coerce").fillna(0).to_numpy() > 0
    return mask


def modelled_rows(results) -> Optional[np.ndarray]:
    """True per row of a run's results where an input was modelled; None for a run without a fill.

    For what reads the results of the last run (fits, proposals, core comparison): those leave
    the rows out, as the estimators inside the run do.
    """
    if results is None or "ML_INPUT_FLAG" not in getattr(results, "columns", ()):
        return None
    mask = pd.to_numeric(results["ML_INPUT_FLAG"], errors="coerce").fillna(0).to_numpy() > 0
    return mask if mask.any() else None


def measured_only(results, values) -> np.ndarray:
    """``values`` (one per row of ``results``) with NaN where an input of the run was modelled."""
    values = np.asarray(values, dtype=float)
    mask = modelled_rows(results)
    return values if mask is None else np.where(mask, np.nan, values)


def input_flag(data: pd.DataFrame, p) -> Optional[np.ndarray]:
    """``ML_INPUT_FLAG`` per row: the highest flag among the fills in use; None without a fill."""
    used = filled_types(data, p)
    if not used:
        return None
    flag = np.zeros(len(data), dtype=int)
    for t in used:
        flag = np.maximum(flag, pd.to_numeric(data[flag_name(t)], errors="coerce")
                          .fillna(0).to_numpy().astype(int))
    return flag


def name_collisions(columns: Sequence[str], ctype: str) -> list:
    """LAS curves that are named like the ML columns of ``ctype`` (Apply refuses such a well)."""
    upper = {str(c).upper(): str(c) for c in columns}
    return [upper[n] for n in reserved_names(ctype) if n in upper]
