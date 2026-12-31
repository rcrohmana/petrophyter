"""Monte Carlo on porosity points, GR baseline and temperature gradient, and draws between wells."""

import copy

import numpy as np
import pytest
from PyQt6.QtGui import QShowEvent
from scipy import stats

from modules import uncertainty as U
from modules.param_scopes import GR_MANUAL
from modules.pipeline import run_pipeline
from services.analysis_service import snapshot_well
from services.export_service import uncertainty_header_frame
from services.session_service import session_version_for
from tests.golden.cases import ML_CASES, build_case, build_ml_model
from tests.test_lrlc_uncertainty import CALLS, freeze, lrlc_p, register_test_steps  # noqa: F401
from tests.test_session_v2 import three_wells  # noqa: F401
from tests.test_uncertainty import cfg_for, make_cfg, synth_frozen, zone_plan_for
from tests.test_uncertainty_params import cfg, page, window  # noqa: F401

NEW = U.LATER_PARAMS
KEYS = ("hcpv_net_pay", "hcpv_net_res", "net_pay", "avg_phie_pay", "avg_sw_pay")
OFFSETS = {"rho_matrix": 0.015, "rho_fluid": -0.02, "rho_shale": -0.03, "nphi_shale": 0.03,
           "nphi_matrix": 0.01, "gr_min": 7.0, "gr_max": -9.0, "temp_gradient": 0.12}
FIXED = {"rw": 0.08, "rw_mode": "manual", "rsh": 4.0, "rsh_mode": "manual", "rsh_ref_temp": 80.0,
         "temp_correction": True, "vsh_baseline_method": GR_MANUAL, "gr_min_manual": 30.0,
         "gr_max_manual": 115.0, "nphi_matrix": -0.02}
KEY_OF = {"gr_min": "gr_min_manual", "gr_max": "gr_max_manual"}
SCENARIOS = {
    "simandoux": ("defaults_whole_well", {}),
    "gas_rms": ("gas_all_sw_models", {"gas_correction_enabled": True, "primary_phie_method": "PHIE_GAS"}),
    "waxman_auto_b": ("gas_all_sw_models", {"ws_b_auto": True, "sw_primary_method": "Waxman-Smits",
                                            "sw_methods": ["Waxman-Smits"]}),
    "dual_water": ("dual_water_primary", {}),
    "two_vsh_methods": ("defaults_whole_well", {"vsh_methods": ["Linear", "Larionov Tertiary"],
                                                "vsh_primary_method": "Larionov Tertiary"}),
    "density_only": ("defaults_whole_well", {"primary_phie_method": "PHIE_D"}),
    "zoned": ("rock_typing_enabled", {}),
}


def scenario(name):
    case, extra = SCENARIOS[name]
    data, mapping, params, tops = build_case(case)
    params = {**params, **FIXED, **extra}
    if name == "zoned":
        params["zone_plan"] = zone_plan_for(params)
    return data, mapping, params, tops


def moved(params, theta):
    out = dict(params)
    for name, off in theta.items():
        if name not in NEW:
            continue
        key = KEY_OF.get(name, name)
        base = {**{"rho_matrix": 2.65, "rho_fluid": 1.0, "rho_shale": 2.45, "nphi_shale": 0.35,
                   "temp_gradient": 1.5}, **params}[key]
        out[key] = U.apply_offset(name, base, off, U.DEFAULT_MODES[name])[0]
    return out


@pytest.mark.parametrize("name", list(SCENARIOS))
def test_a_fixed_offset_equals_a_run_with_that_parameter(name):
    data, mapping, params, tops = scenario(name)
    fw = U.freeze_well("w", "w", data, mapping, params, tops)
    assert name != "zoned" or len(fw.segments) == 2
    base = U.evaluate(fw, {})["well"]
    thetas = [{n: OFFSETS[n]} for n in NEW] + [dict(OFFSETS), {**OFFSETS, "m": 0.1, "sw_cutoff": -0.03},
                                               {"rho_matrix": 0.015}]
    changed = set()
    for theta in thetas:
        got = U.evaluate(fw, theta)
        change = moved(params, theta)
        for k in ("m", "sw_cutoff"):
            if k in theta:
                change[k] = params.get(k, {"m": 2.15, "sw_cutoff": 0.6}[k]) + theta[k]
        if name == "zoned":
            change["zone_plan"] = zone_plan_for(change)
            if "m" in theta:                  # the zone holds an m of its own: compare the rest
                continue
        _, summary = run_pipeline(data, mapping, change, None, tops)
        for k in KEYS:
            np.testing.assert_allclose(got["well"][k], summary[k], rtol=1e-9, equal_nan=True,
                                       err_msg=f"{theta} {k}")
        if got["well"] != base:
            changed.update(theta)
    assert set(OFFSETS) - changed <= ({"rho_fluid", "nphi_shale", "nphi_matrix"} if name == "density_only"
                                      else set())
    assert U.evaluate(fw, {})["well"] == base            # nothing is left behind in the frozen well


