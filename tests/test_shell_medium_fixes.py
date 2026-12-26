"""The workspace, the main window, the note card and the Data Browser: reported defects."""
import json

import pytest
from PyQt6.QtCore import QEvent, QPoint, QRect, Qt
from PyQt6.QtGui import QColor, QIcon
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QFileDialog, QLabel, QMenu, QMessageBox

from tests.test_data_browser_multiwell import _well
from themes.colors import get_color, get_current_theme, set_current_theme
from themes.tokens import METRICS
from ui.main_window import MainWindow
from ui.widgets.notification_banner import NotificationBanner
from ui.workspace import TOOLS, VIEW_TABBED, VIEW_WINDOWS, Workspace

RETRAIN = "Retrain 2 ML models (about 30 s)"


@pytest.fixture(autouse=True)
def no_modal_dialogs(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError(f"unexpected dialog: {args[1:3]}")

    for name in ("warning", "critical", "information", "question"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(refuse))
    for name in ("getOpenFileName", "getOpenFileNames", "getSaveFileName"):
        monkeypatch.setattr(QFileDialog, name, staticmethod(refuse))


class Tool(QLabel):
    def __init__(self):
        super().__init__("tool")
        self.draws = 0
        self.setMinimumSize(900, 900)       # larger than its window: it scrolls

    def update_display(self):
        self.draws += 1


@pytest.fixture()
def ws(qtbot):
    workspace = Workspace()
    qtbot.addWidget(workspace)
    for tool in TOOLS:
        workspace.add_tool(tool.id, Tool())
    start = QLabel("start")
    workspace.set_start_page(start)
    workspace.resize(1400, 900)
    workspace.show()
    qtbot.waitExposed(workspace)
    return workspace


@pytest.fixture()
def window(qtbot):
    w = MainWindow()

    def settle(w):
        w._set_busy(None)
        w.model.mark_clean()

    qtbot.addWidget(w, before_close_func=settle)
    w.resize(1400, 850)
    w.show()
    qtbot.waitExposed(w)
    return w


def add_well(window, name="BKS-01"):
    ds = _well(f"WELL:{name}", name)
    window.model.add_well(ds)
    return ds


def _layout(**extra):
    return {"view": VIEW_WINDOWS, "open": ["qc", "petro"], "current": "qc", **extra}


# ---- 2.1.1 apply_layout ---------------------------------------------------------------------
def test_a_layout_without_geometry_does_not_inherit_the_last_one(ws):
    assert ws.apply_layout(_layout(geometry={"qc": [30, 40, 700, 500]}))
    assert ws.apply_layout(_layout(geometry={}))
    box = ws.layout_state()["geometry"]
    assert box.get("qc") != [30, 40, 700, 500]
    qc, petro = ws._windows["qc"].geometry(), ws._windows["petro"].geometry()
    assert not qc.intersects(petro)                       # tiled


def test_a_layout_applied_behind_the_start_page_stays_behind_it(ws, qtbot):
    ws.show_start_page(True)
    ws.mark_dirty("petro")
    seen = []
    ws.layout_changed.connect(lambda: seen.append(ws.start_page_shown()))
    before = ws.widget("petro").draws
    assert ws.apply_layout(_layout(current="petro", geometry={"petro": [20, 30, 700, 500]}))
    qtbot.wait(20)
    assert ws.start_page_shown() and all(seen) and ws.current() == "petro"
    assert ws.widget("petro").draws == before
    assert ws.layout_state()["geometry"]["petro"] == [20, 30, 700, 500]
    ws.show_start_page(False)
    qtbot.waitUntil(lambda: ws.widget("petro").draws == before + 1)
    assert ws._windows["qc"].pos() != ws._windows["petro"].pos()
    assert ws._windows["petro"].geometry() == QRect(20, 30, 700, 500)


# ---- 2.1.2 minimised windows ----------------------------------------------------------------
def test_closing_a_minimised_window_keeps_its_normal_place(ws, qtbot):
    ws.apply_layout(_layout(geometry={"petro": [20, 30, 700, 500], "qc": [0, 0, 700, 500]}))
    ws._windows["petro"].showMinimized()
    ws.close_tool("petro")
    assert ws.layout_state()["geometry"]["petro"] == [20, 30, 700, 500]


def test_restoring_a_minimised_window_redraws_it(ws, qtbot):
    ws.apply_layout(_layout(open=["qc"], geometry={}))
    window = ws._windows["qc"]
    ws.open("qc")
    qtbot.wait(20)
    assert ws._mdi.activeSubWindow() is window        # so restoring it activates nothing
    window.showMinimized()
    ws.mark_dirty("qc")
    qtbot.wait(20)
    before = ws.widget("qc").draws
    window.showNormal()                      # the title bar button: no activation follows
    qtbot.waitUntil(lambda: ws.widget("qc").draws == before + 1)


# ---- 2.1.3 / 2.1.4 sub-window view ----------------------------------------------------------
def test_tools_opened_in_tabbed_view_are_arranged_as_sub_windows(ws):
    ws.open("qc")
    ws.set_view(VIEW_WINDOWS)
    ws._windows["qc"].setGeometry(0, 0, 600, 400)
    ws.set_view(VIEW_TABBED)
    ws.open("petro")
    ws.open("log")
    ws.set_view(VIEW_WINDOWS)
    boxes = {t: w.geometry() for t, w in ws._windows.items()}
    assert boxes["qc"] == QRect(0, 0, 600, 400)              # where it was left
    corners = [(b.x(), b.y()) for b in boxes.values()]
    assert len(set(corners)) == 3
    assert all(x == y for x, y in corners)                   # cascaded from the top left
    assert max(x for x, _ in corners) < 100                  # not Qt's scattered places
    assert set(ws.layout_state()["geometry"]) == {"qc", "petro", "log"}


def test_opening_a_tool_leaves_the_other_windows_as_they_are(ws, qtbot):
    ws.apply_layout(_layout(geometry={"qc": [0, 0, 600, 400], "petro": [600, 0, 600, 400]}))
    qtbot.wait(20)
    windows, holders = dict(ws._windows), dict(ws._holders)
    bar = holders["qc"].verticalScrollBar()
    bar.setValue(120)
    assert bar.value() == 120
    ws.open("diag")
    ws.open("log")                           # before diag in the registry
    qtbot.wait(20)
    assert all(ws._windows[t] is windows[t] and ws._holders[t] is holders[t] for t in windows)
    assert bar.value() == 120
    assert list(ws._windows) == ws.open_ids()
    assert ws.current() == "log" and ws.widget("log").isVisible()
    ws.close_tool("log")
    ws.open("log")
    assert ws.current() == "log" and bar.value() == 120
    ws.set_view(VIEW_TABBED)                 # the tabs are in registry order again
    from PyQt6.QtWidgets import QTabBar
    tabs = ws._mdi.findChild(QTabBar)
    titles = [tabs.tabText(i) for i in range(tabs.count())]
    assert titles == [t.title for t in TOOLS if ws.is_open(t.id)]


# ---- 2.1.5 / 2.1.6 the start page -----------------------------------------------------------
def test_a_session_without_a_layout_keeps_the_open_tool(window, qtbot, tmp_path, monkeypatch):
    if window.workspace.is_classic():
        pytest.skip("the classic tabs have no open and closed tools")
    path = tmp_path / "w.las"
    path.write_text(
        "~V\nVERS. 2.0:\nWRAP. NO:\n~W\nSTRT.FT 100:\nSTOP.FT 102:\nSTEP.FT 1:\nNULL. -999.25:\n"
        "WELL. W1:\n~C\nDEPT.FT:\nGR.API:\n~A\n100 50\n101 60\n102 70\n", encoding="utf-8")
    window._load_single_las(str(path))
    qtbot.waitUntil(lambda: len(window.model.project) == 1)
    session = tmp_path / "s.json"
    window.workspace.open("petro")
    assert window.session_service.save_session(window.model, str(session))
    data = json.loads(session.read_text(encoding="utf-8"))
    data.pop("workspace_layout", None)                        # as v2.0.0 wrote it
    session.write_text(json.dumps(data), encoding="utf-8")
    window.workspace.close_tool("qc")
    window.model.mark_clean()
    window._load_session_file(str(session))
    qtbot.waitUntil(lambda: window._restore_worker is None, timeout=15000)
    assert len(window.model.project) == 1
    assert window.workspace.current() == "petro" and not window.workspace.is_open("qc")


def test_the_window_menu_lists_no_tools_behind_the_start_page(window):
    assert window.workspace.start_page_shown()
    window._fill_window_list()
    assert window._window_list_actions == []
    add_well(window)
    window._fill_window_list()
    assert window._window_list_actions


# ---- 2.3.4 the active well first ------------------------------------------------------------
@pytest.mark.parametrize("name, what", [("tops", "formation tops"), ("core", "core data"),
                                        ("pc", "Pc data")])
def test_no_file_dialog_without_a_well(window, name, what):
    getattr(window, f"_open_{name}_dialog")()
    assert window.banner.message_label.text() == (
        f"Load a LAS file first. The {what} are attached to the active well.")


# ---- 2.4.1 the wait cursor ------------------------------------------------------------------
def test_an_export_error_is_shown_without_the_wait_cursor(window, monkeypatch, tmp_path):
    cursors = []
    monkeypatch.setattr(QMessageBox, "critical", staticmethod(
        lambda *a: cursors.append(QApplication.overrideCursor())))
    ds = add_well(window)
    monkeypatch.setattr(type(window.model), "calculated", property(lambda self: True))
    monkeypatch.setattr(type(window.model), "results", property(lambda self: ds.las_data))
    window._on_export_csv(str(tmp_path / "no" / "such" / "dir" / "x.csv"))
    assert cursors == [None]
    assert QApplication.overrideCursor() is None


# ---- 2.4.2 the Run button's icon ------------------------------------------------------------
def _icon_color(icon):
    """The colour of the icon's most opaque pixel (its strokes are thin and antialiased)."""
    image = icon.pixmap(18, 18, QIcon.Mode.Normal).toImage()
    pixels = [image.pixelColor(x, y) for x in range(image.width()) for y in range(image.height())]
    return max(pixels, key=lambda c: c.alpha())


def _contrast(one, two):
    def luminance(color):
        parts = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
                 for c in (color.redF(), color.greenF(), color.blueF())]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]

    high, low = sorted((luminance(one), luminance(two)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def _is(color, token):
    want = QColor(get_color(token))
    return max(abs(color.red() - want.red()), abs(color.green() - want.green()),
               abs(color.blue() - want.blue())) <= 3


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_run_button_icon_has_the_button_text_colour(window, theme):
    before = get_current_theme()
    try:
        set_current_theme(theme)
        window._handle_theme_change(theme)
        add_well(window)                                      # enables Run
        QApplication.processEvents()
        assert window.run_button.isEnabled()
        action = window.actions_["run_analysis"]
        shown = _icon_color(window.run_button.icon())
        assert _is(shown, "text_on_accent")
        assert _contrast(shown, QColor(get_color("accent"))) >= 3.0      # WCAG, graphics
        assert _is(_icon_color(action.icon()), "text_secondary")          # the menu entry
        action.setEnabled(False)                              # a change of the action
        action.setEnabled(True)
        assert _is(_icon_color(window.run_button.icon()), "text_on_accent")
    finally:
        set_current_theme(before)


# ---- 2.4.3 the card's buttons ---------------------------------------------------------------
@pytest.mark.parametrize("panel", ["panel_min_width", "panel_default_width"])
def test_long_card_buttons_are_not_cut(window, panel):
    width = METRICS[panel] - 16
    banner = window.banner
    window.show_banner("warning", "First")
    window.show_banner("warning", "Second", RETRAIN, lambda: None)
    banner.fit_width(width)
    QApplication.processEvents()
    assert banner.width() == width
    for button in (banner.history_btn, banner.action_btn):
        right = button.mapTo(banner, QPoint(button.width(), 0)).x()
        bottom = button.mapTo(banner, QPoint(0, button.height())).y()
        assert right <= width and bottom <= banner.height()
        whole = button.width() >= button.sizeHint().width()
        assert whole or (button is banner.action_btn and button.toolTip() == RETRAIN)
    assert banner.action_btn.text() == RETRAIN


def test_short_card_buttons_stay_on_one_row(qtbot):
    banner = NotificationBanner(card=True)
    qtbot.addWidget(banner)
    banner.show_message("warning", "First")
    banner.show_message("warning", "Second", "Fix", lambda: None)
    banner.fit_width(460)
    banner.show()
    QApplication.processEvents()
    # side by side (their heights can differ by the style in use)
    assert banner.history_btn.geometry().right() < banner.action_btn.geometry().left()
    assert banner.history_btn.geometry().top() < banner.action_btn.geometry().bottom()
    assert banner.action_btn.text() == "Fix" and not banner.action_btn.toolTip()


# ---- 2.4.4 the history ----------------------------------------------------------------------
def test_reading_an_earlier_message_does_not_add_it_again(qtbot):
    banner = NotificationBanner(card=True)
    qtbot.addWidget(banner)
    banner.show_message("warning", "one")
    banner.show_message("warning", "two")
    menu = banner._history_menu()
    menu.actions()[0].trigger()
    assert banner.message_label.text() == "one"
    assert [m for _t, _k, m in banner.history()] == ["one", "two"]
    assert banner.history_btn.text() == "Earlier (1)"
    menu = banner._history_menu()                            # the newer one can be read again
    assert [a.toolTip() for a in menu.actions()] == ["two"]


def test_the_card_does_not_leave_while_the_earlier_menu_is_open(qtbot, monkeypatch):
    banner = NotificationBanner(card=True)
    qtbot.addWidget(banner)
    banner.show_message("warning", "one")
    banner.show_message("success", "two")
    active = []

    def fake_exec(menu, *args):
        QApplication.sendEvent(banner, QEvent(QEvent.Type.Leave))
        active.append(banner._leave_timer.isActive())

    monkeypatch.setattr(QMenu, "exec", fake_exec)
    banner._show_history()
    assert active == [False]
    assert banner._leave_timer.isActive()                    # it leaves later, as before


def test_new_project_forgets_the_notes(window, monkeypatch):
    window.show_banner("warning", "a note of the old project")
    window.show_banner("warning", "another")
    window.params_window.show_note("warning", "old")
    add_well(window)
    window.model.mark_clean()
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    window._on_new_project()
    assert window.banner.history() == [] and window.banner.isHidden()
    assert window.params_window.banner.history() == []


# ---- 2.4.5 the Parameters window's note -----------------------------------------------------
def test_the_parameters_note_follows_the_theme(window, monkeypatch):
    called = []
    monkeypatch.setattr(window.params_window.banner, "refresh_theme", lambda: called.append(1))
    window.params_window.refresh_theme()
    assert called == [1]
    window._handle_theme_change(get_current_theme())     # View > Theme reaches the note
    assert called == [1, 1]


# ---- 2.5.1 the Data Browser -----------------------------------------------------------------
def _child(browser, key, kind):
    root = browser._root_item(key)
    return browser._find_group(root, kind)


def _two_wells(window):
    a = add_well(window, "A-1")
    b = add_well(window, "B-2")
    window.model.set_active_well(a.key)
    return a, b


def test_a_right_click_on_a_child_acts_on_its_well(window, qtbot, monkeypatch):
    a, b = _two_wells(window)
    browser = window.data_browser
    shown = []
    monkeypatch.setattr(QMenu, "exec",
                        lambda menu, *args: shown.append(window.model.project.active_key))
    browser.tree.setExpanded(browser._root_item(b.key).index(), True)
    index = _child(browser, b.key, "tops").index()
    browser._show_context_menu(browser.tree.visualRect(index).center())
    assert shown == [b.key]


def test_a_right_click_on_a_well_row_does_not_switch(window, monkeypatch):
    a, b = _two_wells(window)
    browser = window.data_browser
    monkeypatch.setattr(QMenu, "exec", lambda menu, *args: None)
    index = browser._root_item(b.key).index()
    browser._show_context_menu(browser.tree.visualRect(index).center())
    assert window.model.project.active_key == a.key


def _double_click(browser, index):
    viewport = browser.tree.viewport()
    point = browser.tree.visualRect(index).center()
    QTest.mouseClick(viewport, Qt.MouseButton.LeftButton, pos=point)
    QTest.mouseDClick(viewport, Qt.MouseButton.LeftButton, pos=point)
    QApplication.processEvents()


def test_a_double_click_on_another_wells_node_works(window, monkeypatch):
    a, b = _two_wells(window)
    browser = window.data_browser
    asked = []
    browser.action_requested.disconnect()
    browser.action_requested.connect(
        lambda key: asked.append((key, window.model.project.active_key)))
    browser.tree.setExpanded(browser._root_item(b.key).index(), True)
    QApplication.processEvents()
    _double_click(browser, _child(browser, b.key, "tops").index())
    assert asked == [("open_tops", b.key)]


def test_a_double_click_on_another_well_leaves_it_open(window):
    a, b = _two_wells(window)
    browser = window.data_browser
    index = browser._root_item(b.key).index()
    browser.tree.setExpanded(index, False)
    QApplication.processEvents()
    _double_click(browser, browser._root_item(b.key).index())
    assert window.model.project.active_key == b.key
    assert browser.tree.isExpanded(browser._root_item(b.key).index())


# ---- View > Rendering while PETROPHYTER_RENDERING fixes the choice ------------------------------
def test_a_fixed_rendering_keeps_its_tick_and_says_why(window, monkeypatch):
    from ui import rendering as rendering_module
    monkeypatch.setenv(rendering_module.ENV, "software")
    window.actions_["render_gpu"].trigger()
    assert window.actions_["render_software"].isChecked()
    assert not window.actions_["render_gpu"].isChecked()
    assert "PETROPHYTER_RENDERING=software" in window.statusBar.currentMessage()
    monkeypatch.delenv(rendering_module.ENV)
    window.actions_["render_software"].trigger()
    assert window.statusBar.currentMessage().startswith("Rendering: ")
