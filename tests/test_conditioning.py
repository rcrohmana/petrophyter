"""Log conditioning (v2.4.1): bad-hole rule, despiking, core depth shift, and what they reach."""

import io
import json

import numpy as np
import pandas as pd
import pytest

from models.app_model import AppModel
from modules import conditioning as cond
from modules.formation_tops import FormationTops
from modules.las_handler import export_merged_las
from modules.las_utils import density_correction_gcc, normalize_curve_units
from modules.param_diff import describe, param_changes
from modules.pipeline import run_pipeline
from services.analysis_service import AnalysisService, snapshot_well
from services.conditioning_service import (
    add_despiked, carry_over, refresh_curves, remove_despiked, set_bad_hole, set_core_shift,
    update_despiked)
from services.export_service import ExportService, provenance_block
from services.load_service import build_well, parse_file
from services.session_service import SessionService, session_version_for

BIT = 8.5


def frame(n=800, seed=3):
    """Alternating 20 ft sand and shale; the lower half of every shale is washed out, and its
    density and neutron there read mud."""
    rng = np.random.default_rng(seed)
    depth = 5000.0 + 0.5 * np.arange(n)
    bed = (np.arange(n) // 40) % 2 == 1                      # True: shale
    low = bed & ((np.arange(n) % 40) >= 20)
    gr = np.where(bed, 120.0, 30.0) + rng.normal(0, 2, n)
    rhob = np.where(bed, 2.50, 2.30) + rng.normal(0, 0.01, n)
    nphi = np.where(bed, 0.32, 0.20) + rng.normal(0, 0.005, n)
    dt = np.where(bed, 95.0, 80.0) + rng.normal(0, 1, n)
    rt = np.where(bed, 4.0, np.where(np.arange(n) < n // 2, 40.0, 1.5)) * np.exp(rng.normal(0, .05, n))
    rhob[low], nphi[low] = rhob[low] - 0.22, nphi[low] + 0.12
    cali = np.full(n, BIT) + rng.normal(0, 0.05, n)
    cali[low] += 4.0
    drho = rng.normal(0.01, 0.005, n)
    return pd.DataFrame({"DEPTH": depth, "GR": gr, "RHOB": rhob, "NPHI": nphi, "DT": dt, "RT": rt,
                         "CALI": cali, "DRHO": drho}), low


def las_well(tmp_path, data, name="COND-1"):
    path = tmp_path / f"{name}.las"
    path.write_text(export_merged_las(data, {"well_name": name}), encoding="utf-8")
    parsed = parse_file(str(path))
    assert parsed.ok, parsed.error
    return build_well([parsed])


def model_of(ds, bit=BIT):
    model = AppModel()
    ds.bit_size = bit
    model.add_well(ds)
    return model


@pytest.fixture
def well(tmp_path):
    data, low = frame()
    ds = las_well(tmp_path, data)
    return model_of(ds), ds, low


def run(model, ds):
    snap = snapshot_well(model, ds)
    results, summary = run_pipeline(snap.data, snap.curve_mapping, snap.params,
                                    formation_tops=snap.formation_tops, ml=snap.ml)
    ds.results, ds.summary, ds.calculated = results, summary, True
    ds.run_params_hash = snap.params_hash
    ds.last_run = {"params": snap.params, "state": snap.state, "tops": snap.tops}
    return results, summary


def issues(summary, code):
    return [i for i in summary["issues"] if i["code"] == code]


def rule(**changes):
    return {**cond.default_bad_hole(), **changes}


TOPS = "Formation\tTop (ft)\tBottom (ft)\nUpper\t5000\t5200\nLower\t5200\t5400\n"


def tops():
    out = FormationTops()
    assert out.read_tops_from_buffer(io.StringIO(TOPS))
    return out


# ---- the flag ---------------------------------------------------------------
def test_defaults_are_the_agreed_ones():
    assert (cond.CALIPER_LIMIT_IN, cond.DRHO_LIMIT_GCC) == (1.5, 0.15)
    assert cond.default_bad_hole()["exclude"] is False


def test_density_correction_counts_on_both_sides():
    """A washout stand-off gives a large positive DRHO, barite mud cake a large negative one."""
    found = cond.bad_hole_flags(5, drho_gcc=[0.20, -0.20, 0.15, -0.15, np.nan])
    assert found.flag.tolist() == [True, True, False, False, False]
    assert found.unchecked.tolist() == [False, False, False, False, True]


def test_caliper_rule_sees_only_an_enlarged_hole():
    found = cond.bad_hole_flags(4, caliper_in=[10.1, 10.0, 6.0, np.nan], bit_in=8.5)
    assert found.flag.tolist() == [True, False, False, False]


def test_rules_are_combined_with_or():
    found = cond.bad_hole_flags(3, [12.0, 8.5, 8.5], 8.5, [0.0, -0.3, 0.0])
    assert found.flag.tolist() == [True, True, False]
    assert found.by_caliper.tolist() == [True, False, False]
    assert found.by_drho.tolist() == [False, True, False]


@pytest.mark.parametrize("unit", ["KG/M3", "K/M3", "", "G/C3"])
def test_metric_density_correction_is_read_in_gcc(unit):
    """By the unit, or by a median that no g/cc curve can have; 150 kg/m3 is 0.15 g/cc."""
    values = np.array([20.0, -30.0, 150.0, 200.0, -200.0, np.nan])
    assert density_correction_gcc(values, unit)[:5] == pytest.approx([.02, -.03, .15, .2, -.2])
    data, info, notes = normalize_curve_units(pd.DataFrame({"DRHO": values}), {"DRHO": {"unit": unit}})
    assert data["DRHO"][3] == pytest.approx(0.2) and info["DRHO"]["unit"] == "G/C3"
    assert any("DRHO converted to G/C3" in n for n in notes)
    again, _, notes = normalize_curve_units(data, info)
    assert again["DRHO"][3] == pytest.approx(0.2) and not notes


def test_gcc_and_porosity_corrections_are_left_alone():
    small = np.array([0.02, -0.3, 0.6])
    assert density_correction_gcc(small, "") == pytest.approx(small)
    assert density_correction_gcc([2.0, 3.0], "%") == pytest.approx([2.0, 3.0])


def test_metric_las_flags_the_same_samples(tmp_path):
    data, low = frame()
    data["DRHO"] = np.where(low, 0.2, 0.01)
    metric = data.assign(DRHO=data["DRHO"] * 1000)
    path = tmp_path / "m.las"
    path.write_text(export_merged_las(
        metric, {"well_name": "M", "curve_info": {"DRHO": {"unit": "KG/M3"}}}), encoding="utf-8")
    ds = build_well([parse_file(str(path))])
    set_bad_hole(ds, rule(caliper_on=False))
    found = cond.flags_from_block(ds.las_data, cond.run_block(ds)["bad_hole"])
    assert found.flag.tolist() == low.tolist()


def test_zone_limits_replace_the_well_limits():
    data = pd.DataFrame({"CALI": [10.5, 10.5, 12.5]})
    block = {"caliper_limit": 1.5, "drho_limit": 0.15, "caliper": {"curve": "CALI", "unit": "IN"},
             "bit": {"value": 8.5}, "drho": None, "zones": {"B": {"caliper_limit": 3.0}}}
    found = cond.flags_from_block(data, block, pd.Series(["A", "B", "B"]))
    assert found.flag.tolist() == [True, False, True]


def test_zone_names_match_as_the_tops_spell_them(well):
    """The tops say "Lower", the zone labels of a run "LOWER"."""
    model, ds, low = well
    ds.formation_tops = tops()
    set_bad_hole(ds, rule(zones={" Lower ": {"caliper_limit": 9.0}, "": {"caliper_limit": 2.0}}))
    assert ds.conditioning["bad_hole"]["zones"] == {"LOWER": {"caliper_limit": 9.0}}
    flag = run(model, ds)[0]["BAD_HOLE_FLAG"].to_numpy()
    assert flag[:400].tolist() == low[:400].astype(int).tolist() and not flag[400:].any()


def test_no_bit_size_is_guessed(well):
    model, ds, low = well
    ds.bit_size = None
    set_bad_hole(ds, rule())
    _, summary = run(model, ds)
    assert summary["conditioning"]["bad_hole"]["by_caliper"] == 0
    assert [(i["severity"], "a bit size" in i["text"]) for i in issues(summary, "BAD_HOLE_RULE_OFF")
            ] == [("info", True)]
    set_bad_hole(ds, rule(drho_on=False))
    _, summary = run(model, ds)
    assert issues(summary, "BAD_HOLE_RULE_OFF")[0]["severity"] == "warning"
    assert not issues(summary, "BAD_HOLE_FLAGGED")


# ---- what it does to a run --------------------------------------------------



def automatic(model, ds):
    from modules.param_scopes import AUTO as MODE, make_entry
    ds.overrides.update({n: make_entry(MODE) for n in ("rho_shale", "nphi_shale", "dt_shale", "rw")})


def test_without_a_recipe_nothing_is_carried(well):
    model, ds, _ = well
    assert "conditioning" not in model.params_for_well(ds)
    _, summary = run(model, ds)
    assert "conditioning" not in summary and "BAD_HOLE_FLAG" not in ds.results.columns


def test_flag_alone_changes_no_number(well):
    model, ds, low = well
    automatic(model, ds)
    plain, before = run(model, ds)
    set_bad_hole(ds, rule())
    flagged, summary = run(model, ds)
    assert flagged["BAD_HOLE_FLAG"].tolist() == low.astype(int).tolist()
    pd.testing.assert_frame_equal(flagged.drop(columns="BAD_HOLE_FLAG"), plain)
    same = ("net_pay", "rw", "rsh", "swirr_mean", "param_sources")
    assert all(summary[k] == before[k] for k in same)
    row = summary["conditioning"]["bad_hole"]
    assert row["flagged"] == low.sum() and row["excluded"] == [] and row["exclude"] is False


def test_exclusion_gives_the_shale_point_of_the_gauge_hole(well):
    model, ds, low = well
    automatic(model, ds)
    _, before = run(model, ds)
    set_bad_hole(ds, rule(exclude=True))
    _, after = run(model, ds)
    value = lambda s, n: s["param_sources"]["(well)"][n]["value"]
    assert value(before, "rho_shale") == pytest.approx(2.39, abs=0.04)       # half of it is mud
    assert value(after, "rho_shale") == pytest.approx(2.50, abs=0.01)
    assert value(after, "nphi_shale") == pytest.approx(0.32, abs=0.01)
    row = next(r for r in after["conditioning"]["bad_hole"]["excluded"] if r["use"] == "shale_point")
    assert row["excluded"] + row["used"] <= 400 and row["excluded"] > 100 and not row["short"]
    assert "shale point" in issues(after, "BAD_HOLE_EXCLUDED")[0]["text"]


def test_gr_baseline_and_rsh_keep_every_sample(well):
    """Washouts sit in shale: a shale line without them would lower GRmax and raise Vsh."""
    model, ds, _ = well
    automatic(model, ds)
    plain, before = run(model, ds)
    set_bad_hole(ds, rule(exclude=True))
    results, after = run(model, ds)
    assert (after["gr_min"], after["gr_max"], after["rsh"]) == (
        before["gr_min"], before["gr_max"], before["rsh"])
    assert results["VSH"].equals(plain["VSH"])


def test_exclusion_touches_estimates_only(well):
    """With entered values and Buckles there is no estimate, so no number may move."""
    model, ds, _ = well
    from modules.param_scopes import MANUAL, make_entry
    ds.overrides.update({"rw": make_entry(MANUAL, 0.05), "rsh": make_entry(MANUAL, 4.0)})
    model.swirr_method = "Buckles Number"
    plain, _ = run(model, ds)
    set_bad_hole(ds, rule(exclude=True))
    results, summary = run(model, ds)
    pd.testing.assert_frame_equal(results.drop(columns="BAD_HOLE_FLAG"), plain)
    assert summary["conditioning"]["bad_hole"]["excluded"] == []


def test_rw_leaves_out_what_was_read_in_bad_hole(well):
    """The water sand is washed out and its porosity doubles: Rw without it comes from the rest."""
    model, ds, _ = well
    automatic(model, ds)
    wet = (ds.las_data["RT"] < 2.5) & (ds.las_data["DEPTH"] < 5300)
    ds.las_data = ds.las_data.assign(
        RHOB=ds.las_data["RHOB"] - 0.25 * wet, CALI=ds.las_data["CALI"] + 5.0 * wet)
    _, before = run(model, ds)
    set_bad_hole(ds, rule(exclude=True))
    _, after = run(model, ds)
    row = next(r for r in after["conditioning"]["bad_hole"]["excluded"] if r["use"] == "auto_rw")
    assert row["excluded"] >= wet.sum() and row["used"] > 0
    assert after["rw"] != before["rw"]


@pytest.mark.parametrize("method, use", [
    ("Hierarchical (Recommended)", "swirr"), ("Clean Zone", "swirr_clean"),
    ("Statistical", "swirr_stat")])
def test_swirr_leaves_bad_hole_out(well, method, use):
    model, ds, _ = well
    model.swirr_method = method
    sand = ds.las_data["RT"] > 20
    low_sw = sand & (ds.las_data["DEPTH"] < 5030)
    ds.las_data = ds.las_data.assign(RT=ds.las_data["RT"].where(~low_sw, 4000.0),
                                     CALI=ds.las_data["CALI"] + 5.0 * low_sw)
    plain, _ = run(model, ds)
    set_bad_hole(ds, rule(exclude=True))
    results, summary = run(model, ds)
    rows = [r for r in summary["conditioning"]["bad_hole"]["excluded"] if r["use"] == use]
    assert len(rows) == 1 and rows[0]["excluded"] >= low_sw.sum() * 0.8 and rows[0]["used"] > 0
    good = (sand & ~low_sw).to_numpy()
    assert results["SWIRR"][good].median() > plain["SWIRR"][good].median()
    assert results["SW"].equals(plain["SW"])


def test_too_few_shale_samples_says_why(well):
    """Nearly every shale is washed out: the message gives both counts and what to do."""
    model, ds, _ = well
    automatic(model, ds)
    shale = ds.las_data["GR"] > 75
    keep = ds.las_data["DEPTH"] < 5025
    ds.las_data = ds.las_data.assign(CALI=np.where(shale & ~keep, 13.0, 8.5))
    set_bad_hole(ds, rule(exclude=True))
    _, summary = run(model, ds)
    found = issues(summary, "BAD_HOLE_TOO_FEW")
    assert len(found) == 1 and found[0]["severity"] == "warning"
    assert "Shale point" in found[0]["text"] and "leaving 10 usable (50 needed)" in found[0]["text"]
    assert "turn the exclusion off" in found[0]["text"]
    assert issues(summary, "SHALE_POINT_UNAVAILABLE")
    set_bad_hole(ds, rule())
    assert not issues(run(model, ds)[1], "BAD_HOLE_TOO_FEW")


def test_a_zone_with_its_own_estimate_is_named(well):
    from modules.param_scopes import AUTO as MODE, make_entry
    model, ds, low = well
    ds.formation_tops = tops()
    ds.zone_overrides = {"LOWER": {"rho_shale": make_entry(MODE)}}
    set_bad_hole(ds, rule(exclude=True))
    _, summary = run(model, ds)
    rows = [r for r in summary["conditioning"]["bad_hole"]["excluded"] if r["use"] == "shale_point"]
    assert [r["zone"] for r in rows] == ["LOWER"]
    assert summary["param_sources"]["LOWER"]["rho_shale"]["value"] == pytest.approx(2.50, abs=0.01)
    assert "shale point in LOWER" in issues(summary, "BAD_HOLE_EXCLUDED")[0]["text"]


def test_the_calculate_buttons_agree_with_the_run(well):
    model, ds, _ = well
    automatic(model, ds)
    set_bad_hole(ds, rule(exclude=True))
    _, summary = run(model, ds)
    service = AnalysisService()
    shale = service.calculate_shale_parameters(model)
    assert shale["rho_shale"] == summary["param_sources"]["(well)"]["rho_shale"]["value"]
    assert shale["bad_hole_excluded"] > 100
    found = service.calculate_rw_rsh(model)
    assert found["rw"] == round(summary["rw"], 4) and found["rsh"] == round(summary["rsh"], 2)
    assert any("left out as bad hole" in t for t in found["warnings"])


def test_the_calculate_button_lines_the_flags_up_with_one_formation(well):
    """The samples of one formation do not start at row 0; the flags must follow them."""
    model, ds, low = well
    ds.formation_tops = tops()
    ds.analysis_mode, ds.selected_formations = "Per-Formation", ["Lower"]
    set_bad_hole(ds, rule(exclude=True))
    shale = AnalysisService().calculate_shale_parameters(model)
    assert shale["rho_shale"] == pytest.approx(2.50, abs=0.01)
    assert 0 < shale["bad_hole_excluded"] <= low[400:].sum()


def test_monte_carlo_starts_from_the_same_numbers(well):
    from modules.uncertainty import freeze_well
    model, ds, _ = well
    automatic(model, ds)
    set_bad_hole(ds, rule(exclude=True))
    _, summary = run(model, ds)
    snap = snapshot_well(model, ds)
    frozen = freeze_well("k", "n", snap.data, snap.curve_mapping, snap.params)
    assert frozen.base_summary["net_pay"] == summary["net_pay"]
    assert frozen.base_summary["rw"] == summary["rw"]
    assert not any(k.startswith("_") for seg in frozen.segments for k in seg.params)


def test_changing_the_rule_or_the_bit_size_makes_the_run_out_of_date(well):
    model, ds, _ = well
    plain = model.well_params_hash(ds)
    set_bad_hole(ds, rule())
    first = model.well_params_hash(ds)
    ds.bit_size = 9.5
    second = model.well_params_hash(ds)
    set_bad_hole(ds, rule(exclude=True))
    assert len({plain, first, second, model.well_params_hash(ds)}) == 4
    set_bad_hole(ds, None)
    assert model.well_params_hash(ds) == plain                 # the bit size alone is a picture


# ---- despiking --------------------------------------------------------------
def spiky(n=200, seed=1):
    depth = 1000.0 + 0.5 * np.arange(n)
    return depth, 2.4 + np.random.default_rng(seed).normal(0, 0.01, n)


def test_one_huge_spike_does_not_hide_itself_or_a_smaller_one():
    """With a standard deviation the 30 g/cc would widen the limit past the 2.9 next to it."""
    depth, x = spiky()
    x[100], x[104] = 30.0, 2.9
    found = cond.despike(depth, x, ctype="RHOB")
    assert np.flatnonzero(found.replaced).tolist() == [100, 104]
    window = np.delete(x[95:106], [])
    assert abs(x[104] - window.mean()) < 5 * window.std()      # what a plain deviation would say
    assert found.values[100] == np.median(x[95:106])
    rest = np.delete(np.arange(len(x)), [100, 104])
    assert np.array_equal(found.values[rest], x[rest])


def test_constant_interval_is_not_full_of_spikes():
    depth, _ = spiky()
    x = np.full(len(depth), 2.4)
    x[50::7] += 0.001
    assert not cond.despike(depth, x, ctype="RHOB").replaced.any()
    assert not cond.despike(depth, np.full(len(depth), 7.0)).replaced.any()


def test_missing_samples_stay_missing_and_split_the_curve():
    depth, x = spiky()
    x[90:110] = np.nan
    x[88] = 3.5                      # two samples from the hole: no full window on this side
    x[60] = 3.5
    found = cond.despike(depth, x, ctype="RHOB")
    assert np.array_equal(np.isnan(found.values), np.isnan(x))
    assert np.flatnonzero(found.replaced).tolist() == [60]
    assert found.n_unchecked == 20


def test_a_window_does_not_reach_across_a_hole():
    """Above and below the hole are different rocks; the median of both would be neither."""
    depth, x = spiky()
    x[100:] += 0.3
    x[95:105] = np.nan
    found = cond.despike(depth, x, ctype="RHOB")
    assert not found.replaced.any()


def test_a_single_missing_sample_does_not_split():
    depth, x = spiky()
    x[97], x[100] = np.nan, 3.5
    found = cond.despike(depth, x, ctype="RHOB")
    assert np.flatnonzero(found.replaced).tolist() == [100] and np.isnan(found.values[97])


def test_a_thin_bed_is_kept():
    depth, x = spiky()
    x[100:104] = 2.75                # 2 ft
    found = cond.despike(depth, x, ctype="RHOB")
    assert not found.replaced.any() and found.n_wide == 4
    assert cond.despike(depth, x, ctype="RHOB", max_width_ft=2.0).replaced.sum() == 4


def test_bed_boundary_is_not_a_spike():
    depth, x = spiky()
    x[100:] += 0.3
    assert not cond.despike(depth, x, ctype="RHOB").replaced.any()


def test_resistivity_is_judged_in_decades():
    depth, noise = spiky()
    x = 10.0 ** ((noise - 2.4) * 3) * 2.0
    x[50], x[120] = 200.0, 0.02       # both two decades away
    found = cond.despike(depth, x, log10=True)
    assert np.flatnonzero(found.replaced).tolist() == [50, 120]
    assert found.values[120] == pytest.approx(2.0, rel=0.1)


def test_spikes_can_be_blanked():
    depth, x = spiky()
    x[100] = 3.5
    found = cond.despike(depth, x, ctype="RHOB", replace="blank")
    assert np.flatnonzero(np.isnan(found.values)).tolist() == [100]


def test_depths_may_run_upwards():
    depth, x = spiky()
    x[100] = 3.5
    found = cond.despike(depth[::-1], x[::-1], ctype="RHOB")
    assert np.flatnonzero(found.replaced).tolist() == [99]


def test_despiked_curve_is_new_and_used_only_when_mapped(well):
    model, ds, _ = well
    ds.las_data.loc[30, "RHOB"] = 3.9
    measured = ds.las_data.copy()
    plain, _ = run(model, ds)
    entry = add_despiked(ds, "RHOB")
    assert entry["name"] == "RHOB_DSP" and entry["log10"] is False
    pd.testing.assert_frame_equal(ds.las_data[measured.columns], measured)
    results, summary = run(model, ds)
    assert results["PHIE"].equals(plain["PHIE"]) and ds.curve_mapping["RHOB"] == "RHOB"
    row = summary["conditioning"]["despike"][0]
    assert row["changed"] == 1 and row["intervals"] == "5015 ft"
    ds.curve_mapping["RHOB"] = "RHOB_DSP"
    results, _ = run(model, ds)
    changed = np.flatnonzero(~np.isclose(results["PHIE"], plain["PHIE"], equal_nan=True))
    assert 30 in changed


def test_resistivity_entry_is_log10_by_itself(well):
    _, ds, _ = well
    assert add_despiked(ds, "RT")["log10"] is True


def test_changing_and_removing_a_despiked_curve(well):
    model, ds, _ = well
    ds.las_data.loc[30, "RHOB"] = 3.9
    add_despiked(ds, "RHOB")
    ds.curve_mapping["RHOB"] = "RHOB_DSP"
    first = model.well_params_hash(ds)
    update_despiked(ds, "RHOB_DSP", replace="blank")
    assert np.isnan(ds.las_data["RHOB_DSP"][30]) and model.well_params_hash(ds) != first
    with pytest.raises(ValueError):
        update_despiked(ds, "RHOB_DSP", window_ft=0.0)
    remove_despiked(ds, "RHOB_DSP")
    assert "RHOB_DSP" not in ds.las_data.columns and ds.curve_mapping["RHOB"] == "RHOB"
    assert ds.conditioning == {} and "RHOB_DSP" not in ds.las_parser.curve_info


def test_a_measured_curve_of_that_name_is_never_overwritten(well):
    _, ds, _ = well
    ds.las_data = ds.las_data.assign(RHOB_DSP=1.0)
    assert add_despiked(ds, "RHOB")["name"] == "RHOB_DSP_2"
    assert (ds.las_data["RHOB_DSP"] == 1.0).all()


def test_a_blanked_spike_is_a_gap_that_a_model_may_fill(well):
    """Conditioning comes first, then the ML fill."""
    from tests.ml_synth import inject_output
    model, ds, _ = well
    ds.las_data.loc[30, "RHOB"] = 3.9
    add_despiked(ds, "RHOB", replace="blank")
    ds.curve_mapping["RHOB"] = "RHOB_DSP"
    n = len(ds.las_data)
    model_id = inject_output(model, ds, "impute", {"RHOB_ML": np.full(n, 2.31),
                                                   "RHOB_ML_FLAG": np.ones(n, int)}, "RHOB")
    ds.ml_inputs = {"RHOB": {"model_id": model_id}}
    results, _ = run(model, ds)
    assert np.flatnonzero(results["RHOB_ML_FLAG"]).tolist() == [30]
    assert results["RHOB_FILLED"][30] == 2.31


# ---- core depth shift -------------------------------------------------------
CORE = "Depth_ft,Porosity,Permeability\n" + "".join(
    f"{5000 + 2 * i},{0.10 + 0.005 * i:.3f},{10 * (i + 1)}\n" for i in range(20))


def with_core(ds):
    from modules.core_handler import CoreDataHandler
    core = CoreDataHandler()
    assert core.read_core_from_buffer(io.BytesIO(CORE.encode()))
    ds.core_data = core
    return core


def test_positive_shift_moves_the_core_deeper(well):
    _, ds, _ = well
    core = with_core(ds)
    before = core.data.copy()
    assert set_core_shift(ds, 2.5) == []
    assert ds.core_data.get_core_porosity()[0][:3].tolist() == [5002.5, 5004.5, 5006.5]
    assert ds.core_data is ds.core_data                       # one copy: its identity keys a cache
    assert ds.core_original is core
    pd.testing.assert_frame_equal(core.data, before)
    assert set_core_shift(ds, 0.0) == [] and ds.core_data is core and ds.conditioning == {}


def test_an_interval_replaces_the_shift_of_the_well(well):
    _, ds, _ = well
    with_core(ds)
    assert set_core_shift(ds, 1.0, [{"top": 5010, "bottom": 5020, "shift": 2.0},
                                    {"top": 5020, "bottom": 5030, "shift": 3.0}]) == []
    depth = ds.core_data.get_core_depths()
    assert depth[[4, 5, 9, 10, 15, 16]].tolist() == [5009, 5012, 5020, 5023, 5033, 5033]


@pytest.mark.parametrize("shift, intervals, words", [
    (0.0, [{"top": 5000, "bottom": 5012, "shift": 1}, {"top": 5010, "bottom": 5020, "shift": 2}],
     "overlap"),
    (0.0, [{"top": 5000, "bottom": 5010, "shift": 6.0}], "keep their order"),
    (0.0, [{"top": 5010, "bottom": 5000, "shift": 1.0}], "below its bottom"),
    (500.0, [], "between")])
def test_an_impossible_shift_is_refused_and_changes_nothing(well, shift, intervals, words):
    _, ds, _ = well
    with_core(ds)
    set_core_shift(ds, 1.0)
    problems = set_core_shift(ds, shift, intervals)
    assert len(problems) == 1 and words in problems[0]
    assert ds.conditioning["core_shift"]["shift"] == 1.0


def test_pc_samples_keep_the_plug_they_came_from(well):
    """Pc files carry original depths; matched with shifted ones they would take a neighbour."""
    from types import SimpleNamespace
    from modules.pc_handler import PcDataHandler
    from modules.well_import import well_refs
    _, ds, _ = well
    core = with_core(ds)
    set_core_shift(ds, 2.0)
    assert cond.original_core(ds) is core
    refs = well_refs(SimpleNamespace(wells=[ds], zone_params={}), "pc")
    assert refs[0].core is core
    text = "Sample,Depth_ft,Pc_psi,Sw\n" + "".join(
        f"1,5010,{p},{s}\n" for p, s in ((1, 1.0), (10, .6), (100, .3)))
    pc = PcDataHandler()
    assert pc.read_pc_from_buffer(io.BytesIO(text.encode()), pc_unit="psi", system="hg-air"), pc.last_error
    pc.complete_from_core(cond.original_core(ds))
    assert pc.data["PHI"].iloc[0] == pytest.approx(0.125)     # the plug of 5010, not of 5008


def test_core_labels_follow_the_shift_and_make_the_run_out_of_date(well):
    from modules.rock_typing import well_core_input
    _, ds, _ = well
    with_core(ds)
    assert well_core_input(ds).depth_shifted is False
    set_core_shift(ds, 2.0)
    found = well_core_input(ds)
    assert found.depth_shifted is True and found.depth_ft[0] == 5002.0


def test_shift_alone_leaves_the_run_current(well):
    model, ds, _ = well
    with_core(ds)
    before = model.well_params_hash(ds)
    set_core_shift(ds, 2.0)
    assert model.well_params_hash(ds) == before


def test_a_new_core_comes_without_the_shift_of_the_old_one(well):
    _, ds, _ = well
    with_core(ds)
    set_bad_hole(ds, rule())
    set_core_shift(ds, 2.0)
    with_core(ds)
    assert "core_shift" not in ds.conditioning and "bad_hole" in ds.conditioning


def test_plugs_in_bad_hole_are_taken_apart(well):
    _, ds, low = well
    core = with_core(ds)
    kept, left = cond.split_core(core, ds.las_data["DEPTH"], low)
    depth = core.get_core_depths()
    assert left.get_core_depths().tolist() == [d for d in depth if 5029.5 < d < 5040]
    assert len(kept.data) + len(left.data) == len(core.data) == 20
    assert cond.split_core(core, ds.las_data["DEPTH"], None) == (core, None)


# ---- Revert, reload ---------------------------------------------------------
def test_revert_puts_the_recipe_back_but_not_the_core(well):
    model, ds, _ = well
    with_core(ds)
    add_despiked(ds, "RHOB")
    ds.curve_mapping["RHOB"] = "RHOB_DSP"
    run(model, ds)
    remove_despiked(ds, "RHOB_DSP")
    set_bad_hole(ds, rule())
    set_core_shift(ds, 2.0)
    changes = param_changes(ds.last_run["params"], model.params_for_well(ds))
    lines = [describe(c) for c in changes]
    assert sum(line.startswith("Conditioning: RHOB_DSP") for line in lines) == 1
    assert all(c["revertible"] for c in changes)
    model.restore_param_state(ds, ds.last_run["state"])
    assert ds.curve_mapping["RHOB"] == "RHOB_DSP" and "RHOB_DSP" in ds.las_data.columns
    assert "bad_hole" not in ds.conditioning and ds.conditioning["core_shift"]["shift"] == 2.0
    assert model.well_params_hash(ds) == ds.run_params_hash


def test_a_reloaded_well_keeps_core_and_recipe(well, tmp_path):
    _, ds, _ = well
    core = with_core(ds)
    set_core_shift(ds, 2.0)
    add_despiked(ds, "RHOB")
    add_despiked(ds, "DT")
    ds.curve_mapping.update(RHOB="RHOB_DSP", DT="DT_DSP")
    fresh = las_well(tmp_path, frame()[0].drop(columns="DT"))
    notes = carry_over(fresh, ds)
    assert fresh.core_original is core and fresh.core_data.get_core_depths()[0] == 5002.0
    assert fresh.conditioned_columns == ("RHOB_DSP",) and len(notes) == 1 and "DT_DSP" in notes[0]
    assert fresh.curve_mapping["RHOB"] == "RHOB_DSP" and fresh.curve_mapping["DT"] != "DT_DSP"


def test_revert_puts_the_bit_size_of_the_caliper_rule_back(well):
    model, ds, _ = well
    set_bad_hole(ds, rule())
    run(model, ds)
    ds.bit_size = 9.5
    assert model.well_params_hash(ds) != ds.run_params_hash
    model.restore_param_state(ds, ds.last_run["state"])
    assert ds.bit_size == BIT and model.well_params_hash(ds) == ds.run_params_hash


def test_revert_keeps_a_bit_size_that_the_run_did_not_use(well):
    model, ds, _ = well
    ds.bit_size = None
    run(model, ds)
    ds.bit_size = BIT                                          # entered for the log picture
    set_bad_hole(ds, rule())
    model.restore_param_state(ds, ds.last_run["state"])
    assert ds.bit_size == BIT and model.well_params_hash(ds) == ds.run_params_hash


# ---- session ----------------------------------------------------------------
def save_and_load(model, tmp_path, edit=None):
    path = tmp_path / "s.json"
    assert SessionService().save_session(model, str(path))
    data = json.loads(path.read_text(encoding="utf-8"))
    if edit:
        edit(data)
    fresh = AppModel()
    service = SessionService()
    service.apply_session_to_model(fresh, data)
    return data, fresh, service.restore_wells(fresh, data)


def test_session_without_a_recipe_is_as_before(well, tmp_path):
    model, ds, _ = well
    assert session_version_for(model) == "2.1"
    data, fresh, notes = save_and_load(model, tmp_path)
    assert "conditioning" not in data["wells"][0] and notes == []
    assert fresh.active_well.conditioning == {} and fresh.active_well.conditioned_columns == ()


def test_session_round_trip_gives_the_same_run(well, tmp_path):
    model, ds, _ = well
    path = tmp_path / "core.csv"
    path.write_text(CORE, encoding="utf-8")
    from services.session_service import attach_core
    assert attach_core(ds, str(path)) == []
    ds.las_data.loc[30, "RHOB"] = ds.las_data["RHOB"][30]
    set_bad_hole(ds, rule(exclude=True, zones={"UPPER": {"caliper_limit": 2.0}}))
    set_core_shift(ds, 1.0, [{"top": 5010.0, "bottom": 5020.0, "shift": 2.0}])
    add_despiked(ds, "RHOB", threshold=4.0)
    ds.curve_mapping["RHOB"] = "RHOB_DSP"
    data, fresh, notes = save_and_load(model, tmp_path)
    again = fresh.active_well
    assert data["_session_version"] == "2.13" and notes == []
    assert again.conditioning == ds.conditioning and again.curve_mapping["RHOB"] == "RHOB_DSP"
    assert again.core_data.get_core_depths().tolist() == ds.core_data.get_core_depths().tolist()
    assert fresh.well_params_hash(again) == model.well_params_hash(ds)
    pd.testing.assert_frame_equal(run(fresh, again)[0], run(model, ds)[0])


def test_malformed_recipe_is_left_out_with_a_note(well, tmp_path):
    model, ds, _ = well

    def spoil(data):
        data["wells"][0]["conditioning"] = {"bad_hole": 3, "core_shift": {"shift": "x"},
                                            "despike": [{"curve": 1}]}
    _, fresh, notes = save_and_load(model, tmp_path, spoil)
    assert fresh.active_well.conditioning == {}
    assert len(notes) == 1 and "could not be read" in notes[0]


def test_shift_without_its_core_is_reported(well, tmp_path):
    model, ds, _ = well
    with_core(ds)
    set_core_shift(ds, 2.0)                    # a core without a path is not in the session
    _, fresh, notes = save_and_load(model, tmp_path)
    assert fresh.active_well.conditioning == {}
    assert any("core depth shift was left out" in n for n in notes)


def test_values_outside_the_range_fall_back():
    found = cond.clean_bad_hole({"caliper_limit": -4, "drho_limit": True, "exclude": "yes"})
    assert found == cond.default_bad_hole()
    assert cond.clean_bad_hole({"caliper_on": False, "drho_on": False}) is None


# ---- exports ----------------------------------------------------------------
def conditioned(model, ds):
    with_core(ds)
    ds.las_data.loc[30, "RHOB"] = 3.9
    set_core_shift(ds, 1.5)
    set_bad_hole(ds, rule(exclude=True))
    add_despiked(ds, "RHOB")
    automatic(model, ds)
    return run(model, ds)


def test_provenance_records_what_was_moved_flagged_and_replaced(well):
    model, ds, low = well
    plain = provenance_block(ds)
    assert not {"Core depth shift", "Bad hole", "Despiked curves"} & set(plain)
    conditioned(model, ds)
    block = provenance_block(ds)
    assert block["Core depth shift"] == "+1.5 ft (positive is deeper)"
    assert block["Bad hole"].startswith("CALI - 8.5 in > 1.5 in or |DRHO| > 0.15 g/cc; "
                                        f"{low.sum()} of 800 samples flagged: 5030-5039.5, ")
    assert "left out of: shale point" in block["Bad hole"]
    assert "RHOB_DSP from RHOB" in block["Despiked curves"]
    assert block["Despiked curves"].endswith("1 samples: 5015 ft")


def test_las_export_holds_flag_curve_and_notes(well, tmp_path):
    model, ds, low = well
    conditioned(model, ds)
    assert ExportService().export_las_wells([ds], str(tmp_path / "out"))
    text = next((tmp_path / "out").glob("*.las")).read_text(encoding="utf-8")
    assert " RHOB_DSP.G/CC" in text and " BAD_HOLE_FLAG.UNITLESS" in text
    assert "Core depth shift +1.5 ft" in text and "Bad hole CALI - 8.5 in" in text
    back = parse_file(str(next((tmp_path / "out").glob("*.las"))))
    assert back.parser.data["BAD_HOLE_FLAG"].tolist() == low.astype(int).tolist()
    assert back.parser.data["RHOB"][30] == pytest.approx(3.9)


def test_excel_and_csv_exports_work(well, tmp_path):
    model, ds, _ = well
    results, summary = conditioned(model, ds)
    service = ExportService()
    errors = []
    service.export_error.connect(errors.append)
    service.export_excel(results, summary, str(tmp_path / "a.xlsx"), provenance_block(ds))
    assert service.export_excel_wells([ds], str(tmp_path / "b.xlsx"))
    assert service.export_csv_wells([ds], str(tmp_path / "c.csv"))
    assert errors == []
    assert "Bad hole:" in (tmp_path / "c.provenance.txt").read_text(encoding="utf-8")
    book = pd.read_excel(tmp_path / "b.xlsx", sheet_name="Provenance")
    assert "Despiked curves" in book.columns


def test_refresh_leaves_a_plain_well_alone(well):
    _, ds, _ = well
    version, data = ds.data_version, ds.las_data
    assert refresh_curves(ds) == [] and ds.data_version == version and ds.las_data is data


# ---- the main window --------------------------------------------------------
@pytest.fixture
def window(qtbot, well):
    from ui.main_window import MainWindow
    _, ds, low = well
    widget = MainWindow()
    qtbot.addWidget(widget)
    widget.model.add_well(ds)
    yield widget, ds, low
    widget.model.mark_clean()
    widget.close()


def test_permeability_estimate_leaves_bad_hole_out_and_says_so(window):
    widget, ds, low = window
    form = widget.params_window.perm_params_widget
    run(widget.model, ds)
    widget._on_calculate_perm()
    assert "bad-hole" not in form.result_label.text()
    set_bad_hole(ds, rule(exclude=True))
    results, _ = run(widget.model, ds)
    widget._on_calculate_perm()
    n = int((results["PHIE"].notna().to_numpy() & low).sum())
    assert f"{n} bad-hole samples left out" in form.result_label.text()
    ds.las_data = ds.las_data.assign(CALI=14.0)
    run(widget.model, ds)
    widget._on_calculate_perm()
    assert "excluded as bad hole, leaving 0" in form.result_label.text()
    assert "turn the exclusion off" in form.result_label.text()


def test_core_comparison_marks_the_plugs_in_bad_hole(window, qtbot):
    from ui.tabs.diagnostics_tab import BAD_HOLE_PLUG_LABEL, DiagnosticsTab
    widget, ds, low = window
    with_core(ds)
    set_bad_hole(ds, rule(exclude=True))
    run(widget.model, ds)
    tab = DiagnosticsTab(widget.model)
    qtbot.addWidget(tab)
    tab.update_display()
    ax = tab.core_por_crossplot.figure.axes[0]
    marked = [c for c in ax.collections if c.get_label() == BAD_HOLE_PLUG_LABEL]
    assert len(marked) == 1 and len(marked[0].get_offsets()) == 5
    assert len(ax.collections[0].get_offsets()) == 15


def _bad_hole_markers(plot):
    from ui.tabs.diagnostics_tab import BAD_HOLE_PLUG_LABEL
    return [len(c.get_offsets()) for ax in plot.figure.axes for c in ax.collections
            if c.get_label() == BAD_HOLE_PLUG_LABEL]


def test_plugs_are_drawn_when_all_of_them_are_in_bad_hole(window, qtbot):
    from ui.tabs.diagnostics_tab import DiagnosticsTab
    widget, ds, _ = window
    with_core(ds)
    set_bad_hole(ds, rule(exclude=True))
    ds.las_data = ds.las_data.assign(CALI=14.0)
    run(widget.model, ds)
    tab = DiagnosticsTab(widget.model)
    qtbot.addWidget(tab)
    tab.update_display()
    assert _bad_hole_markers(tab.core_por_crossplot) == [20]
    assert len(_bad_hole_markers(tab.core_perm_crossplot)) == 1
    assert tab.core_por_stats_model.rowCount() == 0
    assert "20 of 20 plugs are in bad hole" in tab.core_warnings.text()


def test_a_plug_that_is_both_modelled_and_in_bad_hole_is_drawn_once(window, qtbot):
    from ui.tabs.diagnostics_tab import DiagnosticsTab, MODELLED_PLUG_LABEL
    widget, ds, _ = window
    with_core(ds)
    set_bad_hole(ds, rule(exclude=True))
    results, _ = run(widget.model, ds)
    ds.results = results.assign(ML_INPUT_FLAG=1)
    tab = DiagnosticsTab(widget.model)
    qtbot.addWidget(tab)
    tab.update_display()
    assert _bad_hole_markers(tab.core_por_crossplot) == [5]
    marked = [c for c in tab.core_por_crossplot.figure.axes[0].collections
              if c.get_label() == MODELLED_PLUG_LABEL]
    assert len(marked) == 1 and len(marked[0].get_offsets()) == 15


def test_a_despiked_curve_can_be_mapped_in_the_parameters_window(window):
    widget, ds, _ = window
    add_despiked(ds, "RHOB")
    widget._refresh_active_well_ui()
    combo = widget.params_window.curve_mapping_widget.curve_combos["RHOB"]
    assert combo.findText("RHOB_DSP") > 0 and combo.currentText() == "RHOB"
    assert "RHOB_DSP" in widget.model.get_available_curves()


def test_bit_size_makes_a_run_with_a_caliper_rule_out_of_date(window):
    widget, ds, _ = window
    spin = widget.params_window.curve_mapping_widget.bit_size_spin
    run(widget.model, ds)
    spin.setValue(9.5)
    assert ds.bit_size == 9.5 and not ds.stale                 # only the log reads it
    set_bad_hole(ds, rule())
    run(widget.model, ds)
    spin.setValue(8.5)
    assert ds.stale
    spin.setValue(9.5)
    assert not ds.stale


def test_a_new_core_file_says_that_the_shift_is_gone(window, tmp_path, monkeypatch):
    widget, ds, _ = window
    with_core(ds)
    set_core_shift(ds, 2.0)
    path = tmp_path / "core.csv"
    path.write_text(CORE, encoding="utf-8")
    said = []
    monkeypatch.setattr(widget, "_show_load_notes", lambda parser=None, extra=(), **k: said.extend(extra))
    widget._on_core_file_selected(str(path))
    assert said == ["The depth shift of the previous core was removed: +2 ft (positive is deeper)."]
    assert ds.core_data is ds.core_original


def test_merged_las_holds_the_measured_curves_only(window, tmp_path, monkeypatch):
    from PyQt6.QtWidgets import QFileDialog
    widget, ds, _ = window
    add_despiked(ds, "RHOB")
    monkeypatch.setattr(type(ds), "merged", property(lambda self: True), raising=False)
    path = tmp_path / "merged.las"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(path), ""))
    widget._on_download_merged()
    text = path.read_text(encoding="utf-8")
    assert " RHOB." in text and "RHOB_DSP" not in text
