"""Fixes: Start Page, rendering choice, folding sections, the Interactive log (theme, long
wells), narrow windows, Log Display reset and the Remediation "Apply to" switch."""

import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from unittest.mock import MagicMock

import numpy as np
import pandas as pd
import pytest
from PyQt6.QtCore import QCoreApplication, QPoint, Qt
from PyQt6.QtGui import QColor, QFont
from PyQt6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                             QScrollArea, QVBoxLayout, QWidget)

import themes.colors as theme_colors
from tests import test_lrlc_workbench_l2 as l2
from themes.tokens import PLOT_CHROME
from ui import rendering as rd
from ui.recent_files import add_recent
from ui.rendering import AUTO, GPU, SOFTWARE, Probe, Rendering, classify
from ui.start_page import StartPage
from ui.widgets.section import SectionBox

# the fixtures of the workbench tests
no_modal_dialogs, run_result, window = l2.no_modal_dialogs, l2.run_result, l2.window


def _events():
    for _ in range(3):
        QCoreApplication.processEvents()


# ---- 2.2.1: Start Page ----------------------------------------------------------------------
def test_start_page_titles_follow_the_type_rules(qtbot):
    page = StartPage()
    qtbot.addWidget(page)
    for label in page.findChildren(QLabel):
        assert label.font().pointSizeF() <= 11
        assert label.font().weight() <= QFont.Weight.DemiBold
    heading = next(x for x in page.findChildren(QLabel) if x.text() == "Start a project")
    assert heading.objectName() == "AboutTitle"              # the 11 pt 600 title style
    assert page.recent_heading.objectName() == "SectionLabel"
    assert page.recent_heading.text() == "RECENT"


def test_an_ampersand_in_a_recent_file_is_shown_not_taken_as_a_mnemonic(tmp_path, qtbot):
    folder = tmp_path / "Sand & Shale"
    folder.mkdir()
    path = folder / "A&B.las"
    path.write_text("")
    add_recent(str(path), "las")
    page = StartPage()
    qtbot.addWidget(page)
    button = page.recent_buttons[0]
    assert button.text() == "A&&B.las  ·  Sand && Shale"
    assert button.shortcut().isEmpty()
    assert button.toolTip().endswith("A&B.las")


# ---- 2.2.2: rendering -----------------------------------------------------------------------
def _mode(probe, monkeypatch, env=None):
    monkeypatch.delenv(rd.ENV, raising=False)
    if env:
        monkeypatch.setenv(rd.ENV, env)
    mode = Rendering()
    mode._probe = probe
    return mode


def test_an_unknown_environment_value_is_not_named_as_the_reason(qtbot, monkeypatch):
    mode = _mode(Probe("gpu", "Card", "4.6"), monkeypatch, env="nonsense")
    mode.set_choice(SOFTWARE)
    assert mode.describe() == "Software (chosen in View > Rendering)"
    assert mode.fixed_note() == ""


def test_a_choice_fixed_by_the_environment_says_so_and_is_not_saved(qtbot, monkeypatch):
    mode = _mode(Probe("gpu", "Card", "4.6"), monkeypatch)
    mode.set_choice(AUTO)
    monkeypatch.setenv(rd.ENV, "gpu")
    mode.set_choice(SOFTWARE)
    assert mode.choice() == GPU and mode.use_gpu()
    assert mode.fixed_note() == ("Rendering is set by PETROPHYTER_RENDERING=gpu; the menu "
                                 "choice has no effect.")
    assert mode.describe() == "GPU (Card, OpenGL 4.6; set by PETROPHYTER_RENDERING)"
    monkeypatch.delenv(rd.ENV)
    assert mode.choice() == AUTO                              # nothing was written


@pytest.mark.parametrize("renderer, version, why", [
    ("Some Old Card", "1.4.0", "OpenGL older than 2.0"),
    ("GDI Generic", "1.1.0", "software renderer"),
    ("Mali", "OpenGL ES 3.0", "OpenGL ES"),
])
def test_gpu_chosen_on_an_unusable_opengl_draws_in_software(qtbot, monkeypatch, renderer,
                                                            version, why):
    mode = _mode(classify(renderer, version), monkeypatch)
    mode.set_choice(GPU)
    assert not mode.use_gpu()
    assert mode.describe() == (f"Software (GPU chosen, but this OpenGL cannot be used: "
                               f"{renderer}, OpenGL {version} ({why}))")


