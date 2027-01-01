"""Log conditioning: bad-hole flag, despiking and the core depth shift (pure: numpy and pandas).

Nothing here changes what was read from a file. A well keeps a *recipe*
(``WellDataset.conditioning``), and everything is calculated from it again:

``{"core_shift": {"shift": ft, "intervals": [{"top", "bottom", "shift"}]},``
`` "bad_hole": {"caliper_on", "caliper_limit", "drho_on", "drho_limit", "drho_curve",``
``              "exclude", "zones": {ZONE: {"caliper_limit", "drho_limit"}}},``
`` "despike": [{"name", "curve", "window_ft", "threshold", "max_width_ft", "log10", "replace"}]}``

An empty recipe (the default) leaves every result, hash and session as it was. Depths are in
feet; a positive shift moves the core deeper.
"""

import copy
import math
import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from modules.hole_size import constant_bit_size, curve_in_inches
from modules.las_utils import canonical_unit, density_correction_gcc, resistivity_curves

BAD_HOLE_FLAG = "BAD_HOLE_FLAG"

# CALI - BS: 1 to 2 in is the usual range. |DRHO|: both signs, because a stand-off in a washout
# gives a large positive correction and barite mud cake a large negative one.
CALIPER_LIMIT_IN = 1.5
DRHO_LIMIT_GCC = 0.15
CALIPER_RANGE = (0.1, 20.0)
DRHO_RANGE = (0.01, 1.0)
_EPS = 1e-9

SHIFT_RANGE_FT = (-200.0, 200.0)

MAD_TO_SIGMA = 1.4826
DESPIKE_DEFAULTS = {"window_ft": 5.0, "threshold": 5.0, "max_width_ft": 1.0, "replace": "median"}
DESPIKE_RANGES = {"window_ft": (1.0, 50.0), "threshold": (2.0, 20.0), "max_width_ft": (0.1, 10.0)}
REPLACEMENTS = ("median", "blank")
DESPIKED_SUFFIX = "_DSP"
MIN_WINDOW_SAMPLES = 5
# A hole in the curve longer than this many sample steps splits it: the two sides are judged
# on their own, and nothing is ever written into the hole.
GAP_STEPS = 2.5
# The smallest spread a window is given (working units; log10 decades for resistivity), so that
# a constant interval does not turn its last digit into spikes.
SIGMA_FLOOR = {"GR": 1.5, "RHOB": 0.01, "NPHI": 0.005, "DT": 1.0, "log10": 0.02}
RELATIVE_FLOOR = 0.01            # of the P5 to P95 range, for every other curve
_CHUNK = 20000


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def _number(value, bounds=None) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    if bounds is not None and not bounds[0] <= value <= bounds[1]:
        return None
    return float(value)


def depth_runs(depth, mask) -> List[Tuple[float, float, int]]:
    """``(top, bottom, samples)`` of each run of neighbouring True rows."""
    mask = np.asarray(mask, dtype=bool)
    depth = np.asarray(depth, dtype=float)
    edges = np.flatnonzero(np.diff(np.concatenate(([0], mask.astype(np.int8), [0]))))
    return [(float(min(depth[a], depth[b - 1])), float(max(depth[a], depth[b - 1])), int(b - a))
            for a, b in zip(edges[::2], edges[1::2])]


def runs_text(runs, limit: int = 40) -> str:
    """``5012.5, 5100-5101 ft``; the count of what is not listed when there are many."""
    parts = [f"{a:g}" if a == b else f"{a:g}-{b:g}"
             for a, b in ((round(r[0], 2), round(r[1], 2)) for r in runs[:limit])]
    more = f" and {len(runs) - limit} more" if len(runs) > limit else ""
    return f"{', '.join(parts)} ft{more}" if parts else "none"


# ---------------------------------------------------------------------------
# Bad hole
# ---------------------------------------------------------------------------
@dataclass
class BadHole:
    """Per sample: flagged, by which rule, and where neither rule had a value to look at."""

    flag: np.ndarray
    by_caliper: np.ndarray
    by_drho: np.ndarray
    unchecked: np.ndarray


