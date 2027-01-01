"""Fixes before v2.4: the log stays where it is, the docked Parameters window, All wells
exports, the steps of the tools and the tools that follow every well."""
import types

import pytest
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtWidgets import QToolButton

from modules.formation_tops import FormationTops
from tests.test_dense_forms import real_fonts  # noqa: F401 (a fixture)
from tests.test_layouts_and_steps import _window
from tests.test_multiwell_outputs import export_tab, model  # noqa: F401 (fixtures)
from tests.test_track_headers_core import _depths, _settle, tab  # noqa: F401 (a fixture)
from tests.test_well_import_apply import (  # noqa: F401 (fixtures)
    dialogs, three_wells, tops_file, well, window,
)
from themes.renderer import render_qss
from themes.tokens import METRICS
from ui.tabs.export_tab import ZONE_ONE_WELL
from ui.widgets.eliding import ElidingLabel
from ui.workspace import VIEW_TABBED, VIEW_WINDOWS

LONG_NAME = "NORTH_FIELD_15_9-F-11A_ST1"


def _tops(*rows):
    tops = FormationTops()
    tops.formations = [types.SimpleNamespace(name=n, top_depth=t, bottom_depth=b)
                       for n, t, b in rows]
    return tops


def _span(tab):
    """The depths on the screen of either engine."""
    if tab.is_interactive_mode():
        return tuple(_depths(tab.interactive_log))
    return tuple(sorted(tab.classic_log.figure.axes[0].get_ylim()))


def _ends(tab):
    depth = tab.model.results["DEPTH"]
    return float(depth.min()), float(depth.max())


def _middle(tab):
    low, high = _ends(tab)
    return round(low + 0.3 * (high - low), 1), round(low + 0.6 * (high - low), 1)


# ---- the interval of the crossplots on the depth track -----------------------------------
def test_the_interval_on_the_depth_track_is_that_of_the_crossplots(tab, qtbot):
    log = tab.interactive_log
    assert log.get_region() == pytest.approx(_ends(tab), abs=0.06)       # not 0 to 1
    top, base = _middle(tab)
    tab.top_spin.setValue(top)
    tab.bottom_spin.setValue(base)
    _settle(qtbot, 150)
    assert log.get_region() == pytest.approx((top, base), abs=0.06)
    log.reset_view()
    _settle(qtbot, 200)
    assert log.get_region() == pytest.approx(_ends(tab), abs=0.06)
    log.clear()
    assert not log.depth_region.isVisible()
    tab.update_display()
    assert log.depth_region.isVisible()
    assert log.get_region() == pytest.approx(_ends(tab), abs=0.06)


def test_dragging_an_edge_leaves_the_log_and_its_lists_alone(tab, qtbot):
    log = tab.interactive_log
    top, base = _middle(tab)
    log.depth_region.lines[0].setValue(top)
    assert tab.xplot_top_spin.value() == pytest.approx(top, abs=0.06)
    assert (tab.top_spin.value(), tab.bottom_spin.value()) == pytest.approx(_ends(tab), abs=0.06)
    assert tab.zone_combo.currentIndex() == 0 and tab.scale_combo.currentIndex() == 0
    assert not tab.xplot_sync_check.isChecked()
    log.set_depth_range(top + 1, base)                       # the log moves, the interval stays
    _settle(qtbot, 150)
    assert tab.xplot_top_spin.value() == pytest.approx(top, abs=0.06)
    assert log.get_region()[0] == pytest.approx(top, abs=0.06)
    tab.xplot_sync_check.setChecked(True)                    # follows the log again
    _settle(qtbot, 150)
    assert log.get_region() == pytest.approx((top + 1, base), abs=0.06)


def test_a_typed_crossplot_interval_is_kept_while_the_log_moves(tab):
    top, base = _middle(tab)
    tab.xplot_top_spin.setValue(top)
    assert not tab.xplot_sync_check.isChecked()
    tab.interactive_log.set_depth_range(top + 2, base)
    assert tab.xplot_top_spin.value() == top
    assert tab.interactive_log.get_region()[0] == pytest.approx(top, abs=0.06)


