"""Pooled training sets for the ML tools: imputation, permeability and rock type.

Pure: numpy and pandas only, no Qt, no scikit-learn. Every excluded row, feature and well is
counted or listed; nothing is filled or clipped to make a row usable.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from modules.ml.features import FeatureSpec, column_name, feature_frame, plan_features
from modules.rock_typing import STATUS_OK, CoreInput, build_core_table

TVD_NOTE = "core depth is TVD; it cannot be matched to the measured depth of the logs"
DEPTH_NOTE = "core and log depths are assumed aligned; no depth shift was applied"


def depth_note(wells) -> str:
    """:data:`DEPTH_NOTE`, or which wells' core was shifted to the log."""
    names = [w.display_name for w in wells if w.core is not None and w.core.depth_shifted]
    return ("the core depths include the depth shift of: " + ", ".join(names)
            if names else DEPTH_NOTE)


GATES = {
    "impute": {"min_rows": 500, "warn_rows": 2000, "warn_wells": 2},
    "property": {"min_rows": 500, "warn_rows": 2000, "warn_wells": 2},
    "perm": {"min_rows": 30, "warn_rows": 100, "warn_well_rows": 10},
    "rocktype": {"min_rows": 30, "min_classes": 2, "min_class_rows": 8, "warn_class_rows": 15},
}
FIT_SCOPE_BLOCK = ("rock types are fitted per well (or per zone): a label is not the same rock in "
                   "two wells, so a pooled classifier cannot be trained. Fit the definitions at "
                   "project scope to use it.")


@dataclass(frozen=True)
class WellInput:
    """Detached snapshot of one well; safe for a worker thread."""
    key: str
    display_name: str
    data: pd.DataFrame
    curve_mapping: Dict[str, str]
    aux_curves: Dict[str, str] = field(default_factory=dict)
    core: Optional[CoreInput] = None
    core_labels: Optional[dict] = None
    results: Optional[pd.DataFrame] = None
    zones: Optional[pd.Series] = None
    units: Dict[str, str] = field(default_factory=dict)
    ml_outputs: Optional[pd.DataFrame] = None
    data_version: int = 0
    params_hash: str = ""


@dataclass
class TrainingSet:
    X: pd.DataFrame
    y: pd.Series
    groups: pd.Series
    depth: pd.Series
    meta: pd.DataFrame
    excluded: Dict[str, int] = field(default_factory=dict)
    feature_notes: List[str] = field(default_factory=list)
    well_notes: List[str] = field(default_factory=list)
    fingerprint: str = ""
    features: Tuple[str, ...] = ()
    task: str = ""
    target: str = ""

    def __len__(self) -> int:
        return len(self.y)

    @property
    def wells(self) -> List[str]:
        return list(pd.unique(self.groups))


def match_core_to_log(log_depth, log_values, core_depth, max_dist_ft: float = 2.0) -> np.ndarray:
    """Log values at core depths by linear interpolation, NaN across a log gap.

    A value is kept only when the valid log samples immediately above and below the core depth
    are both within ``max_dist_ft`` (an exact sample match counts). Same result as
    ``CoreDataHandler.interpolate_log_to_core``.
    """
    log_depth = np.asarray(log_depth, dtype=float)
    log_values = np.asarray(log_values, dtype=float)
    core_depth = np.asarray(core_depth, dtype=float)
    out = np.full(len(core_depth), np.nan)
    valid = ~np.isnan(log_values) & ~np.isnan(log_depth)
    if valid.sum() < 2 or len(core_depth) == 0:
        return out
    d, v = log_depth[valid], log_values[valid]
    order = np.argsort(d, kind="stable")
    d, v = d[order], v[order]
    inside = (core_depth >= d[0]) & (core_depth <= d[-1])
    with np.errstate(invalid="ignore"):
        out[inside] = np.interp(core_depth[inside], d, v)
    hi = np.searchsorted(d, core_depth, side="left")
    hi_c = np.clip(hi, 0, len(d) - 1)
    lo_c = np.clip(hi - 1, 0, len(d) - 1)
    exact = d[hi_c] == core_depth
    with np.errstate(invalid="ignore"):
        near = (core_depth - d[lo_c] <= max_dist_ft) & (d[hi_c] - core_depth <= max_dist_ft)
    out[~np.isnan(out) & ~(exact | near)] = np.nan
    return out


