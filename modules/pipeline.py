"""
Petrophysics analysis pipeline.

Pure, Qt-free entry point that turns a log DataFrame plus a plain parameter
dict into a results DataFrame and a summary dict. The GUI worker in
``services/analysis_service.py`` is a thin adapter around :func:`run_pipeline`;
Monte Carlo, ML, scripts, and tests call it directly.

Contract:
- ``data`` has a numeric ``DEPTH`` column in feet (see ADR 0010).
- ``params`` keys follow :data:`PARAM_DEFAULTS`; missing keys take defaults.
- Never imports PyQt6, directly or indirectly.
"""

from dataclasses import dataclass
from typing import Callable, Dict, NamedTuple, Optional, Tuple

import numpy as np
import pandas as pd

from modules.issue_codes import ISSUE_CODES, IssueLog  # noqa: F401  (re-exported)
from modules.las_utils import mask_nonpositive
from modules.conditioning import (
    BAD_HOLE_FLAG, USE_LABELS, changed_runs, depth_runs, despike_text, flags_from_block, rule_text,
    rules_not_applied, runs_text, uses_text)
from modules.lrlc import l2
from modules.lrlc.chain import DERIVES, MEASUREMENT_ONLY, apply_rt_chain, chain_active_anywhere
from modules.lrlc.config import LRLC_DEFAULTS, WELL_ONLY_KEYS
from modules.lrlc.decon_step import decon_needed
from modules.lrlc.elastic import elastic_screen
from modules.lrlc.invasion import invasion_count_issues, temperature_needed
from modules.lrlc.rt_cutoff import SwInputs
from modules.lrlc.stage import (
    LrlcRun, apply_lrlc_stage, build_aux, lrlc_summary, resolved_for, zone_keys_for)
from modules.lrlc.variable_mn import build_mn_curves, curve_percentiles, mn_issues
from modules.ml import RUN_INPUT_TYPES
from modules.ml.inputs import imputed_mask, input_flag as ml_input_flag
from modules.ml.run_report import ml_run_summary
from modules.param_scopes import (
    GR_MANUAL, OPTIONAL_SOURCE_PARAMS, PROJECT, PROJECT_ZONE, SPECS, UNZONED,
    ZONE_AUTO_MIN_FT, ZONE_AUTO_MIN_SAMPLES, arps_factor, flat_value, formation_temperature,
    juhasz_b, normalize_zone, resolve_tvd, tvd_mnemonic_is_subsea,
)
from modules.petrophysics import PetrophysicsCalculator, depth_increments, pay_summary
from modules.rock_typing import (
    apply_rock_types, rock_type_rows, rock_types_zone_scoped, rock_typing_unavailable)
from modules.shf_stage import compare_stats
from modules.shf_stage import (
    apply_shf, fluids_at_defaults, fluids_default_issue, merge_counts,
    new_counts, pay_refused_for, perm_from_resistivity, perm_from_resistivity_text,
    shf_count_issues, shf_summary, zone_series)
from modules.shale_estimation import SHALE_PARAMS, estimate_shale_point, is_estimate
from modules.statistics_utils import (
    gr_baseline_from_series,
    MIN_GR_SEPARATION, StatisticsUtils, get_default_matrix_parameters,
)

ProgressFn = Callable[[str, int], None]

# A zone's own GR P95 is its shale line only if it reaches this fraction of the
# way from the well's GRmin to its GRmax; below it the zone has no shale.
ZONE_SHALE_REACH = 0.75

# Hierarchical Swirr limit counts (floor, 0.60) are a warning only above this share
# of the samples that have a Swirr; below it they are info. Samples limited to the
# measured Sw are always info.
SWIRR_COUNT_SHARE = 0.10

# Analysis parameters read by the pipeline, with the defaults the GUI ships.
# Keys match the AppModel attribute names and the session-file fields.
PARAM_DEFAULTS: Dict[str, object] = {
    "analysis_mode": "Whole Well",
    "selected_formations": [],
    "vsh_baseline_method": "Statistically (Auto)",
    "gr_min_manual": 20.0,
    "gr_max_manual": 120.0,
    "vsh_methods": ["Linear"],
    "vsh_primary_method": None,     # None: the first of vsh_methods
    "rho_matrix": 2.65,
    "dt_matrix": 55.5,
    "nphi_matrix": None,
    "rho_fluid": 1.0,
    "dt_fluid": 189.0,
    "rho_shale": 2.45,
    "dt_shale": 100.0,
    "nphi_shale": 0.35,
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
    "gas_correction_enabled": False,
    "gas_nphi_factor": 0.30,
    "gas_rhob_factor": 0.15,
    "gas_crossover_min": 0.02,
    "gas_vsh_max": 0.40,
    # PHIT and PHIE_DN from PHID and PHIN: "Average" or "RMS" (RMS on gas-flagged samples).
    "dn_combination": "Average",
    # Formation temperature (degF, degF/100 ft) and the Arps correction of Rw.
    "temp_correction": False,
    "surface_temp": 80.0,
    "temp_gradient": 1.5,
    "rw_ref_temp": 75.0,
    # Datum depth d0 (ft) at which surface_temp applies, on the TVD axis.
    "temp_datum_depth": 0.0,
    # Temperature (degF) at which a manual Rsh was read; None = not corrected.
    "rsh_ref_temp": None,
    # Waxman-Smits B from temperature (Juhasz 1981) instead of the entered B.
    "ws_b_auto": False,
    # Rock typing (inert until the feature is switched on).
    "rock_typing_enabled": False,
    "rock_types": None,
    "rock_core": None,
    "perm_primary": "Timur",
    "rt_log_perm": "Timur",
}

# ``summary["param_sources"]`` key for the well-level parameters.
WELL_SOURCES_KEY = "(well)"

VSH_METHOD_MAP = {
    "Linear": "linear",
    "Larionov Tertiary": "larionov_tertiary",
    "Larionov Older": "larionov_older",
}

VSH_COLUMN_MAP = {
    "linear": "VSH_LINEAR",
    "larionov_tertiary": "VSH_LARIO_TERT",
    "larionov_older": "VSH_LARIO_OLD",
}

SW_COLUMN_MAP = {
    "Archie": "SW_ARCHIE",
    "Indonesian": "SW_INDO",
    "Simandoux": "SW_SIMAN",
    "Waxman-Smits": "SW_WS",
    "Dual-Water": "SW_DW",
}

SWIRR_METHOD_MAP = {
    "Buckles Number": ["buckles"],
    "Clean Zone": ["clean_zone"],
    "Statistical": ["statistical"],
    "All Methods": ["buckles", "clean_zone", "statistical"],
}


class PipelineError(ValueError):
    """Raised for input conditions that make an analysis impossible."""


def resolve_nphi_matrix(params: Dict) -> float:
    """Explicit ``nphi_matrix`` wins; otherwise derive it from the lithology preset."""
    configured = params.get("nphi_matrix")
    if configured is not None:
        return configured
    preset = str(params.get("lithology_preset", "sandstone")).lower()
    if "dolomite" in preset:
        lithology = "dolomite"
    elif "carbonate" in preset or "limestone" in preset:
        lithology = "limestone"
    else:
        lithology = "sandstone"
    return get_default_matrix_parameters(lithology)["nphi_matrix"]


def resolve_vsh_primary(vsh_methods, stored=None) -> Optional[str]:
    """The primary Vsh method (UI name): the stored one if still selected, else the first.

    ``stored`` is ``vsh_primary_method`` (``None`` by default). Returns ``None``
    only when no method is selected.
    """
    names = list(vsh_methods or [])
    if stored is not None and stored in names:
        return stored
    return names[0] if names else None


def vsh_reference(calc: PetrophysicsCalculator, methods, data: pd.DataFrame, gr_curve: str,
                  primary: Optional[str] = None):
    """Return the VSH series used for shale masking and its label.

    ``methods`` are the calculated method keys; the reference is the column of
    ``primary`` (a key, default the first of ``methods``). The other selected
    methods stay in the results as comparison curves.
    """
    method = primary if primary in methods else (methods[0] if methods else "linear")
    key = VSH_COLUMN_MAP.get(method, "VSH_LINEAR")
    vsh_ref = calc.results.get(
        key,
        calc.results.get("VSH", pd.Series(0.5, index=data.index)),
    )
    return vsh_ref, method


def _has(curve: Optional[str], data: pd.DataFrame) -> bool:
    return bool(curve and curve != "None" and curve in data.columns)


AUTO_UNAVAILABLE = "manual (auto estimate unavailable)"


def _compute_vsh(calc, stats_util, data, curve_mapping, p, warnings):
    """GR baseline and reference VSH, shared by the pipeline and Rw/Rsh estimation.

    Also sets the ``VSH`` result column to the series used downstream (with
    several methods that is the row-wise maximum, not the first method).
    """
    gr_curve = curve_mapping.get("GR", "GR")
    has_gr = _has(gr_curve, data)
    if p["vsh_baseline_method"] == "Custom (Manual)":
        gr_min, gr_max = p["gr_min_manual"], p["gr_max_manual"]
    elif has_gr and p.get("ml") and imputed_mask(data, p, ("GR",)) is not None:
        gr_min, gr_max = gr_baseline_from_series(_measured_gr(data, gr_curve, p))
    elif has_gr:
        gr_min, gr_max = stats_util.estimate_gr_baseline(gr_curve)
    else:
        gr_min, gr_max = 20, 120

    vsh_selected = p["vsh_methods"] or ["Linear"]
    methods_to_calc = [VSH_METHOD_MAP[m] for m in vsh_selected if m in VSH_METHOD_MAP] or ["linear"]
    primary = VSH_METHOD_MAP.get(resolve_vsh_primary(vsh_selected, p.get("vsh_primary_method")))

    if has_gr:
        calc.calculate_all_vshale(gr_curve, gr_min, gr_max, methods_to_calc)
        vsh, _ = vsh_reference(calc, methods_to_calc, data, gr_curve, primary)
        calc.results["VSH"] = vsh
    else:
        vsh = pd.Series([0.3] * len(data), index=data.index)
        calc.results["VSH"] = vsh
        warnings.add("VSH_DEFAULTED", "VSH defaulted to 0.3 because no GR curve was available.")
    return vsh, gr_min, gr_max

# ---------------------------------------------------------------------------
# Samples with a modelled input (ML fills): what may read them
# ---------------------------------------------------------------------------

_SHALE_CURVE = {"rho_shale": "RHOB", "nphi_shale": "NPHI", "dt_shale": "DT"}


def _ml_note(p, name, mask, index) -> None:
    """Record the samples a consumer left out because an input there is modelled."""
    store = p.get("_ml_masked")
    if store is None or mask is None:
        return
    mask = np.asarray(mask, dtype=bool)
    if mask.any():
        store.setdefault(name, set()).update(np.asarray(index)[mask].tolist())


def _ml_calc(calc, data, p):
    """Tell ``calc`` which samples have a modelled input. No-op for a run without a fill."""
    if p.get("ml"):
        calc.detect_exclude = imputed_mask(data, p, ("NPHI", "RHOB"))
        calc.estimate_exclude = imputed_mask(data, p)
    calc.bad_hole = _bad_mask(p, data.index)
    return calc


# ---------------------------------------------------------------------------
# Bad hole (modules.conditioning): a flag, and optionally samples the statistics leave out
# ---------------------------------------------------------------------------
def _bad_hole_setup(data, p, labels):
    """Flag ``data`` with the well's bad-hole rule; None for a run without one.

    When the rule excludes, ``p["_bad_hole"]`` holds the flagged rows for the shale point, the
    automatic Rw and the Swirr estimates, and collects what each left out. The GR baseline and
    Rsh keep every sample: washouts sit in shale, and a shale line without shale is wrong. The
    results of the flagged samples themselves do not change.
    """
    block = (p.get("conditioning") or {}).get("bad_hole")
    if not block:
        return None
    found = flags_from_block(data, block, labels)
    if block.get("exclude"):
        p["_bad_hole"] = {"mask": pd.Series(found.flag, index=data.index), "rows": []}
    return found


def bad_hole_mask(data, conditioning, formation_tops=None) -> Optional[pd.Series]:
    """The rows of ``data`` that the statistics of a well leave out; None when they keep all.

    ``conditioning`` is ``modules.conditioning.run_block`` of the well.
    """
    p = {"conditioning": conditioning}
    _bad_hole_setup(data, p, None if formation_tops is None
                    else assign_zones(data["DEPTH"], formation_tops)[0])
    return p["_bad_hole"]["mask"] if "_bad_hole" in p else None


def _bad_mask(p, index) -> Optional[np.ndarray]:
    """True per row of ``index`` that a statistic leaves out; None when there is none."""
    store = p.get("_bad_hole")
    if store is None:
        return None
    mask = store["mask"].reindex(index, fill_value=False).to_numpy(dtype=bool)
    return mask if mask.any() else None


def _bad_row(p, row: Dict) -> None:
    """Record what one estimate left out: use, excluded, used, needed and short (too few left)."""
    store = p.get("_bad_hole")
    if store is not None and row["excluded"]:
        store["rows"].append({"zone": p.get("_zone"), **row})


def _bad_shale_row(p, estimate) -> None:
    excluded = (estimate or {}).get("bad_hole_excluded", 0)
    used, needed = (estimate or {}).get("shale_points_after", 0), int(p.get("shale_min_points", 50))
    _bad_row(p, {"use": "shale_point", "excluded": excluded, "used": used, "needed": needed,
                 "short": used < needed <= used + excluded})


def _bad_hole_short(p, warnings) -> None:
    """Warn for each estimate that had enough samples before the bad hole was left out."""
    for row in (p.get("_bad_hole") or {}).get("rows", ()):
        if row["short"]:
            zone = f" in {row['zone']}" if row["zone"] else ""
            warnings.add(
                "BAD_HOLE_TOO_FEW",
                f"{USE_LABELS[row['use']][0].upper()}{USE_LABELS[row['use']][1:]}{zone}: "
                f"{row['excluded']} samples excluded as bad hole, leaving {row['used']} usable "
                f"({row['needed']} needed); the fallback value was used. Widen the bad-hole limits "
                "or turn the exclusion off.")


def _conditioning_summary(p, data, found, results, warnings) -> dict:
    """``summary["conditioning"]`` and its issues for one run."""
    block, out = p["conditioning"], {}
    if found is not None:
        rule = block["bad_hole"]
        rows = (p.get("_bad_hole") or {}).get("rows", [])
        pay = (np.asarray(results["NET_PAY_FLAG"]).astype(bool)
               if "NET_PAY_FLAG" in results.columns else np.zeros(len(data), dtype=bool))
        n, flagged = len(data), int(found.flag.sum())
        out["bad_hole"] = {
            "rule": rule_text(rule), "samples": n, "flagged": flagged,
            "by_caliper": int(found.by_caliper.sum()), "by_drho": int(found.by_drho.sum()),
            "unchecked": int(found.unchecked.sum()), "net_pay_samples": int(pay.sum()),
            "net_pay_flagged": int((pay & found.flag).sum()), "exclude": bool(rule.get("exclude")),
            "excluded": [dict(r) for r in rows],
            "intervals": runs_text(depth_runs(data["DEPTH"], found.flag))}
        reasons = rules_not_applied(data, rule)
        usable = (rule.get("caliper_on", False) + rule.get("drho_on", False)) > len(reasons)
        for text in reasons:
            warnings.add("BAD_HOLE_RULE_OFF", text, severity="info" if usable else "warning")
        if usable:
            row = out["bad_hole"]
            text = (f"{flagged} of {n} samples are flagged as bad hole ({row['rule']}; caliper "
                    f"{row['by_caliper']}, DRHO {row['by_drho']}), {row['net_pay_flagged']} of "
                    f"{row['net_pay_samples']} net-pay samples among them.")
            if row["unchecked"]:
                text += f" {row['unchecked']} samples have no value to check."
            warnings.add("BAD_HOLE_FLAGGED", text)
        if rows:
            warnings.add("BAD_HOLE_EXCLUDED",
                         "Samples left out as bad hole: " + uses_text(rows) + ".")
        _bad_hole_short(p, warnings)
    spikes = []
    for entry in block.get("despike") or []:
        if entry["name"] in data.columns and entry["curve"] in data.columns:
            runs = changed_runs(data, entry)
            spikes.append({"name": entry["name"], "curve": entry["curve"],
                           "text": despike_text(entry), "changed": sum(r[2] for r in runs),
                           "intervals": runs_text(runs)})
    if spikes:
        out["despike"] = spikes
    return out