# ---- the depths on the screen stay --------------------------------------------------------
@pytest.mark.parametrize("engine", [0, 1])
def test_other_curves_or_bands_keep_the_depths(tab, qtbot, engine):
    tab.engine_combo.setCurrentIndex(engine)
    top, base = _middle(tab)
    tab.top_spin.setValue(top)
    tab.bottom_spin.setValue(base)
    _settle(qtbot)
    before = _span(tab)
    for act in (lambda: tab.show_zones_check.setChecked(True),
                lambda: tab.show_hcpv_check.setChecked(False),
                lambda: tab.show_hcpv_check.setChecked(True),
                lambda: tab.hcpv_mode_combo.setCurrentText("Gross"),
                lambda: tab.show_tops_check.setChecked(False)):
        act()
        _settle(qtbot, 10)
        assert _span(tab) == pytest.approx(before, abs=0.05)
        assert (tab.top_spin.value(), tab.bottom_spin.value()) == (top, base)


def test_zone_shading_does_not_draw_the_interactive_log_again(tab, monkeypatch):
    monkeypatch.setattr(tab.interactive_log, "plot_curves",
                        lambda *a, **k: pytest.fail("the log was drawn again"))
    tab.show_zones_check.setChecked(True)
    tab.show_zones_check.setChecked(False)


def test_the_other_engine_opens_at_the_same_depths(tab, qtbot):
    top, base = _middle(tab)
    tab.top_spin.setValue(top)
    tab.bottom_spin.setValue(base)
    for engine in (1, 0):
        tab.engine_combo.setCurrentIndex(engine)
        _settle(qtbot)
        low, high = _span(tab)
        room = 0.1 * (base - top)
        assert top - room < low <= top and base <= high < base + room
        assert (tab.top_spin.value(), tab.bottom_spin.value()) == pytest.approx((top, base), abs=0.06)


def test_a_chosen_scale_survives_the_change_of_engine(tab, qtbot):
    index = tab.scale_combo.findData(200)
    tab.scale_combo.setCurrentIndex(index)
    tab._on_scale_chosen(index)
    for engine in (1, 0):
        tab.engine_combo.setCurrentIndex(engine)
        _settle(qtbot, 200)
        low, high = _span(tab)
        assert tab.scale_combo.currentData() == 200
        assert high - low == pytest.approx(tab._track_height_inches() * 200 / 12, rel=0.01)


def test_the_whole_log_stays_whole(tab, qtbot):
    tab.show_hcpv_check.setChecked(False)
    _settle(qtbot)
    low, high = _span(tab)
    top, base = _ends(tab)
    assert low <= top and high >= base and tab.zone_combo.currentIndex() == 0


# ---- zone shading and tops ------------------------------------------------------------------
def test_zone_shading_uses_the_tops_the_well_has_now(tab):
    top, base = _ends(tab)
    half = (top + base) / 2
    tab.model.results["ZONE"] = "OLD"
    tab.model.formation_tops = _tops(("NEW A", top + 2, half), ("NEW B", half, base + 1))
    names = [span[0] for span in tab._zone_spans()]
    assert names == ["NEW A", "NEW B"]                       # no old zone, no unzoned samples


def test_classic_draws_only_the_tops_of_the_depths_it_shows(tab):
    top, base = _ends(tab)
    low, high = _middle(tab)
    tab.model.formation_tops = _tops(("ABOVE", top - 500, low - 1), ("IN", low + 1, high),
                                     ("BELOW", base + 500, base + 900))
    tab.engine_combo.setCurrentIndex(1)
    tab.top_spin.setValue(low)
    tab.bottom_spin.setValue(high)
    axes = tab.classic_log.figure.axes
    assert [t.get_text() for t in axes[0].texts] == ["IN"]
    bottom, upper = axes[0].get_ylim()
    assert bottom > upper                                    # depth grows downward
    assert (upper, bottom) == pytest.approx((low, high), abs=0.05 * (high - low))


