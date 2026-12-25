"""The workspace: tool registry, opening a tool, and the lazy redraw."""
import pytest
from PyQt6.QtWidgets import QWidget

from ui.workspace import TOOL_BY_ID, TOOLS, Workspace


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
    assert ws.close_tool("ml") is False and ws.is_visible("ml")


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
    windows[3].close()                                                  # closing hides, keeps the tool
    assert workspace.widget("diag") is not None and windows[3] in area.subWindowList()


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
