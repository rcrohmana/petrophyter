"""TVD from a deviation survey: geometry, import, priority of the sources, session, UI."""

import json
import math
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pandas as pd
import pytest
from PyQt6.QtWidgets import QDialog, QFileDialog

import tests.synth_deviated as synth
from models.app_model import AppModel
from modules.deviation_survey import (
    clean_record, make_record, read_survey, station_issues, survey_path)
from modules.param_scopes import SURVEY_SWITCH, header_with_tvd_td, params_hash, resolve_tvd
from modules.pipeline import run_pipeline
from services.load_service import build_well, parse_file
from services.session_service import SessionService, session_version_for
from tests.test_deviated_well_hint import shf_payload
from tests.test_pc_session import no_modal_dialogs, wait_for_restore  # noqa: F401
from ui.main_window import MainWindow
from ui.widgets.survey_dialog import SurveyDialog

BUILD_END = synth.KICK_OFF_MD_FT + synth.HOLD_DEG / synth.BUILD_DEG_PER_100_FT * 100.0
STATIONS = [[0.0, 0.0, 45.0], [synth.KICK_OFF_MD_FT, 0.0, 45.0],
            [BUILD_END, synth.HOLD_DEG, 45.0], [7600.0, synth.HOLD_DEG, 45.0]]


def exact_tvd(md):
    """Closed form of the synthetic well: vertical, circular build, hold."""
    radius = 100.0 / math.radians(synth.BUILD_DEG_PER_100_FT)
    a = np.radians(synth.inclination_deg(md))
    hold = np.maximum(np.asarray(md) - BUILD_END, 0.0) * math.cos(math.radians(synth.HOLD_DEG))
    return np.minimum(md, synth.KICK_OFF_MD_FT) + radius * np.sin(a) + hold


# ---------------------------------------------------------------- geometry
def test_vertical_survey_is_md():
    path = survey_path([[0, 0, None], [3000, 0, None], [9000, 0, 10]])
    md = np.linspace(0, 9500, 777)
    np.testing.assert_allclose(path.at(md), md, atol=1e-9)


def test_constant_inclination():
    path = survey_path([[0, 30, 90], [1000, 30, 90], [5000, 30, 90]])
    md = np.linspace(0, 6000, 601)
    np.testing.assert_allclose(path.at(md), md * math.cos(math.radians(30)), atol=1e-6)


def test_published_minimum_curvature_example():
    # drillingformulas.com/minimum-curvature-method: 3500 ft, 15 deg, azimuth 20 deg to 3600 ft,
    # 25 deg, azimuth 45 deg: beta 0.22605 rad, TVD step 94.01 ft.
    path = survey_path([[3500, 15, 20], [3600, 25, 45]])
    assert path.dogleg[0] == pytest.approx(0.22605, abs=2e-5)
    assert path.tvd[1] - path.tvd[0] == pytest.approx(94.01, abs=0.01)


def test_build_and_hold_follows_the_arc_between_stations():
    md = synth.md_grid()
    np.testing.assert_allclose(survey_path(STATIONS).at(md), exact_tvd(md), atol=1e-6)


def test_arc_with_a_turn_matches_dense_stations():
    path = survey_path([[0, 10, 0], [500, 40, 120]])
    t1, t2 = (np.array([math.sin(i) * math.cos(a), math.sin(i) * math.sin(a), math.cos(i)])
              for i, a in ((math.radians(10), 0.0), (math.radians(40), math.radians(120))))
    b = math.acos(t1 @ t2)
    assert path.dogleg[0] == pytest.approx(b, abs=1e-12)
    f = np.linspace(0, 1, 20001)
    vertical = (np.sin((1 - f) * b) * t1[2] + np.sin(f * b) * t2[2]) / math.sin(b)
    dense = np.concatenate([[0], np.cumsum((vertical[1:] + vertical[:-1]) / 2 * np.diff(f))]) * 500
    np.testing.assert_allclose(path.at(f * 500), dense, atol=1e-5)


