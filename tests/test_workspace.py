"""The workspace: tool registry, opening a tool, and the lazy redraw."""
import pytest
from PyQt6.QtWidgets import QApplication, QWidget

from ui.workspace import TOOL_BY_ID, TOOLS, VIEW_TABBED, VIEW_WINDOWS, Workspace


def _open_every_tool(workspace):
    """A new workspace opens Data QC only; most tests here want every tool open."""
    for tool in TOOLS:
        workspace.open(tool.id)
    workspace.open("qc")
    for widget in (workspace.widget(t.id) for t in TOOLS):
        widget.draws = 0
    workspace.clear_dirty()


class _Tool(QWidget):
    def __init__(self):
        super().__init__()
        self.draws = 0

    def update_display(self):
        self.draws += 1


@pytest.fixture(params=["windows", "tabs"])
def ws(qtbot, request):
    workspace = Workspace(classic=request.param == "tabs")
    qtbot.addWidget(workspace)
    for tool in TOOLS:
        workspace.add_tool(tool.id, _Tool())
    _open_every_tool(workspace)
    return workspace


def test_registry_lists_the_tools_in_order(ws):
    assert ws.tool_ids() == [t.id for t in TOOLS]
    assert ws.titles()[:3] == ["Data QC", "Conditioning", "Petrophysics"]
    assert len(TOOL_BY_ID) == len(TOOLS) == 12
    assert ws.is_lazy("log") and not ws.is_lazy("summary")
    assert ws.id_of(ws.widget("ml")) == "ml" and ws.id_of(QWidget()) is None


def test_tools_are_added_in_registry_order(qtbot):
    workspace = Workspace()
    qtbot.addWidget(workspace)
    with pytest.raises(ValueError):
        workspace.add_tool("petro", _Tool())


def test_open_shows_a_tool_and_reports_visibility(ws):
    events = []
    ws.visibility_changed.connect(lambda tool_id, on: events.append((tool_id, on)))
    assert ws.current() == "qc" and ws.is_visible("qc")
    assert ws.open("ml") is ws.widget("ml")
    assert ws.current() == "ml" and ws.current_widget() is ws.widget("ml")
    assert not ws.is_visible("qc")
    assert events == [("qc", False), ("ml", True)]
    ws.open("ml")                                   # already open: no event
    assert len(events) == 2


def test_a_dirty_tool_is_redrawn_once_when_it_becomes_visible(ws):
    ws.mark_dirty("log")
    ws.refresh_visible()                            # qc is visible and clean
    assert ws.widget("log").draws == 0 and ws.is_dirty("log")
    ws.open("log")
    assert ws.widget("log").draws == 1 and not ws.is_dirty("log")
    ws.open("qc")
    ws.open("log")
    assert ws.widget("log").draws == 1


def test_a_burst_of_marks_on_the_visible_tool_makes_one_redraw(ws, qtbot):
    for _ in range(5):
        ws.mark_dirty("qc")
    assert ws.widget("qc").draws == 0
    qtbot.waitUntil(lambda: ws.widget("qc").draws == 1, timeout=2000)
    qtbot.wait(20)
    assert ws.widget("qc").draws == 1


def test_mark_lazy_dirty_leaves_the_cheap_tools_and_the_skipped_ones(ws):
    ws.mark_lazy_dirty(skip=("rock",))
    assert ws.is_dirty("diag") and not ws.is_dirty("rock") and not ws.is_dirty("export")
    ws.clear_dirty()
    assert not ws.is_dirty("diag")


def test_switching_the_presentation_keeps_the_tools_and_the_open_one(ws):
    start = ws.is_classic()
    tools = [ws.widget(t) for t in ws.tool_ids()]
    ws.open("diag")
    ws.mark_dirty("log")
    events = []
    ws.visibility_changed.connect(lambda tool_id, on: events.append((tool_id, on)))
    for classic in (not start, start):
        ws.set_classic(classic)
        assert ws.is_classic() is classic
        assert ws.current() == "diag" and ws.is_visible("diag") and not ws.is_visible("log")
        assert [ws.widget(t) for t in ws.tool_ids()] == tools
        assert ws.titles()[0] == "Data QC" and ws.is_dirty("log")
    assert events == []                              # the open tool did not change
    ws.open("log")
    assert ws.widget("log").draws == 1


