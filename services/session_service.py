"""
Session Service for Petrophyter PyQt
Manages saving and loading of analysis sessions.
"""

import copy
import json
import logging
import os
import tempfile
from typing import Callable, Dict, Any, List, Optional
import numpy as np
from PyQt6.QtCore import QObject, pyqtSignal


from modules.conditioning import clean_conditioning, original_core
from modules.deviation_survey import clean_record
from modules.hole_size import clean_bit_size
from modules.fingerprint import fingerprint_file
from models.app_model import MERGE_GAP_RANGE, MERGE_STEP_RANGE, clamp_merge_value
from modules.shf_config import merge_shf, shf_in_use
from modules.lrlc.config import (
    clean_curves, clean_well_lrlc, lrlc_in_use, lrlc_l2_configured, lrlc_l3_configured,
    lrlc_l4_configured, lrlc_l5_configured, lrlc_l6_configured,
    merge_lrlc)
from modules.ml.config import merge_ml, merge_ml_inputs, ml_in_use
from modules.uncertainty import (
    UncertaintyConfig, config_from_dict, config_to_dict, uses_later_setup,
)
from version import APP_VERSION, version_tuple

logger = logging.getLogger(__name__)

# First release whose calculations differ from what older sessions displayed (P0 I10).
# A session saved before it gets a notice, but only once the running app is at least this version.
CALC_CHANGE_VERSION = "1.7.2"


class RestoreCancelled(Exception):
    """Raised by ``build_wells_from_session`` when ``cancelled()`` turns true."""

_SESSION_DEFAULTS = {
    "analysis_mode": "Whole Well",
    "selected_formations": [],
    "curve_mapping": {"GR": "None", "RHOB": "None", "NPHI": "None", "DT": "None", "RT": "None"},
    "vsh_baseline_method": "Statistically (Auto)",
    "gr_min_manual": 20.0,
    "gr_max_manual": 120.0,
    "vsh_methods": ["Linear"],
    "vsh_primary_method": None,
    "rho_matrix": 2.65,
    "dt_matrix": 55.5,
    # Optional explicit matrix neutron response; absent/None preserves the
    # lithology-derived default used by older sessions.
    "nphi_matrix": None,
    "rho_fluid": 1.0,
    "dt_fluid": 189.0,
    "shale_approach": "Custom (Manual)",
    "rho_shale": 2.45,
    "dt_shale": 100.0,
    "nphi_shale": 0.35,
    "shale_vsh_threshold": 0.80,
    "shale_gate_logs": True,
    "shale_iqr_filter": True,
    "shale_selection_mode": "fixed_threshold",
    "shale_vsh_quantile": 0.90,
    "shale_min_points": 50,
    "shale_sweep_tmin": 0.65,
    "shale_sweep_tmax": 0.95,
    "shale_sweep_step": 0.02,
    "primary_phie_method": "PHIE_DN",
    "lithology_preset": "Sandstone (Humble)",
    "a": 0.62,
    "m": 2.15,
    "n": 2.0,
    "rw": 0.05,
    "rsh": 5.0,
    "rw_mode": "manual",
    "rsh_mode": "auto",
    "perm_C": 8581.0,
    "perm_P": 4.4,
    "perm_Q": 2.0,
    "swirr_method": "Hierarchical (Recommended)",
    "buckles_preset": "Sandstone (Clean)",
    "k_buckles": 0.02,
    "vsh_cutoff": 0.4,
    "phi_cutoff": 0.08,
    "sw_cutoff": 0.6,
    "sw_methods": ["Simandoux"],
    "sw_primary_method": "Simandoux",
    "ws_qv": 0.2,
    "ws_b": 1.0,
    "dw_swb": 0.1,
    "dw_rwb": 0.2,
    "merge_step": 0.5,
    "merge_gap_limit": 5.0,
    "core_depth_unit": "Auto",
    "core_max_dist": 2.0,
    "gas_correction_enabled": False,
    "gas_nphi_factor": 0.30,
    "gas_rhob_factor": 0.15,
    "gas_crossover_min": 0.02,
    "gas_vsh_max": 0.40,
    "dn_combination": "Average",
    "temp_correction": False,
    "surface_temp": 80.0,
    "temp_gradient": 1.5,
    "rw_ref_temp": 75.0,
    "temp_datum_depth": 0.0,
    "rsh_ref_temp": None,
    "ws_b_auto": False,
    "rock_typing_enabled": False,
    "perm_primary": "Timur",
    "rt_log_perm": "Timur",
}

# Per-well settings that live in each ``wells`` entry in v2.0 sessions, not in
# ``global_params``.
_PER_WELL_FIELDS = ("analysis_mode", "selected_formations", "curve_mapping")


def _json_safe(value):
    """Recursively convert numpy / tuple / set values to plain JSON types."""
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(v) for v in value]
    if isinstance(value, np.ndarray):
        return _json_safe(value.tolist())
    if isinstance(value, np.generic):
        return _json_safe(value.item())
    if isinstance(value, float) and value != value:
        return None
    return value


def is_project_session(session_data: Dict) -> bool:
    """True for a v2.x or newer session (a whole project: wells, scopes, tops and core)."""
    major = str(session_data.get("_session_version", "1.0")).split(".")[0]
    return major.isdigit() and int(major) >= 2


# Aliases kept for older callers.
is_v2_session = is_project_session
_is_v2 = is_project_session


def _major(version) -> Optional[int]:
    """The major number of a session version string, or None when it has none."""
    try:
        return int(str(version).split(".")[0])
    except (TypeError, ValueError):
        return None


def _minor(version) -> Optional[int]:
    """The minor number of a session version string, or None when it has none."""
    try:
        return int(str(version).split(".")[1])
    except (IndexError, TypeError, ValueError):
        return None


def _uncertainty_configured(project) -> bool:
    """True when an uncertainty distribution is enabled or the setup differs from a fresh one."""
    cfg = getattr(project, "uncertainty", None)
    if cfg is None:
        return False
    dists = getattr(cfg, "distributions", None) or {}
    if any(getattr(d, "enabled", False) for d in dists.values()):
        return True
    return config_to_dict(cfg) != config_to_dict(UncertaintyConfig())


def _clean_contacts(raw) -> Dict:
    """Fluid contacts read back from a session; anything malformed is dropped."""
    if not isinstance(raw, dict):
        return {}

    def num(v):
        return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v else None

    def row(r):
        if not isinstance(r, dict) or num(r.get("fwl")) is None:
            return None
        return {"fwl": num(r["fwl"]),
                "fluid": r["fluid"] if r.get("fluid") in ("oil", "gas") else "oil",
                "water_density": num(r.get("water_density"))}

    out: Dict = {}
    if raw.get("datum") in ("TVD", "TVDSS"):
        out["datum"] = raw["datum"]
    if "kb_ft" in raw:
        out["kb_ft"] = num(raw["kb_ft"])
    default = row(raw.get("default"))
    if default:
        out["default"] = default
    raw_zones = raw.get("zones") if isinstance(raw.get("zones"), dict) else {}
    zones = {str(z): r for z, v in raw_zones.items() if (r := row(v))}
    if zones:
        out["zones"] = zones
    return out