def _measured_frame(data, curve_mapping, p, names, consumer="shale_point"):
    """``data`` as a well-level estimator reads it: filled curves blanked where they are modelled.

    ``names`` are the shale-point parameters being estimated; the count recorded is of the
    samples where one of their curves is modelled. Returns ``data`` itself without a fill.
    """
    if not p.get("ml"):
        return data
    any_mask = imputed_mask(data, p)
    if any_mask is None:
        return data
    frame = data.copy()
    for ctype in RUN_INPUT_TYPES:              # a modelled GR does not pick the shale samples
        mask = imputed_mask(data, p, (ctype,))
        column = curve_mapping.get(ctype)
        if mask is not None and column in frame.columns:
            frame.loc[mask, column] = np.nan
    wanted = [_SHALE_CURVE[n] for n in names if n in _SHALE_CURVE]
    _ml_note(p, consumer, imputed_mask(data, p, wanted + ["GR"]), data.index)
    return frame


def _measured_gr(data, gr_curve, p) -> pd.Series:
    """The GR a baseline is estimated from: NaN where GR is modelled (recorded as left out)."""
    gr = data[gr_curve]
    mask = imputed_mask(data, p, ("GR",)) if p.get("ml") else None
    if mask is None:
        return gr
    _ml_note(p, "gr_baseline", mask, data.index)
    return gr.mask(mask)


def _shale_auto_names(p):
    """Shale-point parameters in AUTO mode for the scope resolved into ``p``."""
    auto = p.get("shale_auto") or ()
    return [n for n in SHALE_PARAMS if n in auto]


def _resolve_shale_auto(data, curve_mapping, p, gr_min, gr_max, warnings):
    """Fill the AUTO shale-point parameters of ``p`` from ``data`` (in place).

    The estimator runs once on the scope's samples with that scope's GR
    baseline. Returns the names whose estimate is unavailable; those keep the
    entered (project) value.
    """
    names = _shale_auto_names(p)
    if not names:
        return []
    estimate = estimate_shale_point(_measured_frame(data, curve_mapping, p, names),
                                    curve_mapping, p, gr_min, gr_max,
                                    exclude=_bad_mask(p, data.index))
    _bad_shale_row(p, estimate)
    if not is_estimate(estimate):
        warnings.add(
            "SHALE_POINT_UNAVAILABLE",
            "Shale point could not be estimated automatically "
            f"({estimate.get('vsh_method_used', 'no estimate')}); using the entered values."
        )
        return names
    for name in names:
        p[name] = estimate[name]
    return []


def _compute_porosity(calc, vsh, data, curve_mapping, p, warnings, only=None):
    """Density, neutron and sonic porosity, PHIT and PHIE (results land in ``calc``).

    ``only`` repeats the calculation on a ``calc`` that already holds one: just that PHIE method
    runs, and the sonic porosity and the NPHI unit check are not repeated (Monte Carlo).
    """
    rhob_curve = curve_mapping.get("RHOB", "RHOB")
    nphi_curve = curve_mapping.get("NPHI", "NPHI")
    dt_curve = curve_mapping.get("DT", "DT")
    has_density = _has(rhob_curve, data)
    has_neutron = _has(nphi_curve, data)
    has_sonic = _has(dt_curve, data)
    rho_matrix, rho_fluid = p["rho_matrix"], p["rho_fluid"]
    dt_matrix, dt_fluid = p["dt_matrix"], p["dt_fluid"]

    if only is None and has_neutron and data[nphi_curve].median() > 1.0:
        warnings.add(
            "NPHI_PERCENT",
            f"NPHI curve {nphi_curve} has a median above 1.0; it looks like percent, "
            "not fractional porosity (v/v). Porosity and Sw results will be wrong."
        )

    if has_density:
        calc.calculate_porosity_density(rhob_curve, rho_matrix, rho_fluid)
    if has_neutron:
        calc.calculate_porosity_neutron(nphi_curve, resolve_nphi_matrix(p))
    if has_sonic and only is None:
        calc.calculate_porosity_sonic(dt_curve, dt_matrix, dt_fluid)
    # Gas samples are flagged whenever the correction is on, whatever the primary
    # PHIE method; PHIT then uses RMS there (Gaymard-Poupon).
    gas_flag = None
    if p["gas_correction_enabled"] and has_density and has_neutron:
        gas_flag = calc.calculate_gas_flag(vsh, p["gas_crossover_min"], p["gas_vsh_max"])
        _ml_note(p, "gas_flag", calc.detect_exclude, data.index)
    if has_density or has_neutron or has_sonic:
        calc.calculate_phit_neutron_density(
            dn_combination=p["dn_combination"], gas_flag=gas_flag
        )
    else:
        warnings.add(
            "PHIT_UNAVAILABLE",
            "PHIT was not calculated because no RHOB, NPHI or DT curve was available.")

    calc.calculate_all_phie(
        vsh=vsh,
        nphi_shale=p["nphi_shale"],
        rhob_shale=p["rho_shale"],
        dt_shale=p["dt_shale"],
        rho_matrix=rho_matrix,
        rho_fluid=rho_fluid,
        dt_matrix=dt_matrix,
        dt_fluid=dt_fluid,
        gas_correction=p["gas_correction_enabled"],
        gas_nphi_factor=p["gas_nphi_factor"],
        gas_rhob_factor=p["gas_rhob_factor"],
        primary_method=p["primary_phie_method"],
        nphi_matrix=resolve_nphi_matrix(p),
        dn_combination=p["dn_combination"],
        gas_crossover_min=p["gas_crossover_min"],
        gas_vsh_max=p["gas_vsh_max"],
        only=only,
    )
    partial = getattr(calc, "phie_partial", None)
    if partial is not None:
        method, fraction = partial
        if method is None:
            warnings.add("PHIE_NO_VALID",
                         "PHIE has no valid samples: no porosity method produced a value, "
                         "so Sw, pay and HCPV are NaN.")
        else:
            warnings.add(
                "PHIE_SUBSTITUTED",
                f"PHIE from {method} covers {fraction * 100:.0f} % of the samples; the rest "
                "have no porosity and are excluded from pay and HCPV")


@dataclass
class TemperatureContext:
    """Formation temperature per sample and what it was computed from."""

    temp: pd.Series                      # degF per sample
    factor: Optional[pd.Series]          # Arps Rw(T)/Rw(T_ref); None unless temp_correction
    source: Dict                         # recorded in summary["temperature"]
    tvd: Optional[pd.Series] = None      # ft per sample, what ``temp`` was computed from


def _tvd_source(data: pd.DataFrame, p: Dict, curve_mapping: Optional[Dict] = None,
                noun: str = "temperatures"):
    """TVD source of a well (see :func:`resolve_tvd`) on the already filtered ``data``.

    Resolve it once per well and reuse it; ``noun`` words the vertical-well note.
    """
    tvd_curve = (curve_mapping or p.get("curve_mapping") or {}).get("TVD")
    return resolve_tvd(data, tvd_curve, p.get("depth_reference"),
                       p.get("header_deviation") or False, noun=noun,
                       survey=p.get("tvd_survey"), survey_off=bool(p.get("tvd_survey_off")))


def temperature_context(data: pd.DataFrame, p: Dict,
                        curve_mapping: Optional[Dict] = None) -> Optional[TemperatureContext]:
    """Formation temperature of every sample, or None when nothing needs it.

    ``T(z) = Ts + g (TVD(z) - d0) / 100`` (degF, degF/100 ft, ft). TVD comes
    from a mapped TVD curve, else the depth index when the log is on TVD, else
    the measured ``DEPTH`` (assumed vertical); see :func:`resolve_tvd`. Needed
    for the Arps correction (``temp_correction``) and for WS B from
    temperature (``ws_b_auto``).
    """
    if not (p.get("temp_correction") or p.get("ws_b_auto")):
        return None
    tvd_source = _tvd_source(data, p, curve_mapping)
    tvd = pd.Series(tvd_source.at(data["DEPTH"].to_numpy(dtype=float)), index=data.index)
    datum = float(p.get("temp_datum_depth") or 0.0)
    temp = formation_temperature(tvd, float(p["surface_temp"]), float(p["temp_gradient"]), datum)
    factor = arps_factor(temp, float(p["rw_ref_temp"])) if p.get("temp_correction") else None
    source = {
        "tvd_source": tvd_source.label,
        "kind": tvd_source.kind,
        "extrapolated_fraction": tvd_source.extrapolated,
        "datum_depth": datum,
        "surface_temp": float(p["surface_temp"]),
        "gradient": float(p["temp_gradient"]),
        "range": [float(temp.min()), float(temp.max())],
        "notes": list(tvd_source.notes),
    }
    return TemperatureContext(temp, factor, source, tvd)


def with_gradient(tctx: TemperatureContext, p: Dict, gradient: float, index) -> TemperatureContext:
    """``tctx`` at another temperature gradient, for the samples of ``index`` (Monte Carlo)."""
    temp = formation_temperature(tctx.tvd.loc[index], float(p["surface_temp"]), float(gradient),
                                 float(p.get("temp_datum_depth") or 0.0))
    factor = None if tctx.factor is None else arps_factor(temp, float(p["rw_ref_temp"]))
    return TemperatureContext(temp, factor, tctx.source, tctx.tvd)


def temperature_factor(data: pd.DataFrame, p: Dict,
                       curve_mapping: Optional[Dict] = None) -> Optional[pd.Series]:
    """Arps multiplier ``Rw(T(z)) / Rw(T_ref)`` per sample, or None when off."""
    ctx = temperature_context(data, {**p, "ws_b_auto": False}, curve_mapping)
    return None if ctx is None else ctx.factor


def _factor(tctx: Optional[TemperatureContext]) -> Optional[pd.Series]:
    return None if tctx is None else tctx.factor


def _auto_rw(stats_util, calc, vsh, rt_curve, p, temp_factor=None, info=None):
    """Rwa-method Rw on PHIE (PHIT if PHIE is absent) and the reference VSH, or None.

    With temperature correction the RT values are first brought to the Rw
    reference temperature, so the estimate is Rw at that temperature. When
    ``info`` is given it receives ``quality``, ``n_water``, ``n_hc`` and the
    estimator's ``warnings``.
    """
    phi = calc.results.get("PHIE")
    if phi is None or not phi.notna().any():
        phi = calc.results.get("PHIT")
    if phi is None:
        return None
    if calc.estimate_exclude is not None:
        # A porosity that rests on a modelled curve does not calibrate Rw.
        phi = phi.mask(np.asarray(calc.estimate_exclude, dtype=bool))
        _ml_note(p, "auto_rw", calc.estimate_exclude, phi.index)
    bad = None
    if calc.bad_hole is not None:
        # Nor does one that was read in bad hole.
        rt = pd.to_numeric(stats_util.data[rt_curve], errors="coerce").to_numpy(dtype=float)
        candidates = phi.notna().to_numpy() & np.isfinite(rt)
        excluded = int((candidates & calc.bad_hole).sum())
        bad = {"use": "auto_rw", "excluded": excluded, "used": int(candidates.sum()) - excluded,
               "needed": 1}
        phi = phi.mask(calc.bad_hole)
    if temp_factor is not None:
        frame = stats_util.data.copy()
        frame[rt_curve] = frame[rt_curve] / temp_factor.loc[frame.index]
        stats_util = StatisticsUtils(frame)
    rw, quality = stats_util.estimate_rw_from_rt_water_zone(
        rt_curve, phi, 0.15, p["a"], p["m"], vsh_series=vsh, n=p["n"]
    )
    if bad is not None:
        bad["short"] = rw is None and bad["used"] == 0
        _bad_row(p, bad)
    if info is not None:
        detail = getattr(stats_util, "rw_info", None) or {}
        info.update(quality=quality, n_water=detail.get("n_water", 0),
                    n_hc=detail.get("n_hc", 0), warnings=list(detail.get("warnings", [])))
        if rw is None:
            info["warnings"].append(
                "auto Rw: no water-bearing samples found; entered Rw used.")
    return rw or None


def _auto_rsh(stats_util, vsh, rt_curve, temp_factor=None, info=None, calc=None, p=None):
    """Median RT of the shale zone (VSH > 0.8), or None when there is none.

    With temperature correction each sample's RT is first brought to the Rw
    reference temperature (``RT / factor``), so the median is Rsh at that
    temperature (as for :func:`_auto_rw`). Samples with a modelled input are left out.
    """
    if calc is not None and calc.estimate_exclude is not None:
        vsh = vsh.mask(np.asarray(calc.estimate_exclude, dtype=bool))
        _ml_note(p or {}, "auto_rsh", calc.estimate_exclude, vsh.index)
    if temp_factor is not None:
        frame = stats_util.data.copy()
        frame[rt_curve] = frame[rt_curve] / temp_factor.loc[frame.index]
        stats_util = StatisticsUtils(frame)
    rsh = stats_util.estimate_rsh(rt_curve, vsh, unavailable_default=None) or None
    if info is not None:
        detail = getattr(stats_util, "rsh_info", None) or {}
        info.update(n_shale=detail.get("n_shale", 0),
                    warnings=list(detail.get("warnings", [])))
        if rsh is None and detail.get("n_shale", 0):
            info["warnings"].append(
                f"auto Rsh: only {detail['n_shale']} samples with Vsh above 0.8 "
                "(at least 10 are needed); entered Rsh used.")
    return rsh


def _rsh_effective(rsh, rsh_auto, p, tctx, index):
    """Rsh as used in Sw: a number, or per-sample values at formation temperature.

    Arps form ``R(T2) = R(T1) (T1 + 6.77) / (T2 + 6.77)``. An auto Rsh is at the
    Rw reference temperature; a manual Rsh is corrected from ``rsh_ref_temp``
    and left as entered when that is not set. Without correction it is the number.
    """
    if tctx is None or tctx.factor is None:
        return rsh
    if rsh_auto:
        return rsh * tctx.factor.loc[index]
    ref = p.get("rsh_ref_temp")
    if ref is None:
        return rsh
    return rsh * arps_factor(tctx.temp.loc[index], float(ref))


def _unavailable_warning(name, entered):
    return (
        f"{name} could not be estimated automatically; using the entered "
        f"{name} of {entered}."
    )


_ESTIMATOR_CODES = (
    ("auto Rw: no water", "RW_AUTO_NO_WATER"),
    ("auto Rw: Rwa shows no", "RW_AUTO_UNIFORM"),
    ("auto Rw of", "RW_AUTO_CLAMPED"),
    ("auto Rsh: only", "RSH_AUTO_FEW_SHALE"),
    ("auto Rsh of", "RSH_AUTO_CLAMPED"),
)


def _add_estimator_warnings(log, which, texts):
    """Record the Rw / Rsh estimators' warning texts under their codes."""
    for text in texts:
        code = next((c for prefix, c in _ESTIMATOR_CODES if text.startswith(prefix)),
                    f"{which}_AUTO_NOTE")
        log.add(code, text)