def test_the_tools_are_frameless_sub_windows_in_tabbed_view(qtbot):
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QMdiArea, QTabBar

    workspace = Workspace()
    qtbot.addWidget(workspace)
    for tool in TOOLS:
        workspace.add_tool(tool.id, _Tool())
    _open_every_tool(workspace)
    area = workspace.findChild(QMdiArea)
    assert area.viewMode() == QMdiArea.ViewMode.TabbedView
    windows = area.subWindowList()
    assert [w.windowTitle() for w in windows] == workspace.titles()
    assert all(w.windowFlags() & Qt.WindowType.FramelessWindowHint for w in windows)
    bar = area.findChild(QTabBar)
    assert bar.count() == 12 and not bar.expanding() and bar.tabsClosable()
    workspace.show()
    qtbot.waitExposed(workspace)
    assert workspace.current() == "qc" and bar.currentIndex() == 0     # showing keeps the open tool
    bar.setCurrentIndex(4)                                              # a click on a tab
    assert workspace.current() == "diag"
    # only the open tool's widget is shown: the covered ones must not repaint
    assert [t for t in workspace.tool_ids() if workspace.widget(t).isVisible()] == ["diag"]
    workspace.set_classic(True)
    workspace.set_classic(False)
    assert [t for t in workspace.tool_ids() if not workspace.widget(t).isHidden()] == ["diag"]
    windows = area.subWindowList()


def test_registry_gives_every_tool_an_icon_a_shortcut_and_a_group():
    from ui.workspace import TOOL_GROUPS

    assert all(t.icon and t.shortcut and t.group in TOOL_GROUPS + ("file",) for t in TOOLS)
    assert [t.id for t in TOOLS if t.group == "file"] == ["export"]
    assert len({t.shortcut for t in TOOLS}) == len(TOOLS)


def test_interpretation_menu_lists_the_tools_by_group_and_file_holds_export(qtbot):
    from ui.main_window import MainWindow
    from ui.workspace import TOOL_GROUPS

    window = MainWindow()
    qtbot.addWidget(window)
    entries, groups = [], [[]]
    for action in window._menus["interpretation"].actions():
        if action.isSeparator():
            groups.append([])
        elif action.menu() is None:                   # the LRLC Panels submenu is not a tool
            groups[-1].append(action.text())
            entries.append(action)
    assert groups == [[t.title for t in TOOLS if t.group == g] for g in TOOL_GROUPS]
    file_keys = window._menus["file"].actions()
    assert window.actions_["tool_export"] in file_keys
    for key in ("save_session", "save_session_as", "load_session"):     # Session is part of File
        assert window.actions_[key] in file_keys
    params = window._menus["parameters"].actions()
    assert params[0] is window.actions_["params_window"]
    assert all(window.actions_[k] in params for k in window.actions_ if k.startswith("page_"))
    for tool in TOOLS:
        action = window.actions_[f"tool_{tool.id}"]
        assert action in entries + window._menus["file"].actions()
        assert action.shortcut().toString() == tool.shortcut
        assert not action.icon().isNull()
        window.workspace.open("qc" if tool.id != "qc" else "export")
        action.trigger()
        assert window.workspace.current() == tool.id


def test_classic_tabs_have_no_menu_entry_and_come_from_the_environment_only(qtbot, monkeypatch):
    from PyQt6.QtCore import QSettings
    from ui.main_window import MainWindow, classic_tabs_setting

    monkeypatch.delenv("PETROPHYTER_WORKSPACE", raising=False)
    QSettings(QSettings.defaultFormat(), QSettings.Scope.UserScope, "Petrophyter Team",
              "Petrophyter").setValue("ui/classicTabs", True)      # left by an earlier build
    assert classic_tabs_setting() is False
    window = MainWindow()
    qtbot.addWidget(window)
    assert "classic_tabs" not in window.actions_ and not window.workspace.is_classic()
    assert [x.text() for x in window._menus["view"].actions() if x.text()] == [
        "Data Browser", "Dock Parameters Window", "Rendering", "Theme"]
    monkeypatch.setenv("PETROPHYTER_WORKSPACE", "tabs")
    assert classic_tabs_setting() is True


def test_the_main_window_keeps_no_tab_widget(qtbot):
    from ui.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)
    assert not hasattr(window, "tab_widget") and not hasattr(window, "_dirty_tabs")
    assert [window.workspace.widget(t.id) for t in TOOLS] == [
        getattr(window, f"{t.id}_tab") for t in TOOLS]
    assert window.workspace.current() == "qc"