def session_version_for(project_or_model) -> str:
    """The highest version among the features the project uses.

    "2.13" when a well has a conditioning recipe (core depth shift, bad-hole rule, despiked curves);
    "2.12" when a well has a deviation survey or marks its mapped RT as vertically enhanced, or
    the uncertainty setup varies porosity, GR or the temperature gradient or draws per well;
    "2.11" when the project holds an ML model spec, ML rock-type propagation, or a well fill
    (2.10 is not used);
    "2.9" when a well marks its mapped RT as invasion corrected;
    "2.8" when LRLC uses Rt deconvolution, the elastic flag or a setting of either;
    "2.7" when LRLC uses variable m/n curves or the radial invasion step;
    "2.6" when LRLC uses a laminated-sand, mineral, Qv, guard, diagnosis or shoulder-bed setting;
    "2.5" when LRLC is on or configured; "2.4" when it holds saturation-height content (Pc data, fits, contacts or SHF on); "2.3" when
    the uncertainty setup is configured (a distribution enabled, or any setting changed); "2.2"
    when rock typing is on or the project holds rock types; else "2.1".

    Accepts an ``AppModel`` or a ``Project``, so a session that does not use a feature stays
    readable by the previous release.
    """
    project = getattr(project_or_model, "project", project_or_model)
    rock = (bool(getattr(project_or_model, "rock_typing_enabled", False))
            or bool(getattr(project, "rock_types", None)))
    surveyed = any(getattr(ds, "survey", None) for ds in getattr(project, "wells", None) or ())
    conditioned = any(getattr(ds, "conditioning", None)
                      for ds in getattr(project, "wells", None) or ())
    setup = getattr(project, "uncertainty", None)
    ladder = ((conditioned, "2.13"), (surveyed or lrlc_l6_configured(project)
               or (setup is not None and uses_later_setup(setup)), "2.12"), (ml_in_use(project), "2.11"), (lrlc_l5_configured(project), "2.9"), (lrlc_l4_configured(project), "2.8"), (lrlc_l3_configured(project), "2.7"), (lrlc_l2_configured(project), "2.6"), (lrlc_in_use(project), "2.5"), (shf_in_use(project), "2.4"), (_uncertainty_configured(project), "2.3"),
              (rock, "2.2"))
    return max((v for on, v in ladder if on), key=version_tuple, default="2.1")


def session_app_version(data) -> Optional[str]:
    """The ``_app_version`` a session was saved by, or None (v1.7.0 and older write none)."""
    value = data.get("_app_version") if isinstance(data, dict) else None
    return str(value) if value not in (None, "") else None


def app_version_notes(data) -> List[str]:
    """Non-modal notice for a session saved before the calculation changes (P0 I10).

    Empty while the running app is older than ``CALC_CHANGE_VERSION``, so v1.7.1 shows nothing.
    """
    if version_tuple(APP_VERSION) < version_tuple(CALC_CHANGE_VERSION):
        return []
    saved = session_app_version(data)
    if saved is not None and version_tuple(saved) >= version_tuple(CALC_CHANGE_VERSION):
        return []
    return [
        f"Saved by Petrophyter {saved or '1.7.0 or older'}. Calculations changed in "
        f"{CALC_CHANGE_VERSION} (porosity, Dual-Water and Waxman-Smits Sw, auto Rw, pay thickness "
        f"and averages); Run to see the corrected results. See the {CALC_CHANGE_VERSION} release notes."
    ]


def _is_number(value) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and value == value and abs(value) != float("inf"))


def validate_session(data) -> List[str]:
    """Shape problems that would make a restore fail midway; empty when the session is usable.

    Run before anything is cancelled or reset, so a malformed file leaves the open project alone.
    """
    if not isinstance(data, dict):
        return ["the session file does not hold a JSON object"]
    problems: List[str] = []
    for key in ("merge_step", "merge_gap_limit"):
        if key in data and data[key] is not None and not _is_number(data[key]):
            problems.append(f"{key} is not a finite number")
    wells = data.get("wells")
    if wells is None:
        return problems
    if not isinstance(wells, list):
        return problems + ["wells is not a list"]
    for index, entry in enumerate(wells, 1):
        if not isinstance(entry, dict):
            problems.append(f"well entry {index} is not an object")
            continue
        sources = entry.get("sources", [])
        if sources is None:
            sources = []
        if not isinstance(sources, list) or not all(isinstance(s, str) for s in sources):
            problems.append(f"well entry {index}: sources is not a list of file paths")
        for key in ("merge_step", "merge_gap_limit"):
            if entry.get(key) is not None and not _is_number(entry[key]):
                problems.append(f"well entry {index}: {key} is not a finite number")
    return problems


def clamp_merge(step, gap, label: Optional[str] = None):
    """``(step, gap, notes)`` limited to the merge dialog's ranges (H5); a change adds a note."""
    notes: List[str] = []
    prefix = f"{label}: " if label else ""
    new_step = clamp_merge_value(step, MERGE_STEP_RANGE, 0.5)
    new_gap = clamp_merge_value(gap, MERGE_GAP_RANGE, 5.0)
    if new_step != step:
        notes.append(f"{prefix}merge step {step} ft is outside {MERGE_STEP_RANGE[0]}-"
                     f"{MERGE_STEP_RANGE[1]} ft; used {new_step} ft.")
    if new_gap != gap:
        notes.append(f"{prefix}merge gap limit {gap} ft is outside {MERGE_GAP_RANGE[0]:g}-"
                     f"{MERGE_GAP_RANGE[1]:g} ft; used {new_gap} ft.")
    return new_step, new_gap, notes


def session_level_notes(data) -> List[str]:
    """Load notes about the session as a whole: clamped project merge values, old app version."""
    notes: List[str] = []
    if isinstance(data, dict):
        flat = dict(data.get("global_params") or {}) if is_v2_session(data) else dict(data)
        for source in (flat, data):
            if source.get("merge_step") is not None or source.get("merge_gap_limit") is not None:
                _, _, found = clamp_merge(source.get("merge_step", 0.5),
                                          source.get("merge_gap_limit", 5.0))
                for note in found:
                    if note not in notes:
                        notes.append(note)
    return notes + app_version_notes(data)