def bad_hole_flags(n: int, caliper_in=None, bit_in=None, drho_gcc=None,
                   caliper_limit=CALIPER_LIMIT_IN, drho_limit=DRHO_LIMIT_GCC) -> BadHole:
    """Flag a sample when ``CALI - BS`` or ``|DRHO|`` is above its limit.

    None switches a rule off. The caliper rule looks at an enlarged hole only; a caliper below
    the bit size (mud cake, a closed tool) is not a washout. Limits are numbers or one value per
    sample. A missing value never flags.
    """
    by_caliper, by_drho = np.zeros(n, dtype=bool), np.zeros(n, dtype=bool)
    seen = np.zeros(n, dtype=bool)
    with np.errstate(invalid="ignore"):
        if caliper_in is not None and bit_in is not None:
            over = np.asarray(caliper_in, dtype=float) - np.asarray(bit_in, dtype=float)
            over = np.broadcast_to(over, (n,))
            seen |= np.isfinite(over)
            by_caliper = over > np.asarray(caliper_limit, dtype=float) + _EPS
        if drho_gcc is not None:
            size = np.broadcast_to(np.abs(np.asarray(drho_gcc, dtype=float)), (n,))
            seen |= np.isfinite(size)
            by_drho = size > np.asarray(drho_limit, dtype=float) + _EPS
    return BadHole(by_caliper | by_drho, by_caliper, by_drho, ~seen)


def default_bad_hole() -> dict:
    return {"caliper_on": True, "caliper_limit": CALIPER_LIMIT_IN, "drho_on": True,
            "drho_limit": DRHO_LIMIT_GCC, "drho_curve": None, "exclude": False, "zones": {}}


def _drho_curve(columns, units) -> Optional[str]:
    """The density-correction curve; one in porosity units is no density correction."""
    from modules.las_parser import find_curve

    found = find_curve(columns, "DRHO")
    if found is None:
        found = next((c for c in columns if str(c).upper() == "HDRA"), None)
    if found is not None and canonical_unit(units.get(found, "")) in ("V/V", "%"):
        return None
    return found


def _curve_units(ds) -> Dict[str, str]:
    info = getattr(getattr(ds, "las_parser", None), "curve_info", None) or {}
    return {str(k): str((v or {}).get("unit") or "") for k, v in info.items()}


def density_correction_curve(ds) -> Optional[str]:
    """The curve the DRHO rule reads when none was chosen."""
    return _drho_curve([str(c) for c in ds.las_data.columns], _curve_units(ds))


def run_block(ds) -> Optional[dict]:
    """What a run has to know of the recipe (``flat["conditioning"]``), None without one.

    Plain values only, so it hashes. The bad-hole rule is resolved to the curves, units and bit
    size it reads; the core shift is left out, because a run reads the core only through the
    rock-type labels, which carry their own depths.
    """
    from modules.las_parser import find_curve

    recipe = getattr(ds, "conditioning", None) or {}
    data = getattr(ds, "las_data", None)
    out = {}
    rule = recipe.get("bad_hole")
    if rule and data is not None:
        columns, units = [str(c) for c in data.columns], _curve_units(ds)
        block = {"caliper_limit": rule["caliper_limit"], "drho_limit": rule["drho_limit"],
                 "exclude": bool(rule.get("exclude")), "zones": copy.deepcopy(rule.get("zones") or {}),
                 "caliper": None, "bit": None, "drho": None,
                 "caliper_on": bool(rule.get("caliper_on")), "drho_on": bool(rule.get("drho_on"))}
        if block["caliper_on"]:
            caliper, bit = find_curve(columns, "CALI"), find_curve(columns, "BS")
            if caliper is not None:
                block["caliper"] = {"curve": caliper, "unit": units.get(caliper, "")}
            if bit is not None:
                block["bit"] = {"curve": bit, "unit": units.get(bit, "")}
            else:
                size, source = constant_bit_size(getattr(ds, "bit_size", None), ds.well_info)
                if size is not None:
                    block["bit"] = {"value": size, "source": source}
        if block["drho_on"]:
            chosen = rule.get("drho_curve")
            curve = chosen if chosen in columns else _drho_curve(columns, units)
            if curve is not None:
                block["drho"] = {"curve": curve, "unit": units.get(curve, "")}
        out["bad_hole"] = block
    if recipe.get("despike"):
        out["despike"] = copy.deepcopy(recipe["despike"])
    return out or None


def _values(data, name) -> np.ndarray:
    return pd.to_numeric(data[name], errors="coerce").to_numpy(dtype=float)