# ---- the docked Parameters window -------------------------------------------------------------
def test_a_long_well_name_fits_in_the_docked_window(qtbot):
    w = _window(qtbot, METRICS["window_min_width"])
    w.model.project.active.display_name = LONG_NAME
    w.model.project.wells_changed.emit()
    w.actions_["params_window"].trigger()
    qtbot.wait(100)
    pw, bar = w.params_window, w.params_window.scope_bar
    assert pw.is_compact()
    assert bar.minimumSizeHint().width() <= METRICS["params_dock_min_width"]
    assert bar.zone_combo.mapTo(bar, QPoint()).y() > bar.well_btn.geometry().bottom()
    for widget in (bar.project_btn, bar.well_btn, bar.zone_combo):
        assert widget.geometry().right() < bar.width()
    assert LONG_NAME in bar.well_btn.text() and bar.well_btn.toolTip() == LONG_NAME
    w.actions_["params_docked"].trigger()                    # floating: one row again
    qtbot.wait(100)
    assert not pw.is_compact()
    assert bar.zone_combo.geometry().top() <= bar.well_btn.geometry().bottom()


def test_zone_names_stay_while_the_values_scroll(qtbot):
    w = _window(qtbot)
    w.model.formation_tops = _tops(("UPPER", 1000.0, 1040.0), ("LOWER", 1040.0, 1100.0))
    grid = w.params_window.zone_grid
    grid.refresh()
    names = [grid.table.verticalHeaderItem(r).text() for r in range(grid.table.rowCount())]
    assert names == ["UPPER", "LOWER"] and names[0] == grid.table.item(0, 0).text()
    assert grid.table.isColumnHidden(0) and not grid.table.verticalHeader().isHidden()


def test_every_field_of_an_uncertain_parameter_names_it(qtbot):
    page = _window(qtbot, well=False).params_window.uncertainty_page
    for row in page._rows.values():
        for field in (row.kind, row.mode, *row.spins.values()):
            assert field.toolTip() and field.accessibleName() == field.toolTip()


# ---- the toolbar -------------------------------------------------------------------------------
def test_a_long_reason_leaves_the_view_buttons_on_the_toolbar(
        real_fonts, three_wells, qtbot):                     # noqa: F811
    w = three_wells
    w.setStyleSheet(render_qss("light", ""))
    w.model.project.active.display_name = LONG_NAME
    w.model.project.wells_changed.emit()
    w.resize(METRICS["window_min_width"], 740)
    w.show()
    text = "Run All Wells is available when the running analysis has finished"
    w._show_run_reason(text)
    qtbot.wait(100)
    for button in (*w.view_buttons, w.layouts_button, w.run_reason, w.well_selector):
        assert button.isVisible()
    assert w.run_reason.text() == w.run_reason.toolTip() == text
    assert w.stop_button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly
    w.resize(1500, 740)
    qtbot.wait(50)
    assert w.stop_button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextBesideIcon
    assert isinstance(w.main_toolbar.widgetForAction(w.actions_["save_session"]), QToolButton)


def test_an_eliding_label_paints_within_its_room(qtbot):
    label = ElidingLabel("A reason that is longer than the room it gets here")
    qtbot.addWidget(label)
    assert label.minimumSizeHint().width() == 80 < label.sizeHint().width()
    label.resize(90, 20)
    assert not label.grab().isNull()
    label.setText("No")
    assert label.minimumSizeHint().width() < 80 and label.toolTip() == "No"


# ---- export --------------------------------------------------------------------------------------
def _choose_zone(tab, index):
    tab.zone_combo.setCurrentIndex(index)
    tab.zone_combo.activated.emit(index)


def test_a_zone_is_exported_for_one_well_only(export_tab):
    _choose_zone(export_tab, 1)
    assert export_tab.depth_range() is not None and export_tab.zone_combo.currentIndex() == 1
    export_tab.scope_combo.setCurrentIndex(1)                # All wells
    assert export_tab.depth_range() is None
    assert not export_tab.zone_combo.isEnabled()
    assert export_tab.zone_combo.toolTip() == ZONE_ONE_WELL
    export_tab.update_display()                              # a run does not open it again
    assert not export_tab.zone_combo.isEnabled()
    export_tab.interval_combo.setCurrentIndex(1)             # an interval of depths still can be
    assert export_tab.depth_range() is not None
    export_tab.scope_combo.setCurrentIndex(0)
    assert export_tab.zone_combo.isEnabled()


