"""LRLC writes (no Qt widgets, no pipeline).

The LRLC Workbench changes the model only through these functions: each one marks the session
dirty, and the caller asks for the stale recompute (``stale_requested``). Nothing here runs the
analysis.

Levels: ``"project"`` writes ``Project.lrlc["params"]``; ``"well"`` writes the well's own
``ds.lrlc`` (the active well unless ``ds`` is given). ``zone=None`` is the level's default.
"""

import copy
import datetime
import logging
from dataclasses import dataclass, field
from typing import Any, List, Optional, Sequence

import math

import numpy as np
from PyQt6.QtCore import QObject, QRunnable, pyqtSignal

from modules.lrlc.config import (
    AUX_ROLES, BLOCK_PAIRS, BLOCK_RANGES, CURVE_MARKERS, GUARD_RESOLVED_DEFAULTS, L2_BLOCKS,
    L3_BLOCKS, L4_BLOCKS, LRLC_PARAM_DEFAULTS, clean_param,
    lrlc_defaults, resolve_lrlc)
from modules.param_scopes import UNZONED, normalize_zone

logger = logging.getLogger(__name__)

LEVELS = ("project", "well")
SETTING_BLOCKS = (("screening", "rt_cutoff", "movable", "pickett", "buckles") + L2_BLOCKS
                  + L3_BLOCKS + L4_BLOCKS)


def _is_num(value) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def _clean_block_value(block: str, key: str, default, value):
    """``(value, True)`` for a valid value of a settings block key of the laminated, mineral,
    Qv, guard and diagnosis blocks, else ``(None, False)``."""
    if isinstance(default, bool):
        return (value, True) if isinstance(value, bool) else (None, False)
    if isinstance(default, str):
        return (value, True) if isinstance(value, str) and value else (None, False)
    if not _is_num(value):
        return None, False
    if isinstance(default, int):
        if float(value) != int(value):
            return None, False
        value = int(value)
    else:
        value = float(value)
    rng = BLOCK_RANGES.get(block, {}).get(key)
    if rng is not None and not rng[0] <= value <= rng[1]:
        return None, False
    return value, True


def _clean_l3_value(block: str, key: str, default, value):
    """``(value, True)`` for a valid key of the variable m/n and invasion blocks (numbers and
    ``[low, high]`` pairs with their ranges, and the ``fit`` options of variable m/n), else
    ``(None, False)``."""
    if isinstance(default, dict):
        if not isinstance(value, dict):
            return None, False
        out = {}
        for sub, sub_default in default.items():
            if sub not in value:
                out[sub] = copy.deepcopy(sub_default)
                continue
            cleaned, ok = _clean_l3_value(f"{block}.{key}", sub, sub_default, value[sub])
            if not ok:
                return None, False
            out[sub] = cleaned
        return out, True
    if isinstance(default, list):
        if not (isinstance(value, (list, tuple)) and len(value) == len(default)
                and all(_is_num(x) for x in value)):
            return None, False
        pair = [float(x) for x in value]
        bounds = BLOCK_PAIRS.get(block, {}).get(key)
        if bounds is not None and not (bounds[0] <= pair[0] < pair[1] <= bounds[1]):
            return None, False
        return pair, True
    return _clean_block_value(block, key, default, value)