def test_tie_in_rules():
    deep = [[2000, 20, 0], [3000, 20, 0]]
    assert survey_path([[50, 10, 0], [1050, 10, 0]]).at(0.0) == 0.0
    free = survey_path(deep)
    assert free.at(2000.0) == 2000.0 and free.at(1000.0) == 1000.0
    assert "2,000 ft MD" in free.note and "vertical above" in free.note
    tied = survey_path(deep, [1500, 1450])
    assert tied.at(1500.0) == pytest.approx(1450) and tied.note == ""
    assert tied.at(2000.0) == pytest.approx(1450 + 500 * math.cos(math.radians(20)))
    with pytest.raises(ValueError, match="deeper than its measured depth"):
        survey_path(deep, [1500, 1600])
    with pytest.raises(ValueError, match="needs a measured depth and a TVD"):
        survey_path(deep, [1500, None])


@pytest.mark.parametrize("rows,text", [
    ([[0, 0, 0]], "at least two stations"),
    ([[100, 0, 0], [100, 1, 0]], "must increase"),
    ([[0, 0, 0], [100, 190, 0]], "0 to 180"),
    ([[0, 0, 0], [100, 180, 0]], "right round"),
])
def test_unusable_stations(rows, text):
    with pytest.raises(ValueError, match=text):
        survey_path(rows)


# ---------------------------------------------------------------- checks
def issues(rows, deviation=None):
    return dict(reversed(station_issues(rows, deviation)))


def test_station_checks():
    fine = [[0, 0, 0], [400, 5, 0], [800, 10, 0]]
    assert station_issues(fine, 10.0) == []
    assert "may be in radians" in issues([[0, 0, 0], [400, 0.5, 0]], 30.0)["TVD_SURVEY_NOTE"]
    assert station_issues([[0, 0, 0], [400, 0.5, 0]], None) == []
    assert "up to 501 ft apart (from 400 ft MD)" in issues(
        [[0, 0, 0], [400, 5, 0], [901, 5, 0]])["TVD_SURVEY_INFO"]
    text = issues([[0, 0, 0], [100, 0, 0], [200, 12, 0]])["TVD_SURVEY_NOTE"]
    assert "12.0 degrees per 100 ft at 200 ft MD" in text
    assert "no azimuth: the well is taken" in issues([[0, 0, None], [400, 5, None]])["TVD_SURVEY_INFO"]
    assert "1 inclined station(s)" in issues([[0, 0, 0], [300, 5, None], [600, 5, 9]])["TVD_SURVEY_INFO"]


def write(tmp_path, text, name="survey.csv"):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return str(path)


def test_read_one_well(tmp_path):
    parsed = read_survey(write(tmp_path, "MD (ft),Incl (deg),Azim (deg)\n500,10,400\n400,8,20\n"
                                         "0,0,\n400,9,20\n600,200,0\nx,3,1\n700,,1\n800,12,30\n"))
    assert parsed.unit_known and parsed.depth_unit == "FT"
    assert [p.stations for p in parsed.parts] == [[[0, 0, None], [400, 8, 20], [800, 12, 30]]]
    notes = " ".join(parsed.notes())
    assert "4 row(s) left out" in notes and "1 repeated station(s)" in notes
    for reason in ("azimuth outside 0 to 360", "inclination outside 0 to 180",
                   "no measured depth", "no inclination"):
        assert reason in notes


def test_read_units_and_wells(tmp_path):
    parsed = read_survey(write(tmp_path, "Well,MD,INC\n,m,deg\nA-1,0,0\n,100,5\nB-2,0,0\n,200,7\n"))
    assert parsed.depth_unit == "M" and [p.name for p in parsed.parts] == ["A-1", "B-2"]
    assert parsed.parts[1].stations[1][0] == pytest.approx(656.168)
    path = write(tmp_path, "MD,INC\n0,0\n100,5\n", "plain.csv")
    assert "feet were assumed" in read_survey(path).notes()[0]
    metres = read_survey(path, "M")
    assert metres.notes() == [] and metres.parts[0].stations[1][0] == pytest.approx(328.084)


def test_read_refuses(tmp_path):
    with pytest.raises(ValueError):
        read_survey(write(tmp_path, "MD,GR\n0,50\n100,60\n"))
    with pytest.raises(ValueError, match="two usable stations"):
        read_survey(write(tmp_path, "MD,INC\n0,0\n100,200\n"))


# ---------------------------------------------------------------- the source of a run
SURVEY = {"stations": STATIONS, "tie_in": None}


def frame(**extra):
    md = np.arange(5000.0, 7000.0, 10.0)
    return pd.DataFrame({"DEPTH": md, **{k: v(md) for k, v in extra.items()}})


