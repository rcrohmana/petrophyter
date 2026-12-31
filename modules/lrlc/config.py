"""LRLC settings kept on the project and per well (pure, no Qt).

``LRLC_DEFAULTS`` is the shape of ``Project.lrlc``: plain JSON types and string keys, so the
session writer can store it as is. ``merge_lrlc`` reads a stored dict back tolerantly (the
twin of ``modules.shf_config.merge_shf``).

The ladder parameters (``LRLC_PARAM_DEFAULTS``) are resolved per zone from four levels, later
wins per key: built-in, project default, project zone, well default, well zone.

A well's own levels (``WellDataset.lrlc``) are ``{}`` while nothing is set (that is "not in
use"), else ``{"default": {...}, "zones": {ZONE: {...}}}`` with empty parts allowed.

This module must not import ``modules.lrlc.chain``: ``rt_steps`` takes any strings.
"""

import copy
import math
from typing import Any, Dict, List, Optional, Tuple

from modules.param_scopes import normalize_zone

# Auxiliary curve roles a well can map (``WellDataset.lrlc_curves``).
AUX_ROLES = ("RM", "RS", "RXO", "PEF", "DTS", "HIRES")
# Marker keys stored beside the roles in ``WellDataset.lrlc_curves`` (not curve roles):
# ``RT_SBC`` names the log curve the user declares shoulder-bed corrected, ``RT_IC`` the one
# declared invasion corrected.
CURVE_MARKERS = ("RT_SBC", "RT_IC", "RT_VE")
L2_CURVE_MARKERS = ("RT_SBC",)          # markers of session format 2.6
L5_CURVE_MARKERS = ("RT_IC",)           # markers of session format 2.9
L6_CURVE_MARKERS = ("RT_VE",)           # markers of session format 2.12

LEVEL_BUILTIN = "built-in"
LEVEL_PROJECT_DEFAULT = "project default"
LEVEL_PROJECT_ZONE = "project zone"
LEVEL_WELL_DEFAULT = "well default"
LEVEL_WELL_ZONE = "well zone"

# Pickett plot / fit options (Workbench-only: saved, never hashed).
PICKETT_DEFAULTS: Dict[str, Any] = {
    "phi_source": "PHIE",
    "color_by": "VSH",
    "vsh_max": 0.25,
    "phi_min": 0.05,
    "wet_quantile": 0.10,
    "n_bins": 8,
    "min_points": 10,
    "fit_mode": "m_and_rw",
    "iso_sw": [1.0, 0.8, 0.6, 0.4, 0.2],
}
PHI_SOURCES = ("PHIE", "PHIT")
COLOR_BY = ("VSH", "zone")
FIT_MODES = ("m_and_rw", "rw_only")

# Thomas-Stieber decomposition settings (spec L2 3.5).
THOMAS_STIEBER_DEFAULTS: Dict[str, Any] = {
    "enabled": False,
    "vsh_column": "VSH",
    "clean_vsh": 0.05,
    "clean_pct": 90.0,
    "clean_min_n": 30,
    "shale_vsh": 0.80,
    "shale_min_n": 10,
    "class_share": 0.20,
    "class_tol": 0.03,
    "class_vsh_min": 0.05,
    "class_vsh_max": 0.95,
}

PYRITE_DEFAULTS: Dict[str, Any] = {
    "enabled": False,
    "u_fluid": 0.4,
    "pef_max": 25.0,
    "neg_tol": 0.01,
    "vpyr_max": 0.25,
}

QV_DEFAULTS: Dict[str, Any] = {
    "phi_min": 0.03,
    "qv_max": 3.0,
    "pair_tol_ft": 0.5,
    "min_pairs": 5,
}

GUARD_DEFAULTS: Dict[str, Any] = {
    "enabled": True,
    "vlam_share": 0.50,
    "min_vlam": 0.05,
    "vsh_min": 0.10,
}

# Resolved shale beds (thick enough for the tool to see) are left out of the laminated check:
# the switch, the margin (ft) on each side, and the retained share of the zone below which the
# zone has no laminated population. Members of the guard block that exist in the project
# settings only while they differ from these values (so a session that never changed them is
# written as before); ``l2.block`` fills them in. Not shown in the UI.
GUARD_RESOLVED_DEFAULTS: Dict[str, Any] = {
    "exclude_resolved": True,
    "edge_ft": 3.0,
    "min_frac": 0.10,
}