def test_every_tab_carries_the_icon_of_its_tool_and_follows_the_theme(ws):
    from PyQt6.QtWidgets import QTabBar
    from themes.colors import get_current_theme, set_current_theme
    from themes.icon_loader import get_icon

    def pixels(icon):
        image = icon.pixmap(16, 16).toImage()
        return bytes(image.constBits().asarray(image.sizeInBytes()))

    bar = [b for b in ws.findChildren(QTabBar) if b.count() == len(TOOLS)][0]
    start = get_current_theme()
    try:
        for theme in ("light", "dark"):
            set_current_theme(theme)
            ws.refresh_theme()
            shown = [pixels(bar.tabIcon(i)) for i in range(bar.count())]
            assert shown == [pixels(get_icon(t.icon)) for t in TOOLS]
            assert len(set(shown)) == len(TOOLS)            # no two tabs share an icon
    finally:
        set_current_theme(start)
        ws.refresh_theme()


# ---- closing, reopening and the sub-window view (W3) ---------------------------------------
@pytest.fixture
def mdi(qtbot):
    workspace = Workspace()
    qtbot.addWidget(workspace)
    for tool in TOOLS:
        workspace.add_tool(tool.id, _Tool())
    _open_every_tool(workspace)
    workspace.resize(1300, 800)
    workspace.show()
    qtbot.waitExposed(workspace)
    return workspace


def test_a_new_workspace_opens_data_qc_only_and_other_tools_on_request(qtbot):
    workspace = Workspace()
    qtbot.addWidget(workspace)
    for tool in TOOLS:
        workspace.add_tool(tool.id, _Tool())
    assert workspace.open_ids() == ["qc"] and workspace.current() == "qc"
    workspace.open("shf")
    assert workspace.open_ids() == ["qc", "shf"] and workspace.current() == "shf"
    workspace.set_view(VIEW_WINDOWS)
    assert sorted(workspace._windows) == ["qc", "shf"]      # nothing waits below the fold
    workspace.close_tool("qc")
    workspace.close_tool("shf")
    workspace.set_view(VIEW_TABBED)
    assert workspace.open_ids() == [] and not workspace._windows


def test_the_tool_that_takes_over_a_closed_tab_fills_the_workspace(mdi):
    """Closing the open tab left the next tool at its 640 x 480 window size inside the tabbed view."""
    mdi.resize(1200, 760)
    mdi.show()
    for tool_id in ("petro", "log", "diag"):
        mdi.open(tool_id)
    assert mdi.current() == "diag" and mdi._windows["diag"].isMaximized()
    assert mdi.close_tool("diag")
    follower = mdi._windows[mdi.current()]
    assert follower.isMaximized()
    assert follower.width() >= mdi._mdi.viewport().width() - 2
    assert mdi.close_tool(mdi.current())                 # and again, for the next one
    assert mdi._windows[mdi.current()].isMaximized()
    mdi.open("summary")                                  # a tool opened later fills it too
    assert mdi._windows["summary"].isMaximized()


def test_closing_one_tool_leaves_the_other_windows_alone(mdi):
    mdi.set_view(VIEW_WINDOWS)
    kept = {t: mdi._windows[t] for t in ("qc", "log", "ml")}
    assert mdi.close_tool("petro")
    assert "petro" not in mdi._windows and not mdi.widget("petro").isVisible()
    assert all(mdi._windows[t] is w for t, w in kept.items())    # not built again


def test_a_tab_has_a_close_button(mdi):
    from PyQt6.QtWidgets import QTabBar

    bar = mdi._mdi.findChild(QTabBar)
    assert bar.tabsClosable() and bar.count() == len(TOOLS)
    bar.tabCloseRequested.emit(2)                   # the x of the Petrophysics tab
    QApplication.processEvents()
    QApplication.processEvents()
    assert "petro" not in mdi.open_ids() and bar.count() == len(TOOLS) - 1


def _tab_titles(workspace):
    from PyQt6.QtWidgets import QMdiArea, QTabBar

    bar = workspace.findChild(QMdiArea).findChild(QTabBar)
    return [bar.tabText(i) for i in range(bar.count())]


def test_a_closed_tool_loses_its_tab_and_comes_back_in_place_with_its_state(mdi):
    tool = mdi.widget("petro")
    tool.note = "kept"
    mdi.open("petro")
    events = []
    mdi.visibility_changed.connect(lambda tool_id, on: events.append((tool_id, on)))
    assert mdi.close_tool("petro") is True
    assert not mdi.is_open("petro") and not mdi.is_visible("petro")
    assert "Petrophysics" not in _tab_titles(mdi) and len(_tab_titles(mdi)) == 11
    assert mdi.current() == "log"                       # the next tool takes over
    assert events == [("petro", False), ("log", True)]
    assert mdi.close_tool("petro") is False             # already closed
    mdi.mark_dirty("petro")
    assert mdi.open("petro") is tool and tool.note == "kept"
    assert _tab_titles(mdi)[:4] == ["Data QC", "Conditioning", "Petrophysics", "Log Display"]
    assert mdi.current() == "petro" and tool.draws == 1     # caught up when it came back