def attach_tops(well, path: str) -> List[str]:
    """Read a tops file for ``well`` and attach it; returns notes (empty when fine).

    A file with a well column contributes only the rows that match ``well``.
    Sets ``well.formation_tops`` and ``well.tops_path`` on success.
    """
    from modules.formation_tops import FormationTops, extend_last_bottom
    from modules.well_matching import assign_to_wells

    tops = FormationTops()
    try:
        with open(path, "rb") as handle:
            ok = tops.read_tops_from_buffer(handle)
    except OSError as exc:
        return [f"Formation tops file could not be read ({os.path.basename(path)}): {exc.strerror or exc}"]
    if not ok:
        return [f"Formation tops file could not be parsed: {os.path.basename(path)}"]
    tops.convert_to_feet()
    notes = []
    if tops.well_names():
        matches, _ = assign_to_wells(
            tops.split_by_well(), [(well.key, well.well_info)], tops.well_kind
        )
        if well.key not in matches:
            return [f"{os.path.basename(path)} has no tops for well {well.display_name}"]
        tops = matches[well.key]
    bounds = _log_bounds(well)
    if bounds is not None:
        extend_last_bottom(tops, bounds[1])      # decision D4
    well.formation_tops = tops
    well.tops_path = path
    well.tops_import = None
    well.tops_sha256 = fingerprint_file(path)[0]
    return notes


def attach_core(well, path: str, depth_unit: str = "Auto") -> List[str]:
    """Read a core file for ``well`` and attach it; returns notes (empty when fine).

    A file with a well column contributes only the rows that match ``well``.
    Sets ``well.core_data``, ``well.core_path`` and ``well.core_depth_unit``.
    """
    from modules.core_handler import CoreDataHandler
    from modules.well_matching import assign_to_wells

    handler = CoreDataHandler()
    try:
        with open(path, "rb") as handle:
            ok = handler.read_core_from_buffer(handle, depth_unit=depth_unit)
    except OSError as exc:
        return [f"Core file could not be read ({os.path.basename(path)}): {exc.strerror or exc}"]
    if not ok:
        return [f"Core file could not be parsed: {os.path.basename(path)}"]
    if handler.well_names():
        matches, _ = assign_to_wells(
            handler.split_by_well(), [(well.key, well.well_info)], handler.well_kind
        )
        if well.key not in matches:
            return [f"{os.path.basename(path)} has no core data for well {well.display_name}"]
        handler = matches[well.key]
    well.core_data = handler
    well.core_path = path
    well.core_depth_unit = depth_unit
    well.core_import = None
    well.core_sha256 = fingerprint_file(path)[0]
    return []


def attach_pc(well, path: str, record: Optional[dict] = None) -> List[str]:
    """Read a Pc file without a stored multi-well import for ``well``; returns notes.

    ``record`` is the single-well record kept by the loader (``pc_unit``, ``system``,
    ``depth_unit``, ``columns``, ``sheet``, ``porosity_scale``). A file with a well column
    contributes only the rows that match ``well``. Porosity and permeability the file
    lacks are taken from the well's core data (restored before Pc).
    """
    from modules.pc_handler import PcDataHandler
    from modules.well_matching import assign_to_wells

    record = record or {}
    handler = PcDataHandler()
    scale = record.get("porosity_scale")
    ok = handler.read_pc_file(
        path, depth_unit=record.get("depth_unit") or "Auto", sheet=record.get("sheet") or 0,
        columns=dict(record.get("columns") or {}) or None, pc_unit=record.get("pc_unit"),
        system=record.get("system"), porosity_scale=scale if scale in ("percent", "fraction") else None)
    if not ok:
        return [f"Pc file could not be parsed: {os.path.basename(path)}"]
    if handler.pc_unit is None or handler.system_needed:
        return [f"Pc unit or fluid system of {os.path.basename(path)} is not known; "
                "load the file again."]
    if handler.well_names():
        matches, _ = assign_to_wells(
            handler.split_by_well(), [(well.key, well.well_info)], handler.well_kind)
        if well.key not in matches:
            return [f"{os.path.basename(path)} has no Pc data for well {well.display_name}"]
        handler = matches[well.key]
    handler.complete_from_core(original_core(well))
    well.pc_data = handler
    well.pc_path = path
    well.pc_import = record or None
    well.pc_sha256 = fingerprint_file(path)[0]
    return []


def _log_bounds(well):
    """``(top, bottom)`` of the well's DEPTH column in feet, or None."""
    try:
        depth = well.las_data["DEPTH"].dropna()
        return (float(depth.min()), float(depth.max())) if len(depth) else None
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


def replay_import(well, kind: str, path: str, record: dict, cache: Optional[dict] = None,
                  notes: Optional[list] = None) -> bool:
    """Re-run a stored multi-well import for ``well`` exactly as it was made (session 2.1).

    Uses the record's columns, depth unit, sheet, fill-down and porosity scale, and forces
    the file well whose spelling is in ``record["spellings"]`` onto ``well`` (a manual
    mapping such as "BKS-1" to "BKS-01" survives). ``cache`` holds parsed files for one
    restore. Returns False, changing nothing, when the file no longer holds any stored
    spelling or the replay fails; the caller then falls back to identity matching.

    The stored ``tvd_confirmed`` decision is replayed, not assumed: when the file's depth
    column is TVD and the record does not hold a confirmation (False, or absent in older
    sessions) the import is refused: False is returned and a reason is appended to
    ``notes``, which tells the caller not to fall back to a plain re-import.
    """
    import types

    from modules.well_import import (
        ImportOptions, build_import_plan, build_parts, import_record, parse_import_file,
        well_refs,
    )
    from modules.well_matching import group_key

    try:
        scales = {}
        if kind in ("core", "pc") and record.get("porosity_scale") and record.get("file_well"):
            scales = {record["file_well"]: record["porosity_scale"]}
        options = ImportOptions(
            kind=kind, depth_unit=record.get("depth_unit"), fill_down=bool(record.get("fill_down")),
            last_bottom=record.get("last_bottom") or "log_bottom",
            sheet=record.get("sheet") or 0, columns=dict(record.get("columns") or {}) or None,
            porosity_scales=scales,
            tvd_confirmed=bool(record.get("tvd_confirmed")),
            pc_unit=record.get("pc_unit") if kind == "pc" else None,
            system=record.get("system") if kind == "pc" else None)
        cache_key = (os.path.normcase(os.path.abspath(path)), kind, str(options.sheet),
                     options.fill_down, json.dumps(options.columns, sort_keys=True),
                     json.dumps(scales, sort_keys=True), options.pc_unit, options.system)
        parsed = cache.get(cache_key) if cache is not None else None
        if parsed is None:
            parsed = parse_import_file(path, options)
            if cache is not None:
                cache[cache_key] = parsed
        if getattr(parsed, "depth_is_tvd", False) and not options.tvd_confirmed:
            if notes is not None:
                notes.append(f"the {kind} file now has a TVD depth column; "
                             f"import it again to confirm.")
            return False
        wells = well_refs(types.SimpleNamespace(wells=[well], zone_params={}), kind)
        plan = build_import_plan(parsed, path, wells, options)
        wanted = {group_key(s, parsed.well_kind) for s in record.get("spellings") or []}
        target = next((i for i, r in enumerate(plan.rows) if r.group_key in wanted), None)
        if target is None:
            return False
        for index, row in enumerate(plan.rows):
            if index != target:
                plan.set_action(index, "skip")
        plan.set_target(target, well.key)
        part = build_parts(plan, plan.wells)[well.key]
        row = plan.rows[target]
        stored = import_record(plan, row)
    except Exception:
        logger.exception("Could not replay the %s import record of %s", kind, well.key)
        return False
    if kind == "tops":
        well.formation_tops, well.tops_path, well.tops_import = part, path, stored
        well.tops_sha256 = fingerprint_file(path)[0]
    elif kind == "pc":
        well.pc_data, well.pc_path, well.pc_import = part, path, stored
        well.pc_sha256 = fingerprint_file(path)[0]
    else:
        well.core_data, well.core_path, well.core_import = part, path, stored
        well.core_depth_unit = plan.effective_unit
        well.core_sha256 = fingerprint_file(path)[0]
    return True