DIAGNOSIS_DEFAULTS: Dict[str, Any] = {
    "min_n": 10,
    "bvw_cv_max": 0.20,
    "rw_low": 0.06,
    "contrast_low": 3.0,
    "vpyr_flag": 0.01,
    "pef_flag": 4.0,
    "qv_high": 0.30,
    "vsh_clay": 0.15,
    "dsw_clay": 0.10,
}

VARIABLE_MN_DEFAULTS: Dict[str, Any] = {
    "clip_m": [1.0, 4.0],
    "clip_n": [1.0, 4.0],
    "clip_warn_fraction": 0.05,
    "fit": {
        "min_points_per_param": 15,
        "min_phi_range": 0.05,
        "min_vsh_range": 0.10,
        "phi_window": [0.03, 0.60],
        "f_scale": 0.1,
        "max_implausible_fraction": 0.05,
    },
}

INVASION_DEFAULTS: Dict[str, Any] = {
    "rt_bounds": [0.05, 20000.0],
    "chunk": 20000,
    "max_iter": 40,
}

# Elastic-attribute screening switch (project level; the thresholds are ladder keys ``el_*``).
ELASTIC_DEFAULTS: Dict[str, Any] = {"enabled": False}

LRLC_DEFAULTS: Dict[str, Any] = {
    "enabled": False,
    "screening": {"use_gas_flag": True, "use_rs": True},
    "rt_cutoff": {"enabled": False},
    "movable": {"swirr_column": "SWIRR"},
    "pickett": PICKETT_DEFAULTS,
    "buckles": {"bvw_lines": [0.02, 0.04, 0.06, 0.08, 0.10]},
    "thomas_stieber": THOMAS_STIEBER_DEFAULTS,
    "pyrite": PYRITE_DEFAULTS,
    "qv": QV_DEFAULTS,
    "guard": GUARD_DEFAULTS,
    "diagnosis": DIAGNOSIS_DEFAULTS,
    "variable_mn": VARIABLE_MN_DEFAULTS,
    "invasion": INVASION_DEFAULTS,
    "elastic": ELASTIC_DEFAULTS,
    "params": {"default": {}, "zones": {}},
}

# Blocks that only drive Workbench plots: they never raise the session version.
WORKBENCH_ONLY = ("pickett", "buckles")

# Blocks added with session format 2.6 (laminated sands, minerals, Qv, guard, diagnosis).
L2_BLOCKS = ("thomas_stieber", "pyrite", "qv", "guard", "diagnosis")

# Blocks added with session format 2.7 (variable m/n, radial invasion).
L3_BLOCKS = ("variable_mn", "invasion")

# Blocks added with session format 2.8 (elastic-attribute screening switch).
L4_BLOCKS = ("elastic",)

# Inclusive (low, high) for the numeric keys of the setting blocks; a stored value outside
# falls back to the default.
BLOCK_RANGES: Dict[str, Dict[str, Tuple[float, float]]] = {
    "thomas_stieber": {
        "clean_vsh": (0.01, 0.15), "clean_pct": (50.0, 99.0), "clean_min_n": (5, 1000),
        "shale_vsh": (0.5, 0.99), "shale_min_n": (3, 1000), "class_share": (0.05, 0.45),
        "class_tol": (0.0, 0.15), "class_vsh_min": (0.0, 0.5), "class_vsh_max": (0.5, 1.0),
    },
    "pyrite": {
        "u_fluid": (0.0, 2.0), "pef_max": (5.0, 100.0), "neg_tol": (0.0, 0.1),
        "vpyr_max": (0.01, 0.5),
    },
    "qv": {
        "phi_min": (0.0, 0.2), "qv_max": (0.1, 20.0), "pair_tol_ft": (0.0, 5.0),
        "min_pairs": (2, 1000),
    },
    "guard": {"vlam_share": (0.1, 0.95), "min_vlam": (0.0, 0.5), "vsh_min": (0.0, 0.5),
              "edge_ft": (0.0, 10.0), "min_frac": (0.0, 0.5)},
    "diagnosis": {
        "min_n": (1, 10000), "bvw_cv_max": (0.0, 2.0), "rw_low": (0.001, 10.0),
        "contrast_low": (1.0, 100.0), "vpyr_flag": (0.0, 0.5), "pef_flag": (0.0, 20.0),
        "qv_high": (0.0, 20.0), "vsh_clay": (0.0, 1.0), "dsw_clay": (0.0, 1.0),
    },
    "variable_mn": {"clip_warn_fraction": (0.0, 1.0)},
    "variable_mn.fit": {
        "min_points_per_param": (3, 1000), "min_phi_range": (0.0, 0.5),
        "min_vsh_range": (0.0, 1.0), "f_scale": (0.001, 5.0),
        "max_implausible_fraction": (0.0, 1.0),
    },
    "invasion": {"chunk": (1000, 10000000), "max_iter": (5, 500)},
}

