"""The Track Editor, templates in the Classic engine, and templates of a closed session
(v2.4.0)."""
import json
from dataclasses import replace

import numpy as np
import pytest

pytest.importorskip("pyqtgraph")

from PyQt6.QtWidgets import QFileDialog, QMessageBox  # noqa: E402

from models.app_model import AppModel  # noqa: E402
from tests.test_log_display_controls import _model  # noqa: E402
from tests.test_shell_medium_fixes import window  # noqa: E402,F401 (fixture)
from tests.test_track_templates import _raw_frame, _raw_model, _tab, _user  # noqa: E402
from ui.widgets import track_templates as tt  # noqa: E402
from ui.widgets.parameter_groups import CurveMappingGroup  # noqa: E402


@pytest.fixture
def editor(qtbot):
    """The editor on a copy of the Raw Triple-Combo."""
    tab = _tab(qtbot, _raw_model())
    tab.set_template(tt.RAW)
    tab.open_track_editor()
    tab.track_editor.copy_btn.click()
    return tab.track_editor


def _type(edit, text):
    edit.setText(text)
    edit.textEdited.emit(text)


# ---- what can be changed ---------------------------------------------------------------------
def test_a_built_in_template_is_shown_but_not_changed(qtbot):
    tab = _tab(qtbot, _raw_model())
    tab.edit_btn.click()
    editor = tab.track_editor
    assert editor.isVisible() and not editor.isModal()
    assert not editor.track_box.isEnabled() and not editor.add_track_btn.isEnabled()
    assert not editor.delete_btn.isEnabled() and editor.reason.link_text() == "Duplicate"
    editor.reason.link.click()
    assert editor.editable() and tab.template.name == "Standard Evaluation copy"
    assert tt.load_user()[0] == [tab.template]                     # kept on this computer
    assert tt.STANDARD == tt.BUILTINS[0] and len(tt.STANDARD.tracks) == 8


def test_a_change_is_drawn_and_kept(editor):
    tab = editor.tab
    _type(editor.title_edit, "Gamma")
    _type(editor.curve_table.cellWidget(0, 2), "200")
    editor._write_now()
    first = tab.template.tracks[0]
    assert (first.title, first.curves[0].hi) == ("Gamma", 200.0)
    assert editor.track_list.item(0).text() == "Gamma"
    assert tab.interactive_log._scales["GR"][1] == 200.0           # and the log follows
    assert tt.load_user()[0][0] == tab.template
    editor.revert_btn.click()
    assert tab.template.tracks == tt.RAW.tracks and not editor.revert_btn.isEnabled()
    assert editor.title_edit.text() == "Lithology"


def test_the_change_is_written_by_itself_after_a_moment(editor, qtbot):
    _type(editor.name_edit, "My log")
    assert editor.tab.template.name != "My log"
    qtbot.waitUntil(lambda: editor.tab.template.name == "My log", timeout=3000)
    assert editor.tab.template_combo.currentText() == "My log"
    assert editor.template_combo.currentText() == "My log"


@pytest.mark.parametrize("text", ["", "abc", "150"])
def test_a_scale_that_cannot_be_used_waits_with_a_reason(editor, text):
    before = editor.tab.template
    _type(editor.curve_table.cellWidget(0, 1), text)
    editor._write_now()
    assert editor.tab.template == before and "Not used yet" in editor.reason.text()
    _type(editor.curve_table.cellWidget(0, 1), "10,5")             # a decimal comma
    editor._write_now()
    assert editor.tab.template.tracks[0].curves[0].lo == 10.5
    assert "at once" in editor.reason.text()


@pytest.mark.parametrize("text", ["", "abc", "nan", "inf"])
@pytest.mark.parametrize("column", [1, 2])
def test_an_unusable_scale_value_survives_a_look_at_another_track(editor, text, column):
    """v2.4.0 review: an emptied box crashed when the fields of its track were made again."""
    before = editor.tab.template

    def box():
        return editor.curve_table.cellWidget(0, column)

    _type(box(), text)
    editor.track_list.setCurrentRow(1)
    editor.track_list.setCurrentRow(0)
    assert box().text() == ""
    for button in (editor.add_curve_btn, editor.add_fill_btn, editor.remove_fill_btn):
        button.click()
        assert box().text() == ""
    editor.curve_table.setCurrentCell(editor.curve_table.rowCount() - 1, 0)
    editor.remove_curve_btn.click()
    editor._write_now()
    assert editor.tab.template == before and "not a number" in editor.reason.text()
    _type(box(), "7")
    editor._write_now()
    curve = editor.tab.template.tracks[0].curves[0]
    assert (curve.lo, curve.hi)[column - 1] == 7.0 and "at once" in editor.reason.text()