def test_the_close_button_of_a_window_closes_the_tool_not_the_widget(mdi, qtbot):
    mdi.set_view(VIEW_WINDOWS)
    mdi._windows["diag"].close()
    qtbot.waitUntil(lambda: not mdi.is_open("diag"), timeout=2000)
    assert mdi.widget("diag") is not None and not mdi.widget("diag").isVisible()
    mdi.open("diag")
    assert mdi.is_visible("diag")


def test_close_all_empties_the_workspace_and_a_jump_reopens(mdi):
    assert mdi.close_all() == 12
    assert mdi.open_ids() == [] and mdi.current() is None and _tab_titles(mdi) == []
    assert mdi.close_all() == 0
    mdi.open("summary")
    assert mdi.open_ids() == ["summary"] and mdi.current() == "summary"


def test_classic_tabs_show_every_tool_and_cannot_close(mdi):
    mdi.close_tool("qc")
    mdi.set_classic(True)
    assert not mdi.can_close() and mdi.is_open("qc") and mdi.close_tool("log") is False
    assert mdi.close_all() == 0
    mdi.set_classic(False)
    assert not mdi.is_open("qc") and len(mdi.open_ids()) == 11     # closed again on return


def test_sub_window_view_shows_framed_windows_no_smaller_than_their_minimum(mdi):
    from PyQt6.QtCore import Qt

    mdi.open("log")
    mdi.set_view(VIEW_WINDOWS)
    assert mdi.view() == VIEW_WINDOWS and mdi.can_arrange() and mdi.current() == "log"
    assert all(mdi.is_visible(t) for t in mdi.tool_ids())
    assert all(mdi.widget(t).isVisible() for t in mdi.tool_ids())
    for tool in TOOLS:
        window = mdi._windows[tool.id]
        assert not window.windowFlags() & Qt.WindowType.FramelessWindowHint
        assert (window.minimumWidth(), window.minimumHeight()) == tool.min_size
        window.resize(50, 50)
        assert window.width() >= tool.min_size[0] and window.height() >= tool.min_size[1]
    mdi._windows["shf"].showMinimized()
    assert not mdi.is_visible("shf")
    mdi.open("log")
    mdi.set_view(VIEW_TABBED)                            # and back to tabs
    assert not mdi.can_arrange() and mdi.current() == "log"
    assert [t for t in mdi.tool_ids() if mdi.widget(t).isVisible()] == ["log"]
    assert all(mdi._windows[t].windowFlags() & Qt.WindowType.FramelessWindowHint
               for t in mdi.tool_ids())


def test_tile_fills_the_workspace_without_overlap_or_undersized_windows(mdi):
    mdi.set_view(VIEW_WINDOWS)
    for count in (11, 4, 2, 1):
        for tool_id in mdi.open_ids()[count:]:
            mdi.close_tool(tool_id)
        mdi.tile()
        rects = [w.geometry() for w in mdi._windows.values()]
        assert len(rects) == count
        for tool_id, window in mdi._windows.items():
            width, height = TOOL_BY_ID[tool_id].min_size
            assert window.width() >= width and window.height() >= height
        assert not any(a.intersects(b) for i, a in enumerate(rects) for b in rects[i + 1:])
        area = mdi._mdi.viewport().width()
        assert max(r.right() for r in rects) <= area + 1        # no sideways scrolling
    assert rects[0].width() >= area - 2 and rects[0].height() >= mdi._mdi.viewport().height() - 2
    mdi.cascade()                                        # runs; Qt places the windows


def test_a_tool_that_needs_more_room_than_its_window_scrolls(mdi):
    from PyQt6.QtWidgets import QScrollArea

    mdi.widget("lrlc").setMinimumSize(1200, 900)         # as the Pickett panel does
    mdi.set_view(VIEW_WINDOWS)
    window = mdi._windows["lrlc"]
    window.resize(*TOOL_BY_ID["lrlc"].min_size)
    holder = window.widget()
    assert isinstance(holder, QScrollArea) and holder.widget() is mdi.widget("lrlc")
    assert window.width() == 760 and mdi.widget("lrlc").width() >= 1200     # scrolls, not clipped