@pytest.mark.parametrize("name", [
    "defaults_whole_well", "gas_all_sw_models", "dual_water_primary", "per_formation_lower",
    "rock_typing_enabled", "mixed_depth_step", "shaly_manual_baseline", "lrlc_laminated", "lrlc_decon",
    "lrlc_invasion", "lrlc_pyrite", "lrlc_variable_mn", "ml_fill_nphi"])
def test_offset_zero_is_the_deterministic_result(name):
    if name in ML_CASES:
        model = build_ml_model(name)
        s = snapshot_well(model, model._well)
        fw = U.freeze_well(s.key, "w", s.data, s.curve_mapping, s.params, s.formation_tops, ml=s.ml)
        assert fw.base_summary["ml"]["inputs"]
    else:
        fw = U.freeze_well("w", "w", *build_case(name))
    got = U.evaluate(fw, {n: 0.0 for n in NEW})
    for k in KEYS:
        np.testing.assert_allclose(got["well"][k], fw.base_summary[k], rtol=1e-9, equal_nan=True, err_msg=k)
    assert not any(got["clipped"].values())


def test_automatic_estimates_are_varied_not_repeated():
    data, mapping, params, tops = build_case("defaults_whole_well")
    params = {**params, "rw_mode": "auto", "rsh_mode": "auto", "vsh_baseline_method": "Statistically (Auto)"}
    fw = U.freeze_well("w", "w", data, mapping, params, tops)
    s = fw.base_summary
    fixed = {**params, "rw_mode": "manual", "rw": s["rw"], "rsh_mode": "manual", "rsh": s["rsh"],
             "vsh_baseline_method": GR_MANUAL, "gr_min_manual": s["gr_min"] + 5.0,
             "gr_max_manual": s["gr_max"]}
    _, want = run_pipeline(data, mapping, fixed, None, tops)
    got = U.evaluate(fw, {"gr_min": 5.0})["well"]
    for k in KEYS:
        np.testing.assert_allclose(got[k], want[k], rtol=1e-9, equal_nan=True, err_msg=k)


def test_the_baseline_keeps_its_separation():
    data, mapping, params, tops = scenario("simandoux")
    fw = U.freeze_well("w", "w", data, mapping, params, tops)
    seg = fw.segments[0]
    flags = {"gr_min": False, "gr_max": False}

    def pair(**theta):
        return U._gr_baseline(seg.params, theta, lambda n, b: U.apply_offset(n, b, theta[n], "additive")[0],
                              flags)

    assert pair(gr_min=5.0, gr_max=-5.0) == (35.0, 110.0) and not any(flags.values())
    assert pair(gr_min=80.0) == (95.0, 115.0) and flags == {"gr_min": True, "gr_max": False}
    assert pair(gr_min=10.0, gr_max=-90.0) == (40.0, 60.0) and flags["gr_max"]
    assert pair(gr_min=-50.0)[0] == 0.0
    assert U.evaluate(fw, {"gr_min": 80.0})["clipped"] == {"gr_min": True}


def test_the_gradient_reaches_the_replayed_chain(register_test_steps):  # noqa: F811
    extra = {"temp_correction": True, "rsh_ref_temp": 80.0}
    data, mapping, params, tops = freeze(lrlc=lrlc_p(steps=["test_rsh"]))[1]
    params = {**params, **extra}
    fw = U.freeze_well("w", "w", data, mapping, params, tops)
    CALLS.clear()
    got = U.evaluate(fw, {"temp_gradient": 0.3})["well"]
    assert CALLS["test_rsh"] > 0        # this step scales Rt with Rsh, so the change in Rw cancels
    _, want = run_pipeline(data, mapping, moved(params, {"temp_gradient": 0.3}), None, tops)
    for k in KEYS:
        np.testing.assert_allclose(got[k], want[k], rtol=1e-9, equal_nan=True, err_msg=k)


def test_a_gradient_without_a_temperature_is_reported():
    a, b = synth_frozen("a", 0.25, 0.5), synth_frozen("b", 0.2, 0.4)
    r = U.run_monte_carlo([a, b], cfg_for(("temp_gradient",), n=50))
    assert np.ptp(r.values[("field", "hcpv_net_pay")]) == 0 and U.NO_TEMPERATURE in r.warnings


def test_an_old_setup_keeps_its_draws_and_its_session_text():
    names = U.PARAM_ORDER[:8]
    c = make_cfg(names=names)
    d = U.config_to_dict(c)
    assert set(d["distributions"]) == set(names) and "well_draws" not in d
    assert not U.uses_later_setup(c)
    more = make_cfg(names=names + ("gr_min",))
    assert U.uses_later_setup(more) and U.sample_parameters(c).names == names