def test_tracks_are_added_moved_and_removed(editor):
    tab = editor.tab

    def titles():
        editor._write_now()
        return [t.title for t in tab.template.tracks]

    editor._add_track(tt.CURVES)
    assert titles() == ["Lithology", "New Track", "Resistivity", "Neutron-Density"]
    editor.down_btn.click()
    assert titles() == ["Lithology", "Resistivity", "New Track", "Neutron-Density"]
    assert editor.track_list.currentRow() == 2
    editor.remove_track_btn.click()
    assert titles() == ["Lithology", "Resistivity", "Neutron-Density"]
    while len(editor._tracks) > 1:
        editor.remove_track_btn.click()
    assert not editor.remove_track_btn.isEnabled()                 # never an empty log


def test_a_track_of_results_has_only_a_title_and_a_width(editor):
    editor._fill_add_menu()
    actions = {a.text(): a for a in editor.add_menu.actions()}
    assert set(tt.CONTENTS.values()) <= set(actions)
    actions["Bulk Volume"].trigger()
    editor.width_spin.setValue(2.0)
    editor._write_now()
    assert editor.curves_part.isHidden() and "results" in editor.results_note.text()
    track = editor.tab.template.tracks[1]
    assert (track.content, track.width) == ("bulk_volume", 2.0)
    assert not editor.tab.placeholder.isHidden()                   # it now needs a run
    editor._fill_add_menu()
    assert not {a.text(): a for a in editor.add_menu.actions()}["Bulk Volume"].isEnabled()


def test_curves_and_fills(editor):
    tab = editor.tab
    editor.track_list.setCurrentRow(2)
    editor.add_curve_btn.click()
    box = editor.curve_table.cellWidget(2, 0)
    box.setCurrentIndex(box.findText("ILD"))
    box.activated.emit(box.currentIndex())
    editor._write_now()
    added = tab.template.tracks[2].curves[2]
    assert added.name == "ILD" and added.lo < added.hi
    assert added.lo <= 10.1 and added.hi >= 10.9                   # a scale that holds it
    editor.add_fill_btn.click()
    editor._write_now()
    assert len(tab.template.tracks[2].fills) == 3
    # A renamed curve keeps its fills; a removed one takes them along
    editor.curve_table.cellWidget(0, 0).setEditText("DEN")
    editor._write_now()
    assert {"DEN"} <= {f.left for f in tab.template.tracks[2].fills}
    editor.curve_table.setCurrentCell(0, 0)
    editor.remove_curve_btn.click()
    editor._write_now()
    assert [c.name for c in tab.template.tracks[2].curves] == ["NPHI", "ILD"]
    assert tab.template.tracks[2].fills == ()


def test_remove_takes_the_row_the_user_works_in(editor, qtbot):
    editor.curve_table.cellWidget(1, 2).setFocus()
    qtbot.waitUntil(lambda: editor.curve_table.currentRow() == 1, timeout=2000)
    editor.remove_curve_btn.click()
    editor._write_now()
    assert [c.name for c in editor.tab.template.tracks[0].curves] == ["GR", "BS"]
    assert editor.tab.template.tracks[0].fills == ()               # Washout needed CALI


def test_choosing_another_template_keeps_what_was_typed(editor):
    tab, mine = editor.tab, editor.tab.template
    _type(editor.title_edit, "Typed")
    tab.set_template(tt.RAW)                                       # before the timer
    assert not editor.editable() and tab.template == tt.RAW
    kept = next(t for t in tab.templates() if t.id == mine.id)
    assert kept.tracks[0].title == "Typed" and tt.RAW.tracks[0].title == "Lithology"


def test_closing_the_window_keeps_what_was_typed(editor):
    _type(editor.title_edit, "Typed")
    editor.close()
    assert editor.tab.template.tracks[0].title == "Typed"


