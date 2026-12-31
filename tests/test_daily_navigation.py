"""v2.3.1: shorter ways through the daily work. The order of the parameter pages, Run in their
window, the status bar, the Data Browser, zones and scales of the log, and opening files."""
import numpy as np
import pytest
from PyQt6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PyQt6.QtGui import QDropEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QFileDialog, QPushButton, QTabBar, QToolButton

from tests.test_dense_forms import real_fonts  # noqa: F401
from tests.test_multiwell_loading import _write
from tests.test_remediation_log_fold_fixes import _log_data
from tests.test_well_import_apply import dialogs, three_wells, tops_file, well, window  # noqa: F401
from ui.widgets.zone_combo import ZoneCombo

TOPS = "Formation\tTop (ft)\tBottom (ft)\n"


# ---- the Parameters window ------------------------------------------------------------------
def test_pages_follow_the_calculation(window):                                       # noqa: F811
    assert window.params_window.page_keys() == (
        "scope", "curves", "vshale", "rock", "porosity", "sat", "perm", "core", "cutoffs",
        "uncertainty", "zones")
    texts = [a.text() for a in window._menus["parameters"].actions() if a.text()]
    assert texts[1:] == ["Analysis Scope…", "Curve Mapping…", "VShale…", "Rock Properties…",
                         "Porosity Method…", "Saturation Models…", "Permeability…",
                         "Core Matching…", "Cutoffs…", "Uncertainty…"]


def test_run_in_the_parameters_window_is_the_run_command(window, tmp_path, monkeypatch):   # noqa: F811
    button = window.params_window.run_btn
    assert not button.isEnabled() and button.toolTip() == "Open a LAS file to run the analysis"
    window._load_single_las(_write(tmp_path, "a.las", well="A-1"))
    assert button.isEnabled() and "F5" in button.toolTip()
    runs = []
    monkeypatch.setattr(window, "_start_runs", lambda keys, force: runs.append((keys, force)))
    button.click()
    assert runs == [([window.model.project.active_key], True)]
    window._set_busy("load")
    assert not button.isEnabled() and button.toolTip() == "Unavailable while files are loading"
    window._run_from_shortcut()
    assert len(runs) == 1
    window._set_busy(None)
    assert button.isEnabled()


def test_the_run_button_is_no_accent_and_enter_does_not_press_it(window):               # noqa: F811
    pw = window.params_window
    assert not pw.run_btn.autoDefault() and not pw.run_btn.isDefault()
    assert all(b.property("variant") != "primary" for b in (pw.run_btn, pw.revert_btn))


def test_the_footer_fits_the_smallest_window(real_fonts, window):                       # noqa: F811
    pw = window.params_window
    pw.changes_label.setText("12 changes since the last run: vsh_cutoff: 0.4 to 0.3, …")
    for item in (pw.changes_label, pw.revert_btn):
        item.setVisible(True)
    pw.resize(pw.minimumSize())
    pw.show()
    right = max(b.mapTo(pw, QPoint(b.width(), 0)).x() for b in pw.findChildren(QPushButton)
                if b.isVisible() and b.parent().objectName() == "ParamsFooter")
    assert right <= pw.width()


# ---- status bar and the note after a run ----------------------------------------------------
def _click(widget):
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton)


def test_the_status_bar_opens_what_it_names(window, tmp_path, monkeypatch):             # noqa: F811
    window._load_single_las(_write(tmp_path, "a.las", well="A-1"))
    window.workspace.open("log")
    window.update_qc_chip(80)
    _click(window.qc_chip)
    assert window.workspace.current() == "qc"

    ds = window.model.active_well
    assert window.issues_chip.isHidden()
    ds.summary = {"issues": [{"severity": "warning", "text": "one"},
                             {"severity": "warning", "text": "two"},
                             {"severity": "info", "text": "not counted"}]}
    window._sync_stale_label()
    assert window.issues_chip.text() == "2 warnings" and not window.issues_chip.isHidden()
    _click(window.issues_chip)
    assert window.workspace.current() == "diag" and window.diag_tab.current_page() == "issues"

    runs = []
    monkeypatch.setattr(window, "_start_runs", lambda keys, force: runs.append(keys))
    ds.calculated, ds.stale = True, True
    window._sync_stale_label()
    assert "Click to run the analysis" in window.stale_label.toolTip()
    _click(window.stale_label)
    assert runs == [[ds.key]]
    window._set_busy("load")
    _click(window.stale_label)
    assert len(runs) == 1