def test_visible_tools_are_redrawn_one_per_turn_the_open_one_first(mdi, qtbot):
    mdi.open("diag")
    mdi.set_view(VIEW_WINDOWS)
    qtbot.wait(20)
    for tool_id in mdi.tool_ids():
        mdi.widget(tool_id).draws = 0
    mdi.clear_dirty()
    mdi._dirty.update(("qc", "log", "diag"))
    mdi.refresh_visible()
    assert [mdi.widget(t).draws for t in ("qc", "log", "diag")] == [0, 0, 1]
    qtbot.waitUntil(lambda: not mdi.is_dirty("qc") and not mdi.is_dirty("log"), timeout=2000)
    assert [mdi.widget(t).draws for t in ("qc", "log", "diag")] == [1, 1, 1]


def test_window_menu_follows_the_workspace(qtbot, monkeypatch):
    from ui.main_window import MainWindow

    monkeypatch.setenv("PETROPHYTER_WORKSPACE", "windows")
    window = MainWindow()
    qtbot.addWidget(window)
    a, ws = window.actions_, window.workspace
    titles = [m.text().replace("&", "") for m in window.menuBar().actions()]
    assert titles[-3:] == ["View", "Window", "Help"]
    assert ws.start_page_shown() and not a["window_close"].isEnabled()    # nothing to arrange yet
    assert not a["window_subwindows"].isEnabled()
    ws.open("petro")
    ws.open("qc")
    keys = ["window_tabbed", "window_subwindows", None, "layouts_menu", "window_tile",
            "window_cascade", None,
            "window_close", "window_close_all"]
    acts = window._menus["window"].actions()
    for action, key in zip(acts, keys):
        assert action.isSeparator() if key is None else action is a[key]
    assert a["window_tabbed"].isChecked() and not a["window_tile"].isEnabled()
    assert a["window_close"].shortcut().toString() == "Ctrl+W"

    window._menus["window"].aboutToShow.emit()
    listed = window._window_list_actions
    assert [x.text() for x in listed] == ["Data QC", "Petrophysics"]     # the open tools only
    assert [x.text() for x in listed if x.isChecked()] == ["Data QC"]
    assert all(not x.icon().isNull() for x in listed)

    a["window_close"].trigger()                           # closes the open tool
    assert not ws.is_open("qc") and ws.current() == "petro"
    window._menus["window"].aboutToShow.emit()
    assert "Data QC" not in [x.text() for x in window._window_list_actions]
    ws.open("export")
    ws.open("petro")
    window._menus["window"].aboutToShow.emit()
    window._window_list_actions[-1].trigger()             # the list opens a tool
    assert ws.current() == "export"

    a["window_subwindows"].trigger()
    assert ws.view() == VIEW_WINDOWS and a["window_tile"].isEnabled() and a["window_cascade"].isEnabled()
    a["window_tile"].trigger()
    a["window_close_all"].trigger()
    assert ws.open_ids() == [] and not a["window_close"].isEnabled()
    assert not a["window_close_all"].isEnabled() and not a["window_tile"].isEnabled()
    a["tool_log"].trigger()
    assert ws.open_ids() == ["log"] and a["window_close"].isEnabled()

    ws.set_classic(True)                                  # the support fallback
    for key in ("window_tabbed", "window_subwindows", "window_tile", "window_cascade",
                "window_close", "window_close_all"):
        assert not a[key].isEnabled(), key
    ws.set_classic(False)
    assert a["window_subwindows"].isChecked() and a["window_tile"].isEnabled()