def _resolve_rw_rsh(stats_util, calc, vsh, rt_curve, p, warnings, tctx=None, info=None):
    """Effective Rw/Rsh per ``rw_mode`` / ``rsh_mode``.

    Returns ``(rw, rsh, rw_source, rsh_source)``; a source is ``"manual"``,
    ``"auto"`` or :data:`AUTO_UNAVAILABLE`. With temperature correction an
    auto Rw and Rsh are at the reference temperature. When ``info`` is given it
    receives ``rw_quality``, ``rw_water_samples``, ``rw_hc_samples`` and
    ``rsh_shale_samples`` for an auto estimate; the estimators' warnings go to
    ``warnings``.
    """
    temp_factor = _factor(tctx)
    rw, rsh = p["rw"], p["rsh"]
    rw_source = rsh_source = "manual"
    if p["rw_mode"] == "auto":
        rw_info = {}
        estimate = _auto_rw(stats_util, calc, vsh, rt_curve, p, temp_factor, rw_info)
        _add_estimator_warnings(warnings, "RW", rw_info.get("warnings", []))
        if info is not None and rw_info:
            info.update(rw_quality=rw_info.get("quality"),
                        rw_water_samples=rw_info.get("n_water", 0),
                        rw_hc_samples=rw_info.get("n_hc", 0))
        if estimate is not None:
            rw, rw_source = estimate, "auto"
        else:
            rw_source = AUTO_UNAVAILABLE
            warnings.add("RW_AUTO_UNAVAILABLE", _unavailable_warning("Rw", rw))
    if p["rsh_mode"] == "auto":
        rsh_info = {}
        estimate = _auto_rsh(stats_util, vsh, rt_curve, temp_factor, rsh_info, calc, p)
        _add_estimator_warnings(warnings, "RSH", rsh_info.get("warnings", []))
        if info is not None and rsh_info:
            info.update(rsh_shale_samples=rsh_info.get("n_shale", 0))
        if estimate is not None:
            rsh, rsh_source = estimate, "auto"
        else:
            rsh_source = AUTO_UNAVAILABLE
            warnings.add("RSH_AUTO_UNAVAILABLE", _unavailable_warning("Rsh", rsh))
    return rw, rsh, rw_source, rsh_source


def _filter_formations(data, p, formation_tops):
    if p["analysis_mode"] == "Per-Formation" and p["selected_formations"] and formation_tops:
        return formation_tops.filter_by_formations(data, p["selected_formations"], "DEPTH")
    return data


def estimate_rw_rsh(
    data: pd.DataFrame,
    curve_mapping: Dict[str, str],
    params: Dict,
    formation_tops=None,
    zone: Optional[str] = None,
) -> Optional[Dict]:
    """Rw and Rsh exactly as a pipeline run in auto mode would estimate them.

    Uses the same formation filter, GR baseline, VSH and porosity steps as
    :func:`run_pipeline`, then the same estimators, regardless of ``rw_mode`` /
    ``rsh_mode``. With ``zone`` only that zone's samples are used (the
    well · zone "Calculate" of spec §4.7). Returns ``None`` when there is no
    data or no RT curve, otherwise a dict with ``rw`` and ``rsh`` (the estimate,
    or the entered value when it is unavailable), ``rw_source``,
    ``rsh_source``, ``gr_min``, ``gr_max`` and ``warnings``.
    """
    if data is None:
        return None
    p = {**PARAM_DEFAULTS, **params, "rw_mode": "auto", "rsh_mode": "auto"}
    ml_masked: Dict[str, set] = {}
    if p.get("ml"):
        p["_ml_masked"] = ml_masked
    data = _filter_formations(data.copy(), p, formation_tops)
    if (p.get("conditioning") or {}).get("bad_hole") and len(data):
        _bad_hole_setup(data, p, None if formation_tops is None
                        else assign_zones(data["DEPTH"], formation_tops)[0])
    if zone and formation_tops is not None:
        labels, _ = assign_zones(data["DEPTH"], formation_tops)
        data = data[labels == normalize_zone(zone)]
    rt_curve = curve_mapping.get("RT", "RT")
    if len(data) == 0 or not _has(rt_curve, data):
        return None

    warnings = IssueLog()
    calc = _ml_calc(PetrophysicsCalculator(data), data, p)
    stats_util = StatisticsUtils(data)
    vsh, gr_min, gr_max = _compute_vsh(calc, stats_util, data, curve_mapping, p, warnings)
    _resolve_shale_auto(data, curve_mapping, p, gr_min, gr_max, warnings)
    _compute_porosity(calc, vsh, data, curve_mapping, p, warnings)
    tctx = temperature_context(data, p, curve_mapping)
    if tctx is not None:
        for note in tctx.source["notes"]:
            warnings.add("TEMPERATURE_NOTE", note)
    estimator_info = {}
    rw, rsh, rw_source, rsh_source = _resolve_rw_rsh(
        stats_util, calc, vsh, rt_curve, p, warnings, tctx, estimator_info
    )
    if ml_masked.get("auto_rw"):
        warnings.add("ML_ESTIMATOR_MASKED",
                     f"{len(ml_masked['auto_rw'])} samples with an imputed input were left out "
                     "of the Rw estimate.", severity="warning")
    bad_rows = (p.get("_bad_hole") or {}).get("rows")
    if bad_rows:
        warnings.add("BAD_HOLE_EXCLUDED",
                     "Samples left out as bad hole: " + uses_text(bad_rows) + ".",
                     severity="warning")
        _bad_hole_short(p, warnings)
    return {
        "rw": rw,
        "rsh": rsh,
        "rw_source": rw_source,
        "rsh_source": rsh_source,
        "rw_quality": estimator_info.get("rw_quality"),
        "rw_water_samples": estimator_info.get("rw_water_samples"),
        "rw_hc_samples": estimator_info.get("rw_hc_samples"),
        "rsh_shale_samples": estimator_info.get("rsh_shale_samples"),
        "gr_min": gr_min,
        "gr_max": gr_max,
        "warnings": list(warnings),
    }


# ---------------------------------------------------------------------------
# Zones (spec §4.6)
# ---------------------------------------------------------------------------
def assign_zones(depth: pd.Series, formation_tops) -> Tuple[pd.Series, list]:
    """Zone label per sample, plus warnings.

    A sample belongs to the formation with ``top <= d < bottom`` (the deepest
    formation keeps its bottom, as in :class:`FormationTops`). Where intervals
    overlap the shallower formation wins and a warning is returned. Samples
    outside every interval are :data:`UNZONED`. Labels are normalised names.
    """
    labels = pd.Series(UNZONED, index=depth.index, dtype=object)
    formations = list(getattr(formation_tops, "formations", None) or [])
    if not formations:
        return labels, []
    deepest = max(formations, key=lambda fm: fm.bottom_depth)
    ordered = sorted(formations, key=lambda fm: fm.top_depth)
    warnings = []
    for upper, lower in zip(ordered, ordered[1:]):
        if lower.top_depth < upper.bottom_depth:
            warnings.append(
                f"Formation tops overlap: {upper.name} ({upper.top_depth:g}-"
                f"{upper.bottom_depth:g}) and {lower.name} ({lower.top_depth:g}-"
                f"{lower.bottom_depth:g}); the shallower formation is used."
            )
    # Deepest first, so a shallower formation overwrites any overlap.
    for fm in reversed(ordered):
        inside = depth >= fm.top_depth
        inside &= (depth <= fm.bottom_depth) if fm is deepest else (depth < fm.bottom_depth)
        labels[inside] = normalize_zone(fm.name)
    return labels, warnings


def _segment_order(labels: pd.Series, depth: pd.Series):
    """Zone names in order of their shallowest sample."""
    return list(depth.groupby(labels).min().sort_values().index)


def _enough_data(seg: pd.DataFrame, curve: Optional[str]) -> bool:
    """Whether a zone has enough samples of ``curve`` for an AUTO estimate (§4.4)."""
    if not _has(curve, seg):
        return False
    valid = seg.loc[seg[curve].notna(), "DEPTH"]
    return len(valid) >= ZONE_AUTO_MIN_SAMPLES and (
        float(valid.max() - valid.min()) >= ZONE_AUTO_MIN_FT
    )


ZONE_NO_SHALE_NOTE = "zone has no shale; GRmax from the well"


def _zone_gr_baseline(seg, gr_curve, well_baseline=None):
    """P5/P95 of the zone's GR, or None when the zone cannot support it (§4.4).

    GRmax is the zone's P95 only if it reaches ``ZONE_SHALE_REACH`` of the way
    from the well's GRmin to its GRmax (the zone contains shale). Otherwise the
    zone is clean and its own P95 would label clean sand as shale, so GRmax is
    the well's. Returns ``(lo, hi)`` or, when GRmax came from the well,
    ``(lo, hi, ZONE_NO_SHALE_NOTE)``.
    """
    if not _enough_data(seg, gr_curve):
        return None
    gr = seg[gr_curve].dropna()
    lo, hi = float(np.percentile(gr, 5)), float(np.percentile(gr, 95))
    if well_baseline is not None:
        well_lo, well_hi = float(well_baseline[0]), float(well_baseline[1])
        if hi < well_lo + ZONE_SHALE_REACH * (well_hi - well_lo):
            if well_hi - lo < MIN_GR_SEPARATION:
                return None
            return lo, well_hi, ZONE_NO_SHALE_NOTE
    if hi - lo < MIN_GR_SEPARATION:
        return None
    return lo, hi


def _fallback_value(name, plan_entry, well_value):
    fb = plan_entry.get("fallback", {}).get(name, {})
    if fb.get("scope") == PROJECT_ZONE:
        return fb.get("value"), f"auto (fallback: {PROJECT_ZONE})"
    return well_value, "auto (fallback: well)"


def _merge_diagnostics(total, diagnostics):
    for method, diag in diagnostics.items():
        counts = total.setdefault(method, {"no_root": 0, "failed": 0})
        counts["no_root"] += int(diag.get("no_root", 0))
        counts["failed"] += int(diag.get("failed", 0))


SW_MODEL_NAMES = {column: name for name, column in SW_COLUMN_MAP.items()}

# Per-model counts in ``summary["solver_diagnostics"]`` (and per zone under ``"zones"``).
SW_DIAGNOSTIC_KEYS = (
    "no_root", "failed", "at_upper_bound", "at_lower_bound", "no_porosity",
    "no_phit", "bvh_exceeds_phie", "phie_above_phit",
)
# Warn when more than this share of a zone's samples has inconsistent porosities.
INCONSISTENT_POROSITY_SHARE = 0.05
# Warn when more than this share of a zone's clean samples sits at the upper Sw bound.
UPPER_BOUND_SHARE = 0.10
# ...and only when the zone has at least this many clean samples (C8's ``min_samples``),
# so one clean sample in a shale zone does not raise a warning.
UPPER_BOUND_MIN_CLEAN = 10


def _concat_flags(frames, index):
    """Per-sample flag frames of several calculators as one boolean frame on ``index``."""
    return pd.concat(frames).reindex(index).fillna(False).astype(bool)


def _sw_solver_diagnostics(calcs, labels, index, vsh, vsh_cutoffs, default_cutoff, warnings):
    """``solver_diagnostics`` per Sw model and zone from the calculators' sample flags.

    ``{column: {count: n, ..., "zones": {zone: {count: n, ..., "samples": N}}}}``;
    ``"zones"`` is present when the well has formation zones. The counts are the
    ``SW_DIAGNOSTIC_KEYS``; ``no_root`` and ``failed`` are the solver counts of
    Waxman-Smits and Dual-Water. Appends a warning to ``warnings`` per model and
    zone where more than 5 % of the samples have inconsistent porosities or more
    than 10 % of the clean samples sit at the upper Sw bound (Sw > 1.05 before clipping),
    in a zone with at least ``UPPER_BOUND_MIN_CLEAN`` clean samples.
    """
    frames = {}
    for calc in calcs:
        for column, flags in calc.sw_flags.items():
            frames.setdefault(column, []).append(flags)
    vsh_a = np.asarray(vsh, dtype=float)
    zones = list(dict.fromkeys(labels.dropna())) if labels is not None else [None]
    out = {}
    for column in SW_COLUMN_MAP.values():
        if column not in frames:
            continue
        flags = _concat_flags(frames[column], index)
        name = SW_MODEL_NAMES[column]
        entry = {key: int(flags[key].sum()) if key in flags else 0 for key in SW_DIAGNOSTIC_KEYS}
        by_zone = {}
        for zone in zones:
            mask = (np.ones(len(index), dtype=bool) if zone is None
                    else (labels == zone).to_numpy())
            samples = int(mask.sum())
            if not samples:
                continue
            counts = {key: int(flags.loc[mask, key].sum()) if key in flags else 0
                      for key in SW_DIAGNOSTIC_KEYS}
            counts["samples"] = samples
            if zone is not None:
                by_zone[zone] = counts
            where = f" (zone {zone})" if zone is not None else ""
            for key, text in (
                ("bvh_exceeds_phie",
                 "the hydrocarbon volume from total porosity is larger than the effective "
                 "porosity can hold, so it was limited to PHIE"),
                ("phie_above_phit", "effective porosity is above total porosity"),
            ):
                if counts[key] > INCONSISTENT_POROSITY_SHARE * samples:
                    warnings.add(
                        "BVH_CAPPED" if key == "bvh_exceeds_phie" else "PHIE_ABOVE_PHIT",
                        f"{name}{where}: {text} in {counts[key]} of {samples} samples. "
                        "Check that PHIE and PHIT come from the same inputs.",
                        zone=zone,
                    )
            cutoff = vsh_cutoffs.get(zone, default_cutoff)
            with np.errstate(invalid="ignore"):
                clean = mask & (vsh_a < cutoff)
            n_clean = int(clean.sum())
            n_upper = int((flags["at_upper_bound"].to_numpy() & clean).sum())
            if n_clean >= UPPER_BOUND_MIN_CLEAN and n_upper > UPPER_BOUND_SHARE * n_clean:
                warnings.add(
                    "SW_AT_BOUND",
                    f"{name}{where}: Sw > 1.05 before clipping in {n_upper} clean samples: "
                    "check Rw, m, n or Rt.",
                    zone=zone,
                )
        if labels is not None:
            entry["zones"] = by_zone
        if entry["no_phit"]:
            warnings.add(
                "SW_NO_PHIT",
                f"{name}: {entry['no_phit']} samples have an effective porosity but no total "
                f"porosity, so {name} has no Sw there."
            )
        out[column] = entry
    return out


def _swirr_warnings(calcs, index, warnings, n_swirr=0):
    """Record Swirr samples that were limited or taken from Buckles; returns the counts.

    The floor and 0.60 counts are info, and a warning only when one of them
    exceeds ``SWIRR_COUNT_SHARE`` of the ``n_swirr`` samples that have a Swirr.
    Samples limited to the measured Sw are always info: ``min(Swirr, Sw)`` is the
    method's definition (kept on purpose, P0 spec section 12), not a correction.
    The returned dict has ``fallback_samples``, ``floor_samples``, ``limited_by_sw``
    and ``limited_to_max``.
    """
    counts = {"fallback_samples": 0, "floor_samples": 0, "limited_by_sw": 0, "limited_to_max": 0}
    parts = [c.swirr_flags for c in calcs if c.swirr_flags is not None]
    if not parts:
        return counts
    flags = _concat_flags(parts, index)

    def count(column):
        return int(flags[column].sum()) if column in flags else 0

    counts["floor_samples"] = n_raised = count("raised_to_floor")
    counts["limited_by_sw"] = n_by_sw = count("limited_by_sw")
    counts["limited_to_max"] = n_max = count("limited_to_max")
    counts["fallback_samples"] = count("buckles_fallback")

    def level(n):
        return "warning" if n > SWIRR_COUNT_SHARE * n_swirr else "info"

    if n_raised:
        warnings.add(
            "SWIRR_FLOOR",
            f"Hierarchical Swirr: {n_raised} samples were raised to the 0.05 floor "
            "(Swirr is never below 0.05, even where the measured Sw is).",
            severity=level(n_raised))
    if n_by_sw:
        warnings.add(
            "SWIRR_LIMITED",
            f"Hierarchical Swirr: {n_by_sw} samples were limited to the measured Sw "
            "(Swirr cannot exceed Sw).",
            severity="info")
    if n_max:
        warnings.add(
            "SWIRR_MAXED",
            f"Hierarchical Swirr: {n_max} samples were limited to the 0.60 maximum.",
            severity=level(n_max))
    return counts