class LrlcService:
    """Static writers for the LRLC settings."""

    @staticmethod
    def set_enabled(model, on: bool) -> None:
        model.project.lrlc["enabled"] = bool(on)
        model.mark_dirty()

    @staticmethod
    def _store(model, level: str, ds=None) -> dict:
        """The ``{"default", "zones"}`` store of a level, created when missing."""
        if level == "project":
            params = model.project.lrlc.setdefault("params", {"default": {}, "zones": {}})
        elif level == "well":
            ds = ds if ds is not None else model.active_well
            if ds is None:
                raise ValueError("no active well")
            if not ds.lrlc:
                ds.lrlc = {"default": {}, "zones": {}}
            params = ds.lrlc
        else:
            raise ValueError(f"unknown level {level!r}")
        params.setdefault("default", {})
        params.setdefault("zones", {})
        return params

    @staticmethod
    def _level_dict(params: dict, zone: Optional[str], create: bool) -> Optional[dict]:
        if zone is None:
            return params["default"]
        z = normalize_zone(zone)
        if not z:
            return params["default"]
        if create:
            return params["zones"].setdefault(z, {})
        return params["zones"].get(z)

    @staticmethod
    def set_param(model, level: str, zone: Optional[str], key: str, value: Any,
                  ds=None) -> bool:
        """Set one ladder value. False (nothing written) when the value is invalid."""
        cleaned, ok = clean_param(key, value)
        if not ok:
            return False
        params = LrlcService._store(model, level, ds)
        LrlcService._level_dict(params, zone, True)[key] = cleaned
        model.mark_dirty()
        return True

    @staticmethod
    def clear_param(model, level: str, zone: Optional[str], key: str, ds=None) -> bool:
        """Remove one ladder value from a level (the next level down shows through)."""
        if key not in LRLC_PARAM_DEFAULTS:
            return False
        if level == "well":
            target = ds if ds is not None else model.active_well
            if target is None or not target.lrlc:
                return False
        params = LrlcService._store(model, level, ds)
        d = LrlcService._level_dict(params, zone, False)
        if d is None or key not in d:
            return False
        del d[key]
        if zone is not None:
            z = normalize_zone(zone)
            if z and not params["zones"].get(z):
                params["zones"].pop(z, None)
        if level == "well" and not params["default"] and not params["zones"]:
            (ds if ds is not None else model.active_well).lrlc = {}
        model.mark_dirty()
        return True

    @staticmethod
    def set_curve(model, ds, role: str, mnemonic: Optional[str]) -> bool:
        """Assign an auxiliary curve role (``None`` = not used)."""
        if role not in AUX_ROLES or ds is None:
            return False
        ds.lrlc_curves[role] = mnemonic if mnemonic else None
        model.mark_dirty()
        return True

    @staticmethod
    def clear_curve(model, ds, role: str) -> bool:
        """Drop a user assignment, so the role is auto-detected again."""
        if ds is None or role not in (ds.lrlc_curves or {}):
            return False
        del ds.lrlc_curves[role]
        model.mark_dirty()
        return True

    @staticmethod
    def set_setting(model, block: str, key: str, value: Any) -> bool:
        """Set one key of a project settings block. Unknown blocks or keys, and invalid values
        (type or range) of the laminated, mineral, Qv, guard and diagnosis blocks, write
        nothing and return False. A valid value equal to the stored one writes nothing."""
        if block not in SETTING_BLOCKS:
            return False
        current = model.project.lrlc.get(block)
        defaults = lrlc_defaults()[block]
        if block == "guard":
            defaults = {**defaults, **GUARD_RESOLVED_DEFAULTS}
        if not isinstance(current, dict) or key not in defaults:
            return False
        if block in L3_BLOCKS:
            value, ok = _clean_l3_value(block, key, defaults[key], value)
            if not ok:
                return False
            if current.get(key) == value:
                return True
        elif block in L4_BLOCKS:
            if not isinstance(value, bool):
                return False
            if current.get(key) == value:
                return True
        elif block in L2_BLOCKS:
            value, ok = _clean_block_value(block, key, defaults[key], value)
            if not ok:
                return False
            if current.get(key) == value:
                return True
        if block == "guard" and key in GUARD_RESOLVED_DEFAULTS:
            # kept in the block only while it differs from the default
            if value == GUARD_RESOLVED_DEFAULTS[key]:
                if key not in current:
                    return True
                del current[key]
            else:
                current[key] = copy.deepcopy(value)
            model.mark_dirty()
            return True
        current[key] = copy.deepcopy(value)
        model.mark_dirty()
        return True

    @staticmethod
    def set_guard_enabled(model, on: bool) -> bool:
        """Switch the shoulder-bed guard on or off. True when the stored value changed."""
        guard = model.project.lrlc.get("guard")
        if not isinstance(guard, dict):
            guard = model.project.lrlc["guard"] = copy.deepcopy(lrlc_defaults()["guard"])
        on = bool(on)
        if guard.get("enabled", True) == on:
            return False
        guard["enabled"] = on
        model.mark_dirty()
        return True

    @staticmethod
    def set_rt_marker(model, ds, marker: str, marked: bool) -> bool:
        """Declare the well's mapped RT curve shoulder-bed corrected (``RT_SBC``) or invasion
        corrected (``RT_IC``) or vertically enhanced (``RT_VE``), or remove the mark.

        True when the stored marker changed; False when there is no well, no mapped RT curve to
        mark, or nothing to change.
        """
        if ds is None or marker not in CURVE_MARKERS:
            return False
        curves = ds.lrlc_curves
        if marked:
            name = (ds.curve_mapping or {}).get("RT")
            if not name or curves.get(marker) == name:
                return False
            curves[marker] = name
        else:
            if marker not in curves:
                return False
            del curves[marker]
        model.mark_dirty()
        return True

    @staticmethod
    def set_rt_sbc(model, ds, marked: bool) -> bool:
        """Declare the well's mapped RT curve shoulder-bed corrected (or remove the mark)."""
        return LrlcService.set_rt_marker(model, ds, "RT_SBC", marked)

    @staticmethod
    def set_rt_ic(model, ds, marked: bool) -> bool:
        """Declare the well's mapped RT curve invasion corrected (or remove the mark)."""
        return LrlcService.set_rt_marker(model, ds, "RT_IC", marked)

    @staticmethod
    def _log_arrays(ds, vsh_column: Optional[str] = None):
        """``(depth, vsh, phit, zone labels or None)`` from the well's last results, or None."""
        res = getattr(ds, "results", None)
        if res is None or len(res) == 0:
            return None
        col = vsh_column if vsh_column in res.columns else "VSH"
        if col not in res.columns or "PHIT" not in res.columns:
            return None
        if "DEPTH" in res.columns:
            depth = res["DEPTH"].to_numpy(dtype=float)
        else:
            depth = np.asarray(res.index, dtype=float)
        labels = None
        if "ZONE" in res.columns:
            z = res["ZONE"].astype(object)
            labels = z.where(z.notna(), UNZONED).to_numpy()
        # End-point proposals read measured samples only (an imputed porosity input is left out).
        from modules.ml.inputs import measured_only
        return (depth, res[col].to_numpy(dtype=float),
                measured_only(res, res["PHIT"].to_numpy(dtype=float)), labels)

    @staticmethod
    def ts_proposals(model, ds=None) -> Optional[dict]:
        """``{zone: Proposal}`` of Thomas-Stieber end-points from the well's last results;
        None when the well has no usable results."""
        from modules.lrlc.thomas_stieber import propose_endpoints

        ds = ds if ds is not None else model.active_well
        if ds is None:
            return None
        settings = model.project.lrlc.get("thomas_stieber") or {}
        arrays = LrlcService._log_arrays(ds, settings.get("vsh_column"))
        if arrays is None:
            return None
        depth, vsh, phit, labels = arrays
        return propose_endpoints(vsh, phit, depth, labels, settings)

    @staticmethod
    def _stored_value(model, level: str, zone: Optional[str], key: str, ds=None):
        """``(present, value)`` of a key stored at exactly this level; nothing is created."""
        if level == "project":
            params = model.project.lrlc.get("params") or {}
        else:
            target = ds if ds is not None else model.active_well
            params = (target.lrlc if target is not None else None) or {}
        if not params:
            return False, None
        d = LrlcService._level_dict(
            {"default": params.get("default") or {}, "zones": params.get("zones") or {}},
            zone, False)
        if d is None or key not in d:
            return False, None
        return True, d[key]

    @staticmethod
    def _write_values(model, level: str, zone: Optional[str], values: dict, ds=None) -> list:
        """Write already-valid ladder values; keys whose stored value is equal are skipped.
        Returns the keys written (and marks the session dirty when any)."""
        changed = [k for k, v in values.items()
                   if LrlcService._stored_value(model, level, zone, k, ds) != (True, v)]
        if not changed:
            return []
        params = LrlcService._store(model, level, ds)
        target = LrlcService._level_dict(params, zone, True)
        for k in changed:
            target[k] = values[k]
        model.mark_dirty()
        return changed

    @staticmethod
    def apply_endpoints(model, level: str, zone: Optional[str], phi_max, phi_sh,
                        ds=None) -> bool:
        """Write ``phi_max`` and ``phi_sh`` together at a level (project / well, default / zone).

        Both must pass ``check_endpoints``, else nothing is written. False when invalid or when
        both stored values already equal the new ones.
        """
        from modules.lrlc.thomas_stieber import check_endpoints

        if level not in LEVELS:
            return False
        if level == "well" and (ds if ds is not None else model.active_well) is None:
            return False
        if not check_endpoints(phi_max, phi_sh)[0]:
            return False
        pm, ok1 = clean_param("phi_max", phi_max)
        ps, ok2 = clean_param("phi_sh", phi_sh)
        if not (ok1 and ok2):
            return False
        return bool(LrlcService._write_values(
            model, level, zone, {"phi_max": pm, "phi_sh": ps}, ds))

    @staticmethod
    def cec_proposal(model, ds=None, zone: Optional[str] = None):
        """``CecFit`` of ``cec_shale`` from the well's core CEC paired to the log Vsh, or None
        when the well has no results or no core CEC. ``zone`` limits the log samples used."""
        from modules.lrlc.qv import calibrate_cec_shale, pair_core_cec

        ds = ds if ds is not None else model.active_well
        core = getattr(ds, "core_data", None) if ds is not None else None
        data = getattr(core, "data", None)
        if data is None or "CEC" not in data.columns:
            return None
        depth_col = getattr(core, "depth_col", None)
        if depth_col not in data.columns:
            return None
        settings = model.project.lrlc.get("thomas_stieber") or {}
        arrays = LrlcService._log_arrays(ds, settings.get("vsh_column"))
        if arrays is None:
            return None
        depth, vsh, _, labels = arrays
        if zone is not None and labels is not None:
            z = normalize_zone(zone)
            keep = np.array([normalize_zone(str(x)) == z for x in labels], dtype=bool)
            depth, vsh = depth[keep], vsh[keep]
        qv = model.project.lrlc.get("qv") or {}
        cec, v = pair_core_cec(data[depth_col].to_numpy(dtype=float),
                               data["CEC"].to_numpy(dtype=float), depth, vsh,
                               float(qv.get("pair_tol_ft", 0.5)))
        return calibrate_cec_shale(cec, v, min_pairs=int(qv.get("min_pairs", 5)))

    @staticmethod
    def apply_remediation(model, level: str, zone: Optional[str], values: dict,
                          ds=None) -> list:
        """Write ladder values from a diagnosis remedy; returns the keys written.

        All or nothing: an unknown key, an invalid value, a bad level or a broken cross-key
        rule (``s_warn < s_invalid``; ``phi_sh < phi_max - 0.02`` when both are set), checked
        against the values resolved for that level and zone with the new ones applied, writes
        nothing and returns ``[]``. Keys already holding the value are not rewritten.
        """
        if level not in LEVELS or not isinstance(values, dict) or not values:
            return []
        target = ds if ds is not None else model.active_well
        if level == "well" and target is None:
            return []
        cleaned = {}
        for key, value in values.items():
            v, ok = clean_param(key, value)
            if not ok:
                return []
            cleaned[key] = v
        project_params = copy.deepcopy(model.project.lrlc.get("params") or {})
        well_params = copy.deepcopy((target.lrlc if target is not None else None) or {})
        trial = project_params if level == "project" else well_params
        trial.setdefault("default", {})
        trial.setdefault("zones", {})
        LrlcService._level_dict(trial, zone, True).update(cleaned)
        r = resolve_lrlc(project_params, well_params, zone)
        if not r["s_warn"] < r["s_invalid"]:
            return []
        if (r["phi_max"] is not None and r["phi_sh"] is not None
                and not r["phi_sh"] < r["phi_max"] - 0.02):
            return []
        return LrlcService._write_values(model, level, zone, cleaned, ds)

    @staticmethod
    def apply_pickett(model, well, zone: Optional[str], fit, apply_rw: bool,
                      apply_m: bool = True) -> bool:
        """Write a Pickett fit into the existing scoped ``m`` (and ``rw``) of the well.

        Only a fit with status ``"ok"`` is applied. ``zone=None`` writes the well scope, a zone
        name the well-zone scope; the project scope is never written. ``a`` and ``n`` are not
        touched; the Rw written is the fit's ``rw`` (``a_rw / a``). ``apply_m=False`` (a fit
        with m held fixed) leaves the stored ``m`` and its source as they are.
        """
        if fit is None or getattr(fit, "status", None) != "ok" or well is None:
            return False
        meta = dict(source="pickett", method="Pickett wet-point fit",
                    date=datetime.date.today().isoformat())
        z = normalize_zone(zone) if zone else None
        if apply_m:
            model.set_entry("m", "manual", round(float(fit.m), 3), scope="well", zone=z,
                            well=well, **meta)
        if apply_rw:
            model.set_entry("rw", "manual", round(float(fit.rw), 4), scope="well", zone=z,
                            well=well, **meta)
        model.mark_dirty()
        return True