def test_tool_windows_have_a_flat_title_bar_in_the_theme_colours(mdi):
    from PyQt6.QtGui import QColor
    from PyQt6.QtWidgets import QStyle
    from themes.colors import get_color

    mdi.close_all()
    mdi.open("petro")
    mdi.set_view(VIEW_WINDOWS)
    window = mdi._windows["petro"]
    # With an application stylesheet Qt wraps the style, so the look is judged by the pixels.
    assert window.style().pixelMetric(QStyle.PixelMetric.PM_TitleBarHeight, None, window) == 28
    image = window.grab().toImage()
    row = [image.pixelColor(x, 14) for x in range(60, image.width() - 120)]
    surface = QColor(get_color("bg_sunken"))
    # one colour across the title bar (the title text aside): no gradient
    assert sum(c == surface for c in row) > 0.8 * len(row)
    frame = QColor(get_color("border_strong"))
    assert image.pixelColor(0, image.height() // 2) == frame          # a 1 px flat frame
    assert image.pixelColor(image.width() // 2, 0) == frame           # the outline runs over the title
    assert image.pixelColor(0, 14) == frame and image.pixelColor(image.width() - 1, 14) == frame
    # square corners: the outline is not cut by a rounded window mask
    last_x, last_y = image.width() - 1, image.height() - 1
    for corner in ((0, 0), (last_x, 0), (0, last_y), (last_x, last_y)):
        assert image.pixelColor(*corner) == frame, corner
    assert window.mask().isEmpty() or window.mask().contains(window.rect().topLeft())


# ---- saved layout and the start page (W4) --------------------------------------------------
def test_layout_state_round_trips_view_open_tools_current_and_geometry(mdi, qtbot):
    from PyQt6.QtCore import QRect

    for tool_id in ("cond", "rock", "shf", "lrlc", "ml", "uncertainty"):
        mdi.close_tool(tool_id)
    mdi.set_view(VIEW_WINDOWS)
    mdi._windows["log"].setGeometry(QRect(40, 60, 800, 500))
    mdi._windows["petro"].setGeometry(QRect(300, 20, 600, 450))
    mdi.open("log")
    state = mdi.layout_state()
    import json
    state = json.loads(json.dumps(state))                 # it is plain data
    assert state["view"] == VIEW_WINDOWS and state["current"] == "log"
    assert state["open"] == ["qc", "petro", "log", "diag", "summary", "export"]
    assert state["geometry"]["log"] == [40, 60, 800, 500]

    other = Workspace()
    qtbot.addWidget(other)
    for tool in TOOLS:
        other.add_tool(tool.id, _Tool())
    other.resize(1300, 800)
    other.show()
    assert other.apply_layout(state) is True
    assert other.view() == VIEW_WINDOWS and other.open_ids() == state["open"]
    assert other.current() == "log"
    assert other._windows["log"].geometry() == QRect(40, 60, 800, 500)
    assert other._windows["petro"].geometry() == QRect(300, 20, 600, 450)
    assert other.layout_state() == state


def test_windows_keep_their_place_when_a_tool_is_closed_or_the_view_changes(mdi):
    from PyQt6.QtCore import QRect

    mdi.set_view(VIEW_WINDOWS)
    mdi._windows["diag"].setGeometry(QRect(10, 20, 700, 500))
    mdi.close_tool("qc")                                  # the windows are built again
    assert mdi._windows["diag"].geometry() == QRect(10, 20, 700, 500)
    mdi.set_view(VIEW_TABBED)
    mdi.set_view(VIEW_WINDOWS)                            # back: not tiled again
    assert mdi._windows["diag"].geometry() == QRect(10, 20, 700, 500)
    mdi.close_tool("diag")
    mdi.open("diag")                                      # a reopened tool returns to its place
    assert mdi._windows["diag"].geometry() == QRect(10, 20, 700, 500)


@pytest.mark.parametrize("bad", [None, "x", 3, [], {}, {"view": "floating"},
                                 {"view": "windows", "open": "all", "geometry": [1, 2]}])
def test_a_damaged_layout_is_refused_or_read_as_far_as_it_makes_sense(mdi, bad):
    before = mdi.open_ids()
    applied = mdi.apply_layout(bad)
    assert applied is (isinstance(bad, dict) and bad.get("view") == "windows")
    assert mdi.open_ids() == before and mdi.current() == "qc"


def test_layout_ignores_unknown_tools_and_bad_geometry(mdi):
    from PyQt6.QtCore import QRect

    assert mdi.apply_layout({
        "view": "windows", "open": ["petro", "nope", "log"], "current": "gone",
        "maximized": "nope",
        "geometry": {"petro": [5, 5, 10, 10], "log": [1, 2, "wide", 4], "nope": [0, 0, 900, 900],
                     "diag": [-5, 0, 800, 600], "qc": [0, 0, 99999, 500]}})
    assert mdi.open_ids() == ["petro", "log"] and mdi.current() == "petro"
    assert mdi._windows["petro"].geometry() == QRect(5, 5, *TOOL_BY_ID["petro"].min_size)
    assert "log" not in mdi._geometry
    assert "nope" not in mdi.layout_state()["geometry"] and "diag" not in mdi._geometry
    assert "qc" not in mdi._geometry


def test_start_page_covers_the_tools_until_one_is_opened(mdi, qtbot):
    from PyQt6.QtWidgets import QLabel

    page = QLabel("start")
    mdi.set_start_page(page)
    changes = []
    mdi.layout_changed.connect(lambda: changes.append(1))
    mdi.show_start_page(True)
    assert mdi.start_page_shown() and page.isVisible() and changes
    assert not mdi.is_visible("qc") and not mdi.can_close() and not mdi.can_arrange()
    mdi.widget("qc").draws = 0
    mdi.mark_dirty("qc")
    qtbot.wait(20)
    assert mdi.widget("qc").draws == 0                    # nothing is drawn under the page
    mdi.open("qc")
    assert not mdi.start_page_shown() and mdi.is_visible("qc") and mdi.widget("qc").draws == 1


def _window(qtbot, monkeypatch):
    from ui.main_window import MainWindow

    monkeypatch.setenv("PETROPHYTER_WORKSPACE", "windows")
    monkeypatch.setattr(MainWindow, "_confirm_discard", lambda self, action: True)
    window = MainWindow()
    qtbot.addWidget(window)
    return window


def _add_well(window, key="W:A"):
    from models.project import WellDataset
    from tests.golden.cases import FULL_MAPPING, fixture_frame

    dataset = WellDataset(key, key[-1])
    dataset.las_data = fixture_frame("sample_log_data")
    dataset.curve_mapping = dict(FULL_MAPPING)
    window.model.project.add_well(dataset)


def test_start_page_is_the_empty_state_and_the_first_well_opens_data_qc(qtbot, monkeypatch):
    window = _window(qtbot, monkeypatch)
    ws = window.workspace
    assert ws.start_page_shown() and not ws.is_visible("qc")
    ws.open("summary")                                    # the user looks at a tool anyway
    assert not ws.start_page_shown()
    window._on_new_project()
    assert ws.start_page_shown()
    _add_well(window)
    assert not ws.start_page_shown() and ws.current() == "qc"
    _add_well(window, "W:B")
    ws.open("log")
    assert ws.current() == "log"                          # only the first well jumps to Data QC
    window.model.reset()
    assert ws.start_page_shown()


def test_the_window_layout_is_restored_on_the_next_start(qtbot, monkeypatch):
    from PyQt6.QtCore import QRect

    first = _window(qtbot, monkeypatch)
    ws = first.workspace
    ws.open("petro")
    for tool_id in ("rock", "shf", "ml"):
        ws.close_tool(tool_id)
    ws.set_view(VIEW_WINDOWS)
    ws._windows["petro"].setGeometry(QRect(30, 40, 700, 500))
    ws.open("diag")
    first.close()
    second = _window(qtbot, monkeypatch)
    ws = second.workspace
    assert ws.view() == VIEW_WINDOWS and ws.current() == "diag"
    assert not ws.is_open("rock") and not ws.is_open("ml")
    assert ws.open_ids() == ["qc", "petro", "diag"]
    assert ws.start_page_shown()                          # still no well
    assert second.actions_["window_subwindows"].isChecked()
    ws.open("petro")
    assert ws._windows["petro"].geometry() == QRect(30, 40, 700, 500)


def test_damaged_layout_setting_starts_on_data_qc(qtbot, monkeypatch):
    from PyQt6.QtCore import QSettings

    QSettings(QSettings.defaultFormat(), QSettings.Scope.UserScope, "Petrophyter Team",
              "Petrophyter").setValue("ui/workspaceLayout", "{not json")
    window = _window(qtbot, monkeypatch)
    assert window.workspace.current() == "qc" and window.workspace.view() == VIEW_TABBED
    assert window.workspace.open_ids() == ["qc"]


def test_session_carries_the_layout_and_stays_readable_by_the_previous_release(tmp_path, qtbot,
                                                                              monkeypatch):
    import json

    from services.session_service import SessionService, validate_session

    window = _window(qtbot, monkeypatch)
    _add_well(window)
    ws = window.workspace
    ws.close_tool("uncertainty")
    ws.set_view(VIEW_WINDOWS)
    ws.open("log")
    path = tmp_path / "s.json"
    without = tmp_path / "plain.json"
    service = SessionService()
    assert service.save_session(window.model, str(path), workspace_layout=ws.layout_state())
    assert service.save_session(window.model, str(without))
    saved, plain = (json.loads(p.read_text(encoding="utf-8")) for p in (path, without))
    assert saved["workspace_layout"]["view"] == VIEW_WINDOWS
    assert saved["workspace_layout"]["current"] == "log"
    # only the added key differs: same version, so v2.0.0 opens it without a notice
    assert "workspace_layout" not in plain
    assert {k: v for k, v in saved.items() if k != "workspace_layout"} == plain
    assert validate_session(saved) == []
    assert service.load_session(str(path)) is not None and service.last_notice == ""


def test_recent_files_newest_first_without_duplicates_and_limited(tmp_path):
    from ui import recent_files as rf

    paths = [str(tmp_path / f"w{i}.las") for i in range(10)]
    for path in paths:
        rf.add_recent(path, "las")
    rf.add_recent(str(tmp_path / "s.json"), "session")
    rf.add_recent(paths[5], "las")                        # used again: moves to the head
    rf.add_recent(paths[5], "bogus")
    listed = rf.recent_files()
    assert len(listed) == rf.LIMIT and listed[0] == {"path": paths[5], "kind": "las"}
    assert listed[1]["kind"] == "session" and [e["path"] for e in listed].count(paths[5]) == 1
    rf.remove_recent(paths[5])
    assert rf.recent_files()[0]["kind"] == "session"
    rf.clear_recent()
    assert rf.recent_files() == []
    rf._settings().setValue(rf.KEY, "{broken")
    assert rf.recent_files() == []


def test_start_page_lists_recent_files_and_opens_them(tmp_path, qtbot, monkeypatch):
    from ui import recent_files as rf

    las = tmp_path / "A.las"
    las.write_text("x", encoding="utf-8")
    rf.add_recent(str(tmp_path / "gone.las"), "las")
    rf.add_recent(str(las), "las")
    window = _window(qtbot, monkeypatch)
    page = window.start_page
    assert [b.isEnabled() for b in page.recent_buttons] == [True, False]
    assert "A.las" in page.recent_buttons[0].text() and "not found" in page.recent_buttons[1].text()
    assert page.recent_buttons[0].toolTip() == str(las)
    opened, sessions = [], []
    # _open_recent looks these up when it runs, so they can be replaced on the window
    monkeypatch.setattr(window, "_on_las_files_selected", opened.append)
    monkeypatch.setattr(window, "_load_session_file", sessions.append)
    page.recent_buttons[0].click()
    window._open_recent(str(tmp_path / "s.json"), "session")      # missing: dropped, not opened
    assert opened == [[str(las)]] and sessions == []
    from PyQt6.QtWidgets import QFileDialog

    dialogs = []
    monkeypatch.setattr(QFileDialog, "getOpenFileNames",
                        lambda *a, **k: (dialogs.append("las"), ([], ""))[1])
    monkeypatch.setattr(QFileDialog, "getOpenFileName",
                        lambda *a, **k: (dialogs.append("session"), ("", ""))[1])
    page.open_button.click()
    page.session_button.click()
    assert dialogs == ["las", "session"]
    page.clear_button.click()
    assert rf.recent_files() == [] and page.recent_buttons == []
    assert page.clear_button.isHidden() and page.recent_heading.isHidden()


def test_the_flat_window_style_belongs_to_the_application(mdi, qtbot):
    """A window taken out of the workspace is deleted later; the style must still be there."""
    from PyQt6.QtWidgets import QApplication
    from ui.workspace import _flat_window_style

    style = _flat_window_style()
    assert style is _flat_window_style() and style.parent() is QApplication.instance()
    other = Workspace()
    qtbot.addWidget(other)
    assert other._frame_style is mdi._frame_style is style


def test_a_tool_opened_in_sub_window_view_is_placed_where_it_is_seen(qtbot):
    from PyQt6.QtCore import QRect

    workspace = Workspace()
    qtbot.addWidget(workspace)
    for tool in TOOLS:
        workspace.add_tool(tool.id, _Tool())
    workspace.resize(1300, 800)
    workspace.show()
    qtbot.waitExposed(workspace)
    workspace.set_view(VIEW_WINDOWS)
    area = workspace._mdi.viewport().rect()
    workspace._geometry["summary"] = QRect(0, 1880, 830, 400)   # left far below by an old layout
    workspace.open("summary")
    assert area.contains(workspace._windows["summary"].geometry())
    workspace.open("lrlc")                                       # no place remembered
    assert area.contains(workspace._windows["lrlc"].geometry())
    places = {workspace._windows[t].pos() for t in ("qc", "summary", "lrlc")}
    assert len({(p.x(), p.y()) for p in places}) == 3            # no window hides another's title
    inside = QRect(200, 150, 780, 540)
    workspace._windows["lrlc"].setGeometry(inside)               # a window in view stays put
    workspace.open("qc")
    workspace.open("lrlc")
    assert workspace._windows["lrlc"].geometry() == inside
    workspace.close_all()                                        # an empty workspace:
    assert inside.y() > 0 and area.contains(inside)
    workspace.open("lrlc")                                       # the tool opens at the top
    assert workspace._windows["lrlc"].pos().x() == 0 and workspace._windows["lrlc"].pos().y() == 0
    assert workspace._windows["lrlc"].size() == inside.size()
    workspace._windows["lrlc"].move(120, 90)                     # moved by the user: left alone
    workspace.open("lrlc")
    assert (workspace._windows["lrlc"].x(), workspace._windows["lrlc"].y()) == (120, 90)