def _swirr_method_label(method, n_fallback, warnings):
    """The Swirr method shown in the summary: the series actually used."""
    if method == "All Methods":
        return "All methods (Buckles used)"
    if n_fallback:
        warnings.add(
            "SWIRR_FALLBACK",
            f"Swirr method {method}: no value for {n_fallback} samples; "
            "Buckles Swirr was used for them."
        )
        return f"{method} (Buckles used for {n_fallback} samples)"
    return method


@dataclass(frozen=True)
class SandBasis:
    """Sand-fraction porosity and shale volume the Sw models read (one value per segment row).

    Already merged with the bulk values by the caller where a sample has no sand value.
    """

    phie: np.ndarray
    phit: np.ndarray
    vsh: np.ndarray


@dataclass
class SegmentBasis:
    """What the saturation stage used for one segment (``run_pipeline(capture=[])``).

    ``positions`` are integer positions of the segment's samples in the (formation
    filtered) data of the run. ``zone`` is None for an unzoned run and for the
    ``rest`` segment (the unplanned samples run together). ``params`` is the resolved
    flat dict after the zone's Rw / Rsh are set and the manual modes forced.
    ``rw_quality`` is the segment's own auto-Rw quality, or None when its Rw was not
    estimated. ``sw_fallback`` is None when the primary method supplied SW, else the
    column used or ``SW_DEFAULTED``.
    """

    zone: Optional[str]
    positions: np.ndarray
    params: Dict
    rw: float
    rsh: float
    rsh_auto: bool
    tctx: Optional["TemperatureContext"]
    has_rt: bool
    rw_quality: Optional[object]
    vsh: np.ndarray
    phie: np.ndarray
    phit: np.ndarray
    sw_fallback: Optional[str] = None
    # Per-sample Sw held fixed in Monte Carlo (SHF Sw used for pay); NaN = use resistivity Sw.
    sw_hold: Optional[np.ndarray] = None
    # LRLC Rt chain: the frozen RT_SW (None when no step ran) and its replay record.
    rt_sw: Optional[np.ndarray] = None
    chain_replay: Optional[object] = None
    # LRLC: per-sample Qv for Waxman-Smits and the sand basis for the Sw models (None: bulk).
    qv_values: Optional[np.ndarray] = None
    sand_basis: Optional["SandBasis"] = None
    # LRLC variable m / n: the per-sample exponents the Sw models read (None: scalar).
    m_values: Optional[np.ndarray] = None
    n_values: Optional[np.ndarray] = None


def _capture_basis(capture, zone, positions, sp, rw, rsh, rsh_auto, tctx, rw_quality, pay,
                   sw_hold=None):
    """Append one :class:`SegmentBasis` to ``capture`` (a list) from a saturation result."""
    capture.append(SegmentBasis(
        zone=zone, positions=np.asarray(positions, dtype=np.intp), params=sp,
        rw=rw, rsh=rsh, rsh_auto=bool(rsh_auto), tctx=tctx, has_rt=pay["has_rt"],
        rw_quality=rw_quality,
        vsh=np.array(pay["vsh"], dtype=float), phie=np.array(pay["phie"], dtype=float),
        phit=np.array(pay["phit"], dtype=float), sw_fallback=pay["sw_fallback"],
        sw_hold=None if sw_hold is None else np.array(sw_hold, dtype=float),
        rt_sw=None if pay.get("rt_sw") is None else np.array(pay["rt_sw"], dtype=float),
        chain_replay=pay.get("chain_replay"),
        qv_values=None if pay.get("qv_values") is None else np.array(pay["qv_values"], dtype=float),
        sand_basis=pay.get("sand_basis"),
        m_values=None if pay.get("m_values") is None else np.array(pay["m_values"], dtype=float),
        n_values=None if pay.get("n_values") is None else np.array(pay["n_values"], dtype=float),
    ))


def _zone_curves(seg, curve_mapping, p, plan_entry, well, tctx, warnings, zone=None,
                 capture=None, positions=None, tvd=None, lrlc_run=None, ml=None):
    """Compute one planned zone segment; returns ``(calc, pay, sources_table)``.

    ``well`` holds the well-level resolved numbers (GR baseline, Rw, Rsh) and
    their sources, used wherever the zone does not set its own value.
    """
    zone_keys, zone_auto = plan_entry["zone_keys"], plan_entry["zone_auto"]
    sp = dict(p)
    sp["_zone"] = zone
    for name in zone_keys:
        for key in SPECS[name].keys:
            sp[key] = plan_entry["params"].get(key, sp.get(key))
    sources = dict(well["sources"])
    for name in zone_keys:
        sources[name] = plan_entry["info"][name]["source"]

    gr_curve = curve_mapping.get("GR", "GR")
    rt_curve = curve_mapping.get("RT", "RT")
    if "gr_baseline" in zone_auto:
        gr_seg = seg
        if p.get("ml") and gr_curve in seg.columns and imputed_mask(seg, p, ("GR",)) is not None:
            gr_seg = seg.assign(**{gr_curve: _measured_gr(seg, gr_curve, p)})
        baseline = _zone_gr_baseline(gr_seg, gr_curve, well["gr"])
        if baseline is None:
            baseline, sources["gr_baseline"] = _fallback_value("gr_baseline", plan_entry, well["gr"])
        elif len(baseline) == 3:
            sources["gr_baseline"] = f"auto ({baseline[2]})"
            baseline = baseline[:2]
    elif "gr_baseline" in zone_keys:
        baseline = (sp["gr_min_manual"], sp["gr_max_manual"])
    else:
        baseline = well["gr"]
    sp["vsh_baseline_method"] = GR_MANUAL
    sp["gr_min_manual"], sp["gr_max_manual"] = float(baseline[0]), float(baseline[1])

    calc = _ml_calc(PetrophysicsCalculator(seg), seg, p)
    stats_util = StatisticsUtils(seg)
    vsh, _, _ = _compute_vsh(calc, stats_util, seg, curve_mapping, sp, warnings)
    shale_auto = [n for n in SHALE_PARAMS if n in zone_auto]
    if shale_auto:
        # The scope's own shale point; the well's value is the fallback.
        estimate = None
        if _enough_data(seg, gr_curve):
            estimate = estimate_shale_point(
                _measured_frame(seg, curve_mapping, sp, shale_auto), curve_mapping, sp,
                sp["gr_min_manual"], sp["gr_max_manual"], exclude=_bad_mask(sp, seg.index)
            )
            _bad_shale_row(sp, estimate)
        for name in shale_auto:
            if is_estimate(estimate):
                sp[name] = estimate[name]
            else:
                sp[name], sources[name] = _fallback_value(name, plan_entry, p[name])
    _compute_porosity(calc, vsh, seg, curve_mapping, sp, warnings)

    values = {}
    temp_factor = _factor(tctx)
    estimator_info = {"rw": {}, "rsh": {}}
    estimators = {
        "rw": lambda: _auto_rw(stats_util, calc, vsh, rt_curve, sp, temp_factor,
                               estimator_info["rw"]),
        "rsh": lambda: _auto_rsh(stats_util, vsh, rt_curve, temp_factor,
                                 estimator_info["rsh"], calc, sp),
    }
    rsh_auto = well.get("rsh_auto", False)     # is the Rsh used an estimate at T_ref?
    rw_quality = None
    for name, estimator in estimators.items():
        if name in zone_auto:
            estimate = estimator() if _enough_data(seg, rt_curve) else None
            _add_estimator_warnings(warnings, name.upper(),
                                    estimator_info[name].get("warnings", []))
            auto = estimate_found = estimate is not None
            if estimate is None:
                estimate, sources[name] = _fallback_value(name, plan_entry, well[name])
                auto = (plan_entry.get("fallback", {}).get(name, {}).get("scope") != PROJECT_ZONE
                        and well.get(f"{name}_auto", False))
            values[name] = estimate
            if name == "rw" and estimate_found:
                rw_quality = estimator_info["rw"].get("quality")
        elif name in zone_keys:
            values[name], auto = sp[name], False
        else:
            values[name], auto = well[name], well.get(f"{name}_auto", False)
        if name == "rsh":
            rsh_auto = auto
    sp["rw"], sp["rsh"] = values["rw"], values["rsh"]
    sp["rw_mode"] = sp["rsh_mode"] = "manual"
    pay = _saturation_to_pay(calc, seg, curve_mapping, sp, vsh, values["rw"], values["rsh"],
                             tctx, warnings, rsh_auto, zone, tvd, lrlc_run=lrlc_run, ml=ml)
    if capture is not None:
        _capture_basis(capture, zone, positions, sp, values["rw"], values["rsh"],
                       rsh_auto, tctx, rw_quality, pay, pay.get("sw_hold"))
    resolved = {"gr_baseline": [sp["gr_min_manual"], sp["gr_max_manual"]],
                "rw": values["rw"], "rsh": values["rsh"]}
    return calc, pay, _sources_table(sp, sources, resolved)


def _sources_table(p, sources, resolved):
    """``{param: {"value", "source"}}`` for every scoped parameter."""
    table = {}
    for name in SPECS:
        value = resolved[name] if name in resolved else flat_value(name, p)
        if name in OPTIONAL_SOURCE_PARAMS and value in OPTIONAL_SOURCE_PARAMS[name]:
            continue        # inactive optional parameter: nothing to report
        table[name] = {"value": value, "source": sources.get(name, PROJECT)}
    return table


def _well_sources(p, rw_source, rsh_source, shale_failed=()):
    """Sources of the well-level parameters, from the resolver info when given."""
    info = p.get("param_info") or {}
    sources = {name: (info.get(name) or {}).get("source", PROJECT) for name in SPECS}
    if not info:
        if p["vsh_baseline_method"] != GR_MANUAL:
            sources["gr_baseline"] = "auto"
        for name in ("rw", "rsh"):
            if p[f"{name}_mode"] == "auto":
                sources[name] = "auto"
        for name in _shale_auto_names(p):
            sources[name] = "auto"
    for name in shale_failed:
        sources[name] = "auto unavailable (fallback: project)"
    for name, src in (("rw", rw_source), ("rsh", rsh_source)):
        if src == AUTO_UNAVAILABLE:
            sources[name] = "auto unavailable (fallback: project)"
    return sources


# ---------------------------------------------------------------------------
# Saturation, Swirr, permeability, pay flags
# ---------------------------------------------------------------------------
def _primary_perm(p, results=None):
    """``(column, reason)``: the permeability that feeds FLOW_UNIT and the quality flags.

    ``reason`` is why "Rock type" fell back to Timur, else None.
    """
    choice = p.get("perm_primary") or "Timur"
    if choice == "Wyllie-Rose":
        return "PERM_WR", None
    if choice == "Rock type":
        reason = rock_typing_unavailable(p)
        return ("PERM_RT", None) if reason is None else ("PERM_TIMUR", reason)
    if choice == "ML":
        # PERM_ML is handed over by the ML tools; ``results`` is None only for readers that
        # run after the column was written (the summary), where the block says what was used.
        if results is not None:
            ok = "PERM_ML" in results.columns and results["PERM_ML"].notna().any()
        else:
            ok = bool(((p.get("ml") or {}).get("perm") or {}).get("available"))
        return ("PERM_ML", None) if ok else (
            "PERM_TIMUR", "no current ML permeability for this well; apply the model again")
    return "PERM_TIMUR", None


# Marker in ``SegmentBasis.sw_fallback``: no selected method produced a result, SW = 1.
SW_DEFAULTED = "default"


class SwEffectiveInputs(NamedTuple):
    """Effective per-sample Sw inputs: ``rw``, ``rsh``, ``rwb`` and the Waxman-Smits ``ws_b``."""
    rw: object
    rsh: object
    rwb: object
    ws_b: object


def _sw_effective_inputs(p, rw, rsh, rsh_auto, tctx, data):
    """``(rw_eff, rsh_eff, rwb_eff, ws_b)`` as :func:`_primary_sw` feeds the Sw models.

    Arps temperature correction of Rw / Rsh / Rwb when ``tctx`` carries a formation
    temperature, and the Juhasz B (``ws_b_auto``) at each sample's temperature.
    """
    temp_factor = _factor(tctx)
    rw_eff = rw if temp_factor is None else rw * temp_factor.loc[data.index]
    rsh_eff = _rsh_effective(rsh, rsh_auto, p, tctx, data.index)
    rwb_eff = p["dw_rwb"] if temp_factor is None else p["dw_rwb"] * temp_factor.loc[data.index]
    ws_b = p["ws_b"]
    if p.get("ws_b_auto") and tctx is not None:
        # Juhasz B at each sample's formation temperature with Rw AT that temperature.
        ws_b = juhasz_b(tctx.temp.loc[data.index], rw_eff)
    return SwEffectiveInputs(rw_eff, rsh_eff, rwb_eff, ws_b)


def _primary_sw(calc, data, curve_mapping, p, vsh, rw, rsh, tctx, warnings,
                rsh_auto=False, only_primary=False, rt_values=None, qv_values=None,
                basis=None, m_values=None, n_values=None):
    """Effective Rw / Rsh / WS B, PHIE / PHIT, the Sw methods and the ``SW`` column.

    Returns ``(sw, phie, phit, sw_fallback)``. ``sw`` is the ``SW`` Series (also stored
    in ``calc.results["SW"]``), or None when the data has no RT (no Sw column).
    ``sw_fallback`` is None when the primary method supplied ``SW``, else the column
    used instead, or :data:`SW_DEFAULTED`. With ``only_primary`` only the method that
    ends up as ``SW`` is computed; ``SW`` is the same as the full path's.

    ``qv_values`` (an array aligned to the rows) replaces ``p["ws_qv"]`` for Waxman-Smits only.
    ``m_values`` / ``n_values`` (arrays aligned to the rows) replace the scalar cementation and
    saturation exponents in every Sw method.
    ``basis`` (a :class:`SandBasis`) replaces the porosity and shale volume the Sw models read;
    the returned ``phie`` / ``phit`` stay the bulk ones.
    """
    sw = None
    sw_fallback = None
    rt_curve = curve_mapping.get("RT", "RT")
    has_rt = _has(rt_curve, data)
    a, m, n = p["a"], p["m"], p["n"]
    if m_values is not None:
        m = np.asarray(m_values, dtype=float)
    if n_values is not None:
        n = np.asarray(n_values, dtype=float)
    rw_eff, rsh_eff, rwb_eff, ws_b = _sw_effective_inputs(p, rw, rsh, rsh_auto, tctx, data)

    phie = calc.results.get("PHIE")
    if phie is None:
        # Never fabricate porosity: a sample without one has NaN Sw and no pay.
        phie = pd.Series(np.nan, index=data.index)

    phit = calc.results.get("PHIT")
    if phit is None:
        phit = pd.Series(np.nan, index=data.index)

    # What the Sw models read; the bulk phie / phit / vsh are returned and used for pay.
    m_phie, m_phit, m_vsh = phie, phit, vsh
    if basis is not None:
        m_phie = pd.Series(np.asarray(basis.phie, dtype=float), index=data.index)
        m_phit = pd.Series(np.asarray(basis.phit, dtype=float), index=data.index)
        m_vsh = pd.Series(np.asarray(basis.vsh, dtype=float), index=data.index)
    ws_qv = p["ws_qv"] if qv_values is None else np.asarray(qv_values, dtype=float)

    if has_rt:
        selected = p["sw_methods"]
        primary_col = SW_COLUMN_MAP.get(p["sw_primary_method"], "SW_SIMAN")
        if only_primary:
            # Only the method that ends up as SW: the primary if selected, else the
            # first selected one in SW_COLUMN_MAP order (the fallback below).
            wanted = [name for name, col in SW_COLUMN_MAP.items()
                      if name in selected and col == primary_col]
            if not wanted:
                wanted = [name for name in SW_COLUMN_MAP if name in selected][:1]
            selected = wanted
        if "Archie" in selected:
            calc.calculate_sw_archie(rt_curve, m_phie, rw_eff, a, m, n, rt=rt_values)
        if "Indonesian" in selected:
            calc.calculate_sw_indonesian(rt_curve, m_phie, m_vsh, rw_eff, rsh_eff, a, m, n,
                                         rt=rt_values)
        if "Simandoux" in selected:
            calc.calculate_sw_simandoux(rt_curve, m_phie, m_vsh, rw_eff, rsh_eff, a, m, n,
                                        rt=rt_values)
        if "Waxman-Smits" in selected:
            # Total-porosity models: solved on PHIT, returned as effective Sw on PHIE.
            calc.calculate_sw_waxman_smits(rt_curve, m_phit, rw_eff, a, m, n, ws_qv, ws_b,
                                           phie=m_phie, rt=rt_values)
        if "Dual-Water" in selected:
            calc.calculate_sw_dual_water(rt_curve, m_phit, rw_eff, a, m, n, p["dw_swb"], rwb_eff,
                                         phie=m_phie, rt=rt_values)

        if primary_col in calc.results.columns:
            calc.results["SW"] = calc.results[primary_col]
        else:
            available = [c for c in SW_COLUMN_MAP.values() if c in calc.results.columns]
            if available:
                calc.results["SW"] = calc.results[available[0]]
                sw_fallback = available[0]
            else:
                calc.results["SW"] = pd.Series([1.0] * len(data), index=data.index)
                sw_fallback = SW_DEFAULTED
                warnings.add(
                    "SW_DEFAULTED_NO_METHOD",
                    "Water saturation defaulted to 1.0 because no selected method produced a result."
                )
        sw = calc.results["SW"]
    return sw, phie, phit, sw_fallback