def test_the_warnings_go_with_the_well(window, tmp_path):                               # noqa: F811
    window._load_single_las(_write(tmp_path, "a.las", well="A-1"))
    first = window.model.active_well
    first.summary = {"issues": [{"severity": "warning", "text": "one"}]}
    window._sync_stale_label()
    assert window.issues_chip.text() == "1 warning"
    window._load_single_las(_write(tmp_path, "b.las", well="B-1"))
    assert window.issues_chip.isHidden()
    window.model.set_active_well(first.key)
    assert not window.issues_chip.isHidden()
    window._reset_ui()
    assert window.issues_chip.isHidden()


@pytest.mark.parametrize("severities, text, status", [
    (["error"], "1 error", "error"),
    (["error", "warning", "warning"], "1 error, 2 warnings", "error"),
    (["warning"], "1 warning", "warning"),
])
def test_an_error_is_not_called_a_warning(window, tmp_path, severities, text, status):   # noqa: F811
    window._load_single_las(_write(tmp_path, "a.las", well="A-1"))
    window.model.active_well.summary = {
        "issues": [{"severity": s, "text": f"text {i}"} for i, s in enumerate(severities)]}
    window._sync_stale_label()
    assert window.issues_chip.text() == text
    assert window.issues_chip.property("status") == status


@pytest.mark.parametrize("tool, offered", [("qc", True), ("summary", False)])
def test_a_good_run_offers_the_log_on_data_qc_only(window, tmp_path, tool, offered):    # noqa: F811
    window._load_single_las(_write(tmp_path, "a.las", well="A-1"))
    window.workspace.open(tool)
    window.show()
    window._on_batch_finished({"ok": [window.model.project.active_key]})
    banner = window.banner
    assert banner.property("kind") == "success"
    assert banner.action_btn.isHidden() is not offered
    assert window.workspace.current() == tool                    # the user is not moved
    assert banner._leave_timer.isActive()                        # with the shortcut too
    if offered:
        assert banner.action_btn.text() == "Open Log Display"
        banner.action_btn.click()
        assert window.workspace.current() == "log"


def test_a_success_that_asks_something_still_waits(window):                             # noqa: F811
    window.show()
    window.show_banner("success", "Saved", "Open folder", lambda: None)
    assert not window.banner._leave_timer.isActive()
    window.show_banner("warning", "Careful", "Review", lambda: None, leaves=True)
    assert not window.banner._leave_timer.isActive()


# ---- the Data Browser -----------------------------------------------------------------------
def _node(browser, *path):
    index = browser.tree_model.index(0, 0)
    for text in path:
        rows = range(browser.tree_model.rowCount(index))
        index = next(browser.tree_model.index(r, 0, index) for r in rows
                     if browser.tree_model.index(r, 0, index).data() == text)
    return index


@pytest.fixture
def analysed(window, tmp_path):                                                       # noqa: F811
    """One well with tops, core left out, and results from 1000 to 1100 ft."""
    window._load_single_las(_write(tmp_path, "a.las", well="A-1"))
    path = tmp_path / "tops.txt"
    path.write_text(TOPS + "Upper\t1000\t1040\nLower\t1040\t1100\n")
    window._on_tops_file_selected(str(path))
    results = _log_data()
    results["DEPTH"] = np.linspace(1000.0, 1100.0, len(results))
    window.model.set_analysis_results(results, {"net_pay": 1.0})
    window.data_browser.rebuild()
    window.resize(1100, 700)
    window.show()
    return window