# Two-element blocks keys: (lowest allowed low, highest allowed high) of ``[lo, hi]`` with
# lo < hi. Anything else falls back to the default.
BLOCK_PAIRS: Dict[str, Dict[str, Tuple[float, float]]] = {
    "variable_mn": {"clip_m": (0.5, 6.0), "clip_n": (0.5, 6.0)},
    "variable_mn.fit": {"phi_window": (0.0, 1.0)},
    "invasion": {"rt_bounds": (1e-3, 1e6)},
}

LRLC_PARAM_DEFAULTS: Dict[str, Any] = {
    "rt_steps": [],
    "rt_fallback": "nan",
    "screen_rt_max": 5.0,
    "screen_contrast_max": 2.0,
    "screen_min_score": 5,
    "cut_sw_target": None,
    "movable_tol": 0.05,
    # Thomas-Stieber end-points and the Vlam the laminated step reads (None = not applied).
    "phi_max": None,
    "phi_sh": None,
    "vlam_source": "ts",
    "vlam_const": 0.0,
    # Laminated-sand Rt (Hagiwara) and the sensitivity limits shared with the pyrite step.
    "hag_vsh_max": 0.80,
    "s_warn": 0.80,
    "s_invalid": 0.95,
    "sw_basis": "auto",
    # Pyrite volume and correction (None = the zone's rho_matrix / rho_shale).
    "pyr_method": "manual",
    "pyr_vpyr": 0.0,
    "pyr_rho": 4.99,
    "pyr_pef": 16.97,
    "ma_rho": None,
    "ma_pef": 1.81,
    "sh_rho": None,
    # Average shale Pe 3.42 b/e (effective Z 14.07, density 2.65 g/cc) from the standard
    # mineral tables; real shales read about 3 to 3.5, higher with iron-bearing minerals.
    "sh_pef": 3.42,
    "pyr_f": 0.0,
    "pyr_rpy": 0.01,
    # Qv estimate for Waxman-Smits (None = the zone's rho_matrix).
    "qv_source": "manual",
    "cec_shale": 25.0,
    "qv_rho_g": None,
    # Variable m and n: per-sample exponents from porosity and shale volume.
    "mn_mode": "scalar",
    "m_model": "formula",
    "m_coef": [2.15, 0.0, 0.0, 0.0],
    "shell_confirm": False,
    "n_model": "constant",
    "n_coef": [2.0, 0.0],
    "phi_source": "phie",
    # Radial invasion correction (None for inv_r50 = the radii of the tool preset).
    "inv_tool": "generic_induction",
    "inv_r50": None,
    "inv_p": 2.5,
    "inv_rxo_mode": "fixed",
    "inv_di_min": 8.0,
    "inv_di_max": 120.0,
    "inv_min_contrast": 1.15,
    "inv_max_rms": 0.15,
    # Mud-filtrate resistivity (None = not set) at the temperature it was measured.
    "rmf": None,
    "rmf_temp": 75.0,
    # Rt deconvolution (chain step ``decon``); every key but the last two is a well-only key.
    "dec_hires_source": "auto",
    "dec_tool": "custom",
    "dec_fwhm_ft": 4.0,
    "dec_response": "gaussian",
    "dec_doll_spacing_ft": 3.333,
    "dec_smooth_ft": 0.5,
    "dec_edge_k": 4.0,
    "dec_min_contrast": 0.05,
    "dec_min_bed_ft": None,
    "dec_window_ft": 200.0,
    "dec_overlap_ft": 25.0,
    "dec_solver": "lsq",
    "dec_lambda": None,
    "dec_noise_rel": 0.03,
    "dec_mult_max_iter": 100,
    "dec_output": "blocky",
    "dec_max_ratio": 10.0,
    "dec_misfit_warn": None,          # None: automatic, 2 x dec_noise_rel
    "dec_edits": {"add": [], "remove": []},
    "dec_edit_tol_ft": 1.0,
    # Elastic-attribute screening thresholds (design defaults).
    "el_baseline_mode": "rolling",
    "el_shale_window_ft": 100.0,
    "el_shale_min_n": 10,
    "el_vsh_shale": 0.7,
    "el_shale_interval": None,
    "el_sw_wet": 0.9,
    "el_wet_interval": None,
    "el_trend_scope": "well",
    "el_min_wet_n": 30,
    "el_min_phi_span": 0.04,
    "el_ai_drop": 0.05,
    "el_vpvs_drop": 0.03,
    "el_mode": "both",
}