def _has(data, ref) -> bool:
    return bool(ref) and ref.get("curve") in data.columns


def rule_inputs(data: pd.DataFrame, block: dict, labels: Optional[pd.Series] = None) -> dict:
    """The arguments of :func:`bad_hole_flags` for a resolved rule: the curves in inches and g/cc
    (None when a rule cannot look at this well) and the limits per sample."""
    n = len(data)
    limits = {}
    for key in ("caliper_limit", "drho_limit"):
        limit = np.full(n, float(block[key]))
        if labels is not None:
            names = np.asarray(labels, dtype=object)
            for zone, own in (block.get("zones") or {}).items():
                if own.get(key) is not None:
                    limit[names == zone] = float(own[key])
        limits[key] = limit
    caliper = bit = drho = None
    ref = block.get("bit") or {}
    if _has(data, block.get("caliper")) and ("value" in ref or _has(data, ref)):
        caliper = curve_in_inches(_values(data, block["caliper"]["curve"]), block["caliper"]["unit"])
        bit = (float(ref["value"]) if "value" in ref
               else curve_in_inches(_values(data, ref["curve"]), ref["unit"]))
    if _has(data, block.get("drho")):
        drho = density_correction_gcc(_values(data, block["drho"]["curve"]), block["drho"]["unit"])
    return {"n": n, "caliper_in": caliper, "bit_in": bit, "drho_gcc": drho, **limits}


def flags_from_block(data: pd.DataFrame, block: dict, labels: Optional[pd.Series] = None) -> BadHole:
    """:func:`bad_hole_flags` of ``data`` for a resolved rule; ``labels`` are its zone names."""
    return bad_hole_flags(**rule_inputs(data, block, labels))


def rules_not_applied(data, block: dict) -> List[str]:
    """Why a rule that is switched on cannot look at this well, one sentence each."""
    out = []
    if block.get("caliper_on"):
        ref = block.get("bit") or {}
        missing = [] if _has(data, block.get("caliper")) else ["a caliper curve"]
        if not ("value" in ref or _has(data, ref)):
            missing.append("a bit size")
        if missing:
            out.append(f"The caliper rule needs {' and '.join(missing)}; it was not applied.")
    if block.get("drho_on") and not _has(data, block.get("drho")):
        out.append("The DRHO rule needs a density-correction curve; it was not applied.")
    return out


def rule_text(block: dict) -> str:
    """``CALI - BS > 1.5 in or |DRHO| > 0.15 g/cc``, with the limits of zones that differ."""
    def one(limits):
        parts = []
        if block.get("caliper") and block.get("bit"):
            size = block["bit"].get("curve") or f"{block['bit']['value']:g} in"
            parts.append(f"{block['caliper']['curve']} - {size} > {limits['caliper_limit']:g} in")
        if block.get("drho"):
            parts.append(f"|{block['drho']['curve']}| > {limits['drho_limit']:g} g/cc")
        return " or ".join(parts) or "no rule applied"

    text = one(block)
    for zone, own in sorted((block.get("zones") or {}).items()):
        own = {k: v for k, v in own.items() if v is not None}
        if own:
            text += f"; {zone}: {one({**block, **own})}"
    return text


def excluded_rows(results, summary) -> Optional[np.ndarray]:
    """True per row of a run's results that the run left out of its statistics as bad hole.

    None when the run did not leave any out. For what reads the results of the last run
    (the porosity-based permeability estimate, the comparison with core).
    """
    block = ((summary or {}).get("conditioning") or {}).get("bad_hole") or {}
    if not block.get("exclude") or results is None or BAD_HOLE_FLAG not in results.columns:
        return None
    mask = pd.to_numeric(results[BAD_HOLE_FLAG], errors="coerce").fillna(0).to_numpy() > 0
    return mask if mask.any() else None


def without_bad_hole(results, summary, values) -> np.ndarray:
    """``values`` (one per row of ``results``) with NaN where :func:`excluded_rows` is True."""
    values = np.asarray(values, dtype=float)
    mask = excluded_rows(results, summary)
    return values if mask is None else np.where(mask, np.nan, values)


