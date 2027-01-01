"""Log templates (v2.4.0): the model and its JSON, Standard Evaluation unchanged, the Raw
Triple-Combo before a run, the CPI bulk volumes, fills, bit size, and the session."""
import json
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("pyqtgraph")

from models.app_model import AppModel  # noqa: E402
from models.project import WellDataset  # noqa: E402
from modules.bulk_volume import ORDER, bulk_volumes  # noqa: E402
from modules.formation_tops import Formation, FormationTops  # noqa: E402
from modules.hole_size import (  # noqa: E402
    clean_bit_size, constant_bit_size, curve_in_inches, parse_size)
from services.log_curves import with_template_curves  # noqa: E402
from services.session_service import SessionService  # noqa: E402
from tests.log_snapshot import GOLDEN, snapshot  # noqa: E402
from tests.test_log_display_controls import _model  # noqa: E402
from tests.test_shell_medium_fixes import window  # noqa: E402,F401 (fixture)
from themes import tokens  # noqa: E402
from ui.tabs.log_display_tab import LogDisplayTab  # noqa: E402
from ui.widgets import track_templates as tt  # noqa: E402
from ui.widgets.interactive_log import InteractiveLogPlot  # noqa: E402
from ui.widgets.log_fills import MEAN, band_shapes  # noqa: E402


def _raw_frame(n=201):
    ramp = np.linspace(0.0, 1.0, n)
    return pd.DataFrame({
        "DEPTH": 1000.0 + 100.0 * ramp, "GR": 40 + 60 * ramp,
        "RHOB": np.where(ramp < 0.5, 2.1, 2.6), "NPHI": np.where(ramp < 0.5, 0.10, 0.35),
        "ILD": 10.0 + ramp, "RILM": 8.0 + ramp, "MSFL": 5.0 + ramp,
        "HCAL": 8.0 + 3.0 * ramp})


def _raw_model(bit=8.5, frame=None):
    ds = WellDataset("W:R", "Raw")
    ds.las_data = _raw_frame() if frame is None else frame
    ds.curve_mapping = {**ds.curve_mapping, "GR": "GR", "RHOB": "RHOB", "NPHI": "NPHI",
                        "RT": "ILD"}
    ds.bit_size = bit
    tops = FormationTops()
    tops.formations = [Formation("UPPER", 1000.0, 1050.0, 50.0),
                       Formation("LOWER", 1050.0, 1100.0, 50.0)]
    ds.formation_tops = tops
    model = AppModel()
    model.project.add_well(ds)
    return model


def _tab(qtbot, model, show=False):
    tab = LogDisplayTab(model)
    qtbot.addWidget(tab)
    if show:
        tab.resize(1100, 700)
        tab.show()
        qtbot.waitExposed(tab)
    tab.update_display()
    return tab


def _user(name="Mine", **changes):
    return replace(tt.RAW, id="user_mine", name=name, builtin=False, **changes)


def _choose(tab, ident):
    index = tab.template_combo.findData(ident)
    tab.template_combo.setCurrentIndex(index)
    tab._on_template_chosen(index)


# ---- Standard Evaluation is the log of v2.3.5 ------------------------------------------------
def test_standard_evaluation_is_unchanged(qapp, monkeypatch):
    monkeypatch.setenv("PETROPHYTER_RENDERING", "software")
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    now = snapshot()
    assert list(now) == list(golden)
    for key, tracks in golden.items():
        assert [t["title"] for t in now[key]] == [t["title"] for t in tracks], key
        for ours, theirs in zip(now[key], tracks):
            assert ours == theirs, f"{key}: {theirs['title']}"


# ---- the model -------------------------------------------------------------------------------
@pytest.mark.parametrize("template", tt.BUILTINS, ids=lambda t: t.id)
def test_a_template_survives_json(template, tmp_path):
    path = str(tmp_path / "t.json")
    tt.write_file(template, path)
    assert tt.read_file(path) == template
    assert template.builtin and not tt.read_file(path).builtin