def _fingerprint(groups, depth, X: pd.DataFrame, y) -> str:
    """sha1 over the rows sorted by (well, depth), values rounded; independent of row order."""
    frame = X.copy()
    frame.insert(0, "_y", pd.to_numeric(pd.Series(np.asarray(y)), errors="coerce").to_numpy())
    frame.insert(0, "_depth", np.asarray(depth, dtype=float))
    frame.insert(0, "_group", np.asarray(groups, dtype=object).astype(str))
    frame = frame.sort_values(["_group", "_depth"], kind="stable")
    h = hashlib.sha1()
    h.update("|".join(frame.columns).encode("utf-8"))
    h.update("\n".join(frame["_group"]).encode("utf-8"))
    h.update(np.round(frame.drop(columns="_group").to_numpy(dtype=float), 6).tobytes())
    return h.hexdigest()


def _add(excluded: Dict[str, int], reason: str, n) -> None:
    n = int(n)
    if n > 0:
        excluded[reason] = excluded.get(reason, 0) + n


def _finish(parts, names, excluded, notes, well_notes, task, target, ftypes) -> TrainingSet:
    if parts:
        X = pd.concat([p[0] for p in parts], ignore_index=True)
        y = pd.concat([p[1] for p in parts], ignore_index=True)
        groups = pd.concat([p[2] for p in parts], ignore_index=True)
        depth = pd.concat([p[3] for p in parts], ignore_index=True)
        meta = pd.concat([p[4] for p in parts], ignore_index=True)
    else:
        X = pd.DataFrame(columns=list(names), dtype=float)
        y, depth = pd.Series(dtype=float), pd.Series(dtype=float)
        groups = pd.Series(dtype=object)
        meta = pd.DataFrame({"zone": pd.Series(dtype=object), "source": pd.Series(dtype=object)})
    fp = _fingerprint(groups, depth, X, y) if len(y) else ""
    return TrainingSet(X=X, y=y.rename(target), groups=groups.rename("well"),
                       depth=depth.rename("DEPTH"), meta=meta, excluded=excluded,
                       feature_notes=list(notes), well_notes=well_notes, fingerprint=fp,
                       features=tuple(ftypes), task=task, target=target)


def build_imputation_set(wells: Sequence[WellInput], target: str, features: Sequence[str],
                         spec: FeatureSpec) -> TrainingSet:
    """One row per log sample where the target is measured and every feature is finite."""
    target = str(target).upper()
    spec = FeatureSpec(curves=tuple(features), extra=spec.extra, derived=spec.derived,
                       log_rt=spec.log_rt, allow_synthetic=spec.allow_synthetic,
                       smooth_ft=spec.smooth_ft)
    well_notes: List[str] = []
    training = []
    for well in wells:
        name = (well.curve_mapping or {}).get(target)
        if not name or name == "None" or name not in well.data.columns:
            well_notes.append(f"{well.display_name}: no {target} curve; it contributes no training rows")
            continue
        training.append(well)
    ftypes, notes = plan_features(training, spec, target)
    names = [column_name(t, spec) for t in ftypes]
    excluded: Dict[str, int] = {}
    parts = []
    for well in training:
        y = pd.to_numeric(well.data[well.curve_mapping[target]], errors="coerce").to_numpy(dtype=float)
        X = feature_frame(well, ftypes, spec)
        has_y = np.isfinite(y)
        complete = np.isfinite(X.to_numpy(dtype=float)).all(axis=1) if names else np.zeros(len(y), bool)
        keep = has_y & complete
        _add(excluded, "target_missing", (~has_y).sum())
        _add(excluded, "incomplete_features", (has_y & ~complete).sum())
        if not keep.any():
            well_notes.append(f"{well.display_name}: no sample with {target} and every feature")
            continue
        zone = (well.zones.reindex(well.data.index).to_numpy(dtype=object)[keep]
                if well.zones is not None else np.full(int(keep.sum()), None, dtype=object))
        depth = pd.to_numeric(well.data["DEPTH"], errors="coerce").to_numpy(dtype=float)[keep]
        parts.append((X[keep].reset_index(drop=True), pd.Series(y[keep]),
                      pd.Series(np.full(int(keep.sum()), well.key, dtype=object)),
                      pd.Series(depth), pd.DataFrame({"zone": zone, "source": "log"})))
    return _finish(parts, names, excluded, notes, well_notes, "impute", target, ftypes)