# ---------------------------------------------------------------------------
# Despiking
# ---------------------------------------------------------------------------
@dataclass
class Despiked:
    """The conditioned curve and what was done to it."""

    values: np.ndarray
    replaced: np.ndarray            # True where a spike was replaced or blanked
    n_finite: int = 0
    n_wide: int = 0                 # outliers kept: the run is wider than a spike
    n_unchecked: int = 0            # too close to an end or a hole of the curve to judge


def sigma_floor(values, ctype: Optional[str], log10: bool) -> float:
    if log10:
        return SIGMA_FLOOR["log10"]
    if ctype in SIGMA_FLOOR:
        return SIGMA_FLOOR[ctype]
    finite = values[np.isfinite(values)]
    if not len(finite):
        return 0.0
    low, high = np.percentile(finite, [5, 95])
    return RELATIVE_FLOOR * float(high - low)


def _window_statistics(x: np.ndarray, size: int):
    """Median and scaled MAD of every full centred window of ``size`` samples."""
    windows = np.lib.stride_tricks.sliding_window_view(x, size)
    median, sigma = np.empty(len(windows)), np.empty(len(windows))
    for start in range(0, len(windows), _CHUNK):
        part = windows[start:start + _CHUNK]
        mid = np.median(part, axis=1)
        median[start:start + _CHUNK] = mid
        sigma[start:start + _CHUNK] = MAD_TO_SIGMA * np.median(np.abs(part - mid[:, None]), axis=1)
    return median, sigma


def despike(depth, values, window_ft: float = 5.0, threshold: float = 5.0,
            max_width_ft: float = 1.0, log10: bool = False, replace: str = "median",
            ctype: Optional[str] = None) -> Despiked:
    """Hampel filter: a sample further than ``threshold`` robust deviations from the median of
    the window around it is a spike, when no more than ``max_width_ft`` of them are neighbours.

    The deviation is ``1.4826 x MAD`` (a standard deviation would be inflated by the very spike
    it has to find), never below :func:`sigma_floor`. A wider run is a bed, not a spike, and is
    kept. Resistivity (``log10``) is judged in decades. A sample needs a full window: near an end
    of the curve, or of a hole in it, a bed boundary cannot be told from a spike. Missing samples
    stay missing, and a window never reaches across a hole.
    """
    depth = np.asarray(depth, dtype=float)
    original = np.asarray(values, dtype=float)
    out, replaced = original.copy(), np.zeros(len(original), dtype=bool)
    usable = np.isfinite(original) & np.isfinite(depth)
    if log10:
        usable &= original > 0
    rows = np.flatnonzero(usable)
    result = Despiked(out, replaced, n_finite=len(rows))
    if len(rows) < MIN_WINDOW_SAMPLES:
        result.n_unchecked = len(rows)
        return result
    x = np.log10(original[rows]) if log10 else original[rows]
    steps = np.abs(np.diff(depth[rows]))
    step = float(np.median(steps))
    if not step > 0:
        result.n_unchecked = len(rows)
        return result
    floor = sigma_floor(x, ctype, log10)
    size = max(MIN_WINDOW_SAMPLES, int(round(window_ft / step)) | 1)
    half = size // 2
    starts = np.concatenate(([0], np.flatnonzero(steps > GAP_STEPS * step) + 1, [len(rows)]))
    for a, b in zip(starts[:-1], starts[1:]):
        if b - a < size:
            result.n_unchecked += int(b - a)
            continue
        part = x[a:b]
        median, sigma = _window_statistics(part, size)
        result.n_unchecked += 2 * half
        outlier = np.zeros(b - a, dtype=bool)
        outlier[half:b - a - half] = (
            np.abs(part[half:b - a - half] - median) > threshold * np.maximum(sigma, floor))
        edges = np.flatnonzero(np.diff(np.concatenate(([0], outlier.astype(np.int8), [0]))))
        for first, last in zip(edges[::2], edges[1::2] - 1):
            at = rows[a + first:a + last + 1]
            if abs(depth[at[-1]] - depth[at[0]]) + step > max_width_ft + 1e-6:
                result.n_wide += len(at)
                continue
            replaced[at] = True
            if replace == "blank":
                out[at] = np.nan
            else:
                local = median[first - half:last - half + 1]
                out[at] = np.power(10.0, local) if log10 else local
    return result