# ---- draws between wells -------------------------------------------------------------------
MIX = ("rw", "rsh", "rho_matrix", "rho_shale", "gr_min")


def test_shared_and_rho_one_are_the_same_draws():
    c = make_cfg(names=MIX, n=200)
    draws = U.sample_parameters(c)
    assert U.sample_well(c, draws, "a", ("rsh",)) is draws.offsets
    c.well_draws, c.well_rho = "correlated", 1.0
    assert U.sample_well(c, draws, "a", ("rsh",)) is draws.offsets
    c.well_rho = 0.999999
    near = U.sample_well(c, draws, "a", ("rsh",))
    np.testing.assert_allclose(near, draws.offsets, atol=2e-3)


@pytest.mark.parametrize("sampling", ["lhs", "random"])
@pytest.mark.parametrize("rho", [0.0, 0.3, 0.8])
def test_wells_correlate_as_asked_and_keep_marginals_and_pairs(sampling, rho):
    c = make_cfg(names=MIX, n=4000, sampling=sampling)
    c.correlations = {("rw", "rsh"): 0.6, ("rsh", "gr_min"): -0.4}
    c.well_draws, c.well_rho = "correlated", rho
    draws = U.sample_parameters(c)
    own = tuple(nm for nm in draws.names if c.is_per_well(nm))
    assert own == ("rsh", "rho_shale", "gr_min")
    a, b = (U.sample_well(c, draws, k, own) for k in ("a", "b"))
    j = {nm: i for i, nm in enumerate(draws.names)}
    for nm in ("rw", "rho_matrix"):
        np.testing.assert_array_equal(a[:, j[nm]], draws.offsets[:, j[nm]])

    def rank(x, y):
        return stats.spearmanr(x, y)[0]

    # rho_shale has no pair, so its correlation between wells is the one asked for.
    assert rank(a[:, j["rho_shale"]], b[:, j["rho_shale"]]) == pytest.approx(rho, abs=0.05)
    for w in (a, b):
        assert rank(w[:, j["rw"]], w[:, j["rsh"]]) == pytest.approx(0.6, abs=0.04)
        assert rank(w[:, j["rsh"]], w[:, j["gr_min"]]) == pytest.approx(-0.4, abs=0.05)
        for q in (0.1, 0.5, 0.9):
            assert np.quantile(w[:, j["gr_min"]], q) == pytest.approx(
                U.marginal_quantile(c.distributions["gr_min"], q), abs=0.6)


def five(n=5):
    fw = synth_frozen("w0", 0.22, 0.45)
    out = []
    for i in range(n):
        w = copy.copy(fw)
        w.key = w.name = f"w{i}"
        out.append(w)
    return out


def test_independent_field_range_is_narrower_and_a_new_well_changes_nothing():
    c = cfg_for(("rho_shale", "gr_min", "rho_matrix"), n=300)
    c.distributions["rho_matrix"].per_well = True
    shared = U.run_monte_carlo(five(), c)
    assert shared.well_offsets == {} and shared.per_well == {}
    c.well_draws = "independent"
    ind = U.run_monte_carlo(five(), c)
    f = ("field", "hcpv_net_pay")

    def width(r):
        return r.stats[f]["p10"] - r.stats[f]["p90"]

    assert width(ind) < 0.6 * width(shared)
    assert ind.stats[("w1", "hcpv_net_pay")]["p50"] == pytest.approx(
        shared.stats[("w1", "hcpv_net_pay")]["p50"], rel=0.02)
    more = U.run_monte_carlo(five(6), c)
    for k in ind.well_offsets:
        np.testing.assert_array_equal(more.well_offsets[k], ind.well_offsets[k])
        np.testing.assert_array_equal(more.values[(k, "hcpv_net_pay")], ind.values[(k, "hcpv_net_pay")])
    one = cfg_for(("rho_matrix",), n=300, well_draws="independent")
    one.distributions["rho_matrix"].per_well = True
    assert abs(U.run_monte_carlo(five(), one).rank_corr["hcpv_net_pay"]["rho_matrix"]) > 0.9
    c.well_draws, c.well_rho = "correlated", 1.0
    same = U.run_monte_carlo(five(), c)
    np.testing.assert_array_equal(same.values[f], shared.values[f])