def test_built_in_templates_use_known_colours_and_the_scales_of_the_spec():
    for template in tt.BUILTINS:
        for track in template.tracks:
            for item in (*track.curves, *track.fills):
                assert item.color in tokens.PLOT_COLORS
    curves = {c.name: c for t in tt.RAW.tracks for c in t.curves}
    assert (curves["RT"].lo, curves["RT"].hi, curves["RT"].scale) == (0.2, 2000.0, "log")
    assert (curves["RHOB"].lo, curves["RHOB"].hi) == (1.95, 2.95)
    assert (curves["NPHI"].lo, curves["NPHI"].hi) == (0.45, -0.15)
    fills = [f.name for t in tt.RAW.tracks for f in t.fills]
    assert fills == ["Washout", "Crossover", "Shale"]           # never "Gas"
    assert [t.needs_run for t in tt.BUILTINS] == [True, False, True]


def _broken(change):
    data = json.loads(json.dumps(tt.to_dict(_user())))
    change(data)
    return data


@pytest.mark.parametrize("change, says", [
    (lambda d: d.update(format="x"), "not a Petrophyter"),
    (lambda d: d.update(version=99), "newer"),
    (lambda d: d.update(version=True), "version"),
    (lambda d: d.update(tracks=[]), "Tracks"),
    (lambda d: d.update(tracks="abc"), "Tracks"),
    (lambda d: d.update(tracks=[3]), "Tracks"),
    (lambda d: d.update(name="  "), "name"),
    (lambda d: d["tracks"][0].update(width=99), "width"),
    (lambda d: d["tracks"][0].update(content="nope"), "content"),
    (lambda d: d["tracks"][0].update(content=["a"]), "content"),
    (lambda d: d["tracks"][1].update(id="lithology"), "same id"),
    (lambda d: d["tracks"][0]["curves"][0].update(hi=0), "both scale values"),
    (lambda d: d["tracks"][0]["curves"][0].update(hi="a"), "not a number"),
    (lambda d: d["tracks"][0]["curves"][0].update(hi=float("nan")), "not a number"),
    (lambda d: d["tracks"][0]["curves"][0].update(color="#123456"), "colour"),
    (lambda d: d["tracks"][1]["curves"][0].update(lo=-1), "above 0"),
    (lambda d: d["tracks"][0]["curves"].append(d["tracks"][0]["curves"][0]), "twice"),
    (lambda d: d["tracks"][0]["fills"][0].update(left="RHOB"), "fill curve"),
    (lambda d: d["tracks"][0]["fills"][0].update(left="CALI"), "two different"),
    (lambda d: [t.update(content="sw") for t in d["tracks"][:2]], "twice"),
])
def test_a_broken_template_says_why(change, says):
    with pytest.raises(tt.TemplateError, match=says):
        tt.from_dict(_broken(change))


@pytest.mark.parametrize("data", [None, [], 3, "x", {}])
def test_anything_else_is_no_template(data):
    with pytest.raises(tt.TemplateError):
        tt.from_dict(data)