def test_the_probe_marks_an_es_context_unusable(qtbot, monkeypatch):
    from PyQt6 import QtGui
    import OpenGL.GL as gl

    class Context:
        def create(self):
            return True

        def format(self):
            return QtGui.QSurfaceFormat()

        def makeCurrent(self, _surface):
            return True

        def doneCurrent(self):
            pass

        def isOpenGLES(self):
            return True

    surface = MagicMock()
    surface.isValid.return_value = True
    monkeypatch.setattr(QtGui.QGuiApplication, "platformName", lambda *_a: "windows")
    monkeypatch.setattr(QtGui, "QOpenGLContext", Context)
    monkeypatch.setattr(QtGui, "QOffscreenSurface", lambda: surface)
    monkeypatch.setattr(gl, "glGetString",
                        lambda name: b"ANGLE" if name == gl.GL_RENDERER else b"3.0")
    probe = rd.run_probe()
    assert probe.detail == "OpenGL ES" and not probe.usable
    assert not _mode(probe, monkeypatch).use_gpu()


# ---- 2.2.3: folded sections -----------------------------------------------------------------
def _form(qtbot, folded):
    host = QWidget()
    outer = QVBoxLayout(host)
    before = QLineEdit()
    box = SectionBox("Cut-offs")
    inner = QVBoxLayout(box)
    edit, button, unused = QLineEdit(), QPushButton("Apply"), QPushButton("Unused")
    inner.addWidget(edit)
    row = QHBoxLayout()                                     # a widget in a nested layout
    row.addWidget(button)
    inner.addLayout(row)
    inner.addWidget(unused)
    unused.hide()                                           # hidden by its owner
    after = QLineEdit()
    for w in (before, box, after):
        outer.addWidget(w)
    box.set_foldable("test.focus", folded)
    qtbot.addWidget(host)
    host.show()
    host.activateWindow()
    qtbot.waitExposed(host)
    _events()
    return host, box, before, edit, button, unused, after