def test_delete_asks_first(editor, monkeypatch):
    tab, answers = editor.tab, [QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes]
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: answers.pop(0))
    mine = tab.template
    editor.delete_btn.click()
    assert tab.template == mine
    editor.delete_btn.click()
    assert tab.template == tt.STANDARD and tt.load_user() == ([], [])
    assert tab.template_combo.findData(mine.id) < 0


def test_the_lists_offer_the_curves_of_the_well(editor):
    box = editor.curve_table.cellWidget(0, 0)
    assert box.findText("ILD") >= 0
    frame = _raw_frame().rename(columns={"ILD": "LLD"})
    editor.tab.model.active_well.las_data = frame
    editor.tab.update_display()
    box = editor.curve_table.cellWidget(0, 0)
    assert box.findText("LLD") >= 0 > box.findText("ILD") and box.currentText() == "GR"


# ---- files -----------------------------------------------------------------------------------
def test_export_and_import(editor, tmp_path, monkeypatch):
    path = tmp_path / "mine.json"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(path), ""))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(path), ""))
    editor.export_btn.click()
    first = editor.tab.template
    editor.import_btn.click()
    second = editor.tab.template
    assert second.tracks == first.tracks
    assert second.id != first.id and second.name == f"{first.name} (2)"
    assert len(tt.load_user()[0]) == 2


def test_a_broken_file_is_refused_with_the_reason(editor, tmp_path, monkeypatch):
    path, said = tmp_path / "bad.json", []
    path.write_text(json.dumps({"format": "other"}), encoding="utf-8")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(path), ""))
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: said.append(a[2]))
    before = editor.tab.template
    editor.import_btn.click()
    assert editor.tab.template == before and "not a Petrophyter track template" in said[0]


def test_usual_scales():
    assert tt.default_curve("GR").hi == 150.0
    assert (tt.default_curve("PHIE").lo, tt.default_curve("PHIE").hi) == (0.5, 0.0)
    assert tt.default_curve("X", np.full(5, np.nan)).hi == 1.0
    for values in (np.linspace(3.2, 87.0, 50), np.full(9, 7.0), np.full(9, -3.0),
                   np.linspace(-1e5, 1e6, 50), np.zeros(4)):
        curve = tt.default_curve("X", values, "psi")
        assert curve.unit == "psi" and curve.lo < curve.hi
        assert curve.lo <= np.percentile(values, 1) and curve.hi >= np.percentile(values, 99)
    from themes.tokens import PLOT_COLORS
    assert set(tt.CURVE_COLORS) | set(tt.FILL_COLORS) <= set(PLOT_COLORS)
    for names in (tt.CURVE_COLORS, tt.FILL_COLORS):
        assert len(set(names.values())) == len(names)


# ---- a template that came with a session -----------------------------------------------------
def _from_session(tab):
    tab.apply_template_state({"id": "user_mine", "template": tt.to_dict(_user("Theirs"))})
    assert tab.template.name == "Theirs" and tab.is_session_template(tab.template)


def test_a_session_template_can_be_kept(qtbot):
    tab = _tab(qtbot, _raw_model())
    _from_session(tab)
    tab.open_track_editor()
    editor = tab.track_editor
    assert not editor.editable() and editor.reason.link_text() == "Keep on This Computer"
    editor.reason.link.click()
    assert editor.editable() and tab.template.name == "Theirs"
    assert tt.load_user()[0] == [tab.template] and tab._session_template is None


def test_an_older_session_lets_go_of_the_template_of_the_last_one(qtbot):
    tab = _tab(qtbot, _raw_model())
    _from_session(tab)
    tab.reset_ui()                                                 # another well of the session
    assert tab.template.name == "Theirs"
    tab.apply_template_state(None)
    assert tab.template == tt.STANDARD and tab.template_combo.findText(
        "Theirs (from the session)") < 0
    tab.set_template(tt.RAW)
    tab.apply_template_state(None)
    assert tab.template == tt.RAW                                  # a choice of the user stays