def despiked_name(curve: str, taken) -> str:
    """``RHOB_DSP``, or ``RHOB_DSP_2`` … when the well already has a curve of that name."""
    names = {str(c).upper() for c in taken}
    base = f"{curve}{DESPIKED_SUFFIX}"
    name, n = base, 2
    while name.upper() in names:
        name, n = f"{base}_{n}", n + 1
    return name


def despike_source(name: str) -> Optional[str]:
    """``RHOB`` of ``RHOB_DSP`` or ``RHOB_DSP_2``; None for any other name."""
    found = re.fullmatch(rf"(.+?){DESPIKED_SUFFIX}(?:_\d+)?", str(name))
    return found.group(1) if found else None


def despike_entry(curve: str, name: str, log10: bool, **settings) -> dict:
    return {"name": name, "curve": curve, "log10": bool(log10), **DESPIKE_DEFAULTS, **settings}


def is_log_curve(curve: str, unit: str = "") -> bool:
    """A resistivity by its name or unit: judged in log10."""
    return bool(resistivity_curves([curve], {curve: {"unit": unit}}))


def run_despike(data: pd.DataFrame, entry: dict) -> Despiked:
    """:func:`despike` of one recipe entry on the well's measured curve."""
    from modules.las_parser import find_curve

    curve = entry["curve"]
    ctype = next((t for t in ("GR", "RHOB", "NPHI", "DT") if find_curve([curve], t)), None)
    return despike(_values(data, "DEPTH"), _values(data, curve), entry["window_ft"],
                   entry["threshold"], entry["max_width_ft"], entry["log10"], entry["replace"], ctype)


def despike_text(entry: dict) -> str:
    how = "replaced by the local median" if entry["replace"] == "median" else "blanked"
    scale = " in log10" if entry["log10"] else ""
    return (f"{entry['name']} from {entry['curve']}: samples beyond {entry['threshold']:g} robust "
            f"deviations (1.4826 x MAD{scale}, {entry['window_ft']:g} ft window, up to "
            f"{entry['max_width_ft']:g} ft wide) {how}")


# ---------------------------------------------------------------------------
# Core depth shift
# ---------------------------------------------------------------------------
def shift_at(depth, shift: Optional[dict]) -> np.ndarray:
    """The shift in ft at each core depth as read from the file.

    The value of an interval replaces the one of the well there. Where two intervals meet, the
    plug on the boundary goes with the lower one.
    """
    depth = np.asarray(depth, dtype=float)
    shift = shift or {}
    out = np.full(len(depth), float(shift.get("shift") or 0.0))
    for row in sorted(shift.get("intervals") or [], key=lambda r: r["top"]):
        out[(depth >= row["top"]) & (depth <= row["bottom"])] = float(row["shift"])
    return out


def shift_problems(shift: Optional[dict], depths=None) -> List[str]:
    """Why a shift cannot be applied; empty when it can.

    Intervals must not overlap, and the plugs must keep their order: a plug that passes the one
    below it means that an interval or a value is wrong.
    """
    shift = shift or {}
    low, high = SHIFT_RANGE_FT
    out = []
    rows = sorted(shift.get("intervals") or [], key=lambda r: r["top"])
    if any(not low <= v <= high for v in [shift.get("shift") or 0.0, *(r["shift"] for r in rows)]):
        out.append(f"A shift must be between {low:g} and {high:g} ft.")
    for row in rows:
        if not row["top"] < row["bottom"]:
            out.append(f"The interval {row['top']:g} to {row['bottom']:g} ft has its top below its "
                       "bottom.")
    for upper, lower in zip(rows, rows[1:]):
        if lower["top"] < upper["bottom"]:
            out.append(f"The intervals {upper['top']:g}-{upper['bottom']:g} ft and "
                       f"{lower['top']:g}-{lower['bottom']:g} ft overlap.")
    if out or depths is None:
        return out
    depth = np.asarray(depths, dtype=float)
    depth = np.sort(depth[np.isfinite(depth)])
    moved = depth + shift_at(depth, shift)
    back = np.flatnonzero(np.diff(moved) < -1e-6)
    if len(back):
        i = int(back[0])
        out.append(f"The plug at {depth[i]:g} ft would pass the one at {depth[i + 1]:g} ft; plugs "
                   "must keep their order.")
    return out