def changed_note(path: str) -> str:
    """The load note for a source whose hash differs from the one saved (H3)."""
    return (f"{os.path.basename(str(path))} changed since the session was saved (hash differs); "
            f"results will differ from the saved project.")


def _changed_since_save(path: str, stored_sha) -> List[str]:
    """A one-item note list when ``path`` no longer has the hash the session stored."""
    if not isinstance(stored_sha, str) or not stored_sha:
        return []           # v1.7.0 / v1.7.1 session: nothing to compare
    current = fingerprint_file(path)[0]
    return [changed_note(path)] if current and current != stored_sha else []


def _restore_tops(ds, path: str, record: Optional[dict], cache: dict,
                  stored_sha=None) -> List[str]:
    changed = _changed_since_save(path, stored_sha)
    refused: List[str] = []
    if record and replay_import(ds, "tops", path, record, cache, refused):
        return changed
    if refused:
        return changed + refused          # a refused TVD import is not retried by well name
    notes = []
    if record:
        notes.append("the stored import no longer matches the tops file; matched by well name instead.")
    return changed + notes + attach_tops(ds, path)


def _restore_core(ds, path: str, record: Optional[dict], depth_unit: str, cache: dict,
                  stored_sha=None) -> List[str]:
    changed = _changed_since_save(path, stored_sha)
    refused: List[str] = []
    if record and replay_import(ds, "core", path, record, cache, refused):
        return changed
    if refused:
        return changed + refused
    notes = []
    if record:
        notes.append("the stored import no longer matches the core file; matched by well name instead.")
    return changed + notes + attach_core(ds, path, depth_unit)


def _restore_pc(ds, path: str, record: Optional[dict], cache: dict,
                stored_sha=None) -> List[str]:
    """Restore a well's Pc data: replay the stored import, else read the file by well name.

    A missing file is handled by the caller (its note says the fits are kept).
    """
    changed = _changed_since_save(path, stored_sha)
    refused: List[str] = []
    if record and record.get("spellings") and replay_import(ds, "pc", path, record, cache, refused):
        return changed
    if refused:
        return changed + refused
    notes = []
    if record and record.get("spellings"):
        notes.append("the stored import no longer matches the Pc file; matched by well name instead.")
    return changed + notes + attach_pc(ds, path, record)


def _entry_fingerprints(entry) -> List[Optional[str]]:
    """Stored source hashes of one well entry, aligned with ``entry["sources"]``.

    ``source_fingerprints`` is matched to each source by path, or by position when
    the paths differ (the session was relocated before this call). A session
    without fingerprints (v1.7.0 / v1.7.1), or a malformed list, gives all None.
    """
    paths = [str(p) for p in entry.get("sources") or []]
    stored = entry.get("source_fingerprints")
    if not isinstance(stored, list):
        return [None] * len(paths)
    items = [f for f in stored if isinstance(f, dict)]
    by_path = {str(f.get("path")): f.get("sha256") for f in items}
    result: List[Optional[str]] = []
    for index, path in enumerate(paths):
        sha = by_path.get(path)
        if sha is None and len(items) == len(paths):
            sha = items[index].get("sha256")
        result.append(sha if isinstance(sha, str) and sha else None)
    return result


def relocate_missing_sources(session_data: Dict, prompt: Callable[[str], Optional[str]]) -> int:
    """Ask for the files a session lists that are no longer where they were (H3).

    Runs on the GUI thread before the restore worker starts, because the prompt is a
    dialog. ``prompt(path)`` returns the located file or None (Skip). Changes
    ``session_data`` in place: a located file replaces the stored path (the saved
    hash is still compared by the builder, so a different file gets the "changed"
    note). Only files the session fingerprinted are asked for; an older session
    restores as before. The folder of a located file is tried first, silently, for
    the other missing files of the session, and a path asked for once is not asked
    again. Returns how many paths were replaced.
    """
    if not isinstance(session_data, dict):
        return 0
    folders: List[str] = []
    resolved: Dict[str, Optional[str]] = {}

    def locate(path: str) -> Optional[str]:
        if path in resolved:
            return resolved[path]
        found = None
        for folder in folders:
            candidate = os.path.join(folder, os.path.basename(path))
            if os.path.isfile(candidate):
                found = candidate
                break
        if found is None:
            chosen = prompt(path)
            if chosen and os.path.isfile(chosen):
                found = chosen
                folder = os.path.dirname(os.path.abspath(chosen))
                if folder not in folders:
                    folders.append(folder)
        resolved[path] = found
        return found

    replaced = 0
    for entry in session_data.get("wells") or []:
        if not isinstance(entry, dict):
            continue
        fingerprints = _entry_fingerprints(entry)
        sources = entry.get("sources")
        if isinstance(sources, list):
            for index, path in enumerate(sources):
                if fingerprints[index] and not os.path.isfile(str(path)):
                    new = locate(str(path))
                    if new:
                        sources[index] = new
                        replaced += 1
        for path_key, sha_key in (("tops_path", "tops_sha256"), ("core_path", "core_sha256"),
                                  ("pc_path", "pc_sha256")):
            path = entry.get(path_key)
            if path and entry.get(sha_key) and not os.path.isfile(str(path)):
                new = locate(str(path))
                if new:
                    entry[path_key] = new
                    replaced += 1
    return replaced