RT_FALLBACKS = ("nan", "previous")

# String-valued ladder keys and their allowed values.
LRLC_CHOICES: Dict[str, Tuple[str, ...]] = {
    "rt_fallback": RT_FALLBACKS,
    "vlam_source": ("ts", "constant"),
    "sw_basis": ("auto", "sand", "bulk"),
    "pyr_method": ("manual", "rhob_pef"),
    "qv_source": ("manual", "estimate"),
    "mn_mode": ("scalar", "curve"),
    "m_model": ("formula", "shell"),
    "n_model": ("constant", "vsh"),
    "phi_source": ("phie", "phit"),
    "inv_tool": ("generic_induction", "generic_laterolog", "custom"),
    "inv_rxo_mode": ("fixed", "ignore"),
    "dec_hires_source": ("auto", "HIRES", "RXO", "RHOB", "GR"),
    "dec_tool": ("array_induction_1ft", "array_induction_2ft", "array_induction_4ft",
                 "laterolog_deep_2ft", "dual_induction_deep_8ft", "custom"),
    "dec_response": ("gaussian", "doll"),
    "dec_solver": ("lsq", "mult"),
    "dec_output": ("blocky", "residual"),
    "el_baseline_mode": ("rolling", "zone", "window"),
    "el_trend_scope": ("well", "zone"),
    "el_mode": ("both", "ai", "vpvs"),
}

# Integer ladder keys (a whole number inside the range).
LRLC_INTS = ("screen_min_score", "dec_mult_max_iter", "el_shale_min_n", "el_min_wet_n")

# Depth-interval ladder keys: ``None`` or ``[top, bottom]`` in ft with top < bottom.
LRLC_INTERVALS = ("el_shale_interval", "el_wet_interval")

# Boolean ladder keys.
LRLC_BOOLS = ("shell_confirm",)

# List-valued ladder keys: one inclusive (low, high) per element.
LRLC_LISTS: Dict[str, Tuple[Tuple[float, float], ...]] = {
    "m_coef": ((0.5, 5.0), (-10.0, 10.0), (-3.0, 3.0), (-0.5, 0.5)),
    "n_coef": ((1.0, 4.0), (-3.0, 3.0)),
}

# Radii (in) that ``inv_r50`` may hold, one per tool of the radial step.
INV_R50_KEYS = ("deep", "medium", "shallow")
INV_R50_RANGE = (2.0, 400.0)

# Numeric ladder keys that also accept None.
LRLC_NULLABLE = ("cut_sw_target", "phi_max", "phi_sh", "ma_rho", "sh_rho", "qv_rho_g",
                 "rmf", "inv_r50", "dec_min_bed_ft", "dec_lambda", "dec_misfit_warn") + LRLC_INTERVALS

# Ladder keys added with session format 2.6.
L2_PARAM_KEYS = (
    "phi_max", "phi_sh", "vlam_source", "vlam_const", "hag_vsh_max", "s_warn", "s_invalid",
    "sw_basis", "pyr_method", "pyr_vpyr", "pyr_rho", "pyr_pef", "ma_rho", "ma_pef", "sh_rho",
    "sh_pef", "pyr_f", "pyr_rpy", "qv_source", "cec_shale", "qv_rho_g",
)
# Ladder keys added with session format 2.7.
L3_PARAM_KEYS = (
    "mn_mode", "m_model", "m_coef", "shell_confirm", "n_model", "n_coef", "phi_source",
    "inv_tool", "inv_r50", "inv_p", "inv_rxo_mode", "inv_di_min", "inv_di_max",
    "inv_min_contrast", "inv_max_rms", "rmf", "rmf_temp",
)
# Ladder keys added with session format 2.8 (deconvolution and elastic screening).
L4_PARAM_KEYS = tuple(k for k in LRLC_PARAM_DEFAULTS if k.startswith(("dec_", "el_")))
# Keys that describe the tool, the logging run or the well rather than a zone: read at the well
# default at every zone (one convolution stays continuous across zone boundaries).
WELL_ONLY_KEYS = tuple(k for k in L4_PARAM_KEYS if k not in (
    "dec_max_ratio", "dec_misfit_warn", "el_shale_interval", "el_sw_wet", "el_ai_drop",
    "el_vpvs_drop"))
# Chain steps added with session format 2.6.
L2_STEPS = ("laminated", "pyrite")