@dataclass
class MnFitProposal:
    """A variable-m fit proposal for one zone (nothing is stored)."""

    status: str                                  # fit / no_results / no_rt / no_phi / no_rw
    reason: str = ""
    fit: Any = None                              # MnFitResult when a fit was attempted
    zone: Optional[str] = None
    rt_curve: str = ""                           # RT_SW or the mapped RT
    basis: str = "bulk"                          # bulk / sand / mixed
    phi_source: str = "phie"
    rw: float = float("nan")
    rw_mode: str = ""                            # auto / manual / ""
    a: float = 1.0
    temperature: bool = False
    n_rows: int = 0
    n_wet: int = 0
    phi: Any = None                              # zone arrays, for plotting
    vsh: Any = None
    wet: Any = None
    notes: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.fit is not None and bool(self.fit.apply_allowed)


def _zone_labels(res) -> Any:
    """Zone label of every result row ('' without zones)."""
    if "ZONE" in res.columns:
        return res["ZONE"].fillna("").astype(str).to_numpy()
    return np.full(len(res), "", dtype=object)


def temperature_factor_array(model, ds, df) -> Optional[np.ndarray]:
    """Arps multiplier per result row from the well's current parameters, or None when the
    temperature correction is off. A mapped TVD curve that is not in the results is
    interpolated from the log onto the result depths."""
    from modules.pipeline import temperature_factor

    if model is None or ds is None or "DEPTH" not in df.columns:
        return None
    try:
        params = model.params_for_well(ds)
        if not params.get("temp_correction"):
            return None
        mapping = dict(ds.curve_mapping or {})
        frame = df[["DEPTH"]].copy()
        tvd = mapping.get("TVD")
        if tvd and tvd in df.columns:
            frame[tvd] = df[tvd]
        elif tvd and tvd not in ("None", "DEPTH"):
            log = getattr(ds, "las_data", None)
            if log is not None and tvd in log.columns and "DEPTH" in log.columns:
                ok = log["DEPTH"].notna() & log[tvd].notna()
                frame[tvd] = np.interp(frame["DEPTH"].to_numpy(dtype=float),
                                       log.loc[ok, "DEPTH"].to_numpy(dtype=float),
                                       log.loc[ok, tvd].to_numpy(dtype=float))
        factor = temperature_factor(frame, params, mapping)
        return None if factor is None else np.asarray(factor, dtype=float)
    except Exception:      # noqa: BLE001 - callers fall back to the raw Rt
        logger.exception("temperature factor failed")
        return None