def test_a_new_project_lets_go_of_the_template_of_the_session(window):  # noqa: F811
    _from_session(window.log_tab)
    window.model.mark_clean()
    window._on_new_project()
    assert window.log_tab.template == tt.STANDARD
    assert window.log_tab.template_state() == {"id": "standard"}
    assert [t.id for t in window.log_tab.templates()] == [t.id for t in tt.BUILTINS]


def test_bit_size_needs_a_well(qtbot):
    group = CurveMappingGroup()
    qtbot.addWidget(group)
    assert not group.bit_size_spin.isEnabled() and "LAS" in group.bit_size_spin.toolTip()
    group.set_bit_size(8.5)
    assert group.bit_size_spin.isEnabled()


# ---- Classic ---------------------------------------------------------------------------------
def _titles(tab):
    return [a.get_title() for a in tab.classic_log.figure.axes if a.get_title()]


def test_classic_draws_the_templates(qtbot):
    tab = _tab(qtbot, _model())
    tab.engine_combo.setCurrentIndex(1)
    standard = _titles(tab)
    assert "GR / Vsh" in standard
    tab.set_template(tt.CPI)
    assert _titles(tab) == ["GR/Vsh", "RT/Perm", "Porosity", "Sw", "Bulk Volume", "Flags"]
    bulk = next(a for a in tab.classic_log.figure.axes if a.get_title() == "Bulk Volume")
    assert len(bulk.collections) >= 5
    others = next(a for a in tab.classic_log.figure.axes if a.get_title() == "Sw")
    assert bulk.get_position().width == pytest.approx(1.5 * others.get_position().width, rel=.01)
    tab.set_template(tt.STANDARD)
    assert _titles(tab) == standard


def test_classic_keeps_the_depths_and_shows_the_fills(qtbot):
    tab = _tab(qtbot, _raw_model())
    tab.engine_combo.setCurrentIndex(1)
    tab.set_template(tt.RAW)
    tab.top_spin.setValue(1020.0)
    tab.bottom_spin.setValue(1060.0)
    tab.set_template(replace(tt.RAW, id="user_x", name="X"))
    low, high = sorted(tab.classic_log.figure.axes[0].get_ylim())
    assert low == pytest.approx(1019.2, abs=0.1) and high == pytest.approx(1060.8, abs=0.1)
    first = tab.classic_log.figure.axes[0].get_legend()
    assert [t.get_text() for t in first.get_texts()] == ["GR (API)", "CALI (in)", "BS (in)",
                                                         "Washout"]
    lines = {line.get_color() for line in tab.classic_log.figure.axes[0].lines}
    assert len(lines) >= 3


def test_a_template_classic_cannot_draw_gives_standard_evaluation(qtbot, monkeypatch):
    import ui.widgets.classic_template as classic

    tab, said = _tab(qtbot, _model()), []
    tab.template_problem.connect(said.append)
    tab.engine_combo.setCurrentIndex(1)

    def broken(*_a, **_k):
        raise ValueError("no")

    monkeypatch.setattr(classic, "draw_template", broken)
    tab.set_template(tt.CPI)
    assert tab.template == tt.STANDARD and "could not be drawn" in said[0]
    assert "GR / Vsh" in _titles(tab)


def test_every_content_is_drawn_by_classic(qtbot):
    model = _model()
    r = model.project.wells[0].results
    n = len(r)
    r["ROCK_TYPE"], r["SW_SHF"] = np.arange(n) % 3, 0.5
    r["SW_SHF_RESID"] = r["SW"] - 0.5
    r["dHCPV_NET_PAY"], r["HCPV_CUM_NET_PAY"] = 0.1, np.linspace(0, 9, n)
    tab = _tab(qtbot, model)
    tab.engine_combo.setCurrentIndex(1)
    everything = tt.TrackTemplate("user_all", "All", tuple(
        tt.TemplateTrack(c, title, c) for c, title in tt.CONTENTS.items()))
    tab.set_template(everything)
    assert tab.template == everything and _titles(tab) == list(tt.CONTENTS.values())


def test_no_well(qtbot):
    tab = _tab(qtbot, AppModel())
    tab.open_track_editor()
    tab.track_editor.copy_btn.click()
    tab.track_editor._add_track(tt.CURVES)
    tab.track_editor._write_now()
    assert len(tab.template.tracks) == 9 and not tab.can_draw()