PROPERTY_NOTE = ("trained on the results of the training wells' last run: the model reproduces "
                 "that interpretation from the logs, it does not check it")


def build_property_set(wells: Sequence[WellInput], target: str, features: Sequence[str],
                       spec: FeatureSpec) -> TrainingSet:
    """One row per log sample where the last run gave the property and every feature is finite.

    The label is the run's own result (``VSH``, ``PHIE``, ``PHIT`` or ``SW``). Features are
    measured curves only: a derived feature would be the label's own ingredients. Samples whose
    result rests on a modelled input are left out.
    """
    target = str(target).upper()
    spec = FeatureSpec(curves=tuple(features), extra=spec.extra, derived=(),
                       log_rt=spec.log_rt, allow_synthetic=False, smooth_ft=spec.smooth_ft)
    well_notes: List[str] = []
    training = []
    for well in wells:
        res = well.results
        if res is None or target not in res.columns or len(res) != len(well.data):
            well_notes.append(f"{well.display_name}: no {target} from a run; it contributes no "
                              "training rows (run the well first)")
            continue
        training.append(well)
    ftypes, notes = plan_features(training, spec, None)
    names = [column_name(t, spec) for t in ftypes]
    excluded: Dict[str, int] = {}
    parts = []
    for well in training:
        res = well.results
        y = pd.to_numeric(res[target], errors="coerce").to_numpy(dtype=float)
        modelled = (pd.to_numeric(res["ML_INPUT_FLAG"], errors="coerce").fillna(0).to_numpy() > 0
                    if "ML_INPUT_FLAG" in res.columns else np.zeros(len(y), dtype=bool))
        X = feature_frame(well, ftypes, spec)
        has_y = np.isfinite(y)
        complete = np.isfinite(X.to_numpy(dtype=float)).all(axis=1) if names else np.zeros(len(y), bool)
        keep = has_y & complete & ~modelled
        _add(excluded, "target_missing", (~has_y).sum())
        _add(excluded, "modelled_input", (has_y & modelled).sum())
        _add(excluded, "incomplete_features", (has_y & ~modelled & ~complete).sum())
        if not keep.any():
            well_notes.append(f"{well.display_name}: no sample with {target} and every feature")
            continue
        zone = (well.zones.reindex(well.data.index).to_numpy(dtype=object)[keep]
                if well.zones is not None else np.full(int(keep.sum()), None, dtype=object))
        depth = pd.to_numeric(well.data["DEPTH"], errors="coerce").to_numpy(dtype=float)[keep]
        parts.append((X[keep].reset_index(drop=True), pd.Series(y[keep]),
                      pd.Series(np.full(int(keep.sum()), well.key, dtype=object)),
                      pd.Series(depth), pd.DataFrame({"zone": zone, "source": "run"})))
    return _finish(parts, names, excluded, notes, well_notes, "property", target, ftypes)


def _core_rows(well: WellInput, ftypes, spec, max_dist_ft, core_settings):
    """Valid plugs of one well with log features at their depth: (table, X) or None."""
    table, _ = build_core_table([well.core], core_settings)
    log_depth = pd.to_numeric(well.data["DEPTH"], errors="coerce").to_numpy(dtype=float)
    feats = feature_frame(well, ftypes, spec)
    depth = table["depth"].to_numpy(dtype=float)
    X = pd.DataFrame({name: match_core_to_log(log_depth, feats[name].to_numpy(dtype=float),
                                             depth, max_dist_ft) for name in feats.columns})
    return table.reset_index(drop=True), X


