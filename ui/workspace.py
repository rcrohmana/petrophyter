"""The tool registry and the workspace that shows the tools.

A *tool* is one of the application's working views (Data QC ... Export). The workspace is the
only object that knows how the tools are shown; the rest of the application opens a tool by its
id and marks it dirty when its data changed.

The tools are sub-windows of a ``QMdiArea``. In *tabbed* view they look like tabs and one is
shown at a time; in *sub-window* view several are on the screen, each in its own frame, and can
be tiled or cascaded. A tool can be closed and opened again; its widget and state are kept.
The layout (view, open tools, window geometry) can be read and applied as a plain dict, for
the settings and the session file. With no well loaded a *start page* covers the tools.
The former ``QTabWidget`` is kept as the *classic* presentation, for support and the tests
(environment variable PETROPHYTER_WORKSPACE=tabs); it has no menu entry.

When the kind of the windows changes, the sub-windows are built again from the tool widgets
(``_rebuild``): a ``QMdiArea`` keeps the tab of a hidden sub-window and cannot change a
sub-window's frame in place. In sub-window view there are no tabs, so a tool that is opened or
closed there only adds or removes its own window; the others keep their scroll position.
"""
import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from PyQt6.QtCore import QEvent, QRect, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QPainter, QPen, QRegion
from PyQt6.QtWidgets import (
    QApplication, QFrame, QMdiArea, QMdiSubWindow, QProxyStyle, QScrollArea, QStackedLayout,
    QLabel, QMenu, QPushButton, QStyle, QStyleOptionTitleBar, QTabBar, QTabWidget, QToolButton,
    QVBoxLayout, QWidget,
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
    # The smallest its window gets in sub-window view (w, h). A tool that needs more room
    # than its window scrolls, so the minimum only has to keep the tool usable.
    min_size: Tuple[int, int] = (560, 400)


# In the order they are shown.
DEFAULT_OPEN = ("qc",)       # the tools open in a new workspace
TOOLS: Tuple[Tool, ...] = (
    Tool("qc", "Data QC", True, "circle-check", "Ctrl+1", "data"),
    Tool("cond", "Conditioning", True, "audio-waveform", "Ctrl+D", "data", (700, 480)),
    Tool("petro", "Petrophysics", True, "calculator", "Ctrl+2", "results"),
    Tool("log", "Log Display", True, "spline", "Ctrl+3", "results", (590, 480)),
    Tool("diag", "Diagnostics", True, "crosshair", "Ctrl+4", "results", (600, 420)),
    Tool("rock", "Rock Typing", True, "mountain", "Ctrl+5", "specialized", (700, 480)),
    Tool("shf", "Saturation-Height", True, "droplets", "Ctrl+6", "specialized", (700, 480)),
    Tool("lrlc", "LRLC Workbench", True, "activity", "Ctrl+7", "specialized", (760, 520)),
    Tool("ml", "Machine Learning", True, "bot", "Ctrl+8", "specialized", (760, 520)),
    Tool("summary", "Summary", False, "file-text", "Ctrl+9", "results"),
    Tool("uncertainty", "Uncertainty", False, "percent", "Ctrl+0", "specialized"),
    Tool("export", "Export", False, "download", "Ctrl+E", "file"),
)
# The Interpretation menu lists the tools by group, in this order. Export is in File.
TOOL_GROUPS: Tuple[str, ...] = ("data", "results", "specialized")
TOOL_BY_ID: Dict[str, Tool] = {tool.id: tool for tool in TOOLS}

VIEW_TABBED, VIEW_WINDOWS = "tabbed", "windows"


@dataclass(frozen=True)
class Preset:
    """A layout for one kind of work: a tool on the left, the others in a column beside it."""
    id: str
    title: str
    icon: str
    tip: str
    left: str
    right: Tuple[str, ...] = ()       # a second one only where the workspace is tall enough


# "" stands for the specialized tool that was used last (``Workspace.last_specialized``).
PRESETS: Tuple[Preset, ...] = (
    Preset("qc", "QC and Prep", "circle-check", "Data QC alone", "qc"),
    Preset("evaluation", "Standard Evaluation", "calculator",
           "Log Display beside Summary, with Petrophysics under it where there is room",
           "log", ("summary", "petro")),
    Preset("calibration", "Calibration and Diagnostics", "crosshair",
           "Log Display beside Diagnostics", "log", ("diag",)),
    Preset("study", "Specialized Study", "mountain",
           "Log Display beside the specialized tool used last", "log", ("",)),
)
PRESET_BY_ID: Dict[str, Preset] = {preset.id: preset for preset in PRESETS}
LEFT_SHARE = 0.58              # of the width, for the tool on the left of a preset


class _FlatWindowStyle(QProxyStyle):
    """Draws the frame and title bar of a tool window flat, in the colours of the theme.

    The style of the application draws a sub-window with a gradient title bar and raised
    buttons. Here the title bar is one tinted surface inside a 1 px outline, with the title at
    the left; the open window is marked by the accent line that marks the selected tab, and
    the buttons are plain glyphs.
    """

    TITLE_HEIGHT = 28
    FRAME_WIDTH = 4            # the edge the window is resized by; 1 px of it is drawn
    _BUTTONS = (QStyle.SubControl.SC_TitleBarMinButton, QStyle.SubControl.SC_TitleBarMaxButton,
                QStyle.SubControl.SC_TitleBarNormalButton,
                QStyle.SubControl.SC_TitleBarCloseButton)

    def pixelMetric(self, metric, option=None, widget=None):
        if metric == QStyle.PixelMetric.PM_TitleBarHeight:
            return self.TITLE_HEIGHT
        if metric == QStyle.PixelMetric.PM_MdiSubWindowFrameWidth:
            return self.FRAME_WIDTH
        return super().pixelMetric(metric, option, widget)

    def styleHint(self, hint, option=None, widget=None, returnData=None):
        # The application's style rounds the top corners of a window with a mask, which cuts
        # the outline there. The window is a plain rectangle.
        if hint == QStyle.StyleHint.SH_WindowFrame_Mask:
            if returnData is not None and option is not None:
                returnData.region = QRegion(option.rect)
                return 1
            return 0
        return super().styleHint(hint, option, widget, returnData)

    def drawPrimitive(self, element, option, painter, widget=None):
        if element == QStyle.PrimitiveElement.PE_FrameWindow:
            painter.save()
            painter.fillRect(option.rect, QColor(get_color("bg_base")))
            painter.setPen(QPen(QColor(get_color("border_strong")), 1))
            painter.drawRect(option.rect.adjusted(0, 0, -1, -1))
            painter.restore()
            return
        super().drawPrimitive(element, option, painter, widget)

    def drawComplexControl(self, control, option, painter, widget=None):
        if control != QStyle.ComplexControl.CC_TitleBar or not isinstance(
                option, QStyleOptionTitleBar):
            super().drawComplexControl(control, option, painter, widget)
            return
        active = bool(option.titleBarState & Qt.WindowState.WindowActive.value)
        rect = option.rect
        painter.save()
        # A tinted bar inside the window's outline, so a window stands out from the workspace
        # and from the tool under its title.
        painter.fillRect(rect, QColor(get_color("bg_sunken")))
        painter.setPen(QPen(QColor(get_color("border_strong")), 1))
        painter.drawLine(rect.left(), rect.top(), rect.right(), rect.top())
        painter.drawLine(rect.left(), rect.top(), rect.left(), rect.bottom())
        painter.drawLine(rect.right(), rect.top(), rect.right(), rect.bottom())
        painter.drawLine(rect.left(), rect.bottom(), rect.right(), rect.bottom())
        if active:
            painter.fillRect(QRect(rect.left() + 1, rect.top() + 1, rect.width() - 2, 2),
                             QColor(get_color("accent")))
        x = rect.left() + 8
        if not option.icon.isNull():
            option.icon.paint(painter, QRect(x, rect.top() + (rect.height() - 16) // 2, 16, 16))
            x += 22
        right = rect.right()
        for sub in self._BUTTONS:
            if option.subControls & sub:
                box = self.subControlRect(control, option, sub, widget)
                if box.isValid():
                    right = min(right, box.left())
                    self._draw_button(painter, option, sub, box)
        painter.setPen(QColor(get_color("text_primary" if active else "text_secondary")))
        text = option.fontMetrics.elidedText(option.text, Qt.TextElideMode.ElideRight,
                                             max(0, right - x - 8))
        painter.drawText(QRect(x, rect.top(), max(0, right - x - 8), rect.height()),
                         int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), text)
        painter.restore()

    def _draw_button(self, painter, option, sub, box):
        hovered = bool(option.activeSubControls & sub) and bool(
            option.state & QStyle.StateFlag.State_MouseOver)
        if hovered:
            painter.fillRect(box, QColor(get_color("bg_hover")))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setPen(QPen(QColor(get_color("text_primary" if hovered else "text_secondary")), 1))
        c, r = box.center(), 4
        if sub == QStyle.SubControl.SC_TitleBarMinButton:
            painter.drawLine(c.x() - r, c.y() + r, c.x() + r, c.y() + r)
        elif sub == QStyle.SubControl.SC_TitleBarMaxButton:
            painter.drawRect(c.x() - r, c.y() - r, 2 * r, 2 * r)
        elif sub == QStyle.SubControl.SC_TitleBarNormalButton:
            painter.drawRect(c.x() - r, c.y() - r + 2, 2 * r - 2, 2 * r - 2)
            painter.drawLine(c.x() - r + 2, c.y() - r, c.x() + r, c.y() - r)
            painter.drawLine(c.x() + r, c.y() - r, c.x() + r, c.y() + r - 2)
        else:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.drawLine(c.x() - r, c.y() - r, c.x() + r, c.y() + r)
            painter.drawLine(c.x() - r, c.y() + r, c.x() + r, c.y() - r)


_FLAT_STYLE = None


def _flat_window_style() -> "_FlatWindowStyle":
    """The one flat window style, owned by the application.

    It must outlive every tool window. A window taken out of the workspace is deleted later,
    by the event loop; a style owned by the workspace could be destroyed before such a window,
    which then reads a dead style while it is deleted (an access violation, seen in the test
    suite about once in five runs).
    """
    global _FLAT_STYLE
    if _FLAT_STYLE is None:
        _FLAT_STYLE = _FlatWindowStyle("Fusion")       # the application's style, as its base
        _FLAT_STYLE.setParent(QApplication.instance())
    return _FLAT_STYLE


class _ToolWindow(QMdiSubWindow):
    """The sub-window of one tool. Its close button closes the tool, not the widget."""

    close_requested = pyqtSignal()

    def closeEvent(self, event):
        event.ignore()
        self.close_requested.emit()


class Workspace(QWidget):
    """Shows the tools and redraws a dirty one when it becomes visible."""

    visibility_changed = pyqtSignal(str, bool)      # tool id, is the open (focused) tool
    layout_changed = pyqtSignal()                   # view, presentation or set of open tools

    def __init__(self, parent=None, classic: bool = False):
        super().__init__(parent)
        self._stack = QStackedLayout(self)
        self._stack.setContentsMargins(0, 0, 0, 0)
        self._mdi = QMdiArea()
        self._mdi.setDocumentMode(True)
        self._mdi.setTabsClosable(True)      # the x of a tab closes the tool, as its window does
        self._mdi.setTabsMovable(False)
        self._mdi.setActivationOrder(QMdiArea.WindowOrder.CreationOrder)
        self._tabs = QTabWidget()
        self._tabs.setTabPosition(QTabWidget.TabPosition.North)
        self._stack.addWidget(self._mdi)
        self._stack.addWidget(self._tabs)
        self._classic = bool(classic)
        self._view = VIEW_TABBED
        self._widgets: Dict[str, QWidget] = {}
        self._windows: Dict[str, _ToolWindow] = {}
        self._holders: Dict[str, QScrollArea] = {}
        self._closed = set()
        self._geometry: Dict[str, QRect] = {}      # of each tool's window in sub-window view
        self._maximized: Optional[str] = None
        self._start: Optional[QWidget] = None      # the start page, and whether it is shown
        self._covered = False
        self._restoring = False
        self._arrange_pending = False     # windows to arrange when the start page goes
        self._dirty = set()
        self._current: Optional[str] = None
        self._last_specialized = "rock"
        self._scrolled: Dict[str, Tuple[int, int]] = {}    # where a closed window was scrolled
        # The last arrangement and the places it gave: while the user has moved nothing, the
        # windows follow the size of the workspace (a docked Parameters window changes it).
        self._arrangement = None
        self._follow_timer = QTimer(self)
        self._follow_timer.setSingleShot(True)
        self._follow_timer.setInterval(60)
        self._follow_timer.timeout.connect(self._follow_size)
        self._moving = False
        # Bursts of mark_dirty (core for N wells, several well changes) make one redraw, and
        # several visible tools are redrawn one per turn of the event loop.
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self.refresh_visible)
        self._tabs.currentChanged.connect(self._on_tab_changed)
        self._mdi.subWindowActivated.connect(self._on_window_activated)
        # Tabbed view: a button at the right end of the tab bar lists the tools. A QMdiArea has
        # no corner widget, so the button lies over the area and the tab bar leaves it room.
        self.open_button = QToolButton(self._mdi)
        self.open_button.setObjectName("OpenToolButton")
        self.open_button.setProperty("variant", "ghost")
        self.open_button.setToolTip("Open a tool")
        self.open_button.setAccessibleName("Open a tool")
        self.open_button.setIconSize(QSize(16, 16))
        self.open_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._open_menu = QMenu(self.open_button)
        self._open_menu.aboutToShow.connect(self._fill_open_menu)
        self.open_button.setMenu(self._open_menu)
        # With every tool closed the area says so, and offers the same list.
        self._nothing_open = QWidget(self._mdi)
        text = QLabel("No tool is open.")
        text.setObjectName("PlaceholderLabel")
        self.open_any_button = QPushButton("Open a Tool")
        self.open_any_button.setMenu(self._open_menu)
        column = QVBoxLayout(self._nothing_open)
        column.addWidget(text, 0, Qt.AlignmentFlag.AlignHCenter)
        column.addWidget(self.open_any_button, 0, Qt.AlignmentFlag.AlignHCenter)
        self.layout_changed.connect(self._place_nothing_open)
        self._tab_bar: Optional[QTabBar] = None
        self._mdi.installEventFilter(self)
        self.layout_changed.connect(self._place_open_button)
        self._frame_style = _flat_window_style()
        self._apply_view()
        self.refresh_theme()

    # ---- registry ----
    def add_tool(self, tool_id: str, widget: QWidget):
        """Add the widget of a registered tool; tools are added in registry order."""
        expected = TOOLS[len(self._widgets)].id
        if tool_id != expected:
            raise ValueError(f"tool {tool_id!r} added out of order (expected {expected!r})")
        self._widgets[tool_id] = widget
        if not self._classic and tool_id not in DEFAULT_OPEN:
            # Only what the user opens is open: the other tools wait in the Interpretation
            # menu, and a saved layout brings back the ones that were open.
            self._closed.add(tool_id)
            widget.setParent(self)
            widget.hide()
            return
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
        """Switch between the tool windows and the classic tab widget, keeping the open tool.
        The classic tab widget shows every tool; closed tools are closed again on return."""
        classic = bool(classic)
        if classic == self._classic:
            return
        self._classic = classic
        if not classic and self._current in self._closed:
            self._closed.discard(self._current)
        self._rebuild()

    def view(self) -> str:
        return self._view

    def set_view(self, view: str):
        """``VIEW_TABBED``: one tool at a time, as tabs. ``VIEW_WINDOWS``: framed sub-windows."""
        if view not in (VIEW_TABBED, VIEW_WINDOWS):
            raise ValueError(view)
        if view == self._view:
            return
        self._remember_geometry()
        self._view = view
        # Changing the view mode maximises the framed windows; that is not where they were.
        self._restoring = True
        try:
            self._apply_view()
            self._rebuild()
        finally:
            self._restoring = False
        # Windows go back where they were; the first time, they are tiled.
        self._arrange_unplaced()

    def _arrange_unplaced(self):
        """Arrange the windows that have no place yet: tile when none has one, else give
        each of the others a free cascade place and leave the placed ones where they are.
        While the start page covers the tools this waits until it goes."""
        self._arrange_pending = self._windowed() and self._covered
        if not self.can_arrange():
            return
        unplaced = [t for t in self._widgets if t in self._windows and t not in self._geometry]
        if len(unplaced) == len(self._windows):
            self.tile()
            return
        for tool_id in unplaced:
            window = self._windows[tool_id]
            if not (window.isMaximized() or window.isMinimized()):
                self._cascade_place(tool_id)

    def _windowed(self) -> bool:
        return not self._classic and self._view == VIEW_WINDOWS

    def _apply_view(self):
        tabbed = self._view == VIEW_TABBED
        self._mdi.setViewMode(QMdiArea.ViewMode.TabbedView if tabbed
                              else QMdiArea.ViewMode.SubWindowView)
        policy = (Qt.ScrollBarPolicy.ScrollBarAlwaysOff if tabbed
                  else Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._mdi.setHorizontalScrollBarPolicy(policy)
        self._mdi.setVerticalScrollBarPolicy(policy)

    # ---- the button that opens a tool ----
    def _fill_open_menu(self):
        """Every tool by group, as in the Interpretation menu, then Export; open ones ticked."""
        menu = self._open_menu
        menu.clear()
        for index, group in enumerate((*TOOL_GROUPS, "file")):
            if index:
                menu.addSeparator()
            for tool in TOOLS:
                if tool.group != group or tool.id not in self._widgets:
                    continue
                action = menu.addAction(get_icon(tool.icon), tool.title)
                action.setCheckable(True)
                action.setChecked(self.is_open(tool.id))
                action.triggered.connect(lambda _=False, t=tool.id: self.open(t))

    def _place_open_button(self):
        """At the right end of the tab bar, which is made shorter by its width. With every
        tool closed there is no tab bar and the button stays where it was."""
        shown = not self._classic and self._view == VIEW_TABBED
        self.open_button.setVisible(shown)
        if not shown:
            return
        bar = self._mdi.findChild(QTabBar, options=Qt.FindChildOption.FindDirectChildrenOnly)
        if bar is not self._tab_bar:
            self._tab_bar = bar
            if bar is not None:
                bar.installEventFilter(self)
        height = self.open_button.sizeHint().height()
        if bar is not None and bar.isVisibleTo(self._mdi) and bar.height() > 0:
            height = bar.height()
        width = max(height, self.open_button.sizeHint().width())
        self.open_button.setGeometry(self._mdi.width() - width, 0, width, height)
        self.open_button.raise_()
        if bar is not None and bar.width() > self._mdi.width() - width:
            bar.resize(self._mdi.width() - width, bar.height())

    def _place_nothing_open(self):
        note = self._nothing_open
        note.setVisible(not self._classic and bool(self._widgets) and not self.open_ids())
        note.adjustSize()
        note.move((self._mdi.width() - note.width()) // 2,
                  (self._mdi.height() - note.height()) // 3)
        note.raise_()

    def eventFilter(self, obj, event):                   # noqa: N802 (Qt name)
        if (event.type() in (QEvent.Type.Resize, QEvent.Type.Show)
                and (obj is self._mdi or obj is self._tab_bar)):
            self._place_open_button()
            self._place_nothing_open()
            if obj is self._mdi and self._arrangement is not None:
                self._follow_timer.start()
        return super().eventFilter(obj, event)

    def refresh_theme(self):
        self.open_button.setIcon(get_icon("plus"))
        self._mdi.setBackground(QBrush(QColor(get_color("bg_base"))))
        # Icons are coloured for the theme when they are made, so they are set again.
        for tool_id, window in self._windows.items():
            window.setWindowIcon(get_icon(TOOL_BY_ID[tool_id].icon))
            window.update()                    # the flat frame reads the theme when it paints
        for index in range(self._tabs.count()):
            tool_id = self.id_of(self._tabs.widget(index))
            self._tabs.setTabIcon(index, get_icon(TOOL_BY_ID[tool_id].icon))

    def _rebuild(self):
        """Build the tabs or sub-windows again from the tool widgets, in registry order."""
        self._remember_geometry()
        self._moving = True
        try:
            for tool_id, widget in self._widgets.items():
                holder = self._holders.pop(tool_id, None)
                if holder is not None:
                    self._note_scroll(tool_id, holder)
                    holder.takeWidget()
                window = self._windows.get(tool_id)
                if window is not None:
                    window.setWidget(None)
                widget.setParent(self)
                widget.hide()
                if holder is not None:
                    holder.deleteLater()
            for window in self._windows.values():
                self._mdi.removeSubWindow(window)
                window.deleteLater()
            self._windows = {}
            while self._tabs.count():
                self._tabs.removeTab(0)
            for tool_id in self._widgets:
                if self._classic or tool_id not in self._closed:
                    self._place(tool_id)
            self._show_stack_page()
            if self._windowed():
                for tool_id, window in self._windows.items():
                    if tool_id in self._geometry:
                        window.setGeometry(self._geometry[tool_id])
                if self._maximized in self._windows:
                    self._windows[self._maximized].showMaximized()
            if self._current is not None and self.is_open(self._current):
                self._show(self._current)
            self._hide_covered_tools()
        finally:
            self._moving = False
        self.layout_changed.emit()
        self._timer.start()

    def _remember_geometry(self):
        """Note where the framed windows are, so that a rebuild puts them back."""
        if self._restoring:
            return
        maximized = None
        for tool_id, window in self._windows.items():
            if tool_id not in self._holders:
                return                          # tabbed view: the windows have no place
            if window.isMaximized():
                maximized = tool_id
            elif not window.isMinimized():
                self._geometry[tool_id] = QRect(window.geometry())
        if self._windows:
            self._maximized = maximized

    def _show_stack_page(self):
        if self._covered and self._start is not None:
            self._stack.setCurrentWidget(self._start)
        else:
            self._stack.setCurrentWidget(self._tabs if self._classic else self._mdi)

    # ---- the start page ----
    def set_start_page(self, widget: QWidget):
        """The page shown in place of the tools while there is nothing to show in them."""
        self._start = widget
        self._stack.addWidget(widget)

    def show_start_page(self, shown: bool):
        shown = bool(shown) and self._start is not None
        if shown == self._covered:
            return
        self._covered = shown
        self._show_stack_page()
        self.layout_changed.emit()
        if not shown:
            if self._arrange_pending:
                self._arrange_unplaced()
            self._timer.start()                 # tools that changed while covered catch up

    def start_page_shown(self) -> bool:
        return self._covered

    # ---- the layout as data ----
    def layout_state(self) -> dict:
        """The view, the open tools, the open one and the window geometry, as plain data."""
        self._remember_geometry()
        return {
            "view": self._view,
            "open": [t for t in self._widgets if t not in self._closed],
            "current": self._current,
            "maximized": self._maximized,
            "geometry": {t: [r.x(), r.y(), r.width(), r.height()]
                         for t, r in self._geometry.items() if t in self._widgets},
        }

    def apply_layout(self, state) -> bool:
        """Restore a ``layout_state``. Anything it does not understand is left as it is, so a
        damaged or foreign block never stops the application. Returns whether it was applied."""
        if not isinstance(state, dict):
            return False
        view = state.get("view")
        if view not in (VIEW_TABBED, VIEW_WINDOWS):
            return False
        opened = state.get("open")
        if isinstance(opened, list):
            self._closed = {t for t in self._widgets if t not in opened}
        geometry = state.get("geometry")
        if isinstance(geometry, dict):
            self._geometry.clear()          # a tool without a box must not keep an earlier one
            for tool_id, box in geometry.items():
                rect = self._valid_rect(tool_id, box)
                if rect is not None:
                    self._geometry[tool_id] = rect
        maximized = state.get("maximized")
        self._maximized = maximized if maximized in self._widgets else None
        self._view = view
        self._apply_view()
        current = state.get("current")
        if not (isinstance(current, str) and self.is_open(current)):
            current = next(iter(self.open_ids()), None)
        covered = self._covered
        self._restoring = True      # the windows on the screen must not overwrite what was read
        try:
            self._rebuild()
        finally:
            self._restoring = False
        if current is not None:
            if covered:                     # open() would take the start page away
                self._show(current)
                self._set_current(current)
            else:
                self.open(current)
        elif self._current is not None:
            before, self._current = self._current, None
            self.visibility_changed.emit(before, False)
            self.layout_changed.emit()
        self.show_start_page(covered)
        self._arrange_unplaced()
        return True

    def _valid_rect(self, tool_id, box) -> Optional[QRect]:
        if tool_id not in TOOL_BY_ID or not isinstance(box, (list, tuple)) or len(box) != 4:
            return None
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in box):
            return None
        x, y, width, height = box
        min_w, min_h = TOOL_BY_ID[tool_id].min_size
        limit = 20000
        if not (0 <= x <= limit and 0 <= y <= limit and width <= limit and height <= limit):
            return None
        return QRect(x, y, max(width, min_w), max(height, min_h))

    def _place(self, tool_id: str):
        """Put a tool's widget into the present presentation."""
        tool = TOOL_BY_ID[tool_id]
        widget, title = self._widgets[tool_id], tool.title
        # Each tab carries the icon of its tool. Without one, a sub-window shows the
        # application icon, the same on every tab.
        icon = get_icon(tool.icon)
        if self._classic:
            self._tabs.addTab(widget, icon, title)
            return
        window = _ToolWindow()
        if self._view == VIEW_TABBED:
            # The tab is the title; a frame would only draw a border round the tool.
            window.setWindowFlags(Qt.WindowType.SubWindow | Qt.WindowType.FramelessWindowHint)
            window.setWidget(widget)
        else:
            # A tool whose content needs more room than its window scrolls; nothing is clipped.
            holder = QScrollArea()
            holder.setFrameShape(QFrame.Shape.NoFrame)
            holder.setWidgetResizable(True)
            holder.setWidget(widget)
            self._holders[tool_id] = holder
            if tool_id in self._scrolled:
                QTimer.singleShot(0, lambda t=tool_id: self._scroll_back(t))
            window.setWidget(holder)
            window.setStyle(self._frame_style)
            window.setMinimumSize(*tool.min_size)
            window.windowStateChanged.connect(self._on_window_state)
        window.setWindowTitle(title)
        window.setWindowIcon(icon)
        window.close_requested.connect(lambda t=tool_id: QTimer.singleShot(
            0, lambda: self.close_tool(t)))     # after the close event has returned
        self._mdi.addSubWindow(window)
        self._windows[tool_id] = window
        widget.setVisible(self._view == VIEW_WINDOWS or tool_id == self._current)
        window.show()
        bar = self._mdi.findChild(QTabBar)
        if bar is not None and bar.expanding():
            bar.setExpanding(False)          # tabs keep their own width, as in a tab widget
            bar.setDrawBase(False)           # the line under the tabs comes from the stylesheet

    def _note_scroll(self, tool_id: str, holder: QScrollArea):
        self._scrolled[tool_id] = (holder.horizontalScrollBar().value(),
                                   holder.verticalScrollBar().value())

    def _scroll_back(self, tool_id: str):
        """A window that is built again shows the part of its tool that it showed before."""
        holder, place = self._holders.get(tool_id), self._scrolled.pop(tool_id, None)
        if holder is not None and place is not None:
            holder.horizontalScrollBar().setValue(place[0])
            holder.verticalScrollBar().setValue(place[1])

    def _show(self, tool_id: str):
        if self._classic:
            self._tabs.setCurrentWidget(self._widgets[tool_id])
        else:
            window = self._windows[tool_id]
            if window.isMinimized():
                window.showNormal()
            self._mdi.setActiveSubWindow(window)
            # A tab fills the workspace. Qt maximises the next window only when the one it
            # replaces was maximised, and a closed tab is already gone by then.
            if self._view == VIEW_TABBED and not window.isMaximized():
                window.showMaximized()

    # ---- opening and closing ----
    def open(self, tool_id: str) -> QWidget:
        """Show a tool, opening it again if it was closed, and make it the open tool."""
        widget = self._widgets[tool_id]
        opened = not self._classic and tool_id in self._closed
        if opened:
            self._closed.discard(tool_id)
            if self._windowed():
                self._add_window(tool_id)
            else:
                self._rebuild()
        self.show_start_page(False)              # a tool that is asked for is shown
        self._show(tool_id)
        self._set_current(tool_id)
        self._bring_into_view(tool_id, opened)
        return widget

    def _add_window(self, tool_id: str):
        """Sub-window view: the window of one tool, without rebuilding the others."""
        self._remember_geometry()
        self._moving = True
        try:
            self._place(tool_id)
            # Registry order, as after a rebuild: tiling and the loops over windows follow it.
            self._windows = {t: self._windows[t] for t in self._widgets if t in self._windows}
            if tool_id in self._geometry:
                self._windows[tool_id].setGeometry(self._geometry[tool_id])
        finally:
            self._moving = False
        self.layout_changed.emit()
        self._timer.start()

    def _bring_into_view(self, tool_id: str, opened: bool = False):
        """A tool that is asked for is seen: in sub-window view, a window that lies outside
        the visible part of the workspace (below the fold, or where an earlier layout left
        it) is moved to a free cascade place inside it. A tool opened into an empty
        workspace goes to the top left corner, wherever it was last."""
        window = self._windows.get(tool_id)
        if window is None or not self._windowed() or window.isMaximized():
            return
        if not self._mdi.isVisible():
            return                                # nothing is on the screen to be seen
        area = self._mdi.viewport().rect()
        if area.width() < 50 or area.height() < 50:
            return                                # not laid out yet
        box = window.geometry()
        alone = opened and len(self._windows) == 1
        if area.contains(box) and not (alone and (box.x() or box.y())):
            return
        self._cascade_place(tool_id)
        self._geometry[tool_id] = window.geometry()

    def _cascade_place(self, tool_id: str):
        """Move a tool's window to a free cascade place inside the visible workspace."""
        window = self._windows[tool_id]
        area = self._mdi.viewport().rect()
        if area.width() < 50 or area.height() < 50:
            return
        box = window.geometry()
        min_w, min_h = TOOL_BY_ID[tool_id].min_size
        width = max(min_w, min(box.width(), area.width()))
        height = max(min_h, min(box.height(), area.height()))
        taken = {(w.x(), w.y()) for t, w in self._windows.items() if t != tool_id}
        step = _FlatWindowStyle.TITLE_HEIGHT
        x = y = 0
        while (x, y) in taken and x + width + step <= area.width() \
                and y + height + step <= area.height():
            x += step
            y += step
        window.setGeometry(QRect(x, y, width, height))
        window.raise_()

    def is_open(self, tool_id: str) -> bool:
        """Whether the tool has a tab or a window. The classic tab widget shows every tool."""
        return tool_id in self._widgets and (self._classic or tool_id not in self._closed)

    def open_ids(self) -> List[str]:
        return [t for t in self._widgets if self.is_open(t)]

    def can_close(self) -> bool:
        return not self._classic and not self._covered

    def close_tool(self, tool_id: str) -> bool:
        """Close a tool (not ``close``: that is the widget's own). The tool widget and what it
        shows are kept, and ``open`` brings it back. Returns whether a tool was closed."""
        if self._classic or not self.is_open(tool_id):
            return False
        self._closed.add(tool_id)
        follower = None
        if self._current == tool_id:
            ids = list(self._widgets)
            at = ids.index(tool_id)
            follower = next((t for t in ids[at + 1:] + ids[:at][::-1] if self.is_open(t)), None)
            self._current = None
            self.visibility_changed.emit(tool_id, False)
        self._remove(tool_id)       # only this window: the others stay as they are
        if follower is not None:
            self.open(follower)
        self.layout_changed.emit()
        return True

    def _remove(self, tool_id: str):
        """Take one tool out of the present presentation; its widget is kept, hidden."""
        window = self._windows.get(tool_id)
        if window is None:
            return
        if (not self._restoring and self._windowed()
                and not (window.isMaximized() or window.isMinimized())):
            self._geometry[tool_id] = window.geometry()
        self._moving = True
        try:
            widget = self._widgets[tool_id]
            holder = self._holders.pop(tool_id, None)
            if holder is not None:
                self._note_scroll(tool_id, holder)
                holder.takeWidget()
            window.setWidget(None)
            widget.setParent(self)
            widget.hide()
            if holder is not None:
                holder.deleteLater()
            del self._windows[tool_id]
            if self._maximized == tool_id:
                self._maximized = None
            self._mdi.removeSubWindow(window)
            window.deleteLater()
        finally:
            self._moving = False

    def close_all(self) -> int:
        """Close every open tool; returns how many were closed."""
        if self._classic:
            return 0
        closing = self.open_ids()
        if not closing:
            return 0
        self._closed.update(closing)
        if self._current is not None:
            before, self._current = self._current, None
            self.visibility_changed.emit(before, False)
        for tool_id in closing:
            self._remove(tool_id)
        self.layout_changed.emit()
        return len(closing)

    # ---- arranging (sub-window view) ----
    def can_arrange(self) -> bool:
        return self._windowed() and bool(self._windows) and not self._covered

    def tile(self):
        """Lay the open windows out in rows that fill the workspace. No window gets less than
        its minimum size: when they do not all fit, the rows are taller than the workspace and
        the workspace scrolls down."""
        if not self.can_arrange():
            return
        windows = [w for w in self._windows.values() if not w.isMinimized()]
        if not windows:
            return
        for window in windows:
            if window.isMaximized():
                window.showNormal()
        viewport = self._mdi.viewport().size()
        bar = self._mdi.verticalScrollBar()
        width = viewport.width() + (bar.width() if bar.isVisible() else 0)
        rows, heights = self._tile_rows(windows, width, viewport.height())
        if sum(heights) > viewport.height():           # a scroll bar will take some width
            width -= self.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent)
            rows, heights = self._tile_rows(windows, width, viewport.height())
        y = 0
        for row, height in zip(rows, heights):
            needed = sum(w.minimumWidth() for w in row)
            spare, x = max(0, width - needed), 0
            for index, window in enumerate(row):
                share = (width - x if index == len(row) - 1 and spare
                         else window.minimumWidth() + spare * window.minimumWidth() // needed)
                window.setGeometry(QRect(x, y, share, height))
                x += share
            y += height
        self._note_arrangement(self.tile)

    @staticmethod
    def _tile_rows(windows, width: int, height: int):
        """Windows packed into rows by their minimum widths, about as many rows as columns."""
        per_row = math.ceil(math.sqrt(len(windows)))
        rows, row, used = [], [], 0
        for window in windows:
            if row and (used + window.minimumWidth() > width or len(row) >= per_row):
                rows.append(row)
                row, used = [], 0
            row.append(window)
            used += window.minimumWidth()
        rows.append(row)
        share = height // len(rows)
        return rows, [max(share, max(w.minimumHeight() for w in r)) for r in rows]

    def cascade(self):
        if self.can_arrange():
            self._mdi.cascadeSubWindows()
            self._arrangement = None

    def _places(self) -> Dict[str, QRect]:
        return {t: QRect(w.geometry()) for t, w in self._windows.items()
                if not (w.isMinimized() or w.isMaximized())}

    def _note_arrangement(self, again):
        self._arrangement = (again, self._places())

    def _follow_size(self):
        """Arrange again after the workspace changed size, unless the user moved, opened or
        closed a window since."""
        if self._arrangement is None or not self.can_arrange():
            return
        again, places = self._arrangement
        if self._places() != places:
            self._arrangement = None
            return
        again()

    def arrange_width(self) -> int:
        """The width there is for windows side by side."""
        return self._area().width()

    def _area(self) -> QSize:
        """The workspace without tab bar and scroll bars: what windows can fill."""
        frame = 2 * self._mdi.frameWidth()
        return self._mdi.size() - QSize(frame, frame)

    # ---- presets: the layouts of common work ----
    def last_specialized(self) -> str:
        return self._last_specialized

    def preset_tools(self, preset_id: str) -> Tuple[str, Tuple[str, ...]]:
        """``(left, right column)`` of a preset, for the height there is now."""
        preset = PRESET_BY_ID[preset_id]
        right = tuple(t or self._last_specialized for t in preset.right)
        height = self._area().height()
        while len(right) > 1 and sum(TOOL_BY_ID[t].min_size[1] for t in right) > height:
            right = right[:-1]
        return preset.left, right

    def preset_width(self, preset_id: str) -> int:
        """The width at which the tools of a preset stand side by side."""
        left, right = self.preset_tools(preset_id)
        return (TOOL_BY_ID[left].min_size[0]
                + max((TOOL_BY_ID[t].min_size[0] for t in right), default=0))

    def apply_preset(self, preset_id: str) -> bool:
        """Open the tools of a preset, side by side, and close the others; what those show is
        kept, as with ``close_tool``. Returns whether it was applied."""
        if self._classic or self._covered:
            return False
        left, right = self.preset_tools(preset_id)
        wanted = [t for t in (left, *right) if t in self._widgets]
        if self._windowed():
            for tool_id in self.open_ids():
                if tool_id not in wanted:
                    self._closed.add(tool_id)
                    self._remove(tool_id)
            for tool_id in wanted:
                if tool_id in self._closed:
                    self._closed.discard(tool_id)
                    self._add_window(tool_id)
        else:
            self._closed = {t for t in self._widgets if t not in wanted}
            self.set_view(VIEW_WINDOWS)
        if self._current is not None and self._current not in wanted:
            before, self._current = self._current, None
            self.visibility_changed.emit(before, False)
        self._arrange_columns(left, right)
        self._show(left)                # not ``open``: it may move a window that was just placed
        self._set_current(left)
        return True

    def _arrange_columns(self, left: str, right: Tuple[str, ...]):
        """``left`` over the whole height with the larger share of the width, the others under
        each other beside it. Too narrow for that, the windows are tiled."""
        if any(t not in self._windows for t in (left, *right)):
            return
        for window in self._windows.values():
            if window.isMaximized() or window.isMinimized():
                window.showNormal()
        area = self._area()
        need_left = self._windows[left].minimumWidth()
        need_right = max((self._windows[t].minimumWidth() for t in right), default=0)
        if need_left + need_right > area.width():
            self.tile()
        else:
            split = area.width()
            if right:
                split = min(max(need_left, round(area.width() * LEFT_SHARE)),
                            area.width() - need_right)
            self._windows[left].setGeometry(QRect(0, 0, split, area.height()))
            y = 0
            for index, tool_id in enumerate(right):
                height = (area.height() - y) // (len(right) - index)
                self._windows[tool_id].setGeometry(
                    QRect(split, y, area.width() - split, height))
                y += height
        self._note_arrangement(lambda: self._arrange_columns(left, right))

    # ---- what is on the screen ----
    def is_visible(self, tool_id: str) -> bool:
        """Whether the tool is on the screen: it is open, its window is not minimised and,
        where the tools are tabs, it is the open one. The start page covers every tool."""
        if self._covered:
            return False
        if self._classic:
            return self._current == tool_id
        window = self._windows.get(tool_id)
        if window is None or window.isHidden() or window.isMinimized():
            return False
        if self._view == VIEW_TABBED:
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
        """Redraw a visible tool whose data changed: the open tool now, any other visible one
        in a later turn of the event loop, one at a time, so the window stays responsive."""
        waiting = [t for t in self._widgets if t in self._dirty and self.is_visible(t)]
        if not waiting:
            return
        tool_id = self._current if self._current in waiting else waiting[0]
        self._dirty.discard(tool_id)
        self._widgets[tool_id].update_display()
        if len(waiting) > 1:
            self._timer.start()

    def _on_window_state(self, *_):
        # A minimised tool that is restored is on the screen again: redraw it if its data
        # changed. Restoring the active window activates nothing, so no other signal comes.
        self._timer.start()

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
            if tool_id in TOOL_BY_ID and TOOL_BY_ID[tool_id].group == "specialized":
                self._last_specialized = tool_id
            if before is not None:
                self.visibility_changed.emit(before, False)
            if tool_id is not None:
                self.visibility_changed.emit(tool_id, True)
            self._hide_covered_tools()
            self._drop_activation_focus(tool_id)
            self.layout_changed.emit()
        self.refresh_visible()

    def _hide_covered_tools(self):
        """In tabbed view every sub-window stays shown under the open one, and Qt repaints all
        of them. Only the open tool's widget is kept visible, as in a tab widget. In sub-window
        view every open tool is shown."""
        if self._classic:
            return
        tabbed = self._view == VIEW_TABBED
        for tool_id, widget in self._widgets.items():
            if tool_id in self._windows:
                widget.setVisible(not tabbed or tool_id == self._current)

    def _drop_activation_focus(self, tool_id: Optional[str]):
        """A sub-window gives the keyboard focus to its first input when it is activated. With
        tabs the user only chose a tab, so the focus is taken back: typing must not edit a
        value by accident."""
        window = self._windows.get(tool_id)
        if window is None or self._classic or self._view != VIEW_TABBED:
            return
        focused = QApplication.focusWidget()
        if focused is not None and window.isAncestorOf(focused):
            focused.clearFocus()