def test_priority_of_the_sources():
    data = frame(TVD=lambda md: md * 0.9, DEVI=synth.inclination_deg)
    assert resolve_tvd(data, "TVD", None, survey=SURVEY).kind == "curve"
    assert resolve_tvd(data, None, "TVD", survey=SURVEY).kind == "index"
    source = resolve_tvd(data, None, None, 32.0, survey=SURVEY)
    assert (source.kind, source.notes) == ("survey", [])
    assert source.label == "Survey (minimum curvature, 4 stations)"
    np.testing.assert_allclose(source.at(data["DEPTH"]), exact_tvd(data["DEPTH"].to_numpy()), atol=1e-6)
    assert resolve_tvd(data[["DEPTH", "DEVI"]]).kind == "md"       # an inclination curve alone


def test_rejected_curve_falls_to_the_survey_and_says_so():
    source = resolve_tvd(frame(TVD=lambda md: md + 500), "TVD", None, survey=SURVEY)
    assert source.kind == "survey" and "the deviation survey was used" in source.notes[0]
    assert "MD was used" not in source.notes[0]


def test_extrapolation_is_warned_above_five_percent():
    short = {"stations": [r for r in STATIONS[:3]], "tie_in": None}
    data = frame()
    source = resolve_tvd(data, survey=short)
    share = float((data["DEPTH"] > BUILD_END).mean())
    assert source.extrapolated == pytest.approx(share) and "extrapolated" in source.label
    assert any("lie outside the stations" in t for _, t in source.survey_issues)
    few = resolve_tvd(data[data["DEPTH"] < BUILD_END + 20], survey=short)
    assert 0 < few.extrapolated < 0.05
    assert not any("lie outside" in t for _, t in few.survey_issues)


def test_a_survey_that_is_off_is_named_and_not_hashed():
    source = resolve_tvd(frame(), survey_off=True, noun="heights")
    assert source.kind == "md" and SURVEY_SWITCH in source.notes[0]
    assert params_hash({"a": 1, "tvd_survey_off": True}) == params_hash({"a": 1})


def test_total_depth_follows_the_survey():
    header = header_with_tvd_td({"td": 7500.0}, frame(), None, None, SURVEY)
    assert header["_td_tvd_ft"] == pytest.approx(float(exact_tvd(np.array([7500.0]))[0]), abs=1e-6)


@pytest.fixture(scope="module")
def deviated(tmp_path_factory):
    path = synth.write_deviated_wells(tmp_path_factory.mktemp("dev"))["incl"]
    model = AppModel()
    key = model.add_well(build_well([parse_file(path)], None), activate=True)
    return model, model.project.get(key)


def run(model, ds, data=None, mapping=None, **params):
    p = model.params_for_well(ds)
    p.update(shf=shf_payload(), **params)
    return run_pipeline(ds.las_data.copy() if data is None else data,
                        mapping or dict(ds.curve_mapping), p)


def test_run_on_the_survey_equals_a_run_on_the_true_tvd_curve(deviated):
    model, ds = deviated
    ds.survey = {}
    before = model.well_params_hash(ds)
    on_md, md_summary = run(model, ds)
    assert "TVD_CALC" not in on_md.columns and "tvd_source" not in md_summary

    data = ds.las_data.copy()
    data["TVD"] = exact_tvd(data["DEPTH"].to_numpy())
    on_curve, _ = run(model, ds, data, {**ds.curve_mapping, "TVD": "TVD"}, temp_correction=True)

    ds.survey = make_record(STATIONS, use=False)
    assert model.well_params_hash(ds) == before
    off, off_summary = run(model, ds)
    pd.testing.assert_frame_equal(off, on_md)
    assert any(SURVEY_SWITCH in i["text"] for i in off_summary["issues"])

    ds.survey = make_record(STATIONS)
    assert model.well_params_hash(ds) != before
    on_survey, summary = run(model, ds, temp_correction=True)
    for name in ("SW_SHF", "HAFWL", "SW"):
        np.testing.assert_allclose(on_survey[name], on_curve[name], atol=1e-6)
    assert np.nanmax(np.abs(on_survey["SW_SHF"] - on_md["SW_SHF"])) > 0.01
    np.testing.assert_allclose(on_survey["TVD_CALC"], data["TVD"], atol=1e-6)
    label = "Survey (minimum curvature, 4 stations)"
    assert summary["shf"]["tvd_source"] == summary["temperature"]["tvd_source"] == label
    codes = [i["code"] for i in summary["issues"]]
    assert "SHF_TVD_NOTE" not in codes and codes.count("TVD_SURVEY_INFO") == 1   # wide spacing
    # Thickness stays on measured depth.
    assert on_survey["dHCPV"].notna().equals(on_md["dHCPV"].notna())