def _resolved_ladder(model, ds, zones: Sequence[str]) -> dict:
    """``{"resolved": {"default", "zones"}}`` as the pipeline builds it, from the stored ladders."""
    project = model.project.lrlc.get("params") or {}
    well = (getattr(ds, "lrlc", None) or {}) if ds is not None else {}
    return {"resolved": {
        "default": resolve_lrlc(project, well, None),
        "zones": {z: resolve_lrlc(project, well, z) for z in zones if z},
    }}


def zone_exponent_basis(model, ds, res, zone: Optional[str]):
    """``(phie, phit, vsh, basis)`` per result row: the arrays the zone's Sw models read.

    The bulk columns ``PHIE``, ``PHIT`` and ``VSH`` of the last run, replaced by the
    sand-lamina values (rebuilt from ``VLAM``, ``VDISP``, ``PHI_SAND`` and the zone's
    ``phi_max`` with ``l2.sand_basis``) in the zones that read the sand basis. ``basis`` is
    ``"bulk"``, ``"sand"`` or ``"mixed"`` for the rows of ``zone`` (all rows when None).
    """
    from modules.lrlc import l2

    def col(name):
        if name in res.columns:
            return res[name].to_numpy(dtype=float)
        return np.full(len(res), np.nan)

    phie, phit, vsh = col("PHIE"), col("PHIT"), col("VSH")
    labels = _zone_labels(res)
    keys = np.array([k if k else UNZONED for k in labels], dtype=object)
    names = [k for k in dict.fromkeys(keys.tolist()) if k != UNZONED]
    lrlc = _resolved_ladder(model, ds, names)
    in_zone = np.ones(len(res), dtype=bool) if zone is None else labels == zone
    used_keys = list(dict.fromkeys(keys[in_zone].tolist()))
    sand_keys = [k for k in used_keys if l2.resolve_basis(l2._resolved(lrlc, k)) == "sand"]
    if not sand_keys:
        return phie, phit, vsh, "bulk"
    env = l2.SegEnv(lrlc=lrlc, keys=keys, p={}, vsh=vsh, vsh_ts=vsh, phit=phit, phie=phie,
                    rt=col("RT"), dz=np.zeros(len(res)), has_gr=False, rhob=None, pef=None,
                    gas=None, plan=None)
    derived = {k: res[k].to_numpy(dtype=float) for k in ("VLAM", "VDISP", "PHI_SAND")
               if k in res.columns}
    out = l2.sand_basis(env, derived)
    if out is None:
        return phie, phit, vsh, "bulk"
    basis = "sand" if len(sand_keys) == len(used_keys) else "mixed"
    return out[0], out[1], out[2], basis


def _zone_source_table(ds, zone: Optional[str]) -> dict:
    from modules.pipeline import WELL_SOURCES_KEY

    sources = (getattr(ds, "summary", None) or {}).get("param_sources") or {}
    if zone and isinstance(sources.get(zone), dict):
        return sources[zone]
    return sources.get(WELL_SOURCES_KEY) or {}


def _source_float(table: dict, name: str, default: float) -> float:
    try:
        value = float(table[name]["value"])
    except (KeyError, TypeError, ValueError):
        return default
    return value if math.isfinite(value) else default


def variable_m_proposal(model, ds=None, zone: Optional[str] = None,
                        manual: Optional[Sequence] = None,
                        phi_source: Optional[str] = None) -> MnFitProposal:
    """Fit ``c0..c2`` of the m formula on the zone's wet points of the last run.

    Reads the last results: the Rt the Sw models read (``RT_SW``, else the mapped RT), the
    zone's porosity per ``phi_source`` and Vsh on the basis the zone's Sw models read (the sand
    basis is rebuilt with ``l2.sand_basis``), Rw and ``a`` from the zone's parameter table, the
    temperature multiplier when that correction is on, and the wet points of the Pickett
    selection (``manual`` boxes included). Writes nothing.
    """
    from modules.lrlc import pickett
    from modules.lrlc.variable_mn import fit_variable_m

    ds = ds if ds is not None else model.active_well
    prop = MnFitProposal(status="no_results", zone=zone or None,
                         reason="Run the analysis first.")
    res = getattr(ds, "results", None) if ds is not None else None
    if res is None or len(res) == 0:
        return prop
    project = model.project.lrlc.get("params") or {}
    prm = resolve_lrlc(project, getattr(ds, "lrlc", None) or {}, zone or None)
    src = str(phi_source or prm.get("phi_source") or "phie").lower()
    prop.phi_source = src if src in ("phie", "phit") else "phie"
    mapped = (ds.curve_mapping or {}).get("RT")
    rt_col = next((c for c in ("RT_SW", mapped, "RT") if c and c in res.columns), None)
    if rt_col is None:
        prop.status, prop.reason = "no_rt", "The last run has no resistivity curve."
        return prop
    prop.rt_curve = rt_col
    phie, phit, vsh, prop.basis = zone_exponent_basis(model, ds, res, zone or None)
    phi_all = phie if prop.phi_source == "phie" else phit
    labels = _zone_labels(res)
    sel = np.ones(len(res), dtype=bool) if not zone else labels == zone
    if not sel.any():
        prop.status, prop.reason = "no_results", "The zone has no samples in the last run."
        return prop
    from modules.ml.inputs import measured_only
    phi, vs = measured_only(res, phi_all)[sel], vsh[sel]       # a fit leaves imputed samples out
    rt = res[rt_col].to_numpy(dtype=float)[sel]
    if not np.isfinite(phi).any():
        prop.status, prop.reason = "no_phi", f"{prop.phi_source.upper()} is not in the results."
        return prop
    table = _zone_source_table(ds, zone or None)
    prop.a = _source_float(table, "a", 1.0)
    prop.rw = _source_float(table, "rw", float("nan"))
    prop.rw_mode = str((table.get("rw") or {}).get("mode") or "")
    if not math.isfinite(prop.rw) or prop.rw <= 0:
        prop.status = "no_rw"
        prop.reason = "Rw is unknown for this zone: set it in the Sw parameters, then run."
        return prop
    factor = temperature_factor_array(model, ds, res)
    prop.temperature = factor is not None
    rw_i = prop.rw if factor is None else prop.rw * factor[sel]
    rt_norm = rt if factor is None else pickett.normalise_rt_for_temperature(rt, factor[sel])
    settings = dict(pickett.DEFAULT_SETTINGS)
    stored = model.project.lrlc.get("pickett")
    if isinstance(stored, dict):
        settings.update({k: x for k, x in stored.items() if k in settings})
    wet = pickett.wet_points(phi, rt_norm, vs, settings, manual)
    block = model.project.lrlc.get("variable_mn") or {}
    fit = fit_variable_m(phi, rt, vs, rw_i, prop.a, wet, options=block.get("fit"),
                         clip_m=block.get("clip_m") or (1.0, 4.0))
    prop.status, prop.fit = "fit", fit
    prop.n_rows, prop.n_wet = int(sel.sum()), int(wet.sum())
    prop.phi, prop.vsh, prop.wet = phi, vs, wet
    if prop.basis != "bulk":
        prop.notes.append("Sand basis active in this zone: the wet points are the sand-lamina "
                          "values, which are the values the Sw models read.")
    if prop.rw_mode == "auto":
        prop.notes.append("Rw is estimated automatically with the constant m, so the fitted m "
                          "depends on that estimate.")
    return prop