# Inclusive (low, high) for the numeric keys. Cross-key rules (phi_sh < phi_max - 0.02,
# s_warn < s_invalid) are checked where the values are used, not here.
LRLC_RANGES: Dict[str, Tuple[float, float]] = {
    "screen_rt_max": (0.2, 100.0),
    "screen_contrast_max": (0.5, 50.0),
    "screen_min_score": (3, 6),
    "cut_sw_target": (0.05, 0.95),
    "movable_tol": (0.0, 0.30),
    "phi_max": (0.10, 0.45),
    "phi_sh": (0.0, 0.40),
    "vlam_const": (0.0, 0.9),
    "hag_vsh_max": (0.5, 0.99),
    "s_warn": (0.5, 0.99),
    "s_invalid": (0.5, 0.99),
    "pyr_vpyr": (0.0, 0.25),
    "pyr_rho": (3.0, 6.0),
    "pyr_pef": (5.0, 25.0),
    "ma_rho": (2.0, 3.2),
    "ma_pef": (0.0, 10.0),
    "sh_rho": (1.8, 3.2),
    "sh_pef": (0.0, 10.0),
    "pyr_f": (0.0, 1.0),
    "pyr_rpy": (1e-5, 10.0),
    "cec_shale": (1.0, 150.0),
    "qv_rho_g": (2.0, 3.2),
    "inv_p": (1.0, 6.0),
    "inv_di_min": (4.0, 60.0),
    "inv_di_max": (4.0, 300.0),
    "inv_min_contrast": (1.01, 3.0),
    "inv_max_rms": (0.01, 1.0),
    "rmf": (0.005, 20.0),
    "rmf_temp": (32.0, 400.0),
    "dec_fwhm_ft": (0.5, 20.0),
    "dec_doll_spacing_ft": (0.5, 20.0),
    "dec_smooth_ft": (0.1, 5.0),
    "dec_edge_k": (2.0, 10.0),
    "dec_min_contrast": (0.01, 1.0),
    "dec_min_bed_ft": (0.25, 20.0),
    "dec_window_ft": (50.0, 1000.0),
    "dec_overlap_ft": (5.0, 200.0),
    "dec_lambda": (1e-6, 10.0),
    "dec_noise_rel": (0.005, 0.2),
    "dec_mult_max_iter": (5, 500),
    "dec_max_ratio": (2.0, 100.0),
    "dec_misfit_warn": (0.02, 1.0),
    "dec_edit_tol_ft": (0.25, 5.0),
    "el_shale_window_ft": (20.0, 1000.0),
    "el_shale_min_n": (3, 100),
    "el_vsh_shale": (0.5, 1.0),
    "el_sw_wet": (0.5, 1.0),
    "el_min_wet_n": (10, 1000),
    "el_min_phi_span": (0.01, 0.2),
    "el_ai_drop": (0.005, 0.5),
    "el_vpvs_drop": (0.005, 0.5),
}

SWIRR_COLUMNS = ("SWIRR", "SWIRR_BUCKLES", "SWIRR_CLEANZONE", "SWIRR_STAT")


def lrlc_defaults() -> Dict[str, Any]:
    """A fresh deep copy of the defaults."""
    return copy.deepcopy(LRLC_DEFAULTS)


def _is_number(value) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


# ---------------------------------------------------------------------------
# Ladder parameters
# ---------------------------------------------------------------------------
def clean_param(key: str, value) -> Tuple[Any, bool]:
    """``(value, True)`` for a valid ladder value, else ``(None, False)``.

    Type and range checked; ``cut_sw_target`` also accepts ``None`` (the zone's own
    ``sw_cutoff``). Unknown keys are invalid.
    """
    if key not in LRLC_PARAM_DEFAULTS:
        return None, False
    if key == "rt_steps":
        if isinstance(value, (list, tuple)) and all(isinstance(s, str) for s in value):
            return list(value), True
        return None, False
    if key in LRLC_CHOICES:
        if isinstance(value, str) and value in LRLC_CHOICES[key]:
            return value, True
        return None, False
    if key in LRLC_NULLABLE and value is None:
        return None, True
    if key == "dec_edits":
        return _clean_edits(value)
    if key in LRLC_INTERVALS:
        if (isinstance(value, (list, tuple)) and len(value) == 2 and all(_is_number(x) for x in value)
                and value[0] < value[1]):
            return [float(value[0]), float(value[1])], True
        return None, False
    if key in LRLC_BOOLS:
        return (value, True) if isinstance(value, bool) else (None, False)
    if key in LRLC_LISTS:
        bounds = LRLC_LISTS[key]
        if (isinstance(value, (list, tuple)) and len(value) == len(bounds)
                and all(_is_number(x) and lo <= x <= hi for x, (lo, hi) in zip(value, bounds))):
            return [float(x) for x in value], True
        return None, False
    if key == "inv_r50":
        lo, hi = INV_R50_RANGE
        if (isinstance(value, dict) and set(value) == set(INV_R50_KEYS)
                and all(_is_number(v) and lo <= v <= hi for v in value.values())):
            return {k: float(value[k]) for k in INV_R50_KEYS}, True
        return None, False
    if not _is_number(value):
        return None, False
    lo, hi = LRLC_RANGES[key]
    if key in LRLC_INTS:
        if float(value) != int(value):
            return None, False
        value = int(value)
    else:
        value = float(value)
    if value < lo or value > hi:
        return None, False
    return value, True