# ---------------------------------------------------------------- record and session
def test_record_round_trip_and_refusals():
    record = make_record([[0, 0, math.nan], [100, 5, 3]], [0, 0], True, "C:/x/a.csv", "abc")
    assert record["stations"][0][2] is None and record["source"] == "a.csv"
    assert clean_record(json.loads(json.dumps(record))) == record
    for bad in (None, [], {"stations": []}, {"stations": [[0, 0, 0]]}, {"stations": [["x", 1, 2]] * 2},
                {"stations": [[1, 2], [3, 4]]}):
        assert clean_record(bad) == {}


# ---------------------------------------------------------------- window
@pytest.fixture
def window(qtbot, tmp_path):
    widget = MainWindow()
    qtbot.addWidget(widget)
    widget._load_single_las(synth.write_deviated_wells(tmp_path)["incl"])
    yield widget
    widget.close()


def import_file(window, monkeypatch, path, edit=lambda dialog: None):
    seen = {}

    def fake(dialog):
        edit(dialog)
        seen.update(ok=dialog.ok_button.isEnabled(), reason=dialog.reason_label.text(),
                    notes=dialog.notes_label.text(), warnings=dialog.warning_label.text(),
                    use=dialog.use_check.isChecked())
        return QDialog.DialogCode.Accepted if seen["ok"] else QDialog.DialogCode.Rejected

    monkeypatch.setattr(SurveyDialog, "exec", fake)
    window._on_survey_file_selected(path)
    return seen


CSV = "MD (ft),Inclination,Azimuth\n" + "\n".join(f"{a},{b},{c}" for a, b, c in STATIONS) + "\n"


def test_import_switches_the_tvd_on_and_marks_the_well(window, monkeypatch, tmp_path):
    ds = window.model.active_well
    assert window.actions_["open_survey"].isEnabled()
    assert not window.actions_["survey_settings"].isEnabled()
    ds.calculated, ds.run_params_hash = True, window.model.well_params_hash(ds)
    window.model.mark_clean()
    seen = import_file(window, monkeypatch, write(tmp_path, CSV))
    assert seen["ok"] and seen["use"]                          # on by default at import
    assert ds.survey["use"] and len(ds.survey["stations"]) == 4 and ds.survey["sha256"]
    assert ds.stale and window.model.dirty and window.actions_["survey_settings"].isEnabled()
    root = window.data_browser._root_item(ds.key)
    row = window.data_browser._find_group(root, "survey")
    assert root.child(row.row(), 1).text() == "4 stations"
    assert "Survey (minimum curvature" in window.params_window.temperature_widget.readout.text()


def test_dialog_blocks_a_bad_tie_in_and_a_missing_well(window, monkeypatch, tmp_path):
    path = write(tmp_path, "Well,MD (ft),INC\nNOPE,0,0\nNOPE,900,5\n")
    seen = import_file(window, monkeypatch, path)
    assert not seen["ok"] and "Choose a loaded well" in seen["reason"]

    def edit(dialog):
        dialog.well_combos[0].setCurrentIndex(1)
        dialog.tie_edits[0][0].setText("100")
        dialog.tie_edits[0][1].setText("300")
    seen = import_file(window, monkeypatch, path, edit)
    assert not seen["ok"] and "deeper than its measured depth" in seen["reason"]
    assert window.model.active_well.survey == {}


def test_dialog_rereads_in_another_unit(window, monkeypatch, tmp_path):
    path = write(tmp_path, "MD,INC\n0,0\n1000,5\n")
    seen = import_file(window, monkeypatch, path, lambda d: d.unit_combo.setCurrentIndex(2))
    assert seen["ok"] and "feet were assumed" not in seen["notes"]
    assert window.model.active_well.survey["stations"][1][0] == pytest.approx(3280.84)


def test_an_unreadable_file_is_a_note(window, monkeypatch, tmp_path):
    assert import_file(window, monkeypatch, write(tmp_path, "MD,INC\n0,0\n9,200\n")) == {}
    assert "two usable stations" in window.banner.message_label.text()