def _lrlc_setup(p, labels, data, curve_mapping, has_rt, warnings):
    """The run-wide LRLC state, or None (LRLC off, or on without an RT curve).

    With LRLC on and no RT the info issue ``LRLC_NO_RT`` is added and None returned.
    """
    lrlc = p.get("lrlc")
    if not lrlc:
        return None
    if not has_rt:
        warnings.add("LRLC_NO_RT", "No RT curve is mapped: the LRLC screening has no output.")
        return None
    aux, aux_names = build_aux(lrlc, data, warnings)
    keys = pd.Series(zone_keys_for(data.index, labels), index=data.index, dtype=object)
    run = LrlcRun(
        lrlc=lrlc, aux=aux, aux_names=aux_names,
        force_rt_sw=chain_active_anywhere(lrlc, keys.to_numpy(dtype=object)),
        well_labels=keys, well_derived={}, has_labels=labels is not None)
    run.mn_active = mn_curve_anywhere(lrlc, keys.to_numpy(dtype=object))
    if temperature_needed(lrlc, keys.to_numpy(dtype=object)) and "formation_temperature" in DERIVES:
        tvd = _tvd_source(data, p, curve_mapping, noun="temperatures").at(
            data["DEPTH"].to_numpy(dtype=float))
        found = []
        derived = DERIVES["formation_temperature"].fn(
            tvd=tvd, params=p, zone_keys=keys.to_numpy(dtype=object), lrlc=lrlc, issues=found)
        run.well_derived = {name: pd.Series(np.asarray(values, dtype=float), index=data.index)
                            for name, values in derived.items()}
        _issues_to_log(found, warnings)
    if decon_needed(lrlc, keys.to_numpy(dtype=object)) and "decon_well" in DERIVES:
        _decon_well(run, data, curve_mapping, keys.to_numpy(dtype=object), warnings, p)
    run.plan = l2.make_plan(lrlc, keys.to_numpy(dtype=object), curve_mapping.get("RT", "RT"))
    return run


def _rt_measured(data, p, note=True):
    """False per row where RT is modelled (an ML fill), or None when the run has no RT fill.

    The deconvolution and the invasion fit model a tool response: they do not run on a sample
    that is not a measurement, which keeps its input value through those steps.
    """
    if not (p or {}).get("ml"):
        return None
    modelled = imputed_mask(data, p, ("RT",))
    if modelled is None:
        return None
    if note:
        _ml_note(p, "rt_tool_steps", modelled, data.index)
    return ~modelled


def _decon_well(run, data, curve_mapping, keys, warnings, p=None):
    """Solve the Rt deconvolution once for the whole well and merge it into ``run.well_derived``.

    The reference curve is chosen from the HIRES and RXO roles and the mapped RHOB and GR (see
    ``decon_step.pick_reference``). The guard is not consulted here: zones it drops later are
    solved and then discarded.
    """
    rt_curve = curve_mapping.get("RT", "RT")
    candidates = {}
    for role in ("HIRES", "RXO"):
        series = run.aux.get(role)
        candidates[role] = (None if series is None else series.to_numpy(dtype=float),
                            run.aux_names.get(role))
    for kind in ("RHOB", "GR"):
        name = curve_mapping.get(kind, kind)
        candidates[kind] = (pd.to_numeric(data[name], errors="coerce").to_numpy(dtype=float)
                            if _has(name, data) else None, name)
    found, info = [], {}
    out = DERIVES["decon_well"].fn(
        depth=data["DEPTH"].to_numpy(dtype=float),
        rt=pd.to_numeric(data[rt_curve], errors="coerce").to_numpy(dtype=float),
        candidates=candidates, zone_keys=keys, lrlc=run.lrlc, issues=found, info=info,
        data_mask=_rt_measured(data, p))
    run.well_derived = {
        **run.well_derived,
        **{name: pd.Series(np.asarray(values, dtype=float), index=data.index)
           for name, values in out.items()}}
    run.decon_info = info
    _issues_to_log(found, warnings)


def _lrlc_elastic_pass(run, calc, data, curve_mapping, pay, warnings, p=None):
    """The well-level elastic-attribute screening on the merged results (None when it did not run).

    Runs only when the project switch ``elastic.enabled`` is on. Writes ``AI``, ``VPVS`` and
    ``ELASTIC_FLAG`` and adds the flag to ``LRLC_SCORE``; ``LRLC_FLAG`` is not changed. Without
    DTS, DT or RHOB (or with us/m curves) no column is written and the info or warning issue is kept.
    Runs before ``export_results`` so an input curve named ``AI`` or ``VPVS`` is kept as ``<NAME>_IN``.
    """
    lrlc = run.lrlc
    if not (lrlc.get("elastic") or {}).get("enabled"):
        return None
    n = len(data)
    keys = run.well_labels.reindex(calc.results.index).to_numpy(dtype=object)
    curves = {"DEPTH": data["DEPTH"].to_numpy(dtype=float) if "DEPTH" in data.columns else np.arange(n, dtype=float)}
    names = {}
    for kind, role in (("DT", None), ("RHOB", None), ("DTS", "DTS")):
        if role is not None:
            series = run.aux.get(role)
            arr = None if series is None else series.to_numpy(dtype=float)
            name = run.aux_names.get(role)
        else:
            name = curve_mapping.get(kind, kind)
            arr = (pd.to_numeric(data[name], errors="coerce").to_numpy(dtype=float)
                   if _has(name, data) else None)
            modelled = imputed_mask(data, p, (kind,)) if p and p.get("ml") else None
            if arr is not None and modelled is not None:
                # An acoustic attribute of a modelled curve is not a tool response.
                arr = np.where(modelled, np.nan, arr)
                _ml_note(p, "elastic", modelled, data.index)
        if arr is not None:
            curves[kind] = arr
            curves[f"{kind}_NAME"] = name
    curves["VSH"] = np.asarray(pay["vsh"], dtype=float)
    curves["DZ"] = np.broadcast_to(np.asarray(_sample_dz(data), dtype=float), (n,))
    params_by_zone = {}
    default = lrlc["resolved"]["default"]
    for key in dict.fromkeys(keys.tolist()):
        prm = resolved_for(lrlc, key)
        params_by_zone[key] = {k: (default[k] if k in WELL_ONLY_KEYS else v)
                               for k, v in prm.items() if k.startswith("el_")}
    out = elastic_screen(calc.results, curves, params_by_zone, keys)
    _issues_to_log([(c, t, None if z in (None, UNZONED) else z, s) for c, t, z, s in out.issues],
                   warnings)
    if not out.ran:
        return None
    frame = calc.results
    frame["AI"] = out.ai
    frame["VPVS"] = out.vpvs
    frame["ELASTIC_FLAG"] = out.flag
    if "LRLC_SCORE" in frame.columns:
        frame["LRLC_SCORE"] = frame["LRLC_SCORE"] + out.flag
    return out


def mn_curve_anywhere(lrlc, zone_keys) -> bool:
    """True when any zone present evaluates variable m / n (``mn_mode`` is ``"curve"``)."""
    if not lrlc or "resolved" not in lrlc:
        return False
    return any(resolved_for(lrlc, key).get("mn_mode") == "curve"
               for key in dict.fromkeys(np.asarray(zone_keys, dtype=object)))


def _mn_settings(prm: dict) -> dict:
    return {k: prm.get(k) for k in ("mn_mode", "m_model", "m_coef", "shell_confirm", "n_model",
                                    "n_coef", "phi_source")}


def apply_mn_curves(calc, p, lrlc_run, zone, index, vsh, sand_basis, warnings):
    """``M_VAR`` / ``N_VAR`` of one saturation segment; None when no zone of the well uses curves.

    The zone settings are expanded per sample from the zone labels, so a segment holding several
    zones needs no special handling. The porosity and shale volume are the ones the Sw models
    read: the sand-lamina arrays where a zone reads the sand basis, else the bulk ones. Both
    columns are written for every segment of a well that has a curve zone (scalar zones carry the
    segment's ``m`` / ``n``). Issues go to ``warnings``; the per-zone rows to ``lrlc_run``.
    """
    if lrlc_run is None or not lrlc_run.mn_active:
        return None
    lrlc = lrlc_run.lrlc
    keys = zone_keys_for(index, zone)
    n = len(index)
    res = calc.results

    def column(name):
        series = res.get(name)
        return np.full(n, np.nan) if series is None else series.to_numpy(dtype=float)

    if sand_basis is None:
        phie, phit, vsh_eff = column("PHIE"), column("PHIT"), np.asarray(vsh, dtype=float)
    else:
        phie = np.asarray(sand_basis.phie, dtype=float)
        phit = np.asarray(sand_basis.phit, dtype=float)
        vsh_eff = np.asarray(sand_basis.vsh, dtype=float)
    settings = {key: resolved_for(lrlc, key) for key in dict.fromkeys(keys)}
    phi = phie.copy()
    for key, prm in settings.items():
        if str(prm.get("phi_source", "phie")).lower() == "phit":
            mask = keys == key
            phi[mask] = phit[mask]
    blk = {**LRLC_DEFAULTS["variable_mn"], **(lrlc.get("variable_mn") or {})}
    out = build_mn_curves(phi, vsh_eff, keys, settings, p["m"], p["n"], blk["clip_m"],
                          blk["clip_n"], p.get("lithology_preset"))
    res["M_VAR"] = out.m
    res["N_VAR"] = out.n
    for issue in mn_issues(out, float(blk["clip_warn_fraction"])):
        key = issue["zone"]
        text = issue["text"].replace(f"zone {UNZONED}", "the well")
        warnings.add(issue["code"], text, severity=issue["severity"],
                     zone=None if key == UNZONED else key)
    pct = curve_percentiles(out, keys)
    for key, cnt in out.counts.items():
        if cnt["mode"] != "curve":
            continue
        prm = _mn_settings(settings[key])
        lrlc_run.mn_rows.append({
            "zone": "WELL" if key == UNZONED else key,
            "mode": "curve", "m_model": cnt["m_model"], "m_coef": list(prm["m_coef"] or []),
            "n_model": cnt["n_model"], "n_coef": list(prm["n_coef"] or []),
            "phi_source": str(prm["phi_source"] or "phie").lower(),
            **pct.get(key, {}),
            "n_samples": cnt["n_samples"], "n_eval": cnt["n_eval"],
            "n_fallback": cnt["n_fallback"], "n_clipped_m": cnt["n_clipped_m"],
            "n_clipped_n": cnt["n_clipped_n"]})
    return out


def _mn_arrays(mn):
    """``(m_values, n_values)`` for ``_primary_sw``: an array only where a curve was evaluated."""
    if mn is None:
        return None, None
    return (mn.m if mn.m_valid.any() else None), (mn.n if mn.n_valid.any() else None)


def _lrlc_segment_name(zone, lrlc_run) -> str:
    if isinstance(zone, str):
        return "zone"
    return "rest" if lrlc_run.planned else "well"


def _lrlc_env(calc, data, curve_mapping, p, vsh, zone, lrlc_run):
    """The segment environment of the laminated / mineral / Qv derives."""
    index = data.index
    n = len(index)
    res = calc.results

    def column(name):
        series = res.get(name)
        return np.full(n, np.nan) if series is None else series.to_numpy(dtype=float)

    vsh_a = np.asarray(vsh, dtype=float)
    vsh_col = l2.block(lrlc_run.lrlc, "thomas_stieber")["vsh_column"]
    vsh_ts = column(vsh_col) if vsh_col != "VSH" and vsh_col in res.columns else vsh_a
    rhob_curve = curve_mapping.get("RHOB", "RHOB")
    gr_curve = curve_mapping.get("GR", "GR")
    rt_curve = curve_mapping.get("RT", "RT")
    rhob = (pd.to_numeric(data[rhob_curve], errors="coerce").to_numpy(dtype=float)
            if _has(rhob_curve, data) else None)
    modelled = imputed_mask(data, p, ("RHOB",)) if p.get("ml") else None
    if rhob is not None and modelled is not None:
        # The pyrite volume is not solved from a modelled density (its invalid path there).
        rhob = np.where(modelled, np.nan, rhob)
        if l2.block(lrlc_run.lrlc, "pyrite").get("enabled"):
            _ml_note(p, "pyrite", modelled, index)
    return l2.SegEnv(
        lrlc=lrlc_run.lrlc, keys=zone_keys_for(index, zone), p=p, vsh=vsh_a, vsh_ts=vsh_ts,
        phit=column("PHIT"), phie=column("PHIE"),
        rt=pd.to_numeric(data[rt_curve], errors="coerce").to_numpy(dtype=float),
        dz=np.broadcast_to(np.asarray(_sample_dz(data), dtype=float), (n,)),
        has_gr=_has(gr_curve, data),
        rhob=rhob,
        pef=lrlc_run.aux_array("PEF", index),
        gas=column("GAS_FLAG") if "GAS_FLAG" in res.columns else None,
        plan=lrlc_run.plan,
        depth=(pd.to_numeric(data["DEPTH"], errors="coerce").to_numpy(dtype=float)
               if "DEPTH" in data.columns else None))


def _issues_to_log(issues, warnings):
    for code, text, zone, severity in issues:
        warnings.add(code, text, severity=severity, zone=zone)