def apply_variable_m_fit(model, level: str, zone: Optional[str], fit, phi_source: str,
                         ds=None) -> list:
    """Write a variable-m fit: ``mn_mode = "curve"``, ``m_model = "formula"``, ``m_coef`` and
    ``phi_source`` at a scope (``n_model`` is never touched). Only a fit that may be applied is
    written. Returns the keys written."""
    if fit is None or not getattr(fit, "apply_allowed", False) or not fit.coef:
        return []
    values = {"mn_mode": "curve", "m_model": "formula",
              "m_coef": [round(float(c), 6) for c in fit.coef],
              "phi_source": str(phi_source).lower()}
    return LrlcService.apply_remediation(model, level, zone, values, ds)


@dataclass
class NFitProposal:
    """A fit of the saturation exponent for one zone (nothing is stored)."""

    status: str                                  # fit / no_results / refused
    reason: str = ""
    fit: Any = None                              # NFitResult when a fit was attempted
    zone: Optional[str] = None
    source: str = "core"                         # core / shf
    model_name: str = ""                         # the zone's primary Sw method
    n_current: Optional[float] = None
    notes: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.fit is not None and bool(self.fit.apply_allowed)


N_SOURCES = (("core", "Core Sw"), ("shf", "Saturation-height Sw (core Pc fit)"))
CORE_PAIR_TOL_FT = 0.5
_TOTAL_SW = {"Waxman-Smits": "SWT_WS", "Dual-Water": "SWT_DW"}


def _core_sw_on_log(ds, depth) -> Optional[np.ndarray]:
    """Core Sw on the log rows (nearest sample within ``CORE_PAIR_TOL_FT``; the mean when two cores
    share a row), or None when the core file has no water saturation."""
    core = getattr(ds, "core_data", None)
    data = getattr(core, "data", None)
    if data is None or "CORE_SW" not in data.columns or core.depth_col not in data.columns:
        return None
    total, count = np.zeros(len(depth)), np.zeros(len(depth))
    for d, sw in zip(data[core.depth_col].to_numpy(dtype=float), data["CORE_SW"].to_numpy(dtype=float)):
        if not (math.isfinite(d) and math.isfinite(sw)):
            continue
        gap = np.abs(depth - d)
        i = int(np.nanargmin(gap))
        if gap[i] <= CORE_PAIR_TOL_FT:
            total[i] += sw
            count[i] += 1
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(count > 0, total / count, np.nan)