def test_the_well_choice_is_in_view(window, monkeypatch, tmp_path):
    from ui.widgets.survey_dialog import C_WELL

    seen = {}
    import_file(window, monkeypatch, write(tmp_path, CSV), lambda d: (
        d.show(), seen.update(right=d.table.columnViewportPosition(C_WELL)
                              + d.table.columnWidth(C_WELL), width=d.table.viewport().width())))
    assert seen["right"] <= seen["width"]


def test_settings_switch_off_and_remove(window, monkeypatch, tmp_path):
    import_file(window, monkeypatch, write(tmp_path, CSV))
    ds = window.model.active_well
    monkeypatch.setattr(SurveyDialog, "exec", lambda d: (
        d.use_check.setChecked(False), QDialog.DialogCode.Accepted)[1])
    window.actions_["survey_settings"].trigger()
    assert ds.survey["use"] is False and ds.survey["source"] == "survey.csv" and ds.survey["sha256"]
    monkeypatch.setattr(SurveyDialog, "exec", lambda d: (
        d.remove_button.click(), QDialog.DialogCode.Accepted)[1])
    window.actions_["survey_settings"].trigger()
    assert ds.survey == {} and not window.actions_["survey_settings"].isEnabled()


def test_session_round_trip(window, monkeypatch, tmp_path):
    assert session_version_for(window.model) != "2.12"
    import_file(window, monkeypatch, write(tmp_path, CSV))
    saved_survey = dict(window.model.active_well.survey)
    digest = window.model.well_params_hash()
    os.remove(tmp_path / "survey.csv")                         # the stations are in the session
    path = tmp_path / "s.json"
    service = SessionService()
    assert service.save_session(window.model, str(path))
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["_session_version"] == "2.12"
    assert data["wells"][0]["deviation_survey"] == saved_survey

    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(path), ""))
    window.model.mark_clean()
    window._on_load_session()
    wait_for_restore(window)
    assert window.model.active_well.survey == saved_survey
    assert window.model.well_params_hash() == digest

    # What a release that writes 2.11 does with the file: it loads, with the usual notice.
    older = SessionService()
    older.SESSION_VERSION = "2.11"
    assert older.load_session(str(path)) is not None
    assert "settings this version does not know were not loaded" in older.last_notice


def test_las_export_names_the_curve(window, monkeypatch, tmp_path):
    from services.export_service import ExportService

    import_file(window, monkeypatch, write(tmp_path, CSV))
    ds = window.model.active_well
    ds.results, ds.summary = run_pipeline(ds.las_data.copy(), dict(ds.curve_mapping),
                                          window.model.params_for_well(ds))
    ds.calculated = True
    assert ExportService().export_las_wells([ds], str(tmp_path / "out"))
    text = next((tmp_path / "out").glob("*.las")).read_text(encoding="utf-8")
    line = next(l for l in text.splitlines() if l.startswith(" TVD_CALC."))
    assert line.split()[0] == "TVD_CALC.FT" and "DEVIATION SURVEY" in line
    assert "TVD source Survey (minimum curvature, 4 stations)" in text


def test_both_log_displays_show_the_tvd(window, monkeypatch, tmp_path, qtbot):
    from ui.widgets.interactive_log import InteractiveLogPlot
    from ui.widgets.plot_widget import CompositeLogPlot

    import_file(window, monkeypatch, write(tmp_path, CSV))
    ds = window.model.active_well
    results, _ = run_pipeline(ds.las_data.copy(), dict(ds.curve_mapping),
                              window.model.params_for_well(ds))
    classic = CompositeLogPlot()
    qtbot.addWidget(classic)
    classic.plot_petrophysics_summary(results)
    axis = classic.figure.axes[0]
    assert "TVD" in axis.get_ylabel()
    tvd = float(exact_tvd(np.array([7000.0]))[0])
    assert axis.yaxis.get_major_formatter()(7000.0) == f"7000\n({tvd:.0f})"
    classic.plot_petrophysics_summary(results.drop(columns="TVD_CALC"))
    assert classic.figure.axes[0].get_ylabel() == "Depth (ft)"

    live = InteractiveLogPlot()
    qtbot.addWidget(live)
    live.plot_curves(results)
    assert live._get_values_at_depth(7000.0)["TVD_CALC"] == pytest.approx(tvd, abs=1e-3)
    assert live.curve_units["TVD_CALC"] == "ft"