def shifted_core(core, shift: Optional[dict]):
    """A copy of a core handler at the shifted depths; ``core`` itself when nothing moves."""
    data, column = getattr(core, "data", None), getattr(core, "depth_col", None)
    if not shift or data is None or column not in data.columns:
        return core
    depth = pd.to_numeric(data[column], errors="coerce").to_numpy(dtype=float)
    moved = copy.copy(core)
    moved.data = data.copy()
    moved.data[column] = depth + shift_at(depth, shift)
    moved.depth_shift = copy.deepcopy(shift)
    return moved


def original_core(ds):
    """The core at the depths of its file. Pc samples are matched with these: they come from
    the same plugs, so a shift of the core says nothing about which plug is theirs."""
    return ds.core_original if hasattr(ds, "core_original") else getattr(ds, "core_data", None)


def split_core(core, log_depth, bad):
    """``(plugs kept, plugs in bad hole)``; the core itself and None when ``bad`` is None.

    A plug is in bad hole when one of the two log samples around it is: its log value would be
    read from that sample.
    """
    data, column = getattr(core, "data", None), getattr(core, "depth_col", None)
    if bad is None or data is None or column not in data.columns:
        return core, None
    log_depth, bad = np.asarray(log_depth, dtype=float), np.asarray(bad, dtype=float)
    order = np.argsort(log_depth)
    plug = pd.to_numeric(data[column], errors="coerce").to_numpy(dtype=float)
    inside = np.interp(plug, log_depth[order], bad[order], left=0.0, right=0.0) > 0
    if not inside.any():
        return core, None
    kept, left_out = copy.copy(core), copy.copy(core)
    kept.data = data[~inside].reset_index(drop=True)
    left_out.data = data[inside].reset_index(drop=True)
    return kept, left_out


def shift_text(shift: Optional[dict]) -> str:
    shift = shift or {}
    parts = [f"{shift.get('shift') or 0.0:+g} ft"]
    parts += [f"{r['top']:g}-{r['bottom']:g} ft {r['shift']:+g} ft"
              for r in sorted(shift.get("intervals") or [], key=lambda r: r["top"])]
    return "; ".join(parts) + " (positive is deeper)"


# ---------------------------------------------------------------------------
# The recipe of a well
# ---------------------------------------------------------------------------
def clean_shift(raw) -> Optional[dict]:
    """A shift read from a session, None when it is malformed or moves nothing."""
    if not isinstance(raw, dict):
        return None
    shift = _number(raw.get("shift", 0.0), SHIFT_RANGE_FT)
    rows = []
    for item in raw.get("intervals") or []:
        row = item if isinstance(item, dict) else {}
        row = {"top": _number(row.get("top")), "bottom": _number(row.get("bottom")),
               "shift": _number(row.get("shift"), SHIFT_RANGE_FT)}
        if None in row.values():
            return None
        rows.append(row)
    if shift is None or shift_problems({"shift": shift, "intervals": rows}):
        return None
    if not shift and not any(r["shift"] for r in rows):
        return None
    return {"shift": shift, "intervals": sorted(rows, key=lambda r: r["top"])}


def clean_bad_hole(raw) -> Optional[dict]:
    if not isinstance(raw, dict):
        return None
    from modules.param_scopes import normalize_zone

    out = default_bad_hole()
    for key in ("caliper_on", "drho_on", "exclude"):
        if isinstance(raw.get(key), bool):
            out[key] = raw[key]
    if not (out["caliper_on"] or out["drho_on"]):
        return None
    bounds = {"caliper_limit": CALIPER_RANGE, "drho_limit": DRHO_RANGE}
    for key, limits in bounds.items():
        value = _number(raw.get(key), limits)
        if value is not None:
            out[key] = value
    if isinstance(raw.get("drho_curve"), str) and raw["drho_curve"]:
        out["drho_curve"] = raw["drho_curve"]
    zones = raw.get("zones") if isinstance(raw.get("zones"), dict) else {}
    for zone, own in zones.items():
        zone = normalize_zone(zone)          # the labels of assign_zones, which flags are read by
        own = own if isinstance(own, dict) else {}
        row = {k: v for k, limits in bounds.items() if (v := _number(own.get(k), limits)) is not None}
        if zone and row:
            out["zones"][zone] = row
    return out


