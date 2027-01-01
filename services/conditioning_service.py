"""Changing the conditioning recipe of a well (``WellDataset.conditioning``) and keeping what
depends on it in step: the despiked curves among its log data, and the curve mapping.

The calculations are in :mod:`modules.conditioning`. The measured curves and the core as read
are never written to. GUI thread only, except :func:`refresh_curves`, which a session restore
calls on a dataset no one else holds yet.
"""

import copy
from typing import List, Optional

from modules import conditioning as cond


def _set(ds, key: str, value) -> None:
    recipe = {k: v for k, v in (ds.conditioning or {}).items() if k != key}
    if value:
        recipe[key] = value
    ds.conditioning = recipe


# ---------------------------------------------------------------------------
# Core depth shift
# ---------------------------------------------------------------------------
def _core_depths(ds):
    core = ds.core_original
    data, column = getattr(core, "data", None), getattr(core, "depth_col", None)
    return None if data is None or column not in data.columns else data[column].to_numpy(dtype=float)


def set_core_shift(ds, shift: float = 0.0, intervals=()) -> List[str]:
    """Shift the core of ``ds``; returns why it was refused, empty when it was applied.

    Intervals are core depths as read from the file. A shift of 0 without intervals removes it.
    """
    wanted = {"shift": float(shift), "intervals": [dict(r) for r in intervals]}
    problems = cond.shift_problems(wanted, _core_depths(ds))
    if not problems:
        _set(ds, "core_shift", cond.clean_shift(wanted))
    return problems


# ---------------------------------------------------------------------------
# Bad hole
# ---------------------------------------------------------------------------
def set_bad_hole(ds, rule: Optional[dict]) -> None:
    """Set the bad-hole rule of ``ds`` (``modules.conditioning.default_bad_hole``), None for none."""
    _set(ds, "bad_hole", cond.clean_bad_hole(rule))


# ---------------------------------------------------------------------------
# Despiked curves
# ---------------------------------------------------------------------------
def add_despiked(ds, curve: str, **settings) -> dict:
    """Add a despiked copy of ``curve`` to the well's data; returns its recipe entry.

    No run uses it until the curve mapping points at it.
    """
    made = {e["name"] for e in ds.conditioning.get("despike") or []}
    if curve in made or curve == "DEPTH" or curve not in ds.las_data.columns:
        raise ValueError(f"{curve} is not a measured curve of this well")
    info = getattr(ds.las_parser, "curve_info", None) or {}
    log10 = settings.pop("log10", None)
    if log10 is None:
        log10 = cond.is_log_curve(curve, (info.get(curve) or {}).get("unit") or "")
    entry = cond.despike_entry(curve, cond.despiked_name(curve, ds.las_data.columns), log10,
                               **settings)
    checked = cond.clean_despike([entry])
    if checked != [entry]:
        raise ValueError("the despiking settings are outside their range")
    _set(ds, "despike", [*(ds.conditioning.get("despike") or []), entry])
    refresh_curves(ds)
    return entry


def update_despiked(ds, name: str, **settings) -> dict:
    """Change the settings of a despiked curve; its name, source and mapping stay."""
    entries = copy.deepcopy(ds.conditioning.get("despike") or [])
    entry = next(e for e in entries if e["name"] == name)
    entry.update(settings)
    if cond.clean_despike([entry]) != [entry]:
        raise ValueError("the despiking settings are outside their range")
    _set(ds, "despike", entries)
    refresh_curves(ds)
    return entry


def remove_despiked(ds, name: str) -> None:
    """Remove a despiked curve; a mapping that used it goes back to the measured curve."""
    entries = ds.conditioning.get("despike") or []
    source = next(e["curve"] for e in entries if e["name"] == name)
    for mapping in (ds.curve_mapping, ds.lrlc_curves):
        for role, curve in mapping.items():
            if curve == name:
                mapping[role] = source
    _set(ds, "despike", [e for e in entries if e["name"] != name])
    refresh_curves(ds)