def test_a_double_click_opens_what_the_row_is_about(analysed, qtbot):
    w, browser = analysed, analysed.data_browser
    asked = []
    browser.action_requested.connect(asked.append)
    results = _node(browser, "Results")
    browser.tree.setExpanded(results, True)
    browser._on_double_clicked(results)
    browser.tree.setExpanded(results, False)                    # what Qt does after the signal
    qtbot.waitUntil(lambda: browser.tree.isExpanded(_node(browser, "Results")))
    assert asked == ["tool_log"] and w.workspace.current() == "log"
    browser._on_double_clicked(_node(browser, "Formation tops", "Lower"))
    assert asked[-1] == "show_zone:LOWER"
    assert (w.log_tab.top_spin.value(), w.log_tab.bottom_spin.value()) == (1040.0, 1100.0)
    assert w.log_tab.zone_combo.currentText() == "LOWER"


def test_loaded_core_opens_its_diagnostics_page(window):                                # noqa: F811
    window._on_browser_action("diag_core")
    assert window.workspace.current() == "diag" and window.diag_tab.current_page() == "core"


def test_typing_finds_a_row_of_the_tree(analysed):
    tree = analysed.data_browser.tree
    tree.setCurrentIndex(analysed.data_browser.tree_model.index(0, 0))
    tree.keyboardSearch("Form")
    assert tree.currentIndex().data() == "Formation tops"


def test_opening_tops_from_another_well_attaches_them_to_that_well(
        three_wells, tmp_path, monkeypatch):                                          # noqa: F811
    path = tmp_path / "plain.txt"
    path.write_text(TOPS + "A\t1000\t1050\n")
    monkeypatch.setattr(QFileDialog, "getOpenFileName",
                        staticmethod(lambda *a, **k: (str(path), "")))
    browser = three_wells.data_browser
    menu = browser._build_menu(browser.tree_model.index(0, 0))        # BKS-01; BKS-03 is active
    next(a for a in menu.actions() if a.text() == "Open Formation Tops…").trigger()
    assert well(three_wells, "BKS-01").formation_tops is not None
    assert well(three_wells, "BKS-03").formation_tops is None


# ---- zone and vertical scale ----------------------------------------------------------------
def test_zone_list(qapp):
    combo = ZoneCombo()
    assert combo.currentText() == "All depths" and not combo.isEnabled()
    combo.set_spans([("(unzoned)", 990, 1200), ("Upper", 1000, 1040), ("Lower", 1040, 1100),
                     ("Deep", 5000, 5100)], 990, 1200)
    assert [combo.itemText(i) for i in range(combo.count())] == ["All depths", "Upper", "Lower"]
    chosen = []
    combo.zone_chosen.connect(lambda t, b: chosen.append((t, b)))
    combo.setCurrentIndex(1)
    assert chosen == []                                      # only a user choice counts
    combo.activated.emit(1)
    assert chosen == [(1000, 1040)]
    combo.follow(1001, 1030)
    assert combo.currentIndex() == -1 and combo.placeholderText() == "Custom"
    combo.follow(990, 1200)
    assert combo.currentText() == "All depths"
    assert combo.span_of("LOWER") == (2, 1040, 1100) and combo.span_of("none") is None


def test_the_log_goes_to_a_zone_and_back(analysed):
    log = analysed.log_tab
    analysed.workspace.open("log")
    analysed.workspace.refresh_visible()
    log.xplot_sync_check.setChecked(True)
    log.zone_combo.setCurrentIndex(1)
    log.zone_combo.activated.emit(1)
    # the last sample of the zone: the one at 1040 belongs to the next zone, as in a run
    assert (log.top_spin.value(), log.bottom_spin.value()) == (1000.0, 1039.0)
    assert (log.xplot_top_spin.value(), log.xplot_bottom_spin.value()) == (1000.0, 1039.0)
    assert log.scale_combo.currentIndex() == -1
    log.bottom_spin.setValue(1030.0)
    assert log.zone_combo.currentIndex() == -1
    log.scale_combo.setCurrentIndex(0)
    log.scale_combo.activated.emit(0)
    assert (log.top_spin.value(), log.bottom_spin.value()) == (1000.0, 1100.0)
    assert log.zone_combo.currentText() == "All depths"


