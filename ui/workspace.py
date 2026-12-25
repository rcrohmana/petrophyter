"""The tool registry and the workspace that shows the tools.

A *tool* is one of the application's working views (Data QC ... Export). The workspace is the
only object that knows how the tools are shown; the rest of the application opens a tool by its
id and marks it dirty when its data changed. Here the tools are pages of a tab widget.
"""
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from PyQt6.QtCore import QTimer, pyqtSignal
from PyQt6.QtWidgets import QTabWidget, QVBoxLayout, QWidget


@dataclass(frozen=True)
class Tool:
    id: str
    title: str
    # A lazy tool is redrawn only while it is visible; marked dirty, it catches up when shown.
    # The others are cheap and are updated by their owner at once.
    lazy: bool = True


# In the order they are shown.
TOOLS: Tuple[Tool, ...] = (
    Tool("qc", "Data QC"),
    Tool("petro", "Petrophysics"),
    Tool("log", "Log Display"),
    Tool("diag", "Diagnostics"),
    Tool("rock", "Rock Typing"),
    Tool("shf", "Saturation-Height"),
    Tool("lrlc", "LRLC Workbench"),
    Tool("ml", "Machine Learning"),
    Tool("summary", "Summary", lazy=False),
    Tool("uncertainty", "Uncertainty", lazy=False),
    Tool("export", "Export", lazy=False),
)
TOOL_BY_ID: Dict[str, Tool] = {tool.id: tool for tool in TOOLS}


class Workspace(QWidget):
    """Shows the tools and redraws a dirty one when it becomes visible."""

    visibility_changed = pyqtSignal(str, bool)      # tool id, visible

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._tabs = QTabWidget()
        self._tabs.setTabPosition(QTabWidget.TabPosition.North)
        layout.addWidget(self._tabs)
        self._widgets: Dict[str, QWidget] = {}
        self._dirty = set()
        self._visible: Optional[str] = None
        # Bursts of mark_dirty (core for N wells, several well changes) make one redraw.
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self.refresh_current)
        self._tabs.currentChanged.connect(self._on_current_changed)

    # ---- registry ----
    def add_tool(self, tool_id: str, widget: QWidget):
        """Add the widget of a registered tool; tools are added in registry order."""
        expected = TOOLS[len(self._widgets)].id
        if tool_id != expected:
            raise ValueError(f"tool {tool_id!r} added out of order (expected {expected!r})")
        self._widgets[tool_id] = widget
        self._tabs.addTab(widget, TOOL_BY_ID[tool_id].title)

    def tool_ids(self) -> List[str]:
        return list(self._widgets)

    def titles(self) -> List[str]:
        return [TOOL_BY_ID[tool_id].title for tool_id in self._widgets]

    def widget(self, tool_id: str) -> QWidget:
        return self._widgets[tool_id]

    def id_of(self, widget: QWidget) -> Optional[str]:
        for tool_id, candidate in self._widgets.items():
            if candidate is widget:
                return tool_id
        return None

    @staticmethod
    def is_lazy(tool_id: str) -> bool:
        return TOOL_BY_ID[tool_id].lazy

    # ---- showing ----
    def open(self, tool_id: str) -> QWidget:
        """Show a tool and give it the focus of the workspace."""
        widget = self._widgets[tool_id]
        self._tabs.setCurrentWidget(widget)
        return widget

    def close_tool(self, tool_id: str) -> bool:
        """Close a tool (not ``close``: that is the widget's own). Returns whether it closed;
        every tool stays open while they are pages of one tab widget."""
        return False

    def is_visible(self, tool_id: str) -> bool:
        return self.current() == tool_id

    def current(self) -> Optional[str]:
        return self.id_of(self._tabs.currentWidget())

    def current_widget(self) -> Optional[QWidget]:
        return self._tabs.currentWidget()

    # ---- lazy redraw ----
    def mark_dirty(self, *tool_ids: str):
        """The data of these tools changed: each is redrawn once, when (or while) visible."""
        self._dirty.update(tool_ids)
        self._timer.start()

    def mark_lazy_dirty(self, skip: Tuple[str, ...] = ()):
        self.mark_dirty(*(t.id for t in TOOLS if t.lazy and t.id in self._widgets
                          and t.id not in skip))

    def is_dirty(self, tool_id: str) -> bool:
        return tool_id in self._dirty

    def clear_dirty(self):
        self._dirty.clear()

    def refresh_current(self):
        """Redraw the visible tool if its data changed while it was hidden."""
        tool_id = self.current()
        if tool_id in self._dirty:
            self._dirty.discard(tool_id)
            self._widgets[tool_id].update_display()

    def _on_current_changed(self, *_):
        now = self.current()
        if now != self._visible:
            before, self._visible = self._visible, now
            if before is not None:
                self.visibility_changed.emit(before, False)
            if now is not None:
                self.visibility_changed.emit(now, True)
        self.refresh_current()