def test_the_zone_list_says_what_is_exported(export_tab):
    _choose_zone(export_tab, 1)
    export_tab.interval_combo.setCurrentIndex(0)
    assert export_tab.zone_combo.currentText() == "All depths"
    export_tab.interval_combo.setCurrentIndex(1)
    assert export_tab.zone_combo.currentIndex() == 1


# ---- steps of the tools ---------------------------------------------------------------------------
def test_ml_use_is_done_only_after_a_run_with_the_model(qtbot, monkeypatch):
    w = _window(qtbot)
    tab, ds = w.ml_tab, w.model.active_well
    spec = types.SimpleNamespace(apply={"wells": ["x"]}, display_only=False)
    monkeypatch.setattr(tab, "_registered", lambda: [("m", spec)])
    monkeypatch.setattr(tab, "_needs_retraining", lambda: [])
    monkeypatch.setattr(tab, "_used_in_analysis", lambda: True)
    ds.calculated, ds.stale, ds.summary = False, False, {}
    assert tab.step_states()[3] == "todo"
    assert "run the analysis" in tab.next_step()[1]
    ds.calculated = True
    assert tab.step_states()[3] == "attention"               # the run had no output of a model
    assert tab.next_step()[0] == 2
    ds.summary = {"ml": {"perm": {"model_id": "m", "available": True}}}
    assert tab.step_states()[3] == "done" and tab.next_step()[0] is None
    ds.stale = True
    assert tab.step_states()[3] == "attention"


def test_a_new_project_opens_the_tools_on_their_next_step_again(qtbot):
    w = _window(qtbot)
    for name in ("rock", "shf", "ml"):
        tab = getattr(w, f"{name}_tab")
        w.workspace.open(name)
        qtbot.waitUntil(lambda: tab._opened and not tab._open_pending, timeout=3000)
        tab.go_to_step(2)
    w.workspace.open("qc")
    w._reset_ui()
    for name in ("rock", "shf", "ml"):
        tab = getattr(w, f"{name}_tab")
        assert tab._opened is False
        tab.go_to_step(2)
        w.workspace.open(name)
        qtbot.waitUntil(lambda: tab._opened and not tab._open_pending, timeout=3000)
        assert tab.current_step() == tab.next_step()[0]


# ---- tools that follow every well -------------------------------------------------------------------
def test_core_for_other_wells_reaches_the_tools_that_pool_it(three_wells, tmp_path, dialogs):
    w = three_wells
    path = tmp_path / "core.csv"
    path.write_text("Well,Depth (ft),Porosity (v/v),Permeability (mD)\n"
                    "BKS-01,1005,0.2,50\nBKS-01,1010,0.18,30\nBKS-02,1012,0.15,10\n")
    w.workspace.clear_dirty()
    w._import_multi_well("core", str(path))
    assert well(w, "BKS-01").core_data is not None and w.model.core_data is None
    assert w.workspace.is_dirty("rock") and w.workspace.is_dirty("ml")


def test_new_tops_reach_the_contacts_of_saturation_height(three_wells, tmp_path, dialogs):
    w = three_wells
    w.workspace.clear_dirty()
    w._import_multi_well("tops", tops_file(tmp_path))
    assert w.workspace.is_dirty("shf")
    w.workspace.clear_dirty()
    w.model.formation_tops_loaded.emit()
    assert w.workspace.is_dirty("shf")


def test_the_data_browser_shows_the_pc_data_of_a_well(three_wells):
    w, browser = three_wells, three_wells.data_browser
    ds = well(w, "BKS-02")

    def rows():
        root = next(browser.tree_model.item(r) for r in range(browser.tree_model.rowCount())
                    if browser.tree_model.item(r).text() == "BKS-02")
        return {root.child(r).text(): root.child(r, 1).text() for r in range(root.rowCount())}, root

    assert "Pc data" not in rows()[0]
    ds.pc_data = types.SimpleNamespace(curves=lambda: {"a": 1, "b": 2}, n_points=lambda: 31)
    w._emit_pc_changed([ds.key])
    found, root = rows()
    assert found["Pc data"] == "2 curves · 31 points"
    asked = []
    browser.action_requested.connect(asked.append)
    row = next(r for r in range(root.rowCount()) if root.child(r).text() == "Pc data")
    browser._on_double_clicked(root.child(row).index())
    assert asked == ["shf_data"] and w.workspace.current() == "shf"
    texts = [a.text() for a in browser._build_menu(root.child(row).index()).actions()]
    assert "Open Pc Data…" in texts