def _at_plugs(well: WellInput, column: str, depth, max_dist_ft) -> np.ndarray:
    if well.results is None or column not in well.results.columns:
        return np.full(len(depth), np.nan)
    res = well.results
    log_depth = pd.to_numeric(res["DEPTH"] if "DEPTH" in res.columns else well.data["DEPTH"],
                              errors="coerce").to_numpy(dtype=float)
    values = pd.to_numeric(res[column], errors="coerce").to_numpy(dtype=float)
    return match_core_to_log(log_depth, values, depth, max_dist_ft)


def _core_wells(wells, well_notes):
    out = []
    for well in wells:
        if well.core is None:
            well_notes.append(f"{well.display_name}: no core porosity and permeability")
        elif well.core.depth_is_tvd:
            well_notes.append(f"{well.display_name}: {TVD_NOTE}")
        else:
            out.append(well)
    return out


def build_perm_set(wells: Sequence[WellInput], features: Sequence[str], spec: FeatureSpec,
                   max_dist_ft: float = 2.0, core_settings: Optional[dict] = None) -> TrainingSet:
    """One row per valid core plug; target ``log10(k_mD)``; features at the plug depth."""
    spec = FeatureSpec(curves=tuple(features), extra=spec.extra, derived=spec.derived,
                       log_rt=spec.log_rt, allow_synthetic=spec.allow_synthetic,
                       smooth_ft=spec.smooth_ft)
    well_notes: List[str] = []
    training = _core_wells(wells, well_notes)
    ftypes, notes = plan_features(training, spec, None)
    names = [column_name(t, spec) for t in ftypes]
    excluded: Dict[str, int] = {}
    parts = []
    for well in training:
        for reason, n in (well.core.load_excluded or {}).items():
            _add(excluded, f"load_{reason}", n)
        table, X = _core_rows(well, ftypes, spec, max_dist_ft, core_settings)
        status = table["status"].to_numpy(dtype=object)
        for reason in pd.unique(status):
            if reason != STATUS_OK:
                _add(excluded, str(reason), (status == reason).sum())
        k = table["k"].to_numpy(dtype=float)
        ok = (status == STATUS_OK) & np.isfinite(k) & (k > 0)
        complete = np.isfinite(X.to_numpy(dtype=float)).all(axis=1) if names else np.zeros(len(k), bool)
        _add(excluded, "incomplete_features", (ok & ~complete).sum())
        keep = ok & complete
        if not keep.any():
            well_notes.append(f"{well.display_name}: no plug with every feature at its depth")
            continue
        depth = table["depth"].to_numpy(dtype=float)
        meta = pd.DataFrame({
            "zone": table["zone"].to_numpy(dtype=object)[keep], "source": "core",
            "PERM_TIMUR": _at_plugs(well, "PERM_TIMUR", depth, max_dist_ft)[keep],
            "PERM_WR": _at_plugs(well, "PERM_WR", depth, max_dist_ft)[keep]})
        parts.append((X[keep].reset_index(drop=True), pd.Series(np.log10(k[keep])),
                      pd.Series(np.full(int(keep.sum()), well.key, dtype=object)),
                      pd.Series(depth[keep]), meta))
    return _finish(parts, names, excluded, notes, well_notes, "perm", "PERM", ftypes)