def test_defaults_of_the_per_well_marks():
    c = U.UncertaintyConfig()
    marked = {n for n in U.PARAM_ORDER if c.is_per_well(n)}
    assert marked == {"rsh", "rho_shale", "nphi_shale", "gr_min", "gr_max"}
    assert c.is_per_well("temp_gradient", header_gradient=True)
    c.distributions["temp_gradient"].per_well = False
    assert not c.is_per_well("temp_gradient", header_gradient=True)
    assert U.header_gradient({"param_info": {"temp_gradient": {"source": "auto (LAS header)"}}})
    assert not U.header_gradient({}) and not U.header_gradient(None)


def test_text_config_round_trip_and_errors():
    assert U.not_varied_text(names=("rw", "m")) == U.NOT_VARIED
    text = U.not_varied_text(names=("rho_matrix", "gr_min", "temp_gradient"))
    assert "matrix density" not in text and "fluid density" in text and "GR shale baseline" in text
    assert "surface temperature" in text and "sonic points" in text and text.endswith("depth")
    c = make_cfg(names=("rsh", "nphi_shale"))
    c.well_draws, c.well_rho, c.distributions["rsh"].per_well = "correlated", 0.3, False
    back = U.config_from_dict(U.config_to_dict(c))
    assert back == c
    c.well_rho = 1.5
    assert any("between 0 and 1" in e for e in U.validate_config(c))
    c.well_draws = "x"
    assert any("between wells" in e for e in U.validate_config(c))
    r = U.run_monte_carlo([synth_frozen("a", 0.25, 0.5)], back)
    frame = uncertainty_header_frame(r, False).set_index("Item")["Value"]
    assert frame["Draws between wells"] == "Correlated, rho 0.3 (per well: nphi_shale)"
    assert "shale neutron" not in frame["Not varied"]


def test_session_version(three_wells):  # noqa: F811
    model, _ = three_wells
    model.project.uncertainty = make_cfg(names=("a", "m"))
    assert session_version_for(model) == "2.3"
    model.project.uncertainty = make_cfg(names=("a", "rho_fluid"))
    assert session_version_for(model) == "2.12"
    model.project.uncertainty = make_cfg(names=("a",))
    model.project.uncertainty.well_draws = "independent"
    assert session_version_for(model) == "2.12"


# ---- the page ------------------------------------------------------------------------------
def test_page_starts_empty_and_marks_follow_the_choice(window, page):  # noqa: F811
    c = cfg(window)
    row = page._rows["gr_min"]
    assert not row.enable.isChecked() and [s.value() for s in row.spins.values()] == [0.0] * 4
    page.suggest_btn.click()
    assert (c.distributions["gr_min"].low, c.distributions["gr_min"].high) == (-10.0, 10.0)
    assert not any(r.enable.isChecked() for r in page._rows.values())
    row.enable.setChecked(True)
    assert row.per_well.isChecked() and not row.per_well.isEnabled()
    assert not page.well_rho_spin.isEnabled() and "move together" in page.info_label.text()
    page.draws_combo.setCurrentIndex(page.draws_combo.findData("correlated"))
    assert c.well_draws == "correlated" and row.per_well.isEnabled() and page.well_rho_spin.isEnabled()
    assert c.distributions["gr_min"].per_well is None
    row.per_well.click()
    assert c.distributions["gr_min"].per_well is False
    page.well_rho_spin.setValue(0.25)
    assert c.well_rho == 0.25 and "GR shale baseline" in page.info_label.text()
    assert not page._rows["rw"].per_well.isChecked()


def test_page_says_when_the_gradient_does_nothing(window, page):  # noqa: F811
    ds = window.model.project.wells[0] if window.model.project.wells else None
    page._rows["temp_gradient"].enable.setChecked(True)
    if ds is None:
        assert page._temperature_note() == ""
        from models.project import WellDataset
        window.model.project.add_well(WellDataset(key="WELL:A", display_name="A"), activate=True)
        page._refresh_status()
    assert "no effect" in page.status_label.text()
    window.model.temp_correction = True
    page._refresh_status()
    assert "no effect" not in page.status_label.text()


def test_the_gradient_note_follows_a_change_made_on_another_page(window, page):  # noqa: F811
    from models.project import WellDataset
    window.model.project.add_well(WellDataset(key="WELL:T", display_name="T"), activate=True)
    page._rows["temp_gradient"].enable.setChecked(True)
    assert "no effect" in page.status_label.text()
    window.model.temp_correction = True
    page.showEvent(QShowEvent())                    # back on this page, nothing edited here
    assert "no effect" not in page.status_label.text()


def test_a_failed_solve_leaves_no_row_limit(monkeypatch):
    fw = synth_frozen("a", 0.25, 0.5)

    def fail(*args, **kwargs):
        raise RuntimeError("solver")

    monkeypatch.setattr(U, "_primary_sw_values", fail)
    with pytest.raises(RuntimeError):
        U.evaluate(fw, {"rw": 0.1})
    assert fw.segments[0].calc.sw_rows is None
