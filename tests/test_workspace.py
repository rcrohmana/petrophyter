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


@pytest.fixture
def ws(qtbot):
    workspace = Workspace()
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
    ws.refresh_current()                            # qc is visible and clean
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


def test_the_main_window_keeps_no_tab_widget(qtbot):
    from ui.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)
    assert not hasattr(window, "tab_widget") and not hasattr(window, "_dirty_tabs")
    assert [window.workspace.widget(t.id) for t in TOOLS] == [
        getattr(window, f"{t.id}_tab") for t in TOOLS]
    assert window.workspace.current() == "qc"