def clean_despike(raw) -> List[dict]:
    out, seen = [], set()
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        curve, name = item.get("curve"), item.get("name")
        if not (isinstance(curve, str) and curve and isinstance(name, str) and name) or name in seen:
            continue
        settings = {k: v for k, limits in DESPIKE_RANGES.items()
                    if (v := _number(item.get(k), limits)) is not None}
        if item.get("replace") in REPLACEMENTS:
            settings["replace"] = item["replace"]
        seen.add(name)
        out.append(despike_entry(curve, name, item.get("log10") is True, **settings))
    return out


def clean_conditioning(raw) -> dict:
    """A recipe read from a session; what is malformed is left out. ``{}`` when nothing is set."""
    if not isinstance(raw, dict):
        return {}
    parts = {"core_shift": clean_shift(raw.get("core_shift")),
             "bad_hole": clean_bad_hole(raw.get("bad_hole")),
             "despike": clean_despike(raw.get("despike"))}
    return {k: v for k, v in parts.items() if v}


# ---------------------------------------------------------------------------
# What exports say about it
# ---------------------------------------------------------------------------
USE_LABELS = {"shale_point": "shale point", "auto_rw": "automatic Rw", "swirr": "Swirr",
              "swirr_clean": "Swirr (clean zone)", "swirr_stat": "Swirr (statistical)"}


def uses_text(rows) -> str:
    """``shale point 412 of 520, automatic Rw 30 of 900``: samples left out, per use and zone."""
    parts = []
    for row in rows or []:
        zone = f" in {row['zone']}" if row.get("zone") else ""
        parts.append(f"{USE_LABELS.get(row['use'], row['use'])}{zone} {row['excluded']} of "
                     f"{row['excluded'] + row['used']}")
    return ", ".join(parts)


def conditioning_provenance(ds) -> Dict[str, str]:
    """Lines for the provenance of an export, empty for a well without a recipe.

    The bad-hole rule and the despiked curves are those of the last run when there is one,
    because the exported numbers come from it.
    """
    recipe = getattr(ds, "conditioning", None) or {}
    summary = getattr(ds, "summary", None)
    run = (summary or {}).get("conditioning") if isinstance(summary, dict) else None
    out = {}
    if recipe.get("core_shift"):
        out["Core depth shift"] = shift_text(recipe["core_shift"])
    bad = (run or {}).get("bad_hole")
    if bad:
        text = (f"{bad['rule']}; {bad['flagged']} of {bad['samples']} samples flagged: "
                f"{bad['intervals']}")
        if bad["exclude"]:
            text += f"; left out of: {uses_text(bad['excluded']) or 'no estimate'}"
        else:
            text += "; flag only, no statistic leaves them out"
        out["Bad hole"] = text
    elif run is None and recipe.get("bad_hole"):
        out["Bad hole"] = f"{rule_text(run_block(ds)['bad_hole'])} (not run)"
    spikes = (run or {}).get("despike")
    if spikes:
        out["Despiked curves"] = "; ".join(
            f"{row['text']}, {row['changed']} samples: {row['intervals']}" for row in spikes)
    elif run is None and recipe.get("despike") and getattr(ds, "las_data", None) is not None:
        rows = [(e, changed_runs(ds.las_data, e)) for e in recipe["despike"]
                if e["name"] in ds.las_data.columns]
        if rows:
            out["Despiked curves"] = "; ".join(
                f"{despike_text(e)}, {sum(r[2] for r in runs)} samples: {runs_text(runs)}"
                for e, runs in rows)
    return out


def changed_runs(data: pd.DataFrame, entry: dict) -> List[Tuple[float, float, int]]:
    """The depth intervals in which a despiked curve differs from the one it was made from."""
    if entry["curve"] not in data.columns or entry["name"] not in data.columns:
        return []
    before, after = _values(data, entry["curve"]), _values(data, entry["name"])
    return depth_runs(_values(data, "DEPTH"), np.isfinite(before) & ~(before == after))


def conditioning_descriptions(ds) -> Dict[str, str]:
    """LAS curve descriptions of the flag and the despiked curves."""
    recipe = getattr(ds, "conditioning", None) or {}
    out = {e["name"]: despike_text(e) for e in recipe.get("despike") or []}
    if recipe.get("bad_hole"):
        out[BAD_HOLE_FLAG] = "1 BAD HOLE, 0 NOT FLAGGED (" + rule_text(run_block(ds)["bad_hole"]) + ")"
    return out