def _clean_edits(value) -> Tuple[Any, bool]:
    """``{"add": [ft...], "remove": [ft...]}`` from a stored deconvolution edit dict (else invalid)."""
    if not isinstance(value, dict):
        return None, False
    out: Dict[str, List[float]] = {}
    for name in ("add", "remove"):
        items = value.get(name, [])
        if not isinstance(items, (list, tuple)) or not all(_is_number(x) for x in items):
            return None, False
        out[name] = [float(x) for x in items]
    return out, True


def _clean_level(level) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    if isinstance(level, dict):
        for key, value in level.items():
            cleaned, ok = clean_param(str(key), value)
            if ok:
                out[str(key)] = cleaned
    return out


def clean_params(stored) -> Dict[str, Any]:
    """``{"default": {...}, "zones": {ZONE: {...}}}`` from stored data (invalid parts dropped).

    Always the full shape; empty zone levels are kept out.
    """
    out: Dict[str, Any] = {"default": {}, "zones": {}}
    if not isinstance(stored, dict):
        return out
    out["default"] = _clean_level(stored.get("default"))
    zones = stored.get("zones")
    if isinstance(zones, dict):
        for name, level in zones.items():
            zone = normalize_zone(name)
            cleaned = _clean_level(level)
            if zone and cleaned:
                out["zones"][zone] = cleaned
    return out


def clean_well_lrlc(stored) -> Dict[str, Any]:
    """A well's own ladder levels from stored data: ``{}`` when nothing valid is set."""
    params = clean_params(stored)
    if not params["default"] and not params["zones"]:
        return {}
    return params


def clean_curves(stored) -> Dict[str, Optional[str]]:
    """Auxiliary curve assignments: known roles only, value a non-empty string or ``None``."""
    out: Dict[str, Optional[str]] = {}
    if not isinstance(stored, dict):
        return out
    for role in AUX_ROLES + CURVE_MARKERS:
        if role not in stored:
            continue
        value = stored[role]
        if value is None:
            out[role] = None
        elif isinstance(value, str) and value:
            out[role] = value
    return out


# ---------------------------------------------------------------------------
# Project block
# ---------------------------------------------------------------------------
def _overlay(path: str, default: dict, value, block: dict) -> None:
    """Overlay the keys of ``default`` found in ``value`` onto ``block`` (tolerant, recursive)."""
    if not isinstance(value, dict):
        return
    for sub, sub_default in default.items():
        if sub not in value:
            continue
        v = value[sub]
        if isinstance(sub_default, dict):
            _overlay(f"{path}.{sub}", sub_default, v, block[sub])
        elif isinstance(sub_default, bool):
            if isinstance(v, bool):
                block[sub] = v
        elif isinstance(sub_default, list):
            if (isinstance(v, (list, tuple)) and v and all(_is_number(x) for x in v)):
                block[sub] = [float(x) for x in v]
        elif isinstance(sub_default, int):
            if _is_number(v) and float(v) == int(v) and int(v) >= 1:
                block[sub] = int(v)
        elif isinstance(sub_default, float):
            if _is_number(v):
                block[sub] = float(v)
        elif isinstance(sub_default, str):
            if isinstance(v, str) and v:
                block[sub] = v
    if path == "guard":
        for sub, sub_default in GUARD_RESOLVED_DEFAULTS.items():
            v = value.get(sub, sub_default)
            if isinstance(sub_default, bool):
                ok = isinstance(v, bool)
            else:
                ok = _is_number(v) and BLOCK_RANGES["guard"][sub][0] <= v <= BLOCK_RANGES["guard"][sub][1]
            if ok and v != sub_default:
                block[sub] = v if isinstance(v, bool) else float(v)
    for sub, (lo, hi) in BLOCK_RANGES.get(path, {}).items():
        if sub in block and not lo <= block[sub] <= hi:
            block[sub] = copy.deepcopy(default[sub])
    for sub, (lo, hi) in BLOCK_PAIRS.get(path, {}).items():
        pair = block[sub]
        if len(pair) != 2 or not (lo <= pair[0] < pair[1] <= hi):
            block[sub] = copy.deepcopy(default[sub])