@pytest.mark.parametrize("folded_at_start", [True, False])
def test_nothing_in_a_folded_section_takes_focus_or_keys(qtbot, folded_at_start):
    host, box, before, edit, button, unused, after = _form(qtbot, folded_at_start)
    if not folded_at_start:
        button.setFocus()
        box.set_folded(True)
    clicked = []
    button.clicked.connect(lambda: clicked.append(1))
    before.setFocus()
    qtbot.keyClick(before, Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is after
    button.setFocus()
    assert QApplication.focusWidget() is not button
    assert not edit.isVisible() and not button.isVisible() and not clicked
    box.set_folded(False)
    _events()
    assert edit.isVisible() and button.isVisible() and unused.isHidden()


def test_the_owner_can_show_and_hide_children_of_a_folded_section(qtbot):
    host, box, before, edit, button, unused, after = _form(qtbot, True)
    edit.setVisible(False)                                  # hidden while folded
    button.setVisible(False)
    button.setVisible(True)
    unused.setVisible(True)                                 # shown while folded
    late = QLabel("added while folded")
    box.layout().addWidget(late)
    _events()
    assert [w.isVisible() for w in (edit, button, unused, late)] == [False] * 4
    box.set_folded(False)
    _events()
    assert not edit.isVisible()
    assert button.isVisible() and unused.isVisible() and late.isVisible()


def test_folded_height_is_right_before_the_section_is_shown(qtbot):
    app = QApplication.instance()
    before = app.styleSheet()
    app.setStyleSheet("QGroupBox { margin-top: 16px; padding-top: 4px; font-size: 8pt; }")
    try:
        host = QWidget()
        layout = QVBoxLayout(host)
        box = SectionBox("Curve statistics")
        box.set_foldable("test.height", folded=True)
        layout.addWidget(box)
        qtbot.addWidget(host)
        host.show()
        _events()
        assert box.maximumHeight() == box._title_bottom() == box.height()
    finally:
        app.setStyleSheet(before)


def test_the_title_of_a_foldable_section_has_a_hand_cursor(qtbot):
    host, box, *_ = _form(qtbot, False)
    hit = box.childAt(QPoint(20, 4))
    assert hit is not None and hit.cursor().shape() == Qt.CursorShape.PointingHandCursor
    assert box.cursor().shape() == Qt.CursorShape.ArrowCursor    # the body keeps the arrow
    qtbot.mouseClick(hit, Qt.MouseButton.LeftButton, pos=QPoint(20, 4))
    assert box.is_folded()
    hit = box.childAt(QPoint(20, 4))
    assert hit is not None and hit.cursor().shape() == Qt.CursorShape.PointingHandCursor


def test_the_cursor_area_does_not_paint_over_the_title(qtbot):
    app = QApplication.instance()
    before = app.styleSheet()
    app.setStyleSheet("QWidget { background-color: red; }")    # as the theme does
    try:
        host, box, *_ = _form(qtbot, False)
        assert not box.childAt(QPoint(20, 4)).testAttribute(Qt.WidgetAttribute.WA_StyledBackground)
    finally:
        app.setStyleSheet(before)


def test_folding_one_of_two_sections_side_by_side_keeps_both_at_the_top(window):
    tab = window.qc_tab
    boxes = {b.plain_title(): b for b in tab.findChildren(SectionBox)}
    scroll = tab.findChild(QScrollArea)
    for pair in (("Available Curves", "Missing Required Curves"),
                 ("Curve Statistics", "Formation Tops")):
        left, right = (boxes[name] for name in pair)
        right.setVisible(True)
        left.set_folded(True)
        right.set_folded(False)
        right.setMinimumHeight(200)
        scroll.widget().resize(1000, 1400)
        scroll.widget().layout().activate()
        assert left.y() == right.y(), pair
        left.set_folded(False)
        right.setMinimumHeight(0)


# ---- 2.4.5: theme switch ---------------------------------------------------------------------
def _log_frame(n=200):
    ramp = np.linspace(0.0, 1.0, n)
    frame = {"DEPTH": 1000.0 + 100.0 * ramp, "GR": 40 + 40 * ramp, "VSH": 0.2 + 0.3 * ramp,
             "SW": 0.3 + 0.4 * ramp, "RT": 2 + 20 * ramp, "SW_SHF_RESID": 0.1 * ramp,
             "LRLC_FLAG": (ramp > 0.5).astype(float),
             "ELASTIC_FLAG": (ramp > 0.7).astype(float),
             "WATER_FREE_FLAG": (ramp < 0.2).astype(float)}
    for name in ("RT_CUT", "RT_DECON", "RT_INV", "RT_SAND", "RT_PYR"):
        frame[name] = 3 + 10 * ramp
    for name in ("SW_SHF", "SW_BASE", "VLAM"):
        frame[name] = 0.2 + 0.5 * ramp
    return pd.DataFrame(frame)


def _hex(color):
    return QColor(color).name().lower()


@pytest.fixture()
def light_after():
    before = theme_colors.get_current_theme()
    theme_colors.set_current_theme("light")
    yield
    theme_colors.set_current_theme(before)


def test_every_themed_curve_follows_a_theme_switch(qtbot, light_after):
    log = _shown_log(qtbot, _log_frame())
    styles = {n: i.opts["pen"].style() for n, i in log.curve_items.items()}
    theme_colors.set_current_theme("dark")
    log.refresh_theme()
    for name in ("RT_CUT", "RT_DECON", "RT_INV", "RT_SAND", "RT_PYR", "SW_SHF_RESID", "RT",
                 "SW_SHF", "SW_BASE", "VLAM", "LRLC_FLAG", "ELASTIC_FLAG", "WATER_FREE_FLAG"):
        item = log.curve_items[name]
        assert _hex(item.opts["pen"].color()) == theme_colors.get_plot_color(name).lower(), name
        assert item.opts["pen"].style() == styles[name], name      # dotted stays dotted
    for name in ("LRLC_FLAG", "ELASTIC_FLAG", "WATER_FREE_FLAG"):
        fill = log._fills[name][1]
        assert _hex(fill.brush().color()) == theme_colors.get_plot_color(name).lower()
    assert _hex(log._resid_zero.pen.color()) == PLOT_CHROME["dark"]["crosshair"].lower()


def test_zone_shading_follows_a_theme_switch(qtbot, light_after):
    from ui.tabs.log_display_tab import LogDisplayTab

    model = MagicMock()
    frame = _log_frame()
    frame["ZONE"] = np.where(frame["DEPTH"] < 1050, "Upper", "Lower")
    model.results, model.calculated, model.formation_tops = frame, True, None
    tab = LogDisplayTab(model)
    qtbot.addWidget(tab)
    tab.show_zones_check.blockSignals(True)
    tab.show_zones_check.setChecked(True)
    tab._apply_zone_shading()
    count = len(tab._zone_items)
    theme_colors.set_current_theme("dark")
    tab.refresh_theme()
    labels = [i for _p, i in tab._zone_items if hasattr(i, "textItem")]
    assert len(tab._zone_items) == count and len(labels) == 2
    assert _hex(labels[0].textItem.defaultTextColor()) == PLOT_CHROME["dark"]["text"].lower()


# ---- 2.5.2: long wells ------------------------------------------------------------------------
def _shown_log(qtbot, frame):
    from ui.widgets.interactive_log import InteractiveLogPlot

    log = InteractiveLogPlot(n_tracks=8)
    qtbot.addWidget(log)
    log.resize(1400, 700)
    log.show()
    qtbot.waitExposed(log)
    log.plot_curves(frame)
    qtbot.wait(50)
    return log


def test_the_depth_range_is_framed_without_a_curve_in_the_first_track(qtbot):
    frame = _log_frame().drop(columns=["GR", "VSH", "VLAM"])
    log = _shown_log(qtbot, frame)
    log.set_depth_range(1020.0, 1030.0)
    log.reset_view()
    qtbot.wait(50)
    low, high = sorted(log.plot_widgets[0].getViewBox().viewRange()[1])
    assert 990 < low <= 1000 and 1100 <= high < 1110


def test_the_residual_and_the_flags_of_a_long_well_are_thinned(qtbot):
    log = _shown_log(qtbot, _log_frame(100_000))
    for name in ("SW_SHF_RESID", "LRLC_FLAG", "ELASTIC_FLAG", "WATER_FREE_FLAG"):
        assert len(log.curve_items[name].getData()[1]) < 10_000, name
    for name in ("LRLC_FLAG", "ELASTIC_FLAG", "WATER_FREE_FLAG"):
        curve, _fill, base = log._fills[name]
        assert np.array_equal(base.getData()[1], curve.getData()[1])
        assert not np.any(base.getData()[0])
    log.set_depth_range(1050.0, 1050.5)                    # zoomed in: the raw samples
    qtbot.wait(50)
    depth = log.curve_items["LRLC_FLAG"].getData()[1]
    assert np.diff(depth).max() < 0.0011


# ---- 2.5.3: narrow windows --------------------------------------------------------------------
def test_wide_remediation_pages_can_be_scrolled_to(window):
    form = window.lrlc_tab.remediation_form
    for i in range(form.section_stack.count()):
        area = form.section_stack.widget(i)
        assert area.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAsNeeded


def _row_of(layout, widget):
    for i in range(layout.count()):
        item = layout.itemAt(i)
        if item.widget() is widget:
            return layout
        inner = item.layout() or (item.widget().layout() if item.widget() else None)
        found = _row_of(inner, widget) if inner is not None else None
        if found is not None:
            return found
    return None


def test_the_log_controls_are_in_two_rows(qtbot):
    # Widths depend on the fonts (none off screen), so the rows are what is checked here.
    from ui.tabs.log_display_tab import LogDisplayTab

    model = MagicMock()
    model.results, model.calculated, model.formation_tops = None, False, None
    tab = LogDisplayTab(model)
    qtbot.addWidget(tab)
    content = tab.findChild(QScrollArea).widget().layout()
    row = lambda widget: _row_of(content, widget)
    assert row(tab.top_spin) is row(tab.show_zones_check)
    assert row(tab.hcpv_mode_combo) is row(tab.advanced_btn) is not row(tab.top_spin)
    assert row(tab.xplot_top_spin) is row(tab.xplot_bottom_spin)
    assert row(tab.xplot_update_btn) is row(tab.xplot_sync_check) is not row(tab.xplot_top_spin)


# ---- 2.5.5 ------------------------------------------------------------------------------------
def test_reset_ui_stops_the_crossplot_timer_and_forgets_the_zone_items(qtbot):
    from ui.tabs.log_display_tab import LogDisplayTab

    model = MagicMock()
    frame = _log_frame()
    frame["ZONE"] = "Upper"
    model.results, model.calculated, model.formation_tops = frame, True, None
    tab = LogDisplayTab(model)
    qtbot.addWidget(tab)
    tab.show_zones_check.blockSignals(True)
    tab.show_zones_check.setChecked(True)
    tab._apply_zone_shading()
    tab._xplot_timer.start()
    assert tab._zone_items
    model.results, model.calculated = None, False
    tab.reset_ui()
    assert not tab._xplot_timer.isActive() and tab._zone_items == []


def test_changing_apply_to_writes_the_waiting_edit_where_it_was_made(window, qtbot, run_result):
    ds = l2.make_well(window, run_result)
    form = l2.enable(window, qtbot).remediation_form
    form.set_context(window.model, ds, "UPPER", ["UPPER", "LOWER"])
    assert form.scope_combo.currentData() == "zone"
    form.controls["pyr_f"].setValue(0.6)
    assert form._write_timer.isActive()
    stale = []
    form.stale_requested.connect(stale.append)
    form.scope_combo.setCurrentIndex(form.scope_combo.findData("project"))
    assert stale == [["WELL:A"]]                           # written for the zone of this well
    assert form.scope_combo.currentData() == "project"
    assert ds.lrlc["zones"]["UPPER"]["pyr_f"] == 0.6
    assert "pyr_f" not in window.model.project.lrlc["params"]["default"]
    form.flush()
    assert "pyr_f" not in window.model.project.lrlc["params"]["default"]
    form.controls["pyr_f"].setValue(0.7)                   # made under the new choice
    form.flush()
    assert window.model.project.lrlc["params"]["default"]["pyr_f"] == 0.7