def test_a_file_that_is_no_template(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{", encoding="utf-8")
    with pytest.raises(tt.TemplateError, match="JSON"):
        tt.read_file(str(bad))
    bad.write_bytes(b"\xff\xfe\x00\x81")
    with pytest.raises(tt.TemplateError):
        tt.read_file(str(bad))
    with pytest.raises(tt.TemplateError, match="could not be read"):
        tt.read_file(str(tmp_path / "none.json"))


def test_user_templates_are_kept_and_one_broken_leaves_the_others():
    assert tt.load_user() == ([], [])
    good = _user()
    tt.save_user([good])
    assert tt.load_user() == ([good], [])
    entries = [tt.to_dict(good), {"name": "Broken"}, 7, tt.to_dict(tt.STANDARD)]
    tt._settings().setValue(tt.KEY, json.dumps(entries))
    templates, problems = tt.load_user()
    assert templates == [good] and len(problems) == 3 and "Broken" in problems[0]
    tt._settings().setValue(tt.KEY, "{nonsense")
    assert tt.load_user()[0] == [] and tt.load_user()[1]


def test_unique_id():
    assert tt.unique_id("My Log!", set()) == "user_my_log"
    assert tt.unique_id("My Log", {"user_my_log"}) == "user_my_log_2"
    assert tt.unique_id("井", set()) == "user_template"


# ---- bulk volumes ------------------------------------------------------------------------------
def test_bulk_volumes_add_up_and_the_water_is_phie_times_sw():
    rng = np.random.default_rng(1)
    vsh, phie, sw, swirr = rng.uniform(0, 1, (4, 500))
    swirr[::7] = np.nan
    v = bulk_volumes(vsh, phie, sw, swirr)
    assert np.allclose(sum(getattr(v, name) for name in ORDER), 1.0)
    assert np.allclose(v.bound_water + v.free_water, phie * sw)        # also SW < SWIRR
    assert np.allclose(v.edges()[3], phie)                             # the fluids end at PHIE
    assert all((getattr(v, name) >= 0).all() for name in ORDER)
    assert (v.bound_water[::7] == 0).all()                             # no SWIRR: all free
    over = vsh + phie > 1
    assert v.cut == over.sum() and np.allclose(v.matrix[over], 0)
    assert np.allclose(v.clay[~over], vsh[~over])
    assert np.allclose(bulk_volumes(vsh, phie, sw).free_water, phie * sw)


def test_bulk_volumes_leave_a_gap_where_an_input_is_missing():
    v = bulk_volumes([0.1, np.nan, 0.1, 0.4], [0.2, 0.2, 0.2, 0.0], [0.5, 0.5, np.nan, np.nan])
    assert np.isfinite(v.matrix).tolist() == [True, False, False, True]   # no pores: no Sw needed
    assert np.isfinite(v.edges()[0]).tolist() == [True, False, False, True]


# ---- bands -----------------------------------------------------------------------------------
def _area(x, y):
    width = ((x[:, 1] - x[:, 0]) + (x[:, 2] - x[:, 3])) / 2
    return float((width * (y[:, 2] - y[:, 1])).sum())


def test_a_band_ends_where_the_curves_cross():
    x, y = band_shapes([0.0, 1.0], [1.0, 0.0], [10.0, 20.0])
    assert y.min() == 10 and y.max() == pytest.approx(15)
    assert _area(x, y) == pytest.approx(2.5)
    x, y = band_shapes([1.0, 0.0], [0.0, 1.0], [10.0, 20.0])
    assert (y.min(), y.max()) == (pytest.approx(15), 20)
    assert len(band_shapes([1.0, 1.0], [0.0, 0.5], [0, 1])[0]) == 0    # never left of it
    assert len(band_shapes([0.5, 0.5], [0.5, 0.5], [0, 1])[0]) == 0    # on one another


@pytest.mark.parametrize("buckets", [0, 20])
def test_nothing_is_drawn_across_missing_samples(buckets):
    depth = np.arange(1000.0)
    left, right = np.zeros(1000), np.ones(1000)
    right[300:500] = np.nan
    x, y = band_shapes(left, right, depth, buckets)
    assert np.isfinite(x).all() and np.isfinite(y).all()
    assert not ((y[:, 2] > 300) & (y[:, 1] < 500 - 1e-9) & (y[:, 1] >= 300)).any()
    assert _area(x, y) == pytest.approx(798 if not buckets else 800, abs=1)
    assert len(band_shapes(left, np.full(1000, np.nan), depth, buckets)[0]) == 0


def test_a_long_well_gets_one_bar_per_bucket_and_layers_still_add_up():
    n = 50_000
    depth, rng = np.arange(n) * 0.5, np.random.default_rng(2)
    mid = rng.uniform(0.2, 0.8, n)
    a, _ = band_shapes(np.zeros(n), mid, depth, 500, MEAN)
    b, _ = band_shapes(mid, np.ones(n), depth, 500, MEAN)
    assert len(a) == 500 and np.allclose(a[:, 1], b[:, 0])              # no gap, no overlap
    reach, _ = band_shapes(np.zeros(n), mid, depth, 500)
    assert np.allclose(reach[:, 1], mid.reshape(500, 100).max(axis=1))
    assert len(band_shapes([0.0], [1.0], [5.0])[0]) == 0


# ---- caliper and bit size ------------------------------------------------------------------------
@pytest.mark.parametrize("value, unit, inches", [
    (8.5, "", 8.5), (8.5, "IN", 8.5), (215.9, "MM", 8.5), (215.9, "", 8.5), (21.59, "CM", 8.5),
    ("8 1/2", "", 8.5), ('12-1/4"', "", 12.25), ("216 mm", "", 8.5039), ("8.5 in", "", 8.5),
    ("N/A", "", None), ("", "", None), (None, "", None), (0, "", None), (900, "IN", None),
    (float("nan"), "", None), ("8 1/0", "", 8.0)])
def test_bit_size_of_a_header(value, unit, inches):
    assert parse_size(value, unit) == (None if inches is None else pytest.approx(inches, abs=1e-3))


def test_bit_size_entered_comes_before_the_header():
    info = {"bit_size": 12.25, "bit_size_unit": "IN"}
    assert constant_bit_size(8.5, info) == (8.5, "manual")
    assert constant_bit_size(None, info) == (12.25, "header")
    assert constant_bit_size(None, {}) == (None, "")
    assert [clean_bit_size(v) for v in (8.5, 12, True, "8.5", -1, None, float("nan"))] == [
        8.5, 12.0, None, None, None, None, None]
    assert curve_in_inches([215.9, np.nan], "")[0] == pytest.approx(8.5)


LAS = """~Version
VERS. 2.0 :
WRAP. NO :
~Well
STRT.FT 1000 :
STOP.FT 1002 :
STEP.FT 1 :
NULL. -999.25 :
WELL. A-1 :
~Parameter
{param}
~Curve
DEPT.FT :
GR.API :
{curve}
~A
1000 50 {v}
1001 51 {v}
1002 52 {v}
"""


def test_bit_size_of_a_las_file(tmp_path):
    from modules.las_parser import load_las_file
    from services.log_curves import bit_size_curve

    def well(param, curve, v):
        path = tmp_path / "a.las"
        path.write_text(LAS.format(param=param, curve=curve, v=v), encoding="utf-8")
        ds = WellDataset("W:A", "A")
        ds.las_parser = load_las_file(str(path))
        ds.las_data = ds.las_parser.data
        return ds

    ds = well("BS.MM 311.15 : Bit size", "CAL.MM :", 320)
    frame = with_template_curves(ds.las_data, ds, ["CALI", "BS"])
    assert np.allclose(frame["BS"], 12.25) and np.allclose(frame["CALI"], 320 / 25.4)
    assert "BS" not in ds.las_data.columns                              # the well keeps its data
    ds.bit_size = 8.5
    assert np.allclose(with_template_curves(ds.las_data, ds, ["BS"])["BS"], 8.5)
    ds = well("BS.IN 8.5 :", "BIT.IN :", 6.0)
    ds.bit_size = 12.25
    assert bit_size_curve(ds) == "BIT"                                  # a curve comes first
    assert np.allclose(with_template_curves(ds.las_data, ds, ["BS"])["BS"], 6.0)


# ---- the Raw Triple-Combo before a run -------------------------------------------------------------
def test_before_a_run_the_log_offers_the_raw_triple_combo(qtbot):
    tab = _tab(qtbot, _raw_model())
    assert "Standard Evaluation" in tab.placeholder.text()
    assert tab.placeholder.link_text() == "Open Raw Triple-Combo"
    assert not tab.tracks_btn.isEnabled()
    tab.placeholder.link.click()
    log = tab.interactive_log
    assert tab.template is tt.RAW and tab.template_combo.currentText() == "Raw Triple-Combo"
    assert tab.placeholder.isHidden()
    assert [h.title for i, h in enumerate(log.headers) if log.track_shown(i)] == [
        "Lithology", "Resistivity", "Neutron-Density"]
    assert log.headers[0].labels() == ["GR (API)", "CALI (in)", "BS (in)", "Washout"]
    assert log.headers[1].labels() == ["RT (ohm.m)", "RM (ohm.m)", "RXO (ohm.m)"]
    nphi = log.headers[2].row("NPHI (v/v)")
    assert (nphi.left, nphi.right) == ("0.45", "-0.15")
    assert (tab.top_spin.value(), tab.bottom_spin.value()) == (1000.0, 1100.0)
    assert tab.tracks_btn.isEnabled() and tab.scale_combo.isEnabled()
    assert not tab.show_hcpv_check.isEnabled() and "HCPV" in tab.show_hcpv_check.toolTip()
    assert not tab.core_check.isEnabled()
    # Back to a template that needs a run: empty again, with the reason
    _choose(tab, "cpi_summary")
    assert "CPI Interpretation Summary" in tab.placeholder.text() and not log.curve_items


def test_zones_and_tops_work_before_a_run(qtbot):
    tab = _tab(qtbot, _raw_model(), show=True)
    _choose(tab, "raw_triple_combo")
    log = tab.interactive_log
    assert len(log.formation_lines) == 2
    tab.show_tops_check.setChecked(False)
    assert not log.formation_lines
    assert [tab.zone_combo.itemText(i) for i in range(tab.zone_combo.count())] == [
        "All depths", "UPPER", "LOWER"]
    assert tab.show_zone("LOWER")
    low, high = log.depth_track.getViewBox().viewRange()[1]
    assert 1045 < low < 1051 and 1099 < high < 1105
    tab.show_zones_check.setChecked(True)
    assert tab._zone_items


def test_fills_are_where_the_curves_say(qtbot):
    tab = _tab(qtbot, _raw_model())
    _choose(tab, "raw_triple_combo")
    log = tab.interactive_log
    bounds = {key.split("@")[0]: band["item"].boundingRect() for key, band in log._bands.items()}
    assert bounds["Crossover"].bottom() == pytest.approx(1050, abs=1)   # low RHOB, low NPHI
    assert bounds["Shale"].top() == pytest.approx(1050, abs=1)
    assert bounds["Washout"].top() == pytest.approx(1000 + 100 / 6, abs=1)   # caliper > 8.5 in
    assert not any(band["item"].is_empty() for band in log._bands.values())


def test_without_a_bit_size_there_is_no_washout(qtbot):
    tab = _tab(qtbot, _raw_model(bit=None))
    _choose(tab, "raw_triple_combo")
    log = tab.interactive_log
    assert log.headers[0].labels() == ["GR (API)", "CALI (in)"]
    assert "BS" not in log.curve_items and "Washout@lithology" not in log._bands


def test_a_track_without_curves_says_so(qtbot):
    tab = _tab(qtbot, _raw_model(frame=_raw_frame()[["DEPTH", "GR"]]))
    _choose(tab, "raw_triple_combo")
    assert tab.interactive_log.headers[2].labels() == ["No curves in this well"]


def test_classic_shows_the_loaded_curves_before_a_run_too(qtbot):
    tab = _tab(qtbot, _raw_model())
    tab.engine_combo.setCurrentIndex(1)
    assert not tab.placeholder.isHidden() and tab.placeholder.link_text()
    tab.placeholder.link.click()
    assert tab.template_combo.currentText() == "Raw Triple-Combo" and tab.placeholder.isHidden()
    axes = tab.classic_log.figure.axes
    assert [a.get_title() for a in axes[:3]] == ["Lithology", "Resistivity", "Neutron-Density"]
    tab.engine_combo.setCurrentIndex(0)
    assert "GR" in tab.interactive_log.curve_items


def test_no_well_at_all(qtbot):
    tab = _tab(qtbot, AppModel())
    assert tab.placeholder.text().startswith("Load a LAS file") and not tab.placeholder.link_text()
    _choose(tab, "raw_triple_combo")
    assert not tab.can_draw() and not tab.placeholder.isHidden()


# ---- CPI ---------------------------------------------------------------------------------------
def test_cpi_shows_the_bulk_volumes_beside_the_results(qtbot):
    tab = _tab(qtbot, _model(), show=True)
    _choose(tab, "cpi_summary")
    qtbot.wait(50)
    log, track = tab.interactive_log, tt.CPI.index_of("bulk_volume")
    header = log.headers[track]
    assert header.labels()[:5] == ["Hydrocarbon (v/v)", "Free water (v/v)", "Bound water (v/v)",
                                   "Matrix (v/v)", "Shale/Clay (v/v)"]
    assert (header.rows[0].left, header.rows[0].right) == ("0", "1")
    r = tab.model.results
    over = int(((r["VSH"].clip(0, 1) + r["PHIE"].clip(0, 1)) > 1 + 1e-6).sum())
    assert (f"Vsh cut: {over:,} samples" in header.labels()) == bool(over)
    assert [log._content(i) for i in range(len(tt.CPI.tracks)) if log.track_shown(i)] == [
        "gr_vsh", "resistivity", "porosity", "sw", "bulk_volume", "flags"]
    depth = float(r["DEPTH"].iloc[30])
    values = log._get_values_at_depth(depth)
    assert values["Hydrocarbon"] == pytest.approx(r["PHIE"].iloc[30] * (1 - r["SW"].iloc[30]))
    tops = {round(p.getViewBox().sceneBoundingRect().top(), 1)
            for i, p in enumerate(log.plot_widgets) if log.track_shown(i)}
    assert len(tops) == 1                                                # all tracks start level
    wide = log.plot_widgets[track].getViewBox().width()
    assert wide == pytest.approx(1.5 * log.plot_widgets[0].getViewBox().width(), rel=0.03)
    # The layers cannot be hidden one by one
    assert dict((t, c) for t, _n, _s, c in log.track_listing())[track] == []


def test_the_tracks_fill_the_log_and_standard_evaluation_keeps_its_places(qtbot):
    tab = _tab(qtbot, _model(), show=True)
    log = tab.interactive_log

    def places():
        qtbot.wait(50)
        return [(round(p.geometry().left()), round(p.geometry().right()))
                for p in log.plot_widgets if p.isVisible()]

    before = places()
    tab.set_template(tt.RAW)
    room = log.graphics_layout.ci.boundingRect().right()
    assert places()[-1][1] == pytest.approx(room, abs=15)
    tab.set_template(tt.STANDARD)
    assert places() == before


def test_the_cut_of_vsh_is_counted_and_the_results_stay(qtbot):
    model = _model()
    results = model.project.wells[0].results
    results["VSH"], results["PHIE"] = 0.9, 0.3
    before = results.copy()
    tab = _tab(qtbot, model)
    _choose(tab, "cpi_summary")
    row = tab.interactive_log.headers[4].rows[-1]
    assert row.label == f"Vsh cut: {len(results):,} samples" and "results" in row.tip
    pd.testing.assert_frame_equal(results, before)


# ---- changing the template --------------------------------------------------------------------------
def test_the_depths_stay_when_the_template_changes(qtbot):
    tab = _tab(qtbot, _model(), show=True)
    tab.interactive_log.set_depth_range(1020, 1040, padding=0)
    for ident in ("raw_triple_combo", "cpi_summary", "standard"):
        _choose(tab, ident)
        qtbot.wait(30)
        assert tab.interactive_log.depth_track.getViewBox().viewRange()[1] == pytest.approx(
            [1020, 1040], abs=0.2)
    assert tab.interactive_log.template == tt.STANDARD


def test_hidden_tracks_belong_to_their_template(qtbot):
    tab = _tab(qtbot, _model())
    log = tab.interactive_log
    log.set_track_shown(0, False)
    log.set_curve_shown("RT", False)
    _choose(tab, "cpi_summary")
    assert log.hidden_count() == 0 and log.track_shown(0)
    log.set_track_shown(4, False)
    _choose(tab, "raw_triple_combo")
    assert log.hidden_count() == 0
    log.set_curve_shown("Crossover@neutron_density", False)
    assert not log._bands["Crossover@neutron_density"]["item"].isVisible()
    assert "Crossover" not in log.headers[2].labels()
    _choose(tab, "standard")
    assert log.hidden_count() == 2 and not log.track_shown(0) and log.track_shown(4)
    log.show_all()
    _choose(tab, "cpi_summary")
    assert not log.track_shown(4)


def test_core_plugs_go_to_the_track_of_their_content(qtbot):
    log = InteractiveLogPlot(n_tracks=8)
    qtbot.addWidget(log)
    log.set_template(tt.CPI)
    log.plot_curves(_model().results)
    points = {"porosity": ([1010.0], [0.2], [0.19], "PHIE"),
              "permeability": ([1010.0], [5.0], [4.0], "PERM_TIMUR")}
    log.set_core_points(points)
    assert log._core_items["porosity"].getViewBox() is log.plot_widgets[2].getViewBox()
    assert log._core_items["permeability"].getViewBox() is log.plot_widgets[1].getViewBox()
    log.set_template(tt.RAW)
    log.plot_curves(_raw_frame())
    log.set_core_points(points)
    assert not log._core_items and log.core_readout(1010.0) == ""


def test_one_curve_on_two_tracks(qtbot):
    first, second = tt.RAW.tracks[0], tt.RAW.tracks[1]
    extra = replace(second, curves=(first.curves[0], *second.curves))
    log = InteractiveLogPlot(n_tracks=8)
    qtbot.addWidget(log)
    log.set_template(_user(tracks=(first, extra)))
    log.plot_curves(_raw_frame())
    assert log.headers[0].labels()[0] == log.headers[1].labels()[0] == "GR (API)"
    assert list(log._get_values_at_depth(1010.0)).count("GR") == 1       # named once
    log.set_track_shown(0, False)
    assert log._in_readout("GR")
    log.set_track_shown(1, False)
    assert not log._in_readout("GR")


def test_bands_follow_zoom_gaps_and_theme(qtbot):
    from themes.colors import get_current_theme, set_current_theme

    frame = _raw_frame(20_001)
    frame.loc[4000:5000, "NPHI"] = np.nan
    log = InteractiveLogPlot(n_tracks=8)
    qtbot.addWidget(log)
    log.resize(900, 600)
    log.show()
    qtbot.waitExposed(log)
    log.set_template(tt.RAW)
    log.plot_curves(frame)
    qtbot.wait(80)
    band = log._bands["Crossover@neutron_density"]
    assert band["item"].path().elementCount() < 5 * 2100                 # not 10,000 shapes
    gap = float(frame["DEPTH"].iloc[4500])
    from PyQt6.QtCore import QPointF
    assert not band["item"].path().contains(QPointF(0.4, gap))
    assert band["item"].path().contains(QPointF(0.4, 1010.0))
    log.set_depth_range(1001, 1002)
    qtbot.wait(80)
    assert band["item"].boundingRect().height() < 10                     # only what is near
    before, theme = band["item"]._brush.color().name(), get_current_theme()
    shale = log._bands["Shale@neutron_density"]["item"]
    light = shale._brush.color().name()
    try:
        set_current_theme("dark")
        log.refresh_theme()
        assert shale._brush.color().name() != light
        assert band["item"]._brush.color().name() == before              # gold in both
    finally:
        set_current_theme(theme)


# ---- something broken never stops the log -----------------------------------------------------------
def test_a_template_that_cannot_be_drawn_gives_way_to_standard_evaluation(qtbot, monkeypatch):
    tab = _tab(qtbot, _model())
    said = []
    tab.template_problem.connect(said.append)
    plot = tab.interactive_log.plot_curves

    def fails(frame, config):
        if tab.interactive_log.template == tt.CPI:
            raise RuntimeError("no way")
        plot(frame, config)

    monkeypatch.setattr(tab.interactive_log, "plot_curves", fails)
    _choose(tab, "cpi_summary")
    assert tab.template is tt.STANDARD and "RT" in tab.interactive_log.curve_items
    assert tab.template_combo.currentText() == "Standard Evaluation"
    assert len(said) == 1 and "CPI Interpretation Summary" in said[0]


def test_saved_problems_are_said_once(qtbot):
    tt._settings().setValue(tt.KEY, json.dumps([{"name": "Old"}, tt.to_dict(_user())]))
    tab = LogDisplayTab(AppModel())
    qtbot.addWidget(tab)
    said = []
    tab.template_problem.connect(said.append)
    tab.report_saved_problems()
    tab.report_saved_problems()
    assert len(said) == 1 and "Old" in said[0]
    assert tab.template_combo.findText("Mine") >= 0


# ---- session --------------------------------------------------------------------------------------
def test_the_session_keeps_the_template(qtbot):
    tab = _tab(qtbot, _model())
    assert tab.template_state() == {"id": "standard"}
    _choose(tab, "raw_triple_combo")
    state = tab.template_state()
    assert state == {"id": "raw_triple_combo"}
    other = _tab(qtbot, _model())
    other.apply_template_state(None)                                    # an older session
    assert other.template is tt.STANDARD
    other.apply_template_state(state)
    assert other.template is tt.RAW and "CALI" not in other.interactive_log.curve_items


def test_a_user_template_comes_with_the_session(qtbot):
    mine = _user("My log")
    tt.save_user([mine])
    tab = _tab(qtbot, _model())
    _choose(tab, "user_mine")
    state = json.loads(json.dumps(tab.template_state()))
    same = _tab(qtbot, _model())
    same.apply_template_state(state)
    assert same.template == mine and same._session_template is None      # the one it has
    tt.save_user([])
    other = _tab(qtbot, _model())
    other.apply_template_state(state)
    assert other.template_combo.currentText() == "My log (from the session)"
    assert other.template.tracks == mine.tracks and not tt.load_user()[0]   # not stored
    other.apply_template_state({"id": "standard"})
    assert other.template is tt.STANDARD and other.template_combo.findText("My log") < 0


@pytest.mark.parametrize("state", [{}, [], "x", 5, {"id": "gone"}, {"id": ["a"]},
                                   {"id": "user_x", "template": {"format": "no"}}])
def test_a_broken_template_in_a_session(qtbot, state):
    tab = _tab(qtbot, _model())
    _choose(tab, "raw_triple_combo")
    said = []
    tab.template_problem.connect(said.append)
    tab.apply_template_state(state)
    assert tab.template is tt.STANDARD and len(said) == 1
    assert "RT" in tab.interactive_log.curve_items


def test_session_file_has_the_template_and_the_bit_size(tmp_path):
    service, model = SessionService(), _raw_model(bit=12.25)
    path = str(tmp_path / "s.json")
    assert service.save_session(model, path, log_template={"id": "raw_triple_combo"})
    data = json.loads(open(path, encoding="utf-8").read())
    assert data["log_template"] == {"id": "raw_triple_combo"}
    assert data["wells"][0]["bit_size"] == 12.25
    model.project.wells[0].bit_size = None
    version = data["_session_version"]
    assert service.save_session(model, path)
    data = json.loads(open(path, encoding="utf-8").read())
    assert "bit_size" not in data["wells"][0] and "log_template" not in data
    assert data["_session_version"] == version                           # the format is the same


# ---- in the window --------------------------------------------------------------------------------
def test_bit_size_in_curve_mapping_redraws_the_log_and_nothing_gets_stale(window, qtbot):  # noqa: F811
    ds = _raw_model(bit=None).project.wells[0]
    window.model.project.add_well(ds)
    window.workspace.open("log")
    qtbot.wait(50)
    tab, spin = window.log_tab, window.params_window.curve_mapping_widget.bit_size_spin
    _choose(tab, "raw_triple_combo")
    assert spin.text() == "Not set" and "BS" not in tab.interactive_log.curve_items
    window.model.mark_clean()
    spin.setValue(8.5)
    assert ds.bit_size == 8.5 and window.model.dirty and not ds.stale
    assert "BS" in tab.interactive_log.curve_items
    spin.setValue(spin.minimum())
    assert ds.bit_size is None and "BS" not in tab.interactive_log.curve_items
    # The mapping of the raw log is the one in the window
    window.params_window.curve_mapping_widget.curve_combos["RT"].setCurrentText("None")
    assert "RT" not in tab.interactive_log.curve_items


def test_bit_size_box_says_where_the_value_comes_from(qtbot):
    from ui.widgets.parameter_groups import CurveMappingGroup

    group = CurveMappingGroup()
    qtbot.addWidget(group)
    sent = []
    group.bit_size_edited.connect(sent.append)
    group.set_bit_size(None, header=12.25)
    assert group.bit_size_spin.text() == "12.25 in (LAS header)"
    group.set_bit_size(8.5, header=12.25)
    assert group.bit_size_spin.value() == 8.5 and group.bit_size_spin.isEnabled()
    group.set_bit_size(8.5, curve="BIT")
    assert group.bit_size_spin.text() == "BIT curve" and not group.bit_size_spin.isEnabled()
    assert sent == []