@pytest.mark.parametrize("engine", [0, 1])
def test_a_vertical_scale_is_that_scale(analysed, engine):
    log = analysed.log_tab
    analysed.workspace.open("log")
    analysed.workspace.refresh_visible()
    log.engine_combo.setCurrentIndex(engine)
    log.top_spin.setValue(1090.0)
    log.scale_combo.setCurrentIndex(1)
    log.scale_combo.activated.emit(1)
    span = log._track_height_inches() * 200 / 12
    if engine == 0:
        low, high = log.interactive_log.plot_widgets[0].getViewBox().viewRange()[1]
    else:
        low, high = sorted(log.classic_log.figure.axes[0].get_ylim())
    assert high - low == pytest.approx(span, rel=0.01)
    assert low >= 1000.0 - 1e-6                              # moved up, not past the top
    assert log.scale_combo.currentText() == "1:200"


def _entries(combo):
    return [combo.itemText(i).upper() for i in range(combo.count())]


def test_a_new_project_leaves_no_zone_or_scale_behind(analysed):
    log = analysed.log_tab
    analysed.workspace.open("log")
    analysed.workspace.refresh_visible()
    log.scale_combo.setCurrentIndex(1)
    log.scale_combo.activated.emit(1)
    assert log.zone_combo.isEnabled() and log.scale_combo.isEnabled()
    analysed._reset_ui()
    assert _entries(log.zone_combo) == ["ALL DEPTHS"] and not log.zone_combo.isEnabled()
    assert log.zone_combo.currentIndex() == 0 and log.scale_combo.currentIndex() == 0


@pytest.mark.parametrize("zone_of_the_run", [None, "(unzoned)", "OLD ZONE"])
def test_tops_loaded_after_the_run_are_in_every_zone_list(
        window, tmp_path, qtbot, zone_of_the_run):                                    # noqa: F811
    window._load_single_las(_write(tmp_path, "a.las", well="A-1"))
    results = _log_data()
    results["DEPTH"] = np.linspace(1000.0, 1100.0, len(results))
    if zone_of_the_run:
        results["ZONE"] = zone_of_the_run
    window.model.set_analysis_results(results, {"net_pay": 1.0})
    window.resize(1100, 700)
    window.show()
    tabs = {"log": window.log_tab, "petro": window.petro_tab, "export": window.export_tab}
    for tool in tabs:
        window.workspace.open(tool)
        tabs[tool].update_display()
        assert "LOWER" not in _entries(tabs[tool].zone_combo)
    path = tmp_path / "tops.txt"
    path.write_text(TOPS + "Upper\t1000\t1040\nLower\t1040\t1100\n")
    window._on_tops_file_selected(str(path))
    window._on_browser_action("show_zone:LOWER")
    log = window.log_tab
    assert log.top_spin.value() == pytest.approx(1040, abs=1)
    assert log.bottom_spin.value() == pytest.approx(1100, abs=1)
    assert log.show_tops_check.isEnabled()
    for tool, tab in tabs.items():
        window.workspace.open(tool)
        qtbot.waitUntil(lambda: not window.workspace.is_dirty(tool))
        assert _entries(tab.zone_combo) == ["ALL DEPTHS", "UPPER", "LOWER"]


def test_zone_filters_of_petrophysics_and_export(analysed):
    for tool in ("petro", "export"):
        analysed.workspace.open(tool)
    for tab in (analysed.petro_tab, analysed.export_tab):
        tab.update_display()
        assert tab.zone_combo.currentText() == "All depths"
        tab.zone_combo.setCurrentIndex(2)
        tab.zone_combo.activated.emit(2)
        assert (tab.top_md_spin.value(), tab.bottom_md_spin.value()) == (1040.0, 1100.0)
        assert tab.zone_combo.currentText() == "LOWER"
    export = analysed.export_tab
    assert export.depth_range() == (1040.0, 1100.0)          # the files hold the zone as well
    export.zone_combo.setCurrentIndex(0)
    export.zone_combo.activated.emit(0)
    assert export.depth_range() is None