def _apply_rt_chain(calc, data, curve_mapping, p, vsh, eff, tctx, warnings, zone, lrlc_run,
                    seg_derived=None, guard=None):
    """Run the Rt chain on one segment; writes ``RT_SW`` and the step columns to ``calc.results``.

    ``eff`` is the segment's :class:`SwEffectiveInputs`; ``seg_derived`` the segment derives
    (``VLAM``, ``VPYR``, ...) and ``guard`` the bound shoulder-bed guard. Returns the
    ``ChainOutput``.
    """
    index = data.index
    n = len(index)
    rt_curve = curve_mapping.get("RT", "RT")
    rt = pd.to_numeric(data[rt_curve], errors="coerce").to_numpy(dtype=float)
    keys = zone_keys_for(index, zone)

    def results_array(name):
        series = calc.results.get(name)
        return np.full(n, np.nan) if series is None else series.to_numpy(dtype=float)

    rhob_curve = curve_mapping.get("RHOB", "RHOB")
    depth = (data["DEPTH"].to_numpy(dtype=float) if "DEPTH" in data.columns
             else np.arange(n, dtype=float))
    derived = {k: np.asarray(v.reindex(index) if hasattr(v, "reindex") else v)
               for k, v in lrlc_run.well_derived.items()}
    derived.update({k: np.asarray(v) for k, v in (seg_derived or {}).items()})
    ctx = {
        "depth": depth, "rt_raw": rt, "vsh": np.asarray(vsh, dtype=float),
        "phit": results_array("PHIT"), "phie": results_array("PHIE"),
        "rsh": np.asarray(eff.rsh, dtype=float), "rw": np.asarray(eff.rw, dtype=float),
        "temperature": None if tctx is None else tctx.temp.loc[index].to_numpy(dtype=float),
        "rhob": (pd.to_numeric(data[rhob_curve], errors="coerce").to_numpy(dtype=float)
                 if _has(rhob_curve, data) else None),
        "derived": derived,
    }
    measured = _rt_measured(data, p, note=False)
    if measured is not None:
        ctx["data_mask"] = measured
    for role, key in (("PEF", "pef"), ("RM", "rm"), ("RS", "rs"), ("RXO", "rxo"),
                      ("HIRES", "hires")):
        ctx[key] = lrlc_run.aux_array(role, index)
    out = apply_rt_chain(rt, ctx, keys, lrlc_run.lrlc, lrlc_run.force_rt_sw, guard=guard,
                         segment=_lrlc_segment_name(zone, lrlc_run))
    if measured is not None and any(r.get("step") in MEASUREMENT_ONLY for r in out.records):
        _ml_note(p, "rt_tool_steps", ~measured, index)
    _issues_to_log(out.issues, warnings)
    _issues_to_log(l2.chain_count_issues(out.records), warnings)
    _issues_to_log(invasion_count_issues(out.records), warnings)
    if out.write_rt_sw:
        calc.results["RT_SW"] = out.rt_sw
    for name, values in out.columns.items():
        calc.results[name] = values
    if lrlc_run.decon_info and "RT_DECON" not in out.columns:
        # every zone that asked for it was dropped by the guard: the column exists, empty
        calc.results["RT_DECON"] = np.full(n, np.nan)
    zone_depth = {}
    for key in dict.fromkeys(keys):
        zone_depth[None if key == UNZONED else key] = float(np.nanmin(depth[keys == key]))
    for rec in out.records:
        lrlc_run.records.append(rec)
        lrlc_run.record_depths.append(zone_depth.get(rec["zone"], 0.0))
    return out


def _sw_model_cut(p, sw_fallback):
    """Name of the Sw model that ended up as ``SW`` (None when none did)."""
    if sw_fallback == SW_DEFAULTED:
        return None
    column = sw_fallback or SW_COLUMN_MAP.get(p["sw_primary_method"], "SW_SIMAN")
    return SW_MODEL_NAMES.get(column)


def _shf_all_only(p) -> bool:
    """True when one "All" saturation-height fit serves every sample.

    Rock-type ids are not global when the definitions were fitted per zone, and there is no
    rock type at all while rock typing is unavailable.
    """
    return rock_types_zone_scoped(p.get("rock_types")) or rock_typing_unavailable(p) is not None


def _saturation_to_pay(calc, data, curve_mapping, p, vsh, rw, rsh, tctx, warnings,
                       rsh_auto=False, zone=None, tvd=None, lrlc_run=None, ml=None):
    """Sw, Swirr, permeability and pay flags on ``calc``.

    ``rw`` is a number (at the reference temperature when the Arps correction is
    on, ``tctx.factor``); ``rsh`` is an auto estimate at that temperature when
    ``rsh_auto`` or a manual value (see :func:`_rsh_effective`). Returns the
    ``vsh``/``phie``/``sw``/``swirr`` series used and the net-pay summary of
    this calculator's samples. ``zone`` (a name, or a Series of zone labels) picks the
    rock-type set; it is only read when rock typing is on. ``tvd`` (TVD per sample of the
    whole well, resolved once) is read only when saturation height is on. ``lrlc_run`` (None
    for every run without LRLC) switches on the Rt chain at the head and the LRLC stage at the
    tail. ``ml`` (None for every run without an ML hand-over) is the well's frame of
    ``PERM_ML*`` and ``ROCK_TYPE_ML*`` columns; this segment's rows are copied to the results.
    """
    rt_values, chain_out, eff = None, None, None
    qv_values, sand_basis, l2_env = None, None, None
    mn, m_values, n_values = None, None, None
    if lrlc_run is not None:
        eff = _sw_effective_inputs(p, rw, rsh, rsh_auto, tctx, data)
        l2_env = _lrlc_env(calc, data, curve_mapping, p, vsh, zone, lrlc_run)
        derived = l2.run_derives(l2_env)
        for name, values in derived.items():
            calc.results[name] = values
        guard = l2.build_guard(l2_env, derived, lrlc_run.guard_decisions, lrlc_run.guard_states)
        chain_out = _apply_rt_chain(calc, data, curve_mapping, p, vsh, eff, tctx, warnings,
                                    zone, lrlc_run, seg_derived=derived, guard=guard)
        rt_values = chain_out.rt_values
        qv_values = l2.qv_array(l2_env, derived.get("QV_EST"))
        arrays = l2.sand_basis(l2_env, derived)
        if arrays is not None:
            sand_basis = SandBasis(*arrays)
        lrlc_run.ts_notes.update(l2_env.notes.get("ts", {}))
        lrlc_run.rw_eff_parts.append(pd.Series(
            np.broadcast_to(np.asarray(eff.rw, dtype=float), (len(data),)), index=data.index))
        _issues_to_log(l2_env.issues, warnings)
        mn = apply_mn_curves(calc, p, lrlc_run, zone, data.index, vsh, sand_basis, warnings)
        m_values, n_values = _mn_arrays(mn)
    sw_new, phie, phit, sw_fallback = _primary_sw(
        calc, data, curve_mapping, p, vsh, rw, rsh, tctx, warnings, rsh_auto,
        rt_values=rt_values, qv_values=qv_values, basis=sand_basis,
        m_values=m_values, n_values=n_values)

    swirr_method = p["swirr_method"]
    k_buckles = p["k_buckles"]
    sw_for_swirr = calc.results.get("SW", pd.Series([0.5] * len(data), index=data.index))
    if swirr_method != "Buckles Number":
        _ml_note(p, "swirr", calc.estimate_exclude, data.index)
    if swirr_method == "Hierarchical (Recommended)":
        calc.calculate_swirr_hierarchical(phie=phie, sw=sw_for_swirr, vsh=vsh, k_buckles=k_buckles)
    else:
        calc.calculate_all_swirr(
            phie=phie,
            sw=sw_for_swirr,
            vsh=vsh,
            k_buckles=k_buckles,
            vsh_threshold=0.2,
            methods=SWIRR_METHOD_MAP.get(swirr_method, ["buckles"]),
        )
    for row in calc.swirr_left_out:
        _bad_row(p, row)
    # Every Swirr method sets SWIRR; no constant stands in for a missing one.
    swirr = calc.results.get("SWIRR", pd.Series(np.nan, index=data.index))

    perm_timur = calc.calculate_permeability_timur(phie, swirr)
    calc.calculate_permeability_wyllie_rose(phie, swirr, p["perm_C"], p["perm_P"], p["perm_Q"])
    seg_ml = ml.reindex(data.index) if ml is not None else None
    if seg_ml is not None and "PERM_ML" in seg_ml.columns:
        for name in ("PERM_ML", "PERM_ML_FLAG"):
            if name in seg_ml.columns:
                calc.results[name] = seg_ml[name]
    rt_ml = seg_ml if (seg_ml is not None and ((p.get("ml") or {}).get("rock_type") or {})
                       .get("available")) else None
    apply_rock_types(calc, data, p, vsh, zone, warnings, ml=rt_ml)
    perm_column, fallback = _primary_perm(p, calc.results)
    if fallback is not None:
        choice = p.get("perm_primary") or "Rock type"
        warnings.add("PERM_PRIMARY_FALLBACK",
                     f"Primary permeability '{choice}' not used ({fallback}); Timur is used.")
    perm_primary = perm_timur if perm_column == "PERM_TIMUR" else calc.results[perm_column]
    calc.classify_flow_units(perm_primary)
    calc.get_permeability_quality_flags(perm_primary, swirr, phie)

    sw_for_pay = calc.results.get("SW", pd.Series([1.0] * len(data), index=data.index))
    shf_out, sw_hold = None, None
    if p.get("shf") and tvd is not None:
        shf_out = apply_shf(
            p["shf"], calc.results, tvd.reindex(data.index), zone_series(data.index, zone),
            calc.results.get("SW"), perm_column, _shf_all_only(p))
        calc.results["SW_SHF"] = shf_out.sw_shf
        calc.results["HAFWL"] = shf_out.hafwl
        calc.results["SW_SHF_RESID"] = shf_out.resid
        if shf_out.sw_pay is not None:
            calc.results["SW_PAY"] = sw_for_pay = shf_out.sw_pay
            sw_hold = shf_out.sw_shf.to_numpy(dtype=float)
    pay = calc.calculate_net_pay(
        vsh, phie, sw_for_pay, p["vsh_cutoff"], p["phi_cutoff"], p["sw_cutoff"]
    )
    sw_base_pay = None
    if lrlc_run is not None:
        zone_key_array = zone_keys_for(data.index, zone)
        sw_base_pay = _lrlc_baseline(
            calc, data, curve_mapping, p, vsh, phie, rw, rsh, tctx, rsh_auto, sw_for_pay, sw_hold,
            zone_key_array, lrlc_run)
        _vpyr_bias_note(calc.results, zone_key_array, warnings)
        # RT_CUT reads exactly what the primary Sw read: the sand basis, the variable exponents
        # and the per-sample Qv where a zone uses them.
        if sand_basis is None:
            cut_phie, cut_phit, cut_vsh = phie, phit, vsh
        else:
            cut_phie, cut_phit, cut_vsh = sand_basis.phie, sand_basis.phit, sand_basis.vsh
        sw_inputs = SwInputs(
            phie=cut_phie, phit=cut_phit, vsh=cut_vsh, rw_eff=eff.rw, rsh_eff=eff.rsh,
            rwb_eff=eff.rwb, ws_b=eff.ws_b, a=p["a"],
            m=p["m"] if m_values is None else m_values,
            n=p["n"] if n_values is None else n_values,
            ws_qv=p["ws_qv"] if qv_values is None else qv_values, dw_swb=p["dw_swb"])
        apply_lrlc_stage(
            calc, data, p, lrlc_run, rt_curve=curve_mapping.get("RT", "RT"),
            zone_keys=zone_keys_for(data.index, zone), sw_inputs=sw_inputs,
            sw_model=_sw_model_cut(p, sw_fallback), dz=_sample_dz(data), warnings=warnings,
            bulk=(phie, vsh))
    return {"vsh": vsh, "phie": phie, "sw": sw_for_pay, "swirr": swirr, "summary": pay,
            "phit": phit, "sw_fallback": sw_fallback, "has_rt": sw_new is not None,
            "shf": shf_out, "sw_hold": sw_hold, "rt_sw": rt_values,
            "chain_replay": None if chain_out is None else chain_out.replay,
            "qv_values": qv_values, "sand_basis": sand_basis, "sw_base_pay": sw_base_pay,
            "m_values": m_values, "n_values": n_values}


def _lrlc_baseline(calc, data, curve_mapping, p, vsh, phie, rw, rsh, tctx, rsh_auto,
                   sw_for_pay, sw_hold, keys, lrlc_run):
    """``SW_BASE`` and ``NET_PAY_BASE_FLAG`` on ``calc.results``; returns the baseline pay Sw.

    "Before" is the Sw without any LRLC correction (measured RT, constant Qv, bulk basis) with
    the same model and cutoffs. A segment without an active correction copies ``SW`` when
    another segment of the well has one (so every segment writes the columns); a well without
    any active correction writes nothing and returns None.
    """
    if not lrlc_run.plan.any_active:
        return None
    if not l2.segment_active(lrlc_run.lrlc, keys):
        calc.results["SW_BASE"] = calc.results["SW"]
        calc.results["NET_PAY_BASE_FLAG"] = calc.results["NET_PAY_FLAG"]
        return sw_for_pay
    base = _ml_calc(PetrophysicsCalculator(data), data, p)
    base.results = calc.results.copy()
    sw_base = _primary_sw(base, data, curve_mapping, p, vsh, rw, rsh, tctx, IssueLog(), rsh_auto,
                          only_primary=True)[0]
    if sw_hold is not None:
        held = np.isfinite(sw_hold)
        lrlc_run.shf_held += int(held.sum())
        sw_base_pay = pd.Series(np.where(held, sw_hold, sw_base.to_numpy(dtype=float)),
                                index=data.index)
    else:
        sw_base_pay = sw_base
    base.calculate_net_pay(vsh, phie, sw_base_pay, p["vsh_cutoff"], p["phi_cutoff"],
                           p["sw_cutoff"])
    calc.results["SW_BASE"] = sw_base
    calc.results["NET_PAY_BASE_FLAG"] = base.results["NET_PAY_FLAG"]
    return sw_base_pay


def _vpyr_bias_note(results, keys, warnings):
    """Info: pyrite in the net reservoir lowers the density porosity there."""
    if "VPYR" not in results.columns or "NET_RES_FLAG" not in results.columns:
        return
    vpyr = results["VPYR"].to_numpy(dtype=float)
    with np.errstate(invalid="ignore"):
        hit = (vpyr > 0.01) & (results["NET_RES_FLAG"].to_numpy() == 1)
    for key in dict.fromkeys(keys):
        count = int((hit & (keys == key)).sum())
        if count:
            where = "the unzoned interval" if key == UNZONED else f"zone {key}"
            warnings.add("LRLC_PYR_PHI_BIAS",
                         f"Pyrite above 1 percent in {count} net reservoir sample(s) in {where}: "
                         "the density porosity there is biased low (not corrected).",
                         zone=None if key == UNZONED else key)


def _sample_dz(data: pd.DataFrame):
    """Per-sample thickness of the run's samples (:func:`depth_increments`), or 0.1 ft."""
    if "DEPTH" in data.columns:
        return depth_increments(data["DEPTH"])
    return 0.1


def _pay_stats(results, vsh, phie, sw, dz, mask=None):
    """Net-pay numbers from the stored flags (same arithmetic as ``calculate_net_pay``).

    ``dz`` is the per-sample thickness aligned with ``results`` (or a scalar);
    ``mask`` selects one zone's samples.
    """
    if mask is not None:
        results, vsh, phie, sw = results[mask], vsh[mask], phie[mask], sw[mask]
        if not np.isscalar(dz):
            dz = np.asarray(dz, dtype=float)[np.asarray(mask, dtype=bool)]
    return pay_summary(
        results["GROSS_SAND_FLAG"].astype(bool),
        results["NET_RES_FLAG"].astype(bool),
        results["NET_PAY_FLAG"].astype(bool),
        vsh, phie, sw, dz,
    )


ZONE_SUMMARY_PARAMS = ("a", "m", "n", "rw", "rsh", "vsh_cutoff", "phi_cutoff", "sw_cutoff")


def _zone_rows(results, labels, data, pay_series, step, sources_by_zone, base=None):
    """Per-zone pay summary rows in depth order (spec §4.8).

    ``base`` is ``(baseline pay Sw, baseline dHCPV_NET_PAY)`` when the LRLC baseline exists;
    each row then also carries ``net_pay_base``, ``avg_sw_pay_base`` and ``hcpv_net_pay_base``.
    """
    rows = []
    base_results = None
    if base is not None and "NET_PAY_BASE_FLAG" in results.columns:
        base_results = results.copy()
        base_results["NET_PAY_FLAG"] = results["NET_PAY_BASE_FLAG"]
    for zone in _segment_order(labels, data["DEPTH"]):
        mask = labels == zone
        depth = data.loc[mask, "DEPTH"]
        row = {"zone": zone, "top": float(depth.min()), "bottom": float(depth.max()),
               "samples": int(mask.sum())}
        row.update(_pay_stats(results, *pay_series, step, mask))
        if "dHCPV_NET_PAY" in results.columns:
            row["hcpv_net_pay"] = float(results.loc[mask, "dHCPV_NET_PAY"].sum())
        if base_results is not None:
            st = _pay_stats(base_results, pay_series[0], pay_series[1], base[0], step, mask)
            row["net_pay_base"] = st["net_pay"]
            row["avg_sw_pay_base"] = st["avg_sw_pay"]
            row["hcpv_net_pay_base"] = float(np.asarray(base[1], dtype=float)[mask.to_numpy()].sum())
        table = sources_by_zone.get(zone, {})
        names = ZONE_SUMMARY_PARAMS
        if any(str(table.get(k, {}).get("source", "")).startswith("auto")
               for k in SHALE_PARAMS):
            names = names + SHALE_PARAMS
        row["params"] = {k: table[k] for k in names if k in table}
        rows.append(row)
    return rows