# ---- nothing open -----------------------------------------------------------------------------------
@pytest.mark.parametrize("view", [VIEW_TABBED, VIEW_WINDOWS])
def test_with_every_tool_closed_the_area_offers_the_tools(qtbot, view):
    w = _window(qtbot)
    ws = w.workspace
    ws.set_view(view)
    assert not ws._nothing_open.isVisible()
    for tool_id in list(ws.open_ids()):
        ws.close_tool(tool_id)
    qtbot.wait(50)
    assert ws.open_ids() == [] and ws.open_any_button.isVisible()
    menu = ws.open_any_button.menu()
    menu.aboutToShow.emit()
    next(a for a in menu.actions() if a.text() == "Log Display").trigger()
    assert ws.is_open("log") and not ws._nothing_open.isVisible()


def test_a_loaded_session_opens_the_tools_on_their_next_step(window, tmp_path, qtbot):  # noqa: F811
    from tests.test_multiwell_loading import _write

    w = window
    w._load_single_las(_write(tmp_path, "a.las", well="A-1"))
    path = tmp_path / "project.json"
    assert w.session_service.save_session(w.model, str(path))
    w.model.mark_clean()
    w.show()
    w.workspace.open("shf")                                  # in view while the session loads
    for tab in (w.rock_tab, w.shf_tab):
        tab._opened = True
        tab.go_to_step(2)
    w._load_session_file(str(path))
    qtbot.waitUntil(lambda: w._restore_worker is None, timeout=20000)
    qtbot.waitUntil(lambda: w.shf_tab.current_step() == w.shf_tab.next_step()[0], timeout=3000)
    assert w.rock_tab._opened is False                       # opens there when it is shown


# ---- a well without results, a new project ---------------------------------------------------------
@pytest.mark.parametrize("synced", [True, False])
@pytest.mark.parametrize("engine", [0, 1])
def test_a_reset_keeps_the_sync_as_the_user_left_it(tab, qtbot, monkeypatch, engine, synced):
    tab.engine_combo.setCurrentIndex(engine)
    index = tab.scale_combo.findData(200)
    tab.scale_combo.setCurrentIndex(index)
    tab._on_scale_chosen(index)
    tab.top_spin.setValue(_middle(tab)[0])                   # zoomed in, timers waiting
    tab.xplot_sync_check.setChecked(synced)
    moved, drawn = [], []
    tab.depth_selection_changed.connect(lambda *span: moved.append(span))
    monkeypatch.setattr(tab, "_update_classic_log", lambda: drawn.append(1))
    tab.reset_ui()
    monkeypatch.undo()
    assert tab.xplot_sync_check.isChecked() is synced
    assert moved == [] and drawn == []                       # the old well is not drawn again
    for spin in (tab.top_spin, tab.bottom_spin, tab.xplot_top_spin, tab.xplot_bottom_spin):
        assert (spin.value(), spin.minimum(), spin.maximum()) == (0, 0, 100000)
    assert not tab._interval_timer.isActive() and not tab._xplot_timer.isActive()
    assert tab._scale_span is None
    assert not tab._updating_depth and not tab._updating_xplot


def test_after_a_well_without_results_the_crossplots_still_follow_the_log(tab, qtbot):
    ds = tab.model.active_well
    ds.calculated = False
    tab.update_display()                                     # a well that was not run
    ds.calculated = True
    tab.update_display()
    assert tab.xplot_sync_check.isChecked()
    top, base = _middle(tab)
    tab.interactive_log.set_depth_range(top, base)
    _settle(qtbot, 150)
    assert (tab.xplot_top_spin.value(), tab.xplot_bottom_spin.value()) == pytest.approx(
        (top, base), abs=0.06)
    assert tab.interactive_log.get_region() == pytest.approx((top, base), abs=0.06)