def n_fit_proposal(model, ds=None, zone: Optional[str] = None, source: str = "core") -> NFitProposal:
    """Fit ``n`` of the zone's primary Sw model to core Sw or to the saturation-height Sw.

    The Sw at a trial ``n`` comes from the pipeline's own evaluation with the inputs of the current
    parameters (Rt after the corrections, Rw and Rsh at temperature, ``a``, ``m``, the sand basis),
    so the results must be up to date. Core Sw is a total saturation: with Waxman-Smits and
    Dual-Water it is compared with the model's total Sw. Writes nothing.
    """
    from modules.lrlc.n_fit import fit_n
    from modules.issue_codes import IssueLog
    from modules.ml.inputs import measured_only
    from modules.shf import BASIS_LOG
    from modules.shf_stage import perm_from_resistivity
    from modules.uncertainty import UncertaintyExcluded, _primary_sw_values, freeze_well
    from services.analysis_service import snapshot_well

    ds = ds if ds is not None else model.active_well
    prop = NFitProposal(status="no_results", zone=zone or None, source=source,
                        reason="Run the analysis first.")
    res = getattr(ds, "results", None) if ds is not None else None
    if res is None or len(res) == 0 or "DEPTH" not in res.columns:
        return prop
    if getattr(ds, "stale", False):
        prop.reason = "The results are out of date; run the analysis first."
        return prop
    prop.status = "refused"
    depth = res["DEPTH"].to_numpy(dtype=float)
    if source == "shf":
        info = (getattr(ds, "summary", None) or {}).get("shf") or {}
        if "SW_SHF" not in res.columns or not info:
            prop.reason = "The last run has no saturation-height Sw."
            return prop
        if any(f.get("basis") == BASIS_LOG for f in (info.get("fits") or {}).values()):
            prop.reason = ("The saturation-height fit was made on the log Sw, which already contains n, so "
                           "fitting n to it is circular. Use a fit on core capillary pressure.")
            return prop
        ref = res["SW_SHF"].to_numpy(dtype=float)
        if "HAFWL" in res.columns:                  # Sw is 1 below the contact, whatever n is
            ref = np.where(res["HAFWL"].to_numpy(dtype=float) > 0, ref, np.nan)
        if perm_from_resistivity(info.get("perm_source"), res) is not None:
            prop.notes.append(f"The saturation height reads {info.get('perm_source')}, which was calculated "
                              "from the resistivity Sw, so the reference is not fully independent.")
    else:
        ref = _core_sw_on_log(ds, depth)
        if ref is None:
            prop.reason = "The core data of this well has no water saturation column."
            return prop
    if zone:
        ref = np.where(_zone_labels(res) == zone, ref, np.nan)
    if "PHIE" in res.columns:           # a fit leaves out samples that rest on a modelled curve
        ref = np.where(np.isfinite(measured_only(res, res["PHIE"].to_numpy(dtype=float))), ref, np.nan)
    if not np.isfinite(ref).any():
        prop.reason = "No sample of the zone has a reference Sw and a porosity."
        return prop
    snap = snapshot_well(model, ds)
    try:
        frozen = freeze_well(snap.key, snap.display_name, snap.data, snap.curve_mapping, snap.params,
                             snap.formation_tops, snap.ml)
    except UncertaintyExcluded as exc:
        prop.reason = f"The Sw model cannot be evaluated: {exc}."
        return prop
    if len(frozen.dz) != len(res):
        prop.reason = "The results do not match the loaded data; run the analysis first."
        return prop
    parts, names, current = [], [], []
    for seg in frozen.segments:
        rows = np.flatnonzero(np.isfinite(ref[seg.positions]))
        if not rows.size or not seg.has_rt:
            continue
        if seg.n_values is not None and np.ptp(seg.n_values[rows]) > 1e-9:
            prop.reason = ("The n model of the zone is n = d0 + d1 Vsh. Set it to the constant n of the zone "
                           "first.")
            return prop
        name = seg.params["sw_primary_method"]
        selected = seg.params["sw_methods"]
        if name not in selected:
            prop.reason = f"The primary Sw method {name} is not among the selected methods."
            return prop
        names.append(name)
        current.append(float(seg.params["n"]))
        parts.append((seg, rows))
    if not parts:
        prop.reason = "The zone has no resistivity where the reference Sw is."
        return prop
    if len(set(names)) > 1:
        prop.reason = "The zones use different Sw methods: choose one zone."
        return prop
    prop.model_name, prop.n_current = names[0], current[0] if len(set(current)) == 1 else None
    total = _TOTAL_SW.get(prop.model_name) if source == "core" else None
    log = IssueLog()

    def sw_at(n):
        out = []
        for seg, rows in parts:
            sw = _primary_sw_values(seg, frozen.curve_mapping, {**seg.params, "n": float(n)}, seg.rw,
                                    seg.rsh, log, rt_values=seg.rt_sw, qv_values=seg.qv_values,
                                    basis=seg.sand_basis, m_values=seg.m_values)
            if total:
                sw = np.asarray(seg.calc.results[total], dtype=float)
            out.append(sw[rows])
        return np.concatenate(out)

    prop.fit = fit_n(sw_at, np.concatenate([ref[seg.positions][rows] for seg, rows in parts]))
    prop.status, prop.reason = "fit", ""
    if total:
        prop.notes.append("Core Sw is compared with the total Sw of the model.")
    if any(str(seg.rw_quality or "") for seg, _ in parts):
        prop.notes.append("Rw is estimated automatically; the estimate can move when m or n change, so fix Rw "
                          "before you rely on the fit.")
    return prop


def apply_n_fit(model, ds, zone: Optional[str], fit) -> bool:
    """Write a usable ``n`` to the well (or its zone) as a manual value; True when written."""
    if ds is None or fit is None or not getattr(fit, "apply_allowed", False):
        return False
    model.set_entry("n", "manual", round(float(fit.n), 3), scope="well",
                    zone=normalize_zone(zone) if zone else None, well=ds, source="n_fit",
                    method="Fit of n to a reference Sw", date=datetime.date.today().isoformat())
    model.mark_dirty()
    return True


def fix_rw(model, ds, zone: Optional[str], rw) -> bool:
    """Write the automatic ``Rw`` of the last run as a manual value, so that it no longer follows m."""
    if ds is None or not _is_num(rw) or rw <= 0:
        return False
    model.set_entry("rw", "manual", float(f"{rw:.5g}"), scope="well",
                    zone=normalize_zone(zone) if zone else None, well=ds, source="fixed_auto",
                    method="Automatic Rw of the last run, fixed", date=datetime.date.today().isoformat())
    model.mark_dirty()
    return True


def aux_curve_name(ds, role: str) -> Optional[str]:
    """Mnemonic of an auxiliary curve role: the user's assignment, else the auto-detected one;
    None when the role is switched off or nothing matches."""
    curves = getattr(ds, "lrlc_curves", None) or {}
    if role in curves:
        return curves[role] or None
    log = getattr(ds, "las_data", None)
    if log is None:
        return None
    try:
        from modules.las_parser import find_curve
        return find_curve([str(c) for c in log.columns], role)
    except Exception:      # noqa: BLE001 - an unreadable log has no auxiliary curve
        return None


def invasion_view_data(ds, zone: Optional[str] = None) -> Optional[dict]:
    """Arrays for the invasion plots, restricted to ``zone`` (all rows when None).

    ``depth``, the measured ``rt`` (the deep curve), ``rm``, ``rs``, ``rxo`` (None when the role
    has no curve) and the step outputs ``rt_inv``, ``rxo_inv``, ``di`` (None before a run that
    included the step). Rows come from the last results, or from the log when there are no
    results. None when the well has neither.
    """
    res = getattr(ds, "results", None) if ds is not None else None
    log = getattr(ds, "las_data", None) if ds is not None else None
    base = res if res is not None and len(res) else log
    if base is None or len(base) == 0:
        return None
    if "DEPTH" in base.columns:
        depth = base["DEPTH"].to_numpy(dtype=float)
    else:
        depth = np.asarray(base.index, dtype=float)
    sel = np.ones(len(base), dtype=bool)
    if zone and res is not None and base is res:
        sel = _zone_labels(res) == zone

    def from_base(name):
        if name and name in base.columns:
            return base[name].to_numpy(dtype=float)[sel]
        return None

    def from_log(name):
        if not name or log is None or name not in log.columns:
            return None
        if base is log:
            return log[name].to_numpy(dtype=float)[sel]
        return log[name].reindex(base.index).to_numpy(dtype=float)[sel]

    mapped = (getattr(ds, "curve_mapping", None) or {}).get("RT")
    rt = from_base(mapped) if from_base(mapped) is not None else from_base("RT")
    if rt is None:
        rt = from_log(mapped)
    out = {"depth": depth[sel], "rt": rt}
    for role in ("RM", "RS", "RXO"):
        out[role.lower()] = from_log(aux_curve_name(ds, role))
    for key, column in (("rt_inv", "RT_INV"), ("rxo_inv", "RXO_INV"), ("di", "DI_INV")):
        out[key] = from_base(column) if base is res else None
    return out