ZONE_CUTOFFS = (("vsh_cutoff", "pass_vsh"), ("phi_cutoff", "pass_phi"), ("sw_cutoff", "pass_sw"))


def cutoff_preview(vsh, phie, sw, cutoffs, step):
    """What ``cutoffs`` give for curves that exist (the Cutoffs page): the pass fraction of
    each cutoff and the gross, net reservoir and net pay thickness. Same rule and same
    result dict as the zone diagnostics of a run."""
    return _zone_diagnostics(vsh, phie, sw, cutoffs, step)


def _zone_diagnostics(vsh, phie, sw, cutoffs, step):
    """Why a zone has no gross / net reservoir / net pay (spec §9.1).

    ``vsh``, ``phie`` and ``sw`` are one zone's series; ``cutoffs`` holds the
    ``vsh_cutoff``, ``phi_cutoff`` and ``sw_cutoff`` applied in that zone; ``step``
    is the depth step (thicknesses are in the unit of the summary). Samples with a
    NaN in any of the three are not ``valid`` and count nowhere. Passing follows
    the pay flags: ``vsh < cutoff``, ``phie > cutoff``, ``sw < cutoff``.

    ``status``: ``no_data`` (no valid sample; fractions and ``limiting`` are
    ``None``), ``no_gross``, ``no_reservoir``, ``no_pay`` or ``ok``. ``limiting``
    is the cutoff with the lowest pass fraction among the samples that pass the
    other two (``None`` when every cutoff passes everything); a zone without
    gross, reservoir or pay names the Vsh, PHIE or Sw cutoff respectively.
    """
    vsh, phie, sw = (np.asarray(x, dtype=float) for x in (vsh, phie, sw))
    ok = np.isfinite(vsh) & np.isfinite(phie) & np.isfinite(sw)
    vsh, phie, sw = vsh[ok], phie[ok], sw[ok]
    if not np.isscalar(step):
        step = np.asarray(step, dtype=float)[ok]
    n = int(ok.sum())
    out = {"valid": n, "gross": 0.0, "pass_vsh": None, "pass_phi": None, "pass_sw": None,
           "net_reservoir": 0.0, "net_pay": 0.0, "status": "no_data", "limiting": None,
           "cutoffs": {k: float(cutoffs[k]) for k, _ in ZONE_CUTOFFS}}
    if n == 0:
        return out
    passes = {"vsh_cutoff": vsh < cutoffs["vsh_cutoff"],
              "phi_cutoff": phie > cutoffs["phi_cutoff"],
              "sw_cutoff": sw < cutoffs["sw_cutoff"]}
    gross = passes["vsh_cutoff"]
    reservoir = gross & passes["phi_cutoff"]
    pay = reservoir & passes["sw_cutoff"]
    for name, key in ZONE_CUTOFFS:
        out[key] = float(passes[name].sum() / n)
    out["gross"], out["net_reservoir"], out["net_pay"] = (
        float(np.sum(m * step)) for m in (gross, reservoir, pay))
    if not gross.any():
        out["status"], out["limiting"] = "no_gross", "vsh_cutoff"
    elif not reservoir.any():
        out["status"], out["limiting"] = "no_reservoir", "phi_cutoff"
    elif not pay.any():
        out["status"], out["limiting"] = "no_pay", "sw_cutoff"
    else:
        out["status"] = "ok"
        worst = 1.0
        for name, _ in ZONE_CUTOFFS:
            others = np.logical_and.reduce([v for k, v in passes.items() if k != name])
            if others.any():
                fraction = float(passes[name][others].mean())
                if fraction < worst:
                    worst, out["limiting"] = fraction, name
    return out


def zone_diagnostic_note(diag):
    """``(level, text)`` for a zone's diagnostics, or ``None`` when nothing needs a look.

    ``level`` is ``"warning"`` (no net reservoir) or ``"info"``. The wording is
    diagnostic: a tight or water-bearing zone is legitimate.
    """
    note = diag.get("note")
    base = _zone_status_note(diag)
    if note:
        text = f"GR baseline: {note}."
        base = ("info", text) if base is None else (base[0], f"{base[1]} {text}")
    lrlc = diag.get("lrlc_note")
    if lrlc:
        base = ("info", lrlc) if base is None else (base[0], f"{base[1]} {lrlc}")
    return base


def _ft(value):
    """A thickness for a note: one decimal below 10 ft, so 0.5 ft does not read 0."""
    return f"{value:.1f}" if value < 10 else f"{value:.0f}"


def _zone_status_note(diag):
    status, c = diag.get("status"), diag.get("cutoffs") or {}
    if status == "no_data":
        return "info", "No valid samples: VSH, PHIE or Sw is missing over the whole zone."
    if status == "no_gross":
        return "info", (f"No gross: the Vsh cutoff {c['vsh_cutoff']:.2f} passes 0% of "
                        f"{diag['valid']} samples. Shale by this cutoff, as expected for a seal; "
                        "check the cutoff if the zone should be reservoir.")
    if status == "no_reservoir":
        return "warning", (f"No net reservoir: PHIE cutoff {c['phi_cutoff']:.2f} passes 0% of "
                           f"{_ft(diag['gross'])} ft gross. Tight rock, or check the cutoff and "
                           "the porosity inputs (matrix, shale point).")
    if status == "no_pay":
        return "info", (f"No net pay: the Sw cutoff {c['sw_cutoff']:.2f} passes 0% of "
                        f"{_ft(diag['net_reservoir'])} ft net reservoir. May be water-bearing; "
                        "check the cutoff and the Rw inputs if pay is expected.")
    return None


def _zone_diagnostics_by_zone(labels, pay_series, step, sources_by_zone, log=None):
    """``{zone: diagnostics}`` using the cutoffs applied in each zone.

    A zone whose GRmax came from the well also adds an info ``ZONE_NO_SHALE`` to ``log``.
    """
    vsh, phie, sw = pay_series
    out = {}
    for zone in dict.fromkeys(labels.dropna()):
        mask = (labels == zone).to_numpy()
        table = sources_by_zone.get(zone, {})
        try:
            cutoffs = {k: table[k]["value"] for k, _ in ZONE_CUTOFFS}
        except KeyError:
            continue
        zone_step = step if np.isscalar(step) else np.asarray(step, dtype=float)[mask]
        out[zone] = _zone_diagnostics(vsh[mask], phie[mask], sw[mask], cutoffs, zone_step)
        note = str((table.get("gr_baseline") or {}).get("source", ""))
        if ZONE_NO_SHALE_NOTE in note:
            out[zone]["note"] = ZONE_NO_SHALE_NOTE
            if log is not None:
                log.add("ZONE_NO_SHALE", ZONE_NO_SHALE_NOTE, zone=zone)
    return out


def _lrlc_l2_summary(summary, run, results, data, labels, pay, p, curve_mapping, param_sources,
                     base_dhcpv, warnings):
    """Add ``ts``, ``guard``, ``validation`` and ``zones`` to ``summary["lrlc"]`` and the zone notes.

    Every block exists only when its feature is on, so a run with LRLC on and nothing
    selected keeps the summary it had.
    """
    out = summary["lrlc"]
    plan, lrlc = run.plan, run.lrlc
    n = len(data)
    dz = np.broadcast_to(np.asarray(_sample_dz(data), dtype=float), (n,))
    keys = zone_keys_for(data.index, labels)
    if labels is not None:
        keys = labels.to_numpy(dtype=object)
    ts_stats = {}
    if plan.ts_on and "VLAM" in results.columns:
        col = l2.block(lrlc, "thomas_stieber")["vsh_column"]
        vsh_arr = (results[col].to_numpy(dtype=float) if col in results.columns
                   else np.asarray(pay["vsh"], dtype=float))
        depth_arr = (pd.to_numeric(data["DEPTH"], errors="coerce").to_numpy(dtype=float)
                     if "DEPTH" in data.columns else None)
        ts_stats = l2.ts_stats_by_key(results, vsh_arr, keys, dz, lrlc, depth=depth_arr)
        out["ts"] = l2.ts_block(ts_stats, run.ts_notes, labels is not None)
    guard_zones = {}
    if run.guard_states or run.guard_decisions:
        out["guard"] = l2.guard_block(run.guard_states, run.guard_decisions, lrlc)
        guard_zones = {(z["zone"] if z["zone"] is not None else UNZONED): z
                       for z in out["guard"]["zones"]}
    if "NET_PAY_BASE_FLAG" in results.columns and pay.get("sw_base_pay") is not None:
        out["validation"] = l2.validation_block(
            results, _pay_stats, pay["vsh"], pay["phie"], pay["sw"], pay["sw_base_pay"],
            base_dhcpv, dz, summary.get("zones") or [], summary.get("shf"), run.shf_held,
            compare_stats)
        if run.shf_held:
            warnings.add("LRLC_BASE_SHF_HELD",
                         f"Pay Sw is taken from saturation height at {run.shf_held} sample(s); "
                         "the Rt correction changes pay only at the other samples.")
    if not plan.l2_on:
        return
    zone_list = ([(z, z) for z in _segment_order(labels, data["DEPTH"])] if labels is not None
                 else [(l2.WELL_ZONE, UNZONED)])

    def zone_settings(zone):
        key = UNZONED if zone == l2.WELL_ZONE else zone
        source = (param_sources or {}).get(zone) or (param_sources or {}).get(WELL_SOURCES_KEY) or {}

        def val(name):
            try:
                return float(source[name]["value"])
            except (KeyError, TypeError, ValueError):
                return float(p[name])
        return {"sw_cutoff": val("sw_cutoff"), "a": val("a"), "m": val("m")}

    rw_eff = (pd.concat(run.rw_eff_parts).reindex(data.index).to_numpy(dtype=float)
              if run.rw_eff_parts else np.full(n, np.nan))
    rt_curve = curve_mapping.get("RT", "RT")
    diag = l2.diagnose_all(
        results, keys if labels is not None else np.full(n, UNZONED, dtype=object), zone_list,
        dz, pd.to_numeric(data[rt_curve], errors="coerce").to_numpy(dtype=float), pay["vsh"],
        run.aux_array("PEF", data.index), rw_eff, lrlc, ts_stats, zone_settings,
        float(p["ws_qv"]), warnings)
    out["zones"] = diag
    zd = summary.get("zone_diagnostics") or {}
    for res in diag:
        zone = res["zone"]
        if zone in zd:
            text = l2.zone_note(res, guard_zones.get(zone))
            if text:
                zd[zone]["lrlc_note"] = text


def _shf_well_summary(p, curve_mapping, results, stages, tvd_source, warnings) -> dict:
    """``summary["shf"]``; the well-level notes go to ``warnings`` once."""
    shf = p["shf"]
    stages = [s for s in stages if s is not None]
    counts = new_counts()
    fluids, notes = {}, []
    for s in stages:
        merge_counts(counts, s.counts)
        fluids.update(s.fluids)
        notes.extend(s.issues)
    first = stages[0] if stages else None
    all_only = _shf_all_only(p)
    requested = bool(shf.get("use_for_pay"))
    refused = requested and pay_refused_for(shf, all_only)
    for note in tvd_source.notes:
        warnings.add("SHF_TVD_NOTE", note)
    if tvd_source.kind == "md" and not tvd_source.notes:
        warnings.add("SHF_TVD_NOTE", "Height computed on MD (assumed vertical).", severity="info")
    mapped = curve_mapping.get("TVD")
    if tvd_mnemonic_is_subsea(mapped):
        warnings.add("SHF_TVDSS_SUSPECT",
                     f"The mapped depth curve {mapped} looks like a subsea depth; heights above "
                     "the free water level need TVD measured from the same reference as KB.")
    if rock_types_zone_scoped(p.get("rock_types")):
        warnings.add("SHF_ZONE_SCOPE_RT",
                     "Rock types are fitted per zone; one saturation-height fit is used for all "
                     "types.")
    for code, text in dict.fromkeys(notes):
        warnings.add(code, text)
    for code, text, severity in shf_count_issues(counts, requested, refused):
        warnings.add(code, text, severity=severity)
    if requested and not refused:
        from_rt = perm_from_resistivity(first.perm_column if first else None, results,
                                        p.get("ml"))
        if from_rt is not None:
            warnings.add("SHF_PERM_FROM_RT", perm_from_resistivity_text(first.perm_column, from_rt))
    if fluids_at_defaults(shf, fluids):
        code, text, severity = fluids_default_issue(fluids, requested and not refused)
        warnings.add(code, text, severity=severity)
    contacts = shf.get("contacts") or {}
    return shf_summary(
        shf, results, counts, fluids, tvd_source.label,
        first.perm_column if first else None, first.phie_column if first else None,
        requested, refused, all_only,
        {"datum": contacts.get("datum") or "TVD", "kb_ft": contacts.get("kb_ft"),
         "default": contacts.get("default"), "zones": dict(contacts.get("zones") or {})})