def _merge_block(key: str, default, value, out) -> None:
    """Overlay one dict block of the project settings (tolerant)."""
    _overlay(key, default, value, out[key])
    if key == "pickett" and isinstance(value, dict):
        block = out[key]
        if block["phi_source"] not in PHI_SOURCES:
            block["phi_source"] = PICKETT_DEFAULTS["phi_source"]
        if block["color_by"] not in COLOR_BY:
            block["color_by"] = PICKETT_DEFAULTS["color_by"]
        if block["fit_mode"] not in FIT_MODES:
            block["fit_mode"] = PICKETT_DEFAULTS["fit_mode"]


def project_lrlc_defaults() -> Dict[str, Any]:
    """The LRLC settings of a project in the application: the screening is always on. It adds
    four diagnostic columns to a run and leaves Sw, pay and HCPV unchanged until a correction
    step is chosen, so there is no switch for it. ``lrlc_defaults`` (off) stays the default of
    the pipeline itself, for callers that pass no LRLC settings."""
    out = lrlc_defaults()
    out["enabled"] = True
    return out


def merge_lrlc(stored) -> Dict[str, Any]:
    """Defaults overlaid with the stored settings.

    Unknown keys are dropped and a value of the wrong type falls back to its default, so a
    session written by another version never breaks the load.
    """
    out = lrlc_defaults()
    if not isinstance(stored, dict):
        return out
    if isinstance(stored.get("enabled"), bool):
        out["enabled"] = stored["enabled"]
    for key in (("screening", "rt_cutoff", "movable", "pickett", "buckles") + L2_BLOCKS + L3_BLOCKS
                + L4_BLOCKS):
        _merge_block(key, LRLC_DEFAULTS[key], stored.get(key), out)
    out["params"] = clean_params(stored.get("params"))
    return out


def _non_empty(value) -> bool:
    if value is None:
        return False
    try:
        return len(value) > 0
    except TypeError:
        return bool(value)


def lrlc_in_use(project) -> bool:
    """True when the project holds LRLC content worth saving.

    That is any setting or ladder value differing from the defaults (excluding the
    Workbench-only ``pickett`` and ``buckles`` blocks), or any well with its own ladder levels
    or curve assignments. The screening being on is not content: it is always on in a project
    (v2.1), so a session that uses nothing else of LRLC stays readable by earlier releases.
    """
    lrlc = getattr(project, "lrlc", None) or {}
    defaults = lrlc_defaults()
    for key in defaults:
        if key in WORKBENCH_ONLY or key == "enabled":
            continue
        if key in lrlc and lrlc[key] != defaults[key]:
            return True
    try:
        wells = list(project)
    except TypeError:          # not a Project (a bare model in older callers)
        return False
    for ds in wells:
        if _non_empty(getattr(ds, "lrlc", None)) or _non_empty(getattr(ds, "lrlc_curves", None)):
            return True
    return False


def _levels_of(params):
    if not isinstance(params, dict):
        return []
    zones = params.get("zones") or {}
    return [params.get("default") or {}] + [z for z in zones.values() if isinstance(z, dict)]


def _level_uses_l2(level) -> bool:
    if any(key in level for key in L2_PARAM_KEYS):
        return True
    steps = level.get("rt_steps") or []
    return any(step in L2_STEPS for step in steps)


def lrlc_l2_configured(project) -> bool:
    """True when the project uses a setting of session format 2.6.

    That is a 2.6 setting block differing from its default (the guard on, its default, is
    not "configured"), a 2.6 ladder key or a ``laminated`` / ``pyrite`` step at any level,
    or a curve marked shoulder-bed corrected.
    """
    lrlc = getattr(project, "lrlc", None) or {}
    defaults = lrlc_defaults()
    for key in L2_BLOCKS:
        if key in lrlc and lrlc[key] != defaults[key]:
            return True
    if any(_level_uses_l2(level) for level in _levels_of(lrlc.get("params"))):
        return True
    try:
        wells = list(project)
    except TypeError:
        return False
    for ds in wells:
        if any(_level_uses_l2(level) for level in _levels_of(getattr(ds, "lrlc", None))):
            return True
        curves = getattr(ds, "lrlc_curves", None) or {}
        if any(curves.get(marker) for marker in L2_CURVE_MARKERS):
            return True
    return False


def _level_uses_l3(level) -> bool:
    if level.get("mn_mode") == "curve":
        return True
    if any(key in level for key in L3_PARAM_KEYS if key != "mn_mode"):
        return True
    return "invasion" in (level.get("rt_steps") or [])


