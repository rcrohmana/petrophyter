"""The tool registry and the workspace that shows the tools.

A *tool* is one of the application's working views (Data QC ... Export). The workspace is the
only object that knows how the tools are shown; the rest of the application opens a tool by its
id and marks it dirty when its data changed.

The tools are sub-windows of a ``QMdiArea`` in tabbed view, so they look like tabs. The former
``QTabWidget`` is kept as the *classic* presentation (View > Classic tabs) and the two can be
switched while the application runs; the tool widgets and their state move with the switch.
"""
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QBrush, QColor
from PyQt6.QtWidgets import (
    QApplication, QMdiArea, QMdiSubWindow, QStackedLayout, QTabBar, QTabWidget, QWidget,
)

from themes.colors import get_color
from themes.icon_loader import get_icon


@dataclass(frozen=True)
class Tool:
    id: str
    title: str
    # A lazy tool is redrawn only while it is visible; marked dirty, it catches up when shown.
    # The others are cheap and are updated by their owner at once.
    lazy: bool = True
    icon: str = ""
    shortcut: str = ""
    group: str = ""          # its group in the Interpretation menu; "file": the File menu


# In the order they are shown.
TOOLS: Tuple[Tool, ...] = (
    Tool("qc", "Data QC", True, "circle-check", "Ctrl+1", "data"),
    Tool("petro", "Petrophysics", True, "calculator", "Ctrl+2", "results"),
    Tool("log", "Log Display", True, "spline", "Ctrl+3", "results"),
    Tool("diag", "Diagnostics", True, "crosshair", "Ctrl+4", "results"),
    Tool("rock", "Rock Typing", True, "mountain", "Ctrl+5", "specialized"),
    Tool("shf", "Saturation-Height", True, "droplets", "Ctrl+6", "specialized"),
    Tool("lrlc", "LRLC Workbench", True, "activity", "Ctrl+7", "specialized"),
    Tool("ml", "Machine Learning", True, "sigma", "Ctrl+8", "specialized"),
    Tool("summary", "Summary", False, "file-text", "Ctrl+9", "results"),
    Tool("uncertainty", "Uncertainty", False, "percent", "Ctrl+0", "specialized"),
    Tool("export", "Export", False, "download", "Ctrl+E", "file"),
)
# The Interpretation menu lists the tools by group, in this order. Export is in File.
TOOL_GROUPS: Tuple[str, ...] = ("data", "results", "specialized")
TOOL_BY_ID: Dict[str, Tool] = {tool.id: tool for tool in TOOLS}


class _ToolWindow(QMdiSubWindow):
    """The sub-window of one tool. Closing it hides it; the tool and its state are kept."""

    def closeEvent(self, event):
        event.ignore()
        self.hide()