# ---- opening files and tools ----------------------------------------------------------------
def test_the_open_button_lists_every_kind_of_file(window):                              # noqa: F811
    button = window.open_button
    assert button.popupMode() == QToolButton.ToolButtonPopupMode.MenuButtonPopup
    assert button.defaultAction() is window.actions_["open_las"]
    assert button.menu().actions() == [window.actions_[k] for k in (
        "open_las", "open_tops", "open_core", "open_pc", "open_survey")]


def _drop(window, *paths):                                                            # noqa: F811
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
    event = QDropEvent(QPointF(50, 50), Qt.DropAction.CopyAction, mime,
                       Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    window.dropEvent(event)
    return event.isAccepted()


def test_a_dropped_session_is_loaded_as_the_menu_does(window, tmp_path, qtbot, monkeypatch):   # noqa: F811
    loaded = []
    monkeypatch.setattr(window, "_load_session_file", loaded.append)
    assert _drop(window, tmp_path / "a.json")
    assert loaded == []                                      # not inside the drag
    qtbot.waitUntil(lambda: len(loaded) == 1)
    assert loaded[0].endswith("a.json")


def test_a_dropped_table_asks_for_its_kind(three_wells, tmp_path, qtbot, dialogs):       # noqa: F811
    path = tops_file(tmp_path)
    assert _drop(three_wells, path)
    qtbot.waitUntil(lambda: getattr(three_wells, "_drop_menu", None) is not None)
    menu = three_wells._drop_menu
    entries = [a for a in menu.actions() if a.text() and a.isEnabled()]
    assert [a.text() for a in entries] == [
        "Formation Tops", "Core Data", "Pc Data", "Deviation Survey"]
    assert not dialogs.seen                                  # nothing is opened by itself
    entries[0].trigger()
    menu.close()
    assert len(dialogs.seen) == 1 and dialogs.seen[0].kind == "tops"


def test_a_table_needs_a_well(window, tmp_path):                                        # noqa: F811
    window._open_table(lambda path: pytest.fail("opened"), str(tmp_path / "a.csv"))
    assert "Load a LAS file first" in window.banner.message_label.text()


@pytest.fixture
def workspace(window):                                                                # noqa: F811
    if window.workspace.is_classic():
        pytest.skip("the classic fallback has no such button")
    window.workspace.show_start_page(False)
    window.resize(1100, 700)
    window.show()
    return window.workspace


def test_the_tab_bar_button_opens_a_tool(workspace):
    workspace._fill_open_menu()
    entries = [a for a in workspace._open_menu.actions() if a.text()]
    assert {a.text() for a in entries} == set(workspace.titles())
    assert [a.text() for a in entries if a.isChecked()] == ["Data QC"]
    next(a for a in entries if a.text() == "Summary").trigger()
    assert workspace.current() == "summary"


def test_the_tab_bar_leaves_the_button_its_room(workspace, qtbot):
    for tool in workspace.tool_ids():
        workspace.open(tool)
    button = workspace.open_button
    for width in (1100, 1300):
        workspace.window().resize(width, 700)
        qtbot.wait(50)
        bar = workspace._mdi.findChild(
            QTabBar, options=Qt.FindChildOption.FindDirectChildrenOnly)
        assert button.isVisible() and button.geometry().right() < workspace._mdi.width()
        assert bar.geometry().right() < button.geometry().left()
        assert button.height() == bar.height()


def test_the_button_is_there_when_every_tool_is_closed_and_not_in_sub_window_view(workspace):
    workspace.close_all()
    assert workspace.open_button.isVisible()
    workspace.open("qc")
    workspace.set_view("windows")
    assert workspace.open_button.isHidden()
    workspace.set_view("tabbed")
    assert workspace.open_button.isVisible()