def refresh_curves(ds) -> List[str]:
    """Calculate the despiked curves of ``ds`` again and put them after its measured ones.

    Returns a note for each entry that could not be made; that entry leaves the recipe. Does
    nothing, not even a new data version, for a well that has and had none.
    """
    entries, notes, kept = list(ds.conditioning.get("despike") or []), [], []
    old = [c for c in ds.conditioned_columns if ds.las_data is not None and c in ds.las_data.columns]
    if ds.las_data is None or not (entries or old):
        return notes
    base = ds.las_data.drop(columns=old)
    made, info = {}, {}
    parser = ds.las_parser
    known = dict(getattr(parser, "curve_info", None) or {})
    taken = {str(c).upper() for c in base.columns}
    for entry in entries:
        if entry["curve"] not in base.columns:
            notes.append(f"{entry['name']} was left out: {entry['curve']} is not in the data.")
        elif entry["name"].upper() in taken:
            notes.append(f"{entry['name']} was left out: the data now has a curve of that name.")
        else:
            made[entry["name"]] = cond.run_despike(base, entry).values
            info[entry["name"]] = {"unit": (known.get(entry["curve"]) or {}).get("unit", ""),
                                   "description": cond.despike_text(entry)}
            kept.append(entry)
    if len(kept) != len(entries):
        _set(ds, "despike", kept)
    for holder in (parser, ds.merge_report):
        if getattr(holder, "curve_info", None) is not None:
            holder.curve_info = {
                **{k: v for k, v in holder.curve_info.items() if k not in old}, **info}
    ds.las_data = base.assign(**made)
    ds.conditioned_columns = tuple(made)
    return notes


def carry_over(ds, previous) -> List[str]:
    """Give a reloaded well the core and the recipe it had; returns notes.

    A curve that was mapped to a despiked one stays mapped to it.
    """
    ds.core_data = previous.core_original
    ds.conditioning = copy.deepcopy(previous.conditioning)
    notes = refresh_curves(ds)
    for now, before in ((ds.curve_mapping, previous.curve_mapping),
                        (ds.lrlc_curves, previous.lrlc_curves)):
        now.update({role: c for role, c in before.items() if c in ds.conditioned_columns})
    return notes


# ---------------------------------------------------------------------------
# What the Conditioning tool shows
# ---------------------------------------------------------------------------
def zone_labels(ds):
    """The zone of each sample of the well's data as a run names them, None without tops."""
    if ds.las_data is None or ds.formation_tops is None:
        return None
    from modules.pipeline import assign_zones

    return assign_zones(ds.las_data["DEPTH"], ds.formation_tops)[0]


def preview_bad_hole(ds) -> Optional[dict]:
    """What the rule of ``ds`` flags now: ``found`` (``BadHole``), ``inputs`` (the curves and
    limits), ``labels`` (zones) and ``problems``; None without a rule."""
    block = (cond.run_block(ds) or {}).get("bad_hole")
    if not block or ds.las_data is None:
        return None
    labels = zone_labels(ds)
    inputs = cond.rule_inputs(ds.las_data, block, labels)
    return {"block": block, "labels": labels, "inputs": inputs,
            "found": cond.bad_hole_flags(**inputs),
            "problems": cond.rules_not_applied(ds.las_data, block)}


def measured_curves(ds) -> List[str]:
    """The curves that can be despiked: measured, numeric and with values."""
    data = ds.las_data
    if data is None:
        return []
    return [str(c) for c in data.columns
            if c != "DEPTH" and c not in ds.conditioned_columns
            and data[c].dtype.kind in "fiu" and data[c].notna().any()]


def curve_uses(ds, curve: str) -> List[str]:
    """The roles that ``curve`` is mapped to in the analysis."""
    return [role for mapping in (ds.curve_mapping, ds.lrlc_curves)
            for role, mapped in mapping.items() if mapped == curve]


def shift_match(ds, shift: Optional[dict], max_dist_ft: float) -> Optional[dict]:
    """How well core porosity follows PHIE of the last run with ``shift``: ``n`` plugs and their
    rank correlation ``rho``. The plugs are those that Diagnostics > Core compares. None when
    there are not enough of them."""
    from modules.ml.inputs import measured_only

    results, core = ds.results, ds.core_original
    if core is None or results is None or "PHIE" not in results.columns:
        return None
    depth = results["DEPTH"].to_numpy(dtype=float)
    kept, _bad = cond.split_core(cond.shifted_core(core, shift), depth,
                                 cond.excluded_rows(results, ds.summary))
    found = kept.validate_porosity(depth, measured_only(results, results["PHIE"].to_numpy()),
                                   max_dist_ft=max_dist_ft)
    return None if found is None else {"n": int(found.n_points), "rho": float(found.spearman_rho)}
