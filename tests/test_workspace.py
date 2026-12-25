"""The workspace: tool registry, opening a tool, and the lazy redraw."""
import pytest
from PyQt6.QtWidgets import QWidget

from ui.workspace import TOOL_BY_ID, TOOLS, VIEW_TABBED, VIEW_WINDOWS, Workspace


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
    return workspace


def test_registry_lists_the_tools_in_order(ws):
    assert ws.tool_ids() == [t.id for t in TOOLS]
    assert ws.titles()[:3] == ["Data QC", "Petrophysics", "Log Display"]
    assert len(TOOL_BY_ID) == len(TOOLS) == 11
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
    area = workspace.findChild(QMdiArea)
    assert area.viewMode() == QMdiArea.ViewMode.TabbedView
    windows = area.subWindowList()
    assert [w.windowTitle() for w in windows] == workspace.titles()
    assert all(w.windowFlags() & Qt.WindowType.FramelessWindowHint for w in windows)
    bar = area.findChild(QTabBar)
    assert bar.count() == 11 and not bar.expanding() and not bar.tabsClosable()
    workspace.show()
    qtbot.waitExposed(workspace)
    assert workspace.current() == "qc" and bar.currentIndex() == 0     # showing keeps the open tool
    bar.setCurrentIndex(3)                                              # a click on a tab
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


def test_classic_tabs_setting_switches_and_is_remembered(qtbot, monkeypatch):
    from ui.main_window import MainWindow, classic_tabs_setting

    monkeypatch.delenv("PETROPHYTER_WORKSPACE", raising=False)
    assert classic_tabs_setting() is False
    window = MainWindow()
    qtbot.addWidget(window)
    action = window.actions_["classic_tabs"]
    assert action in window._menus["view"].actions() and not action.isChecked()
    window.workspace.open("summary")
    action.trigger()
    assert window.workspace.is_classic() and window.workspace.current() == "summary"
    assert classic_tabs_setting() is True
    again = MainWindow()
    qtbot.addWidget(again)
    assert again.workspace.is_classic() and again.actions_["classic_tabs"].isChecked()
    monkeypatch.setenv("PETROPHYTER_WORKSPACE", "windows")     # the variable overrules the choice
    assert classic_tabs_setting() is False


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
    workspace.resize(1300, 800)
    workspace.show()
    qtbot.waitExposed(workspace)
    return workspace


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
    assert "Petrophysics" not in _tab_titles(mdi) and len(_tab_titles(mdi)) == 10
    assert mdi.current() == "log"                       # the next tool takes over
    assert events == [("petro", False), ("log", True)]
    assert mdi.close_tool("petro") is False             # already closed
    mdi.mark_dirty("petro")
    assert mdi.open("petro") is tool and tool.note == "kept"
    assert _tab_titles(mdi)[:3] == ["Data QC", "Petrophysics", "Log Display"]
    assert mdi.current() == "petro" and tool.draws == 1     # caught up when it came back


def test_the_close_button_of_a_window_closes_the_tool_not_the_widget(mdi, qtbot):
    mdi.set_view(VIEW_WINDOWS)
    mdi._windows["diag"].close()
    qtbot.waitUntil(lambda: not mdi.is_open("diag"), timeout=2000)
    assert mdi.widget("diag") is not None and not mdi.widget("diag").isVisible()
    mdi.open("diag")
    assert mdi.is_visible("diag")


def test_close_all_empties_the_workspace_and_a_jump_reopens(mdi):
    assert mdi.close_all() == 11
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
    assert not mdi.is_open("qc") and len(mdi.open_ids()) == 10     # closed again on return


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
    keys = ["window_tabbed", "window_subwindows", None, "window_tile", "window_cascade", None,
            "window_close", "window_close_all"]
    acts = window._menus["window"].actions()
    for action, key in zip(acts, keys):
        assert action.isSeparator() if key is None else action is a[key]
    assert a["window_tabbed"].isChecked() and not a["window_tile"].isEnabled()
    assert a["window_close"].shortcut().toString() == "Ctrl+W"

    window._menus["window"].aboutToShow.emit()
    listed = window._window_list_actions
    assert [x.text() for x in listed] == ws.titles() and [x.text() for x in listed if x.isChecked()] == ["Data QC"]
    assert all(not x.icon().isNull() for x in listed)

    a["window_close"].trigger()                           # closes the open tool
    assert not ws.is_open("qc") and ws.current() == "petro"
    window._menus["window"].aboutToShow.emit()
    assert "Data QC" not in [x.text() for x in window._window_list_actions]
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

    a["classic_tabs"].trigger()
    for key in ("window_tabbed", "window_subwindows", "window_tile", "window_cascade",
                "window_close", "window_close_all"):
        assert not a[key].isEnabled(), key
    a["classic_tabs"].trigger()
    assert a["window_subwindows"].isChecked() and a["window_tile"].isEnabled()


def test_lrlc_placeholder_column_is_flexible(qtbot):
    from models.app_model import AppModel
    from ui.tabs.lrlc_tab import LrlcTab

    tab = LrlcTab(AppModel())
    qtbot.addWidget(tab)
    column = tab.enable_button.parentWidget()
    assert column.maximumWidth() == 560 and column.minimumWidth() == 320
    tab.resize(1400, 700)
    tab.show()
    qtbot.waitExposed(tab)
    assert column.width() == 560                        # as wide as before where there is room


def test_tool_windows_have_a_flat_title_bar_in_the_theme_colours(mdi):
    from PyQt6.QtGui import QColor
    from PyQt6.QtWidgets import QStyle
    from themes.colors import get_color
    from ui.workspace import _FlatWindowStyle

    mdi.close_all()
    mdi.open("petro")
    mdi.set_view(VIEW_WINDOWS)
    window = mdi._windows["petro"]
    assert isinstance(window.style(), _FlatWindowStyle)
    assert window.style().pixelMetric(QStyle.PixelMetric.PM_TitleBarHeight) == 28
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