def run_pipeline(
    data: pd.DataFrame,
    curve_mapping: Dict[str, str],
    params: Dict,
    progress: Optional[ProgressFn] = None,
    formation_tops=None,
    capture: Optional[list] = None,
    ml: Optional[pd.DataFrame] = None,
) -> Tuple[pd.DataFrame, Dict]:
    """Run the full deterministic evaluation.

    Args:
        data: Log DataFrame with a ``DEPTH`` column. Not mutated.
        curve_mapping: ``{"GR": mnemonic or "None", "RHOB": ..., "NPHI": ..., "DT": ..., "RT": ...}``.
        params: Plain dict; see :data:`PARAM_DEFAULTS`. Optional extras from
            :mod:`modules.param_scopes`: ``zone_plan`` (per-zone parameters)
            and ``param_info`` (provenance of the well-level values).
        progress: Optional ``callback(message, percent)``.
        formation_tops: ``FormationTops`` instance; needed for Per-Formation
            mode and for zones.
        capture: Optional list; each saturation stage appends one
            :class:`SegmentBasis` (used by the uncertainty module). None: nothing
            is recorded.

    Returns:
        ``(results, summary)`` where ``results`` is the original curves plus the
        computed columns (and ``ZONE`` when tops are given) and ``summary``
        holds net pay, HCPV, parameters and their sources (``param_sources``),
        the per-zone pay summary (``zones``), solver diagnostics, and warnings.

    Zones with an entry in ``zone_plan`` are computed as separate segments
    with their own parameters. All other samples are computed together with
    the well's parameters, exactly as an unzoned run (spec §4.6).

    Raises:
        PipelineError: no data, or nothing left after formation filtering.
    """
    emit = progress or (lambda message, percent: None)
    p = {**PARAM_DEFAULTS, **params}
    # Counts per consumer of samples left out because an input there is modelled (ML fills).
    ml_masked: Dict[str, set] = {}
    if p.get("ml"):
        p["curve_mapping"] = dict(curve_mapping)     # the mapping the run reads, fills included
        p["_ml_masked"] = ml_masked

    emit("Preparing data...", 5)
    if data is None:
        raise PipelineError("No data loaded. Please load a LAS file first.")

    data = data.copy()
    warnings = IssueLog()

    # Resistivity, density and slowness cannot be <= 0 (tool-off or casing
    # readings): NaN, counted. Session-restored frames bypass the parser.
    for logical in ("RT", "RHOB", "DT"):
        mnemonic = curve_mapping.get(logical, logical)
        for name, count in mask_nonpositive(data, [mnemonic]).items():
            warnings.add(f"{logical}_NONPOSITIVE",
                         f"{logical}: {count} samples ≤ 0 set to NaN" if name == logical
                         else f"{logical} ({name}): {count} samples ≤ 0 set to NaN")

    analysis_mode = p["analysis_mode"]
    selected_formations = p["selected_formations"]
    data = _filter_formations(data, p, formation_tops)
    missing = []
    if p["analysis_mode"] == "Per-Formation" and selected_formations and formation_tops:
        missing = formation_tops.missing_formations(selected_formations)
    if len(data) == 0:
        if missing and len(missing) == len(selected_formations):
            raise PipelineError(
                f"none of the selected formations ({', '.join(missing)}) "
                "exists in this well's tops")
        raise PipelineError("No data in selected formation(s)")
    if missing:
        warnings.add("FORMATION_MISSING",
                     f"Selected formations not in this well's tops: {', '.join(missing)}")

    labels = None
    if formation_tops is not None and getattr(formation_tops, "formations", None):
        labels, zone_warnings = assign_zones(data["DEPTH"], formation_tops)
        for text in zone_warnings:
            warnings.add("FORMATION_OVERLAP", text)
    plan = {}
    if labels is not None:
        present = set(labels.unique())
        plan = {z: e for z, e in (p.get("zone_plan") or {}).items() if z in present}

    bad_hole = _bad_hole_setup(data, p, labels)

    emit("Initializing calculator...", 10)
    calc = _ml_calc(PetrophysicsCalculator(data), data, p)
    stats_util = StatisticsUtils(data)
    rt_curve = curve_mapping.get("RT", "RT")
    has_rt = _has(rt_curve, data)
    tctx = temperature_context(data, p, curve_mapping)
    if tctx is not None:
        for note in tctx.source["notes"]:
            warnings.add("TEMPERATURE_NOTE", note)
        if p.get("ws_b_auto") and tctx.factor is None:
            warnings.add(
                "WS_B_RW_UNCORRECTED",
                "WS B from temperature uses Rw as entered (the Rw temperature correction is off)."
            )

    shf_tvd = shf_tvd_source = None
    shf_stages = []
    if p.get("shf"):
        shf_tvd_source = _tvd_source(data, p, curve_mapping, noun="heights")
        shf_tvd = pd.Series(shf_tvd_source.at(data["DEPTH"].to_numpy(dtype=float)),
                            index=data.index)

    # ---- Shale volume -------------------------------------------------------
    emit("Calculating VShale...", 20)
    vsh, gr_min, gr_max = _compute_vsh(calc, stats_util, data, curve_mapping, p, warnings)

    # ---- Porosity -----------------------------------------------------------
    emit("Calculating porosity...", 35)
    shale_failed = _resolve_shale_auto(data, curve_mapping, p, gr_min, gr_max, warnings)
    _compute_porosity(calc, vsh, data, curve_mapping, p, warnings)
    emit("Calculating effective porosity...", 45)

    # ---- Water saturation (well-level Rw / Rsh) -----------------------------
    emit("Calculating water saturation...", 55)
    rw, rsh, rw_source, rsh_source = p["rw"], p["rsh"], "manual", "manual"
    rw_rsh_info = {}
    if has_rt:
        rw, rsh, rw_source, rsh_source = _resolve_rw_rsh(
            stats_util, calc, vsh, rt_curve, p, warnings, tctx, rw_rsh_info
        )
    rsh_auto = rsh_source == "auto"
    well_sources = _well_sources(p, rw_source, rsh_source, shale_failed)
    well_table = _sources_table(
        p, well_sources, {"gr_baseline": [gr_min, gr_max], "rw": rw, "rsh": rsh}
    )
    sources_by_zone = {}
    solver_raw = {}
    flag_calcs = []     # calculators whose per-sample Sw / Swirr flags feed the diagnostics

    lrlc_run = _lrlc_setup(p, labels, data, curve_mapping, has_rt, warnings)
    if lrlc_run is not None:
        lrlc_run.planned = bool(plan)

    if not plan:
        emit("Calculating Swirr...", 65)
        pay = _saturation_to_pay(calc, data, curve_mapping, p, vsh, rw, rsh, tctx, warnings,
                                 rsh_auto, labels, shf_tvd, lrlc_run=lrlc_run, ml=ml)
        shf_stages = [pay["shf"]]
        if capture is not None:
            _capture_basis(capture, None, np.arange(len(data)), dict(p), rw, rsh, rsh_auto, tctx,
                           rw_rsh_info.get("rw_quality"), pay, pay["sw_hold"])
        emit("Calculating permeability...", 75)
        emit("Calculating net pay...", 85)
        summary = dict(pay["summary"])
        _merge_diagnostics(solver_raw, calc.solver_diagnostics)
        flag_calcs.append(calc)
    else:
        # Planned zones run as their own segments; every other sample runs
        # together with the well's parameters.
        well = {"gr": (gr_min, gr_max), "rw": rw, "rsh": rsh, "rsh_auto": rsh_auto,
                "sources": well_sources}
        zones = [z for z in _segment_order(labels, data["DEPTH"]) if z in plan]
        parts, pays = [], []
        for i, zone in enumerate(zones):
            emit(f"Calculating zone {zone}...", 55 + int(25 * i / len(zones)))
            seg_calc, seg_pay, table = _zone_curves(
                data[labels == zone], curve_mapping, p, plan[zone], well, tctx, warnings, zone,
                capture, np.flatnonzero((labels == zone).to_numpy()), shf_tvd, lrlc_run, ml,
            )
            parts.append(seg_calc.results)
            pays.append(seg_pay)
            sources_by_zone[zone] = table
            _merge_diagnostics(solver_raw, seg_calc.solver_diagnostics)
            flag_calcs.append(seg_calc)
        rest = ~labels.isin(zones)
        if rest.any():
            rest_data = data[rest]
            rest_calc = _ml_calc(PetrophysicsCalculator(rest_data), rest_data, p)
            sp = {**p, "vsh_baseline_method": GR_MANUAL,
                  "gr_min_manual": gr_min, "gr_max_manual": gr_max}
            rest_vsh, _, _ = _compute_vsh(
                rest_calc, StatisticsUtils(rest_data), rest_data, curve_mapping, sp, warnings
            )
            _compute_porosity(rest_calc, rest_vsh, rest_data, curve_mapping, sp, warnings)
            rest_pay = _saturation_to_pay(rest_calc, rest_data, curve_mapping, sp, rest_vsh,
                                          rw, rsh, tctx, warnings, rsh_auto, labels[rest], shf_tvd,
                                          lrlc_run=lrlc_run, ml=ml)
            pays.append(rest_pay)
            if capture is not None:
                _capture_basis(capture, None, np.flatnonzero(rest.to_numpy()), sp, rw, rsh,
                               rsh_auto, tctx, rw_rsh_info.get("rw_quality"), rest_pay,
                               rest_pay["sw_hold"])
            parts.append(rest_calc.results)
            _merge_diagnostics(solver_raw, rest_calc.solver_diagnostics)
            flag_calcs.append(rest_calc)
        emit("Calculating net pay...", 85)
        calc.results = pd.concat(parts).reindex(data.index)
        shf_stages = [pp["shf"] for pp in pays]
        pay = {k: pd.concat([pp[k] for pp in pays]).reindex(data.index)
               for k in ("vsh", "phie", "sw", "swirr")}
        if all(pp.get("sw_base_pay") is not None for pp in pays):
            pay["sw_base_pay"] = pd.concat([pp["sw_base_pay"] for pp in pays]).reindex(data.index)
        summary = _pay_stats(calc.results, pay["vsh"], pay["phie"], pay["sw"], _sample_dz(data))
        warnings.dedupe()

    emit("Calculating HCPV...", 88)
    hcpv = calc.calculate_hcpv(
        phie=pay["phie"],
        sw=pay["sw"],
        depth=data["DEPTH"],
        net_res_flag=calc.results.get("NET_RES_FLAG"),
        net_pay_flag=calc.results.get("NET_PAY_FLAG"),
    )

    base_dhcpv = None
    if "NET_PAY_BASE_FLAG" in calc.results.columns and pay.get("sw_base_pay") is not None:
        fork = _ml_calc(PetrophysicsCalculator(data), data, p)
        fork.results = calc.results.copy()
        fork.calculate_hcpv(
            phie=pay["phie"], sw=pay["sw_base_pay"], depth=data["DEPTH"],
            net_res_flag=calc.results.get("NET_RES_FLAG"),
            net_pay_flag=calc.results["NET_PAY_BASE_FLAG"])
        base_dhcpv = fork.results["dHCPV_NET_PAY"]

    # ---- Summary ------------------------------------------------------------
    emit("Finalizing results...", 95)
    if labels is not None:
        calc.results["ZONE"] = labels
    survey_source = _tvd_source(data, p, curve_mapping) if p.get("tvd_survey") else None
    if survey_source is not None and survey_source.kind == "survey":
        calc.results["TVD_CALC"] = pd.Series(
            survey_source.at(data["DEPTH"].to_numpy(dtype=float)), index=data.index)
        summary["tvd_source"] = survey_source.label
        for code, text in survey_source.survey_issues:
            warnings.add(code, text)
    if p.get("ml"):
        ml_flag = ml_input_flag(data, p)
        if ml_flag is not None:
            calc.results["ML_INPUT_FLAG"] = pd.Series(ml_flag, index=data.index)
    if bad_hole is not None:
        calc.results[BAD_HOLE_FLAG] = pd.Series(bad_hole.flag.astype(int), index=data.index)
    elastic_out = (_lrlc_elastic_pass(lrlc_run, calc, data, curve_mapping, pay, warnings, p)
                   if lrlc_run is not None else None)
    results = calc.export_results()
    renamed = getattr(calc, "renamed_inputs", [])
    if renamed:
        warnings.add(
            "INPUT_RENAMED",
            f"input curves {', '.join(renamed)} kept as "
            f"{', '.join(c + '_IN' for c in renamed)}")
    summary["gr_min"] = gr_min
    summary["gr_max"] = gr_max
    summary["rw"] = rw
    summary["rsh"] = rsh
    summary["rw_source"] = rw_source
    summary["rsh_source"] = rsh_source
    summary.update(rw_rsh_info)     # rw_quality and sample counts, only for auto Rw / Rsh
    n_swirr = int(pay["swirr"].notna().sum())
    swirr_counts = _swirr_warnings(flag_calcs, data.index, warnings, n_swirr)
    summary["swirr_method"] = _swirr_method_label(
        p["swirr_method"], swirr_counts["fallback_samples"], warnings)
    summary["swirr_diagnostics"] = {
        "method_used": summary["swirr_method"], "samples": n_swirr, **swirr_counts}
    summary["swirr_mean"] = pay["swirr"].mean()
    summary["analysis_mode"] = analysis_mode
    summary["selected_formations"] = selected_formations
    summary["data_points"] = len(data)
    if tctx is not None and tctx.factor is not None:
        rw_at_depth = rw * tctx.factor
        summary["rw_ref_temp"] = float(p["rw_ref_temp"])
        summary["rw_at_depth_range"] = [float(rw_at_depth.min()), float(rw_at_depth.max())]
        # Rsh: auto estimates are at the Rw reference temperature; a manual one
        # is corrected only from rsh_ref_temp.
        rsh_ref = float(p["rw_ref_temp"]) if rsh_auto else p.get("rsh_ref_temp")
        rsh_at_depth = _rsh_effective(rsh, rsh_auto, p, tctx, data.index)
        summary["rsh_temperature"] = {
            "corrected": rsh_ref is not None,
            "ref_temp": None if rsh_ref is None else float(rsh_ref),
            "range": [float(np.min(rsh_at_depth)), float(np.max(rsh_at_depth))],
        }
    if tctx is not None:
        summary["temperature"] = tctx.source

    param_sources = {WELL_SOURCES_KEY: well_table}
    if tctx is not None:
        param_sources["temperature"] = tctx.source
    if labels is not None:
        for zone in _segment_order(labels, data["DEPTH"]):
            param_sources[zone] = sources_by_zone.get(zone, well_table)
    summary["param_sources"] = param_sources
    summary["zones"] = (
        _zone_rows(calc.results, labels, data, (pay["vsh"], pay["phie"], pay["sw"]),
                   _sample_dz(data), param_sources,
                   None if base_dhcpv is None else (pay["sw_base_pay"], base_dhcpv))
        if labels is not None else []
    )
    if summary["zones"]:
        summary["zone_diagnostics"] = _zone_diagnostics_by_zone(
            labels, (pay["vsh"], pay["phie"], pay["sw"]),
            _sample_dz(data), param_sources, warnings)

    if p["rock_typing_enabled"] and p["rock_types"]:
        if "ROCK_TYPE" in calc.results.columns:
            infos = [c.rock_type_info for c in flag_calcs if hasattr(c, "rock_type_info")]
            info = pd.concat(infos).reindex(data.index) if infos else None
            summary["rock_types"] = rock_type_rows(
                calc.results, pay["vsh"], pay["phie"], pay["sw"], _sample_dz(data), labels,
                p["rock_types"], info, _primary_perm(p, calc.results)[0],
                ml_mode=bool((p.get("ml") or {}).get("rock_type")))
    elif p["rock_typing_enabled"]:
        warnings.add("ROCK_TYPES_NO_DEFINITIONS",
                     "Rock typing is on but no definitions are applied; no rock types computed.")

    if p.get("shf"):
        summary["shf"] = _shf_well_summary(
            p, curve_mapping, calc.results, shf_stages, shf_tvd_source, warnings)

    if p.get("ml"):
        summary["ml"] = ml_run_summary(
            p, data, calc.results, {k: len(v) for k, v in ml_masked.items()}, warnings)

    if p.get("conditioning"):
        summary["conditioning"] = _conditioning_summary(p, data, bad_hole, calc.results, warnings)

    if lrlc_run is not None:
        rt_measured = pd.to_numeric(data[rt_curve], errors="coerce").to_numpy(dtype=float)
        summary["lrlc"] = lrlc_summary(
            lrlc_run, calc.results, rt_measured, pay["vsh"], pay["phie"], labels,
            _sample_dz(data), p, summary, param_sources, warnings, elastic=elastic_out)
        _lrlc_l2_summary(summary, lrlc_run, calc.results, data, labels, pay, p, curve_mapping,
                         param_sources, base_dhcpv, warnings)
    elif p.get("lrlc"):
        summary["lrlc"] = {"version": 1, "skipped": "no RT"}

    vsh_cutoffs = {}
    for zone in (dict.fromkeys(labels.dropna()) if labels is not None else ()):
        try:
            vsh_cutoffs[zone] = float(param_sources[zone]["vsh_cutoff"]["value"])
        except (KeyError, TypeError, ValueError):
            pass
    solver_diagnostics = _sw_solver_diagnostics(
        flag_calcs, labels, data.index, pay["vsh"], vsh_cutoffs, p["vsh_cutoff"], warnings
    )
    for method, diagnostics in solver_raw.items():
        counts = solver_diagnostics.setdefault(method, {
            "no_root": int(diagnostics.get("no_root", 0)),
            "failed": int(diagnostics.get("failed", 0)),
        })
        if counts["no_root"] or counts["failed"]:
            warnings.add(
                "SOLVER_FAILED",
                f"{method}: {counts['no_root']} no-root, {counts['failed']} failed solver points."
            )
    summary["solver_diagnostics"] = solver_diagnostics

    if not has_rt:
        warnings.add("SW_DEFAULTED_NO_RT",
                     "Water saturation defaulted to 1.0 because no RT curve was available.")
    summary["warnings"] = list(warnings)
    summary["issues"] = list(warnings.issues)

    if "HCPV_CUM" in hcpv:
        def _last(series):
            return float(series.iloc[-1]) if len(series) > 0 else 0.0
        summary["hcpv_gross"] = _last(hcpv["HCPV_CUM"])
        summary["hcpv_net_res"] = _last(hcpv["HCPV_CUM_NET_RES"])
        summary["hcpv_net_pay"] = _last(hcpv["HCPV_CUM_NET_PAY"])

    emit("Analysis complete!", 100)
    return results, summary