def build_rocktype_set(wells: Sequence[WellInput], features: Sequence[str], spec: FeatureSpec,
                       max_dist_ft: float = 2.0, rt_set: Optional[dict] = None) -> TrainingSet:
    """One row per labelled core plug (``WellInput.core_labels``); target = its rock type.

    ``rt_set`` (the project set) gives the baseline column ``RT_LOG``: the class of the
    log-derived FZI at the plug depth, where the well has results.
    """
    from modules.rock_typing import classify

    spec = FeatureSpec(curves=tuple(features), extra=spec.extra, derived=spec.derived,
                       log_rt=spec.log_rt, allow_synthetic=spec.allow_synthetic,
                       smooth_ft=spec.smooth_ft)
    well_notes: List[str] = []
    training = []
    for well in _core_wells(wells, well_notes):
        if not well.core_labels or not well.core_labels.get("depth"):
            well_notes.append(f"{well.display_name}: no labelled core plug")
        else:
            training.append(well)
    ftypes, notes = plan_features(training, spec, None)
    names = [column_name(t, spec) for t in ftypes]
    excluded: Dict[str, int] = {}
    parts = []
    for well in training:
        depth = np.asarray(well.core_labels["depth"], dtype=float)
        label = np.asarray(well.core_labels["rt"], dtype=int)
        log_depth = pd.to_numeric(well.data["DEPTH"], errors="coerce").to_numpy(dtype=float)
        feats = feature_frame(well, ftypes, spec)
        X = pd.DataFrame({name: match_core_to_log(log_depth, feats[name].to_numpy(dtype=float),
                                                 depth, max_dist_ft) for name in feats.columns})
        complete = np.isfinite(X.to_numpy(dtype=float)).all(axis=1) if names else np.zeros(len(depth), bool)
        _add(excluded, "incomplete_features", (~complete).sum())
        if not complete.any():
            well_notes.append(f"{well.display_name}: no plug with every feature at its depth")
            continue
        rt_log = np.zeros(len(depth), dtype=int)
        if rt_set is not None:
            fzi = _at_plugs(well, "FZI", depth, max_dist_ft)
            with np.errstate(invalid="ignore", divide="ignore"):
                rt_log = classify(np.where(fzi > 0, np.log10(np.where(fzi > 0, fzi, 1.0)), np.nan),
                                  rt_set)[0]
        zone = np.full(len(depth), None, dtype=object)
        meta = pd.DataFrame({"zone": zone[complete], "source": "core", "RT_LOG": rt_log[complete]})
        parts.append((X[complete].reset_index(drop=True), pd.Series(label[complete]),
                      pd.Series(np.full(int(complete.sum()), well.key, dtype=object)),
                      pd.Series(depth[complete]), meta))
    return _finish(parts, names, excluded, notes, well_notes, "rocktype", "ROCK_TYPE", ftypes)


def check_gates(ts: TrainingSet, rock_types: Optional[dict] = None) -> Tuple[List[str], List[str]]:
    """``(blockers, warnings)``: below a blocker the model cannot be trained."""
    g = GATES[ts.task]
    blockers: List[str] = []
    warns: List[str] = []
    n = len(ts)
    per_well = ts.groups.value_counts() if n else pd.Series(dtype=int)
    if not ts.features:
        blockers.append("no feature is available in every training well")
    if ts.task in ("impute", "property"):
        if n < g["min_rows"]:
            blockers.append(f"{n} valid training samples; at least {g['min_rows']} are needed")
        elif n < g["warn_rows"]:
            warns.append(f"only {n} training samples (fewer than {g['warn_rows']})")
        if n and len(per_well) < g["warn_wells"]:
            warns.append("only one well has the target curve" if ts.task == "impute"
                         else "only one well has results for the target")
    elif ts.task == "perm":
        if n < g["min_rows"]:
            blockers.append(f"{n} usable core plugs; at least {g['min_rows']} are needed")
        elif n < g["warn_rows"]:
            warns.append(f"only {n} core plugs (fewer than {g['warn_rows']})")
        small = [str(w) for w, c in per_well.items() if c < g["warn_well_rows"]]
        if small:
            warns.append(f"fewer than {g['warn_well_rows']} plugs in: {', '.join(small)}")
    else:
        if rock_types is None:
            blockers.append("rock typing is off or has no definitions")
        elif (rock_types.get("fit_scope") or "project") != "project":
            blockers.append(FIT_SCOPE_BLOCK)
        if n < g["min_rows"]:
            blockers.append(f"{n} labelled core plugs; at least {g['min_rows']} are needed")
        counts = ts.y.value_counts() if n else pd.Series(dtype=int)
        if n and len(counts) < g["min_classes"]:
            blockers.append("the plugs hold one rock type only; at least 2 are needed")
        thin = [f"RT{int(c)} ({int(k)})" for c, k in counts.items() if k < g["min_class_rows"]]
        if thin:
            blockers.append(f"fewer than {g['min_class_rows']} plugs in: {', '.join(sorted(thin))}")
        else:
            light = [f"RT{int(c)} ({int(k)})" for c, k in counts.items() if k < g["warn_class_rows"]]
            if light:
                warns.append(f"fewer than {g['warn_class_rows']} plugs in: {', '.join(sorted(light))}")
    return blockers, warns