class Workspace(QWidget):
    """Shows the tools and redraws a dirty one when it becomes visible."""

    visibility_changed = pyqtSignal(str, bool)      # tool id, visible

    def __init__(self, parent=None, classic: bool = False):
        super().__init__(parent)
        self._stack = QStackedLayout(self)
        self._stack.setContentsMargins(0, 0, 0, 0)
        self._mdi = QMdiArea()
        self._mdi.setViewMode(QMdiArea.ViewMode.TabbedView)
        self._mdi.setDocumentMode(True)
        self._mdi.setTabsClosable(False)
        self._mdi.setTabsMovable(False)
        self._mdi.setActivationOrder(QMdiArea.WindowOrder.CreationOrder)
        self._tabs = QTabWidget()
        self._tabs.setTabPosition(QTabWidget.TabPosition.North)
        self._stack.addWidget(self._mdi)
        self._stack.addWidget(self._tabs)
        self._classic = bool(classic)
        self._stack.setCurrentWidget(self._tabs if self._classic else self._mdi)
        self._widgets: Dict[str, QWidget] = {}
        self._windows: Dict[str, _ToolWindow] = {}
        self._dirty = set()
        self._current: Optional[str] = None
        self._moving = False
        # Bursts of mark_dirty (core for N wells, several well changes) make one redraw.
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self.refresh_visible)
        self._tabs.currentChanged.connect(self._on_tab_changed)
        self._mdi.subWindowActivated.connect(self._on_window_activated)
        self.refresh_theme()

    # ---- registry ----
    def add_tool(self, tool_id: str, widget: QWidget):
        """Add the widget of a registered tool; tools are added in registry order."""
        expected = TOOLS[len(self._widgets)].id
        if tool_id != expected:
            raise ValueError(f"tool {tool_id!r} added out of order (expected {expected!r})")
        self._widgets[tool_id] = widget
        self._moving = True
        try:
            self._place(tool_id)
            # A new sub-window takes the activation; the open tool stays the open tool.
            self._show(self._current or tool_id)
        finally:
            self._moving = False
        if self._current is None:
            self._set_current(tool_id)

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

    # ---- presentation ----
    def is_classic(self) -> bool:
        return self._classic

    def set_classic(self, classic: bool):
        """Switch between the tool windows and the classic tab widget, keeping the open tool."""
        classic = bool(classic)
        if classic == self._classic:
            return
        current = self._current
        self._moving = True
        try:
            if classic:
                for window in self._windows.values():
                    window.setWidget(None)
                    self._mdi.removeSubWindow(window)
                    window.deleteLater()
                self._windows = {}
            else:
                while self._tabs.count():
                    self._tabs.removeTab(0)
            self._classic = classic
            for tool_id in self._widgets:
                self._place(tool_id)
            self._stack.setCurrentWidget(self._tabs if classic else self._mdi)
            if current is not None:
                self._show(current)
            self._hide_covered_tools()
        finally:
            self._moving = False

    def refresh_theme(self):
        self._mdi.setBackground(QBrush(QColor(get_color("bg_base"))))
        # Icons are coloured for the theme when they are made, so they are set again.
        for tool_id, window in self._windows.items():
            window.setWindowIcon(get_icon(TOOL_BY_ID[tool_id].icon))
        for index in range(self._tabs.count()):
            tool_id = self.id_of(self._tabs.widget(index))
            self._tabs.setTabIcon(index, get_icon(TOOL_BY_ID[tool_id].icon))

    def _place(self, tool_id: str):
        """Put a tool's widget into the present presentation."""
        widget, title = self._widgets[tool_id], TOOL_BY_ID[tool_id].title
        # Each tab carries the icon of its tool. Without one, a sub-window shows the
        # application icon, the same on every tab.
        icon = get_icon(TOOL_BY_ID[tool_id].icon)
        if self._classic:
            self._tabs.addTab(widget, icon, title)
            return
        window = _ToolWindow()
        # In tabbed view the tab is the title; a frame would only draw a border round the tool.
        window.setWindowFlags(Qt.WindowType.SubWindow | Qt.WindowType.FramelessWindowHint)
        window.setWidget(widget)
        window.setWindowTitle(title)
        window.setWindowIcon(icon)
        self._mdi.addSubWindow(window)
        self._windows[tool_id] = window
        widget.setVisible(tool_id == self._current)
        window.show()
        bar = self._mdi.findChild(QTabBar)
        if bar is not None and bar.expanding():
            bar.setExpanding(False)          # tabs keep their own width, as in a tab widget
            bar.setDrawBase(False)           # the line under the tabs comes from the stylesheet

    def _show(self, tool_id: str):
        if self._classic:
            self._tabs.setCurrentWidget(self._widgets[tool_id])
        else:
            window = self._windows[tool_id]
            if window.isHidden():
                window.show()
            self._mdi.setActiveSubWindow(window)

    # ---- showing ----
    def open(self, tool_id: str) -> QWidget:
        """Show a tool and give it the focus of the workspace."""
        widget = self._widgets[tool_id]
        self._show(tool_id)
        self._set_current(tool_id)
        return widget

    def close_tool(self, tool_id: str) -> bool:
        """Close a tool (not ``close``: that is the widget's own). Returns whether it closed;
        every tool stays open in this stage."""
        return False

    def is_visible(self, tool_id: str) -> bool:
        """Whether the tool is on the screen: its window is shown, not minimised, and, where
        the tools are tabs, it is the open one."""
        if self._classic:
            return self._current == tool_id
        window = self._windows.get(tool_id)
        if window is None or window.isHidden() or window.isMinimized():
            return False
        if self._mdi.viewMode() == QMdiArea.ViewMode.TabbedView:
            return self._current == tool_id
        return True

    def current(self) -> Optional[str]:
        return self._current

    def current_widget(self) -> Optional[QWidget]:
        return self._widgets.get(self._current)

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

    def refresh_visible(self):
        """Redraw every visible tool whose data changed while it was hidden."""
        for tool_id in [t for t in self._widgets if t in self._dirty and self.is_visible(t)]:
            self._dirty.discard(tool_id)
            self._widgets[tool_id].update_display()

    # ---- the presentation reports which tool is open ----
    def _on_tab_changed(self, *_):
        if self._classic and not self._moving:
            self._set_current(self.id_of(self._tabs.currentWidget()))

    def _on_window_activated(self, window):
        # None means the area lost its active window (for example the main window lost the
        # focus); the open tool is still the open tool.
        if self._classic or self._moving or window is None:
            return
        for tool_id, candidate in self._windows.items():
            if candidate is window:
                self._set_current(tool_id)
                return

    def _set_current(self, tool_id: Optional[str]):
        if tool_id != self._current:
            before, self._current = self._current, tool_id
            if before is not None:
                self.visibility_changed.emit(before, False)
            if tool_id is not None:
                self.visibility_changed.emit(tool_id, True)
            self._hide_covered_tools()
            self._drop_activation_focus(tool_id)
        self.refresh_visible()

    def _hide_covered_tools(self):
        """In tabbed view every sub-window stays shown under the open one, and Qt repaints all
        of them. Only the open tool's widget is kept visible, as in a tab widget."""
        if self._classic or self._mdi.viewMode() != QMdiArea.ViewMode.TabbedView:
            return
        for tool_id, widget in self._widgets.items():
            if tool_id in self._windows:
                widget.setVisible(tool_id == self._current)

    def _drop_activation_focus(self, tool_id: Optional[str]):
        """A sub-window gives the keyboard focus to its first input when it is activated. With
        tabs the user only chose a tab, so the focus is taken back: typing must not edit a
        value by accident."""
        window = self._windows.get(tool_id)
        if window is None or self._mdi.viewMode() != QMdiArea.ViewMode.TabbedView:
            return
        focused = QApplication.focusWidget()
        if focused is not None and window.isAncestorOf(focused):
            focused.clearFocus()