def summary_record(block, zone: Optional[str]) -> Optional[dict]:
    """The record of a zone in a per-zone summary block (a list of records with a ``zone``
    key, or a dict keyed by zone); the only record when there is just one and no zone is asked
    for. None when absent."""
    if isinstance(block, dict) and isinstance(block.get("zones"), list):
        block = block["zones"]
    if not block:
        return None
    names = (zone,) if zone else (None, "WELL", "")
    if isinstance(block, dict):
        for name in names:
            if name in block and isinstance(block[name], dict):
                return block[name]
        if not zone and len(block) == 1:
            only = next(iter(block.values()))
            return only if isinstance(only, dict) else None
        return None
    records = [r for r in block if isinstance(r, dict)]
    for rec in records:
        if rec.get("zone") in names:
            return rec
    if not zone and len(records) == 1:
        return records[0]
    return None


# ---------------------------------------------------------------------------
# Rt deconvolution proposal (the first LRLC worker)
# ---------------------------------------------------------------------------
DECON_CAPTION_STEP = "decon"
_RESIDUAL_CHUNK = 2000


class _NoteSink:
    """Collects the issue texts of the auxiliary-curve build (the proposal does not show them)."""

    def __init__(self):
        self.items = []

    def add(self, code, text, *args, **kwargs):
        self.items.append((code, text))


def decon_candidates(ds, data=None) -> dict:
    """``{"HIRES"|"RXO"|"RHOB"|"GR": (array or None, column name)}`` of the possible reference
    curves of a well, read from ``data`` (the merged log, ``ds.las_data`` when None)."""
    import pandas as pd

    frame = data if data is not None else getattr(ds, "las_data", None)
    out = {}
    mapping = getattr(ds, "curve_mapping", None) or {}
    for kind in ("HIRES", "RXO", "RHOB", "GR"):
        name = aux_curve_name(ds, kind) if kind in ("HIRES", "RXO") else mapping.get(kind, kind)
        if frame is None or not name or name not in frame.columns:
            out[kind] = (None, name)
        else:
            out[kind] = (pd.to_numeric(frame[name], errors="coerce").to_numpy(dtype=float), name)
    return out


def decon_reference(ds, source: str = "auto"):
    """``(kind, column)`` of the reference curve the deconvolution would use, or ``(None, None)``."""
    from modules.lrlc.decon_step import pick_reference

    kind, column, _arr = pick_reference(source or "auto", decon_candidates(ds))
    return kind, column


class DeconSignals(QObject):
    """Signals of the deconvolution proposal worker; ``token`` identifies the request."""
    completed = pyqtSignal(int, dict)
    error = pyqtSignal(int, str)