class SessionService(QObject):
    """
    Service for saving and loading analysis sessions.
    
    Saves all parameter values to JSON file so users don't need
    to re-enter parameters when reopening the application.
    """
    
    session_saved = pyqtSignal(str)  # file path
    session_loaded = pyqtSignal(dict)  # parameters
    error = pyqtSignal(str)
    
    # Session file version for compatibility
    SESSION_VERSION = "2.13"
    SESSION_FIELDS = tuple(_SESSION_DEFAULTS)
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.last_error = ""    # why the last load_session returned None
        self.last_notice = ""   # a successful load that dropped settings of a newer minor
    
    def save_session(self, model, file_path: str, workspace_layout=None,
                     log_template=None) -> bool:
        """
        Save current session parameters to JSON file.
        
        Args:
            model: AppModel instance with all parameters
            file_path: Path to save the session file
            
        Returns:
            True if successful, False otherwise
        """
        temporary_path = None
        try:
            session_data = self._model_to_session_v2(model)
            # How the tool windows were laid out. An added key: it does not raise the session
            # version, and a release that does not know it (v2.0.0) ignores it.
            if isinstance(workspace_layout, dict):
                session_data["workspace_layout"] = workspace_layout
            # The template of the log, with a copy of one the user made. Added the same way.
            if isinstance(log_template, dict):
                session_data["log_template"] = log_template

            directory = os.path.dirname(os.path.abspath(file_path)) or "."
            fd, temporary_path = tempfile.mkstemp(
                prefix=f".{os.path.basename(file_path)}.",
                suffix=".tmp",
                dir=directory,
            )
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(session_data, handle, indent=2, ensure_ascii=False)
            os.replace(temporary_path, file_path)
            temporary_path = None

            self.session_saved.emit(file_path)
            return True

        except Exception as e:
            logger.exception("Failed to save session")
            self.error.emit(f"Failed to save session: {str(e)}")
            return False
        finally:
            if temporary_path:
                try:
                    os.unlink(temporary_path)
                except OSError:
                    pass
    
    def load_session(self, file_path: str) -> Optional[Dict]:
        """
        Load session parameters from JSON file.
        
        Args:
            file_path: Path to the session file
            
        Returns:
            Dictionary with session parameters, or None if failed (the reason
            is then in ``last_error``)
        """
        self.last_error = ""
        self.last_notice = ""
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                session_data = json.load(f)
            
            # A newer major format may mean something we cannot read: refuse, model untouched.
            version = session_data.get("_session_version", "1.0")
            major, own = _major(version), _major(self.SESSION_VERSION)
            if major is not None and major > own:
                message = (f"This session was saved by a newer Petrophyter (format {version}). "
                           "Update Petrophyter to open it.")
                logger.warning("Refused session of format %s", version)
                self.last_error = message
                self.error.emit(message)
                return None

            # A newer minor of the same major loads, but settings it knows are dropped.
            minor, own_minor = _minor(version), _minor(self.SESSION_VERSION)
            if (major is not None and major == own and minor is not None
                    and own_minor is not None and minor > own_minor):
                self.last_notice = (
                    f"This session was saved by a newer Petrophyter (format {version}); "
                    "settings this version does not know were not loaded.")

            # Check version compatibility while keeping older parameter-only
            # sessions loadable; unknown fields are simply ignored below.
            if not (_is_v2(session_data) or str(version).startswith("1.")):
                logger.warning(
                    "Session version %s differs from current version %s; "
                    "loading compatible fields",
                    version,
                    self.SESSION_VERSION,
                )
            
            if not _is_v2(session_data):
                self._upgrade_legacy(session_data)
            self.session_loaded.emit(session_data)
            return session_data
            
        except Exception as e:
            logger.exception("Failed to load session")
            self.last_error = f"Failed to load session: {str(e)}"
            self.error.emit(self.last_error)
            return None
    
    def apply_session_to_model(self, model, session_data: Dict) -> bool:
        """
        Apply loaded session data to AppModel.
        
        Args:
            model: AppModel instance
            session_data: Dictionary from load_session
            
        Returns:
            True if successful
        """
        try:
            if _is_v2(session_data):
                flat = {
                    k: v for k, v in (session_data.get("global_params") or {}).items()
                    if k not in _PER_WELL_FIELDS
                }
                self._upgrade_legacy(flat)
                self._apply_flat(model, flat)
                if hasattr(model, "project"):
                    model.project.zone_params = copy.deepcopy(
                        session_data.get("zone_params") or {}
                    )
                    model.project.rock_types = copy.deepcopy(
                        session_data.get("rock_types") or None
                    )
                    try:
                        model.project.uncertainty = config_from_dict(
                            session_data.get("uncertainty"))
                    except Exception:
                        model.project.uncertainty = UncertaintyConfig()
                    model.project.uncertainty_result = None
                    model.project.shf = merge_shf(session_data.get("shf"))
                    model.project.lrlc = merge_lrlc(session_data.get("lrlc"))
                    # Always on since v2.1: a session saved with the screening off opens with
                    # it on, and its wells show as out of date until they are run.
                    model.project.lrlc["enabled"] = True
                    model.project.ml = merge_ml(session_data.get("ml"))
                    model.project.ml_models = {}
                return True

            self._upgrade_legacy(session_data)
            self._apply_flat(model, session_data)
            if "_las_filename" in session_data and hasattr(model, "las_filename"):
                model.las_filename = session_data["_las_filename"]

            # A v1.x session describes one well: values that were manual
            # there become that well's entries, so they win over the well's
            # AUTO defaults and the results match what the user saw (§4.9).
            active = getattr(model, "active_well", None)
            if active is not None and hasattr(model, "project_params"):
                from modules.param_scopes import legacy_well_overrides

                active.overrides.update(legacy_well_overrides(model.project_params()))

            return True

        except Exception as e:
            logger.exception("Failed to apply session")
            self.error.emit(f"Failed to apply session: {str(e)}")
            return False

    def _apply_flat(self, model, session_data: Dict) -> None:
        """Set the flat project parameters present in ``session_data`` on ``model``."""
        # Analysis mode
        if 'analysis_mode' in session_data:
            model.analysis_mode = session_data['analysis_mode']
        if 'selected_formations' in session_data:
            model.selected_formations = session_data['selected_formations']
        
        # VShale parameters
        if 'vsh_baseline_method' in session_data:
            model.vsh_baseline_method = session_data['vsh_baseline_method']
        if 'gr_min_manual' in session_data:
            model.gr_min_manual = session_data['gr_min_manual']
        if 'gr_max_manual' in session_data:
            model.gr_max_manual = session_data['gr_max_manual']
        if 'vsh_methods' in session_data:
            model.vsh_methods = session_data['vsh_methods']
        if 'vsh_primary_method' in session_data:
            model.vsh_primary_method = session_data['vsh_primary_method']
        
        # Matrix parameters
        if 'rho_matrix' in session_data:
            model.rho_matrix = session_data['rho_matrix']
        if 'dt_matrix' in session_data:
            model.dt_matrix = session_data['dt_matrix']
        if 'nphi_matrix' in session_data:
            model.nphi_matrix = session_data['nphi_matrix']
        
        # Fluid parameters
        if 'rho_fluid' in session_data:
            model.rho_fluid = session_data['rho_fluid']
        if 'dt_fluid' in session_data:
            model.dt_fluid = session_data['dt_fluid']
        
        # Shale parameters
        if 'shale_approach' in session_data:
            model.shale_approach = session_data['shale_approach']
        if 'rho_shale' in session_data:
            model.rho_shale = session_data['rho_shale']
        if 'dt_shale' in session_data:
            model.dt_shale = session_data['dt_shale']
        if 'nphi_shale' in session_data:
            model.nphi_shale = session_data['nphi_shale']
        
        # Archie parameters
        if 'lithology_preset' in session_data:
            model.lithology_preset = session_data['lithology_preset']
        if 'a' in session_data:
            model.a = session_data['a']
        if 'm' in session_data:
            model.m = session_data['m']
        if 'n' in session_data:
            model.n = session_data['n']
        
        # Resistivity parameters
        if 'rw' in session_data:
            model.rw = session_data['rw']
        if 'rsh' in session_data:
            model.rsh = session_data['rsh']
        if 'rw_mode' in session_data:
            model.rw_mode = session_data['rw_mode']
        if 'rsh_mode' in session_data:
            model.rsh_mode = session_data['rsh_mode']
        
        # Permeability parameters
        if 'perm_C' in session_data:
            model.perm_C = session_data['perm_C']
        if 'perm_P' in session_data:
            model.perm_P = session_data['perm_P']
        if 'perm_Q' in session_data:
            model.perm_Q = session_data['perm_Q']
        
        # Swirr parameters
        if 'swirr_method' in session_data:
            model.swirr_method = session_data['swirr_method']
        if 'buckles_preset' in session_data:
            model.buckles_preset = session_data['buckles_preset']
        if 'k_buckles' in session_data:
            model.k_buckles = session_data['k_buckles']
        
        # Cutoff parameters
        if 'vsh_cutoff' in session_data:
            model.vsh_cutoff = session_data['vsh_cutoff']
        if 'phi_cutoff' in session_data:
            model.phi_cutoff = session_data['phi_cutoff']
        if 'sw_cutoff' in session_data:
            model.sw_cutoff = session_data['sw_cutoff']
        
        # Sw Parameters
        if 'sw_methods' in session_data: model.sw_methods = session_data['sw_methods']
        if 'sw_primary_method' in session_data: model.sw_primary_method = session_data['sw_primary_method']
        if 'ws_qv' in session_data: model.ws_qv = session_data['ws_qv']
        if 'ws_b' in session_data: model.ws_b = session_data['ws_b']
        if 'dw_swb' in session_data: model.dw_swb = session_data['dw_swb']
        if 'dw_rwb' in session_data: model.dw_rwb = session_data['dw_rwb']
        
        # Merge settings
        if 'merge_step' in session_data:
            model.merge_step = session_data['merge_step']
        if 'merge_gap_limit' in session_data:
            model.merge_gap_limit = session_data['merge_gap_limit']
        
        # Core settings
        if 'core_depth_unit' in session_data:
            model.core_depth_unit = session_data['core_depth_unit']
        if 'core_max_dist' in session_data:
            model.core_max_dist = session_data['core_max_dist']
        
        # Gas correction (v1.2)
        if 'gas_correction_enabled' in session_data:
            model.gas_correction_enabled = session_data['gas_correction_enabled']
        if 'gas_nphi_factor' in session_data:
            model.gas_nphi_factor = session_data['gas_nphi_factor']
        if 'gas_rhob_factor' in session_data:
            model.gas_rhob_factor = session_data['gas_rhob_factor']
        if 'gas_crossover_min' in session_data:
            model.gas_crossover_min = session_data['gas_crossover_min']
        if 'gas_vsh_max' in session_data:
            model.gas_vsh_max = session_data['gas_vsh_max']
        if session_data.get('dn_combination') in ('Average', 'RMS'):
            model.dn_combination = session_data['dn_combination']

        # Fields introduced after the original 1.2 schema.
        for field in (
            "curve_mapping",
            "primary_phie_method",
            "shale_vsh_threshold",
            "shale_gate_logs",
            "shale_iqr_filter",
            "shale_selection_mode",
            "shale_vsh_quantile",
            "shale_min_points",
            "shale_sweep_tmin",
            "shale_sweep_tmax",
            "shale_sweep_step",
            "temp_correction",
            "surface_temp",
            "temp_gradient",
            "rw_ref_temp",
            "temp_datum_depth",
            "rsh_ref_temp",
            "ws_b_auto",
            "rock_typing_enabled",
            "perm_primary",
            "rt_log_perm",
        ):
            if field in session_data:
                setattr(model, field, session_data[field])

    def restore_wells(self, model, session_data: Dict,
                      progress: Optional[Callable[[str, int], None]] = None) -> List[str]:
        """Re-open the wells of a v2.0 session synchronously; returns notes.

        A thin wrapper: :meth:`build_wells_from_session` then :meth:`install_wells`.
        The main window runs the builder on a worker thread instead
        (``services.restore_service.RestoreWorker``). Call
        ``apply_session_to_model`` first (it sets the project parameters and
        project zone parameters); existing wells with the same key are replaced,
        call ``model.reset()`` first to start from an empty project.

        A v1.x session has no LAS paths: nothing is restored and, when no well
        is loaded, the note says the LAS file must be opened manually.
        """
        if not _is_v2(session_data):
            notes: List[str] = []
            if getattr(model, "active_well", None) is None:
                name = session_data.get("_las_filename") or ""
                name = os.path.basename(str(name)) if name else ""
                notes.append(
                    "This session was saved by an older version and does not store its "
                    "LAS files. Open the LAS file manually"
                    + (f" ({name})" if name else "") + " to apply the saved parameters."
                )
            return notes
        step = getattr(model, "merge_step", 0.5)
        gap = getattr(model, "merge_gap_limit", 5.0)
        datasets, notes = self.build_wells_from_session(
            session_data, progress=progress, default_merge=(step, gap))
        notes = self.install_wells(model, datasets, session_data.get("active_key"), notes)
        if progress:
            progress("Session restored", 100)
        return notes

    def build_wells_from_session(self, session_data: Dict,
                                 progress: Optional[Callable[[str, int], None]] = None,
                                 cancelled: Optional[Callable[[], bool]] = None,
                                 default_merge=(0.5, 5.0)):
        """Build the wells of a v2.0 session; returns ``(datasets, notes)``.

        Pure: no Qt objects and no model access, so it can run on any thread.
        For each well entry the source LAS files are parsed again (merged with
        the saved step/gap when there are several), then key, name, curve
        mapping, mode, zones, overrides, tops and core are restored. Results are
        not stored, so every restored well needs a run. Wells whose files are
        missing or unreadable are skipped with a note. ``progress(message,
        percent)`` is optional. ``cancelled()`` is polled before each well; when
        it returns True the build stops and :class:`RestoreCancelled` is raised
        (the partial result is discarded). Preset collapse and activation are
        done by :meth:`install_wells`.
        """
        from modules.las_handler import LASHandler
        from services.load_service import build_well, parse_file

        notes: List[str] = []
        datasets: List[Any] = []
        if not _is_v2(session_data):
            return datasets, notes
        entries = session_data.get("wells") or []
        # Defaults for entries that carry no recipe of their own; the note for a clamped
        # project value comes from session_level_notes.
        step, gap, _ = clamp_merge(session_data.get("merge_step", default_merge[0]),
                                   session_data.get("merge_gap_limit", default_merge[1]))
        parse_cache: dict = {}      # parsed tops / core files, shared by the wells of one restore
        total = len(entries)
        for index, entry in enumerate(entries):
            if cancelled is not None and cancelled():
                raise RestoreCancelled()
            label = entry.get("display_name") or entry.get("key") or f"well {index + 1}"
            if progress:
                progress(f"Restoring {index + 1} of {total}: {label}",
                         int(100 * index / max(total, 1)))
            try:
                well = self._restore_one_well(entry, step, gap, notes, parse_file,
                                              build_well, LASHandler, parse_cache)
            except Exception as exc:
                logger.exception("Could not restore well %s", label)
                notes.append(f"{label}: could not be restored ({exc}); skipped.")
                continue
            if well is not None:
                datasets.append(well)
        if cancelled is not None and cancelled():
            raise RestoreCancelled()
        return datasets, notes

    def install_wells(self, model, datasets, active_key, notes=()) -> List[str]:
        """Put built wells into ``model`` (GUI thread); returns the notes.

        Adds every well without activating it, collapses lithology-preset
        entries (wells and project zone parameters), then activates the saved
        well.
        """
        from modules.param_scopes import collapse_preset_stores

        notes = list(notes)
        collapsed = False
        for well in datasets:
            model.add_well(well, activate=False)
            collapsed |= collapse_preset_stores(well.overrides, well.zone_overrides)
        project = getattr(model, "project", None)
        if project is not None:
            collapsed |= collapse_preset_stores(project.zone_params)
        if collapsed:
            notes.append(
                "Lithology presets now supply a, m and n where the saved values equal the "
                "preset; those explicit entries were removed so later preset changes flow down."
            )
        if active_key and active_key in model.project:
            model.set_active_well(active_key)
        elif datasets and active_key:
            notes.append("The previously active well could not be restored; showing the first well.")
        return notes

    @staticmethod
    def _restore_one_well(entry, step, gap, notes, parse_file, build_well, LASHandler,
                          parse_cache=None):
        from modules.las_handler import MERGE_POLICY
        from services.conditioning_service import refresh_curves, set_core_shift

        if parse_cache is None:
            parse_cache = {}
        label = entry.get("display_name") or entry.get("key") or "well"
        paths = [str(p) for p in entry.get("sources") or []]
        if not paths:
            notes.append(f"{label}: the session lists no source files; skipped.")
            return None
        missing = [p for p in paths if not os.path.isfile(p)]
        if missing:
            notes.append(
                f"{label}: source file not found ({', '.join(os.path.basename(p) for p in missing)}); skipped."
            )
            return None
        files = [parse_file(p) for p in paths]
        bad = [f for f in files if not f.ok]
        if bad:
            notes.append(f"{label}: could not read {bad[0].name} ({bad[0].error}); skipped.")
            return None
        # Compare with the hashes saved with the session before merging (H3). A changed
        # source still loads; the well is stale like every restored well.
        for parsed, stored_sha in zip(files, _entry_fingerprints(entry)):
            if stored_sha and parsed.sha256 and parsed.sha256 != stored_sha:
                notes.append(f"{label}: {changed_note(parsed.path)}")
        merge_result = None
        recipe = None
        if len(files) > 1:
            # The well's own recipe (H1); the project-wide values only stand in for a well
            # whose entry has none. Both are limited to the merge dialog's ranges (H5).
            own_step = entry.get("merge_step")
            own_gap = entry.get("merge_gap_limit")
            use_step, use_gap, clamp_notes = clamp_merge(
                step if own_step is None else own_step,
                gap if own_gap is None else own_gap, label)
            notes.extend(clamp_notes)
            merge_result = LASHandler().merge_las_files(
                [f.parser for f in files], file_identifiers=[f.name for f in files],
                step_ft=use_step, gap_limit_ft=use_gap,
            )
            recipe = {"step": use_step, "gap_limit": use_gap, "policy": MERGE_POLICY}
        ds = build_well(files, merge_result)
        if recipe is not None and ds.merge_recipe is None:
            ds.merge_recipe = recipe    # build_well sets it from the merge report when it can
        stored_policy = entry.get("merge_policy")
        if not isinstance(stored_policy, int) or isinstance(stored_policy, bool):
            stored_policy = 0       # absent (v1.7.0 and older) or unreadable
        if recipe is not None and stored_policy < MERGE_POLICY:
            notes.append(
                f"{label}: Merged again with the 1.7.1 merge rules (no edge extrapolation, "
                f"resistivity interpolated in log10). The step recorded by the older version "
                f"({use_step:g} ft) may be the step of a later merge rather than this well's; "
                f"check the row count ({len(ds.las_data)} rows) against your merge.")
        if entry.get("key"):
            ds.key = entry["key"]
        if entry.get("display_name"):
            ds.display_name = entry["display_name"]

        # The despiked curves come first: the saved mapping may point at one.
        recipe = clean_conditioning(entry.get("conditioning"))
        if entry.get("conditioning") and not recipe:
            notes.append(f"{label}: the conditioning settings in the session could not be read and "
                         "were left out.")
        ds.conditioning = {k: v for k, v in recipe.items() if k != "core_shift"}
        notes.extend(f"{label}: {n}" for n in refresh_curves(ds))

        columns = set(ds.las_data.columns)
        for ctype, curve in (entry.get("curve_mapping") or {}).items():
            if curve == "None" or curve in columns:
                ds.curve_mapping[ctype] = curve
            else:
                notes.append(f"{label}: curve {curve} ({ctype}) is no longer in the data; kept {ds.curve_mapping.get(ctype, 'None')}.")
        if entry.get("analysis_mode"):
            ds.analysis_mode = entry["analysis_mode"]
        ds.selected_formations = list(entry.get("selected_formations") or [])
        if "overrides" in entry:
            ds.overrides = copy.deepcopy(entry["overrides"] or {})
        ds.zone_overrides = copy.deepcopy(entry.get("zone_overrides") or {})
        ds.shf_contacts = _clean_contacts(entry.get("shf_contacts"))
        ds.lrlc = clean_well_lrlc(entry.get("lrlc"))
        ds.lrlc_curves = clean_curves(entry.get("lrlc_curves"))
        ds.ml_inputs = merge_ml_inputs(entry.get("ml_inputs"))
        ds.survey = clean_record(entry.get("deviation_survey"))
        ds.bit_size = clean_bit_size(entry.get("bit_size"))
        if entry.get("deviation_survey") and not ds.survey:
            notes.append(f"{label}: the deviation survey in the session could not be read and was "
                         "left out.")

        if entry.get("tops_path"):
            path = entry["tops_path"]
            if os.path.isfile(path):
                notes.extend(f"{label}: {n}" for n in _restore_tops(
                    ds, path, entry.get("tops_import"), parse_cache, entry.get("tops_sha256")))
            else:
                notes.append(f"{label}: formation tops file not found ({os.path.basename(path)}).")
        if entry.get("core_path"):
            path = entry["core_path"]
            if os.path.isfile(path):
                notes.extend(f"{label}: {n}" for n in _restore_core(
                    ds, path, entry.get("core_import"), entry.get("core_depth_unit") or "Auto",
                    parse_cache, entry.get("core_sha256")))
            else:
                notes.append(f"{label}: core file not found ({os.path.basename(path)}).")
        if recipe.get("core_shift"):
            problems = (set_core_shift(ds, **recipe["core_shift"]) if ds.core_original is not None
                        else ["the core was not loaded."])
            if problems:
                notes.append(f"{label}: the core depth shift was left out: {' '.join(problems)}")
        if entry.get("pc_path"):
            path = entry["pc_path"]
            if os.path.isfile(path):
                notes.extend(f"{label}: {n}" for n in _restore_pc(
                    ds, path, entry.get("pc_import"), parse_cache, entry.get("pc_sha256")))
            else:
                ds.pc_path, ds.pc_import = path, entry.get("pc_import")
                ds.pc_sha256 = entry.get("pc_sha256")
                notes.append(f"{label}: Pc file not found; fits kept, plots without points "
                             f"({os.path.basename(path)}).")
        ds.calculated = False
        return ds

    
    @staticmethod
    def _upgrade_legacy(session_data: Dict) -> None:
        """Fill rw_mode/rsh_mode for sessions saved before version 1.4.

        Older pipelines treated ``rw <= 0.01`` as "estimate automatically" and
        always estimated Rsh when the value was not usable.
        """
        if "rw_mode" not in session_data:
            try:
                rw = float(session_data.get("rw", _SESSION_DEFAULTS["rw"]))
            except (TypeError, ValueError):
                rw = _SESSION_DEFAULTS["rw"]
            session_data["rw_mode"] = "auto" if rw <= 0.01 else "manual"
        if "rsh_mode" not in session_data:
            session_data["rsh_mode"] = "auto"

    def _model_to_dict(self, model) -> Dict[str, Any]:
        """Convert known model parameters, tolerating older/minimal models."""
        return {
            field: copy.deepcopy(getattr(model, field, default))
            for field, default in _SESSION_DEFAULTS.items()
        }

    def _model_to_session_v2(self, model) -> Dict[str, Any]:
        """Build the v2.0 session document (parameters + wells; no results)."""
        global_params = {
            k: v for k, v in self._model_to_dict(model).items()
            if k not in _PER_WELL_FIELDS
        }
        project = getattr(model, "project", None)
        wells = []
        for ds in (list(project) if project is not None else []):
            paths = [s_.get("path") for s_ in ds.sources if s_.get("path")]
            if not paths and ds.las_filename and os.path.isfile(str(ds.las_filename)):
                paths = [ds.las_filename]
            # Per-well settings come from the dataset, never from global state (H1).
            recipe = getattr(ds, "merge_recipe", None)
            merge_keys = {}
            if recipe:
                merge_keys = {"merge_step": recipe.get("step"),
                              "merge_gap_limit": recipe.get("gap_limit"),
                              "merge_policy": recipe.get("policy")}
            elif ds.merged:
                # Only for a merged well built before the recipe existed: the model's last
                # merge values are the best available guess for it.
                from modules.las_handler import MERGE_POLICY
                merge_keys = {"merge_step": getattr(model, "merge_step", 0.5),
                              "merge_gap_limit": getattr(model, "merge_gap_limit", 5.0),
                              "merge_policy": MERGE_POLICY}
            fingerprints = [{"path": s_["path"], "sha256": s_["sha256"], "size": s_.get("size")}
                            for s_ in ds.sources if s_.get("path") and s_.get("sha256")]
            hashes = {}
            if fingerprints:
                hashes["source_fingerprints"] = fingerprints
            if getattr(ds, "tops_sha256", None):
                hashes["tops_sha256"] = ds.tops_sha256
            if getattr(ds, "core_sha256", None):
                hashes["core_sha256"] = ds.core_sha256
            if getattr(ds, "pc_sha256", None):
                hashes["pc_sha256"] = ds.pc_sha256
            wells.append({
                "key": ds.key,
                "display_name": ds.display_name,
                "sources": paths,
                "merged": bool(ds.merged),
                **merge_keys,
                "curve_mapping": dict(ds.curve_mapping),
                "analysis_mode": ds.analysis_mode,
                "selected_formations": list(ds.selected_formations),
                "overrides": ds.overrides,
                "zone_overrides": ds.zone_overrides,
                "tops_path": getattr(ds, "tops_path", None),
                "core_path": getattr(ds, "core_path", None),
                "tops_import": getattr(ds, "tops_import", None),
                "core_import": getattr(ds, "core_import", None),
                "core_depth_unit": getattr(ds, "core_depth_unit", None),
                **({"shf_contacts": copy.deepcopy(ds.shf_contacts)}
                   if getattr(ds, "shf_contacts", None) else {}),
                **({"lrlc": copy.deepcopy(ds.lrlc)} if getattr(ds, "lrlc", None) else {}),
                **({"lrlc_curves": dict(ds.lrlc_curves)}
                   if getattr(ds, "lrlc_curves", None) else {}),
                **({"ml_inputs": copy.deepcopy(ds.ml_inputs)}
                   if getattr(ds, "ml_inputs", None) else {}),
                **({"deviation_survey": copy.deepcopy(ds.survey)}
                   if getattr(ds, "survey", None) else {}),
                **({"bit_size": ds.bit_size} if getattr(ds, "bit_size", None) else {}),
                **({"conditioning": copy.deepcopy(ds.conditioning)}
                   if getattr(ds, "conditioning", None) else {}),
                **({"pc_path": ds.pc_path, "pc_import": getattr(ds, "pc_import", None)}
                   if getattr(ds, "pc_path", None) else {}),
                **hashes,
            })
        data = {
            "_session_version": session_version_for(model),
            "_app_version": APP_VERSION,
            "global_params": global_params,
            "zone_params": getattr(project, "zone_params", {}) if project is not None else {},
            "wells": wells,
            "active_key": getattr(project, "active_key", None) if project is not None else None,
            "merge_step": getattr(model, "merge_step", 0.5),
            "merge_gap_limit": getattr(model, "merge_gap_limit", 5.0),
        }
        rock_types = getattr(project, "rock_types", None) if project is not None else None
        if rock_types:
            # Written only when the project holds rock types, so a 2.1 file stays as before.
            data["rock_types"] = rock_types
        if project is not None and _uncertainty_configured(project):
            # Written once the setup is configured (enabled or changed); results are never saved.
            data["uncertainty"] = config_to_dict(project.uncertainty)
        if project is not None and shf_in_use(project):
            data["shf"] = copy.deepcopy(project.shf)
            if not data["shf"].get("fluids_confirmed"):
                # Written only once confirmed, so an unconfirmed session stays as before.
                data["shf"].pop("fluids_confirmed", None)
        # The block is always written (the screening is always on); it raises the session
        # version only when it holds more than the defaults (``session_version_for``).
        if project is not None and isinstance(getattr(project, "lrlc", None), dict):
            data["lrlc"] = copy.deepcopy(project.lrlc)
        if project is not None and ml_in_use(project):
            # Specs only, never weights, outputs or apply records (those are rebuilt).
            ml = copy.deepcopy(project.ml)
            data["ml"] = {"specs": [ml["specs"][k] for k in sorted(ml.get("specs") or {})],
                          "settings": ml.get("settings", {})}
        return _json_safe(data)