def lrlc_l3_configured(project) -> bool:
    """True when the project uses a setting of session format 2.7.

    That is a variable m/n or invasion block differing from its default, a 2.7 ladder key
    (a zone in curve mode, an invasion tool or Rmf value) or the ``invasion`` step at any
    level.
    """
    lrlc = getattr(project, "lrlc", None) or {}
    defaults = lrlc_defaults()
    for key in L3_BLOCKS:
        if key in lrlc and lrlc[key] != defaults[key]:
            return True
    if any(_level_uses_l3(level) for level in _levels_of(lrlc.get("params"))):
        return True
    try:
        wells = list(project)
    except TypeError:
        return False
    return any(_level_uses_l3(level)
               for ds in wells for level in _levels_of(getattr(ds, "lrlc", None)))


def _level_uses_l4(level) -> bool:
    if any(key in level for key in L4_PARAM_KEYS):
        return True
    return "decon" in (level.get("rt_steps") or [])


def lrlc_l4_configured(project) -> bool:
    """True when the project uses a setting of session format 2.8.

    That is the elastic block differing from its default, a ``dec_*`` or ``el_*`` ladder key
    at any level, or the ``decon`` step at any level.
    """
    lrlc = getattr(project, "lrlc", None) or {}
    defaults = lrlc_defaults()
    for key in L4_BLOCKS:
        if key in lrlc and lrlc[key] != defaults[key]:
            return True
    if any(_level_uses_l4(level) for level in _levels_of(lrlc.get("params"))):
        return True
    try:
        wells = list(project)
    except TypeError:
        return False
    return any(_level_uses_l4(level)
               for ds in wells for level in _levels_of(getattr(ds, "lrlc", None)))


def lrlc_l5_configured(project) -> bool:
    """True when a well of the project marks its mapped RT as invasion corrected (session 2.9)."""
    try:
        wells = list(project)
    except TypeError:
        return False
    return any(any((getattr(ds, "lrlc_curves", None) or {}).get(marker)
                   for marker in L5_CURVE_MARKERS) for ds in wells)


def lrlc_l6_configured(project) -> bool:
    """True when a well marks its mapped RT as vertically enhanced (session 2.12)."""
    try:
        wells = list(project)
    except TypeError:
        return False
    return any(any((getattr(ds, "lrlc_curves", None) or {}).get(marker)
                   for marker in L6_CURVE_MARKERS) for ds in wells)


# ---------------------------------------------------------------------------
# Resolution
# ---------------------------------------------------------------------------
def _levels(params, zone):
    """``(default level, zone level)`` of one ``{"default", "zones"}`` store."""
    if not isinstance(params, dict):
        return {}, {}
    default = params.get("default") or {}
    zones = params.get("zones") or {}
    z = normalize_zone(zone) if zone is not None else None
    return default, (zones.get(z) or {} if z else {})


def resolve_lrlc_sources(project_params, well_params, zone) -> Dict[str, Tuple[Any, str]]:
    """``{key: (value, level)}`` for one zone, later levels winning per key."""
    out = {k: (copy.deepcopy(v), LEVEL_BUILTIN) for k, v in LRLC_PARAM_DEFAULTS.items()}
    p_default, p_zone = _levels(project_params, zone)
    w_default, w_zone = _levels(well_params, zone)
    for level_name, level in ((LEVEL_PROJECT_DEFAULT, p_default), (LEVEL_PROJECT_ZONE, p_zone),
                              (LEVEL_WELL_DEFAULT, w_default), (LEVEL_WELL_ZONE, w_zone)):
        for key, value in level.items():
            if key in out:
                out[key] = (copy.deepcopy(value), level_name)
    if zone is not None and (p_zone or w_zone):
        # A well-only key shows (and runs with) the well default at every zone.
        at_well = resolve_lrlc_sources(project_params, well_params, None)
        for key in WELL_ONLY_KEYS:
            out[key] = at_well[key]
    return out


def resolve_lrlc(project_params, well_params, zone) -> Dict[str, Any]:
    """The full ladder dict for one zone (a ``None`` or unknown zone gets the default levels)."""
    return {k: v for k, (v, _) in resolve_lrlc_sources(project_params, well_params, zone).items()}


def ladder_zones(project_params, well_params) -> List[str]:
    """Zone names that either ladder mentions, in first-seen order."""
    names: List[str] = []
    for params in (project_params, well_params):
        if isinstance(params, dict):
            for z in (params.get("zones") or {}):
                if z not in names:
                    names.append(z)
    return names