class DeconWorker(QRunnable):
    """Deconvolve the header zone (or the whole well) on a pool thread from a snapshot taken on
    the GUI thread: ``deconvolve`` and ``width_sensitivity`` through the same well-level derive the
    pipeline calls, so the proposal and the run agree. It never writes the model."""

    def __init__(self, token: int, depth, rt, candidates: dict, keys, lrlc: dict, has_labels: bool,
                 zone: Optional[str]):
        super().__init__()
        self.token = int(token)
        self.depth = depth
        self.rt = rt
        self.candidates = candidates
        self.keys = keys
        self.lrlc = lrlc
        self.has_labels = bool(has_labels)
        self.zone = zone
        self.signals = DeconSignals()
        self._cancelled = False

    def cancel(self):
        """A worker still queued does not start, and no result or error is emitted. A solve
        already under way runs to its end; it is not interrupted."""
        self._cancelled = True

    @classmethod
    def from_model(cls, model, ds, zone: Optional[str] = None, values: Optional[dict] = None,
                   edits: Optional[dict] = None, token: int = 0):
        """Snapshot ``ds`` on the calling (GUI) thread; None when the well has no log.

        ``values`` are ``dec_*`` ladder values that replace the stored ones for this proposal
        (the page's pending values), ``edits`` the manual boundary edits. ``zone`` is the zone
        to deconvolve; None deconvolves every zone. The deconvolution always solves the whole well
        with the beds picked everywhere, so the windows, the bed picks and the result in ``zone``
        are those the run writes; the payload then keeps only ``zone``'s part.
        """
        from modules.las_utils import mask_nonpositive
        from modules.lrlc.stage import build_aux, zone_keys_for
        from modules.pipeline import _filter_formations, assign_zones

        log = getattr(ds, "las_data", None)
        if log is None or len(log) == 0 or "DEPTH" not in log.columns:
            return None
        import pandas as pd

        mapping = dict(getattr(ds, "curve_mapping", None) or {})
        data = log.copy()
        mask_nonpositive(data, [mapping.get(k, k) for k in ("RT", "RHOB", "DT")])
        tops = getattr(ds, "formation_tops", None)
        data = _filter_formations(
            data, {"analysis_mode": getattr(ds, "analysis_mode", None),
                   "selected_formations": getattr(ds, "selected_formations", None)}, tops)
        if len(data) == 0:
            return None
        labels = None
        if tops is not None and getattr(tops, "formations", None):
            labels, _ = assign_zones(data["DEPTH"], tops)
        keys = zone_keys_for(data.index, labels)
        lrlc = copy.deepcopy(model._lrlc_params(ds))
        sink = _NoteSink()
        aux, aux_names = build_aux(lrlc, data, sink)
        candidates = {}
        for role in ("HIRES", "RXO"):
            series = aux.get(role)
            candidates[role] = (None if series is None else series.to_numpy(dtype=float),
                                aux_names.get(role))
        for kind in ("RHOB", "GR"):
            name = mapping.get(kind, kind)
            candidates[kind] = (pd.to_numeric(data[name], errors="coerce").to_numpy(dtype=float)
                                if name in data.columns else None, name)
        rt_name = mapping.get("RT", "RT")
        rt = (pd.to_numeric(data[rt_name], errors="coerce").to_numpy(dtype=float)
              if rt_name in data.columns else None)
        values = dict(values or {})
        if edits is not None:
            values["dec_edits"] = {"add": list(edits.get("add", [])),
                                   "remove": list(edits.get("remove", []))}
        target = None if zone is None else str(zone)
        res = lrlc["resolved"]
        default = dict(res["default"])
        zones = {k: dict(v) for k, v in (res.get("zones") or {}).items()}
        from modules.lrlc.config import WELL_ONLY_KEYS

        for key in dict.fromkeys(keys.tolist()):
            row = dict(zones.get(key, default))
            if target is None or key == target:
                row.update({k: v for k, v in values.items() if k not in WELL_ONLY_KEYS})
            row["rt_steps"] = [DECON_CAPTION_STEP] if target is None or key == target else []
            zones[key] = row
        default.update({k: v for k, v in values.items() if k in WELL_ONLY_KEYS})
        default["rt_steps"] = [DECON_CAPTION_STEP] if target is None else []
        lrlc["resolved"] = {"default": default, "zones": zones}
        return cls(token, data["DEPTH"].to_numpy(dtype=float), rt, candidates, keys, lrlc,
                   labels is not None, target)

    def run(self):
        if self._cancelled:
            return
        try:
            payload = self.compute()
            if not self._cancelled:
                self.signals.completed.emit(self.token, payload)
        except Exception as e:      # noqa: BLE001 - reported to the owner, never raised on the pool
            logger.exception("Rt deconvolution proposal failed")
            if not self._cancelled:
                self.signals.error.emit(self.token, f"Rt deconvolution failed: {e}")

    # -- the work (also callable on the calling thread, for tests)
    def compute(self) -> dict:
        from modules.lrlc.decon import pick_beds, response_weights
        from modules.lrlc.decon_step import _zone_name, decon_block, derive_decon_well, pick_reference

        info: dict = {}
        found: list = []
        out = derive_decon_well(depth=self.depth, rt=self.rt, candidates=self.candidates,
                                zone_keys=self.keys, lrlc=self.lrlc, issues=found, info=info)
        block = decon_block(info, None, self.has_labels)
        active = np.asarray(info.get("active"), dtype=bool) if info else np.zeros(len(self.depth), bool)
        if self.zone is not None:
            # the run's solve, shown for the chosen zone only
            active = active & (np.asarray(self.keys, dtype=object) == self.zone)
            if block is not None:
                name = _zone_name(self.zone)
                block["zones"] = [z for z in block.get("zones", []) if z.get("zone") == name]
                block["boundaries"] = {k: v for k, v in (block.get("boundaries") or {}).items() if k == name}
                stats = info["result"].zone_stats.get(str(self.zone), {})
                block["counts"] = {**(block.get("counts") or {}),
                                   "amplified": int(stats.get("n_amplified", 0)),
                                   "edge": int(stats.get("n_edge", 0))}
        payload = {"token": self.token, "zone": self.zone, "block": block,
                   "issues": [{"code": c, "text": t, "zone": z, "severity": s}
                              for c, t, z, s in found],
                   "reference": dict(info.get("hires") or {}) if info else {},
                   "params": info.get("params") if info else None,
                   "inputs": {k: self.lrlc["resolved"]["default"].get(k)
                              for k in self.lrlc["resolved"]["default"] if k.startswith("dec_")},
                   "plot": None}
        if block is None or not active.any() or (info.get("hires") or {}).get("curve") is None:
            return payload
        depth = np.asarray(self.depth, dtype=float)
        rt = None if self.rt is None else np.asarray(self.rt, dtype=float)
        source = str(self.lrlc["resolved"]["default"].get("dec_hires_source", "auto"))
        _kind, _col, hires = pick_reference(source, self.candidates)
        rows = np.flatnonzero(active)
        lo, hi = rows[0], rows[-1] + 1
        res = info["result"]
        params = info["params"]
        d, r = depth[lo:hi], (None if rt is None else rt[lo:hi])
        h = None if hires is None else np.asarray(hires, dtype=float)[lo:hi]
        auto = np.empty(0)
        log_domain = bool(info["hires"].get("log_domain", True))
        if h is not None and r is not None:
            ok = np.isfinite(h) & (h > 0 if log_domain else True) & active[lo:hi]
            if ok.sum() > 5:
                try:
                    auto = np.asarray(pick_beds(d[ok], h[ok], params, log_domain).boundaries, dtype=float)
                except Exception:      # noqa: BLE001 - the plot then shows no automatic lines
                    logger.debug("automatic boundaries unavailable", exc_info=True)
        beds = [b for b in res.beds if d[0] - 1e-6 <= 0.5 * (b.top + b.bottom) <= d[-1] + 1e-6]
        unique = {(round(float(b.top), 6), round(float(b.bottom), 6)): b for b in beds}
        beds = sorted(unique.values(), key=lambda b: (b.top, b.bottom))
        residual = np.full(len(d), np.nan)
        good = [b for b in beds if np.isfinite(b.rt_decon) and b.rt_decon > 0]
        if good and r is not None:
            tops = np.array([b.top for b in good])
            bottoms = np.array([b.bottom for b in good])
            sigma = 1.0 / np.array([b.rt_decon for b in good])
            for s in range(0, len(d), _RESIDUAL_CHUNK):
                zz = d[s:s + _RESIDUAL_CHUNK]
                w = response_weights(zz, tops, bottoms, params.width_ft, params.response,
                                     params.doll_spacing_ft)
                tot = w.sum(axis=1)
                with np.errstate(divide="ignore", invalid="ignore"):
                    model_rt = tot / (w @ sigma)
                    residual[s:s + _RESIDUAL_CHUNK] = (model_rt - r[s:s + _RESIDUAL_CHUNK]) \
                        / r[s:s + _RESIDUAL_CHUNK]
        final = sorted(x for lst in (block.get("boundaries") or {}).values() for x in lst
                       if d[0] <= x <= d[-1])
        windows = [w for w in block.get("windows", [])
                   if w["bottom"] >= d[0] and w["top"] <= d[-1]]
        payload["plot"] = {
            "depth": d, "rt": r, "hires": h, "rt_decon": np.asarray(out["rt_decon"])[lo:hi],
            "residual": residual, "auto": auto, "final": np.asarray(final, dtype=float),
            "beds": [{"top": float(b.top), "bottom": float(b.bottom), "n_rows": int(b.n_rows),
                      "rt_prior": float(b.rt_prior), "rt_decon": float(b.rt_decon),
                      "at_bound": bool(b.at_bound)} for b in beds],
            "windows": windows, "log_domain": log_domain, "reference": payload["reference"],
            "tol": float(params.edit_tol_ft)}
        return payload
