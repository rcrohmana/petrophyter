"""
Interactive Log Plot Widget for Petrophyter PyQt v1.2
Multi-track log display with zoom, pan, and crosshair features.
Uses pyqtgraph for better interactivity than Matplotlib.
"""

import time
from dataclasses import replace

import numpy as np
import pandas as pd
from PyQt6.QtWidgets import (
    QApplication,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QFrame,
    QLabel,
    QCheckBox,
    QScrollArea,
    QScrollBar,
)
from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFontMetricsF, QPen

from themes.colors import get_plot_chrome, get_plot_color, get_rock_type_color
from themes.helpers import set_status
from themes.icon_loader import get_icon
from themes.tokens import PLOT_COLORS, SPACING as SP

from . import track_specs as ts
from . import track_templates as tt
from .lrlc_pickett import forward_wheel_to_scroll
from .section import QWIDGETSIZE_MAX, ReadoutLabel, subsection_label
from .lod import buckets_for, covered_window, envelope, rises
from ..rendering import rendering
from modules.bulk_volume import ORDER as BULK_ORDER, bulk_volumes

try:
    import pyqtgraph as pg

    from .log_fills import MEAN, REACH, BandItem

    HAS_PYQTGRAPH = True
except Exception as e:
    print(f"Warning: Failed to import pyqtgraph: {e}")
    HAS_PYQTGRAPH = False
    pg = None


def _guard_gl_paint():
    """Report an OpenGL error raised while a curve is drawn, instead of an empty track.

    pyqtgraph catches an exception in a paint call and only prints it, so a curve that fails
    in OpenGL is silently missing. Here the failure is handed to ``rendering().fall_back``,
    which switches the session to software drawing.
    """
    original = pg.PlotCurveItem.paintGL
    if getattr(original, "_petrophyter_guard", False):
        return

    def paintGL(self, painter, option, widget):
        try:
            return original(self, painter, option, widget)
        except Exception as error:
            try:
                painter.endNativePainting()
            except Exception:
                pass
            reason = type(error).__name__
            QTimer.singleShot(0, lambda: rendering().fall_back(reason))

    paintGL._petrophyter_guard = True
    pg.PlotCurveItem.paintGL = paintGL


if HAS_PYQTGRAPH:
    from .track_header import FILL, LINE, MARKER, HeaderRow, TrackHeader

    _guard_gl_paint()

    class _Extent(pg.GraphicsObject):
        """Draws nothing; tells a track's auto-range how far its full curves reach."""

        def __init__(self, x_low, x_high, y_low, y_high):
            super().__init__()
            self._bounds = ((x_low, x_high), (y_low, y_high))
            self.setFlag(self.GraphicsItemFlag.ItemHasNoContents, True)

        def dataBounds(self, axis, frac=1.0, orthoRange=None):
            return self._bounds[axis]

        def pixelPadding(self):
            return 0

        def boundingRect(self):
            from PyQt6.QtCore import QRectF

            (x0, x1), (y0, y1) = self._bounds
            return QRectF(x0, y0, x1 - x0, y1 - y0)

        def paint(self, *args):
            pass

    class LogView(pg.GraphicsLayoutWidget):
        """The log's view: the wheel and the keys move along the well, Ctrl+wheel zooms the
        depth. With the whole well in view there is nowhere to go, and they scroll the page."""

        moved = pyqtSignal(float)    # by this share of the visible depths, down the well
        ended = pyqtSignal(bool)     # to the end of the well (True) or its top

        WHEEL_SHARE = 0.15           # of the visible depths, for one click of the wheel
        KEYS = {Qt.Key.Key_Up: -0.05, Qt.Key.Key_Down: 0.05,
                Qt.Key.Key_PageUp: -0.9, Qt.Key.Key_PageDown: 0.9}
        ENDS = {Qt.Key.Key_Home: False, Qt.Key.Key_End: True}

        def __init__(self):
            super().__init__()
            self.can_move = False

        def wheelEvent(self, event):                     # noqa: N802 (Qt name)
            if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                # pyqtgraph zooms about the pointer as of the last paint: right after a move it
                # would jump back to the depths that were there before.
                for item in self.ci.items:
                    if isinstance(item, pg.PlotItem):
                        item.getViewBox().updateMatrix()
                super().wheelEvent(event)
                event.accept()
            elif self.can_move and event.angleDelta().y():
                self.moved.emit(-event.angleDelta().y() / 120.0 * self.WHEEL_SHARE)
                event.accept()
            elif not forward_wheel_to_scroll(self, event):
                event.ignore()

        def keyPressEvent(self, event):                  # noqa: N802 (Qt name)
            if self.can_move and event.key() in self.KEYS:
                self.moved.emit(self.KEYS[event.key()])
            elif self.can_move and event.key() in self.ENDS:
                self.ended.emit(self.ENDS[event.key()])
            else:
                super().keyPressEvent(event)

    class RealValueAxis(pg.AxisItem):
        """Axis of a normalised track whose ticks read in real curve values.

        The curves are plotted on a 0-1 display range for speed; ``set_real_ticks``
        gives the axis the ``(position, label)`` pairs of the real scale (for a
        log track 0.1, 1, 10, 100, 1000). With no ticks set it behaves like a
        normal axis.
        """

        TICK_GAP = 6     # px kept free between two tick labels

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._real_ticks = None
            self._labelled = None       # positions that get a label (None: all of them)

        def set_real_ticks(self, ticks):
            self._real_ticks = sorted(ticks) if ticks else None
            self._labelled = None
            self.picture = None
            self.update()

        def labelled_ticks(self):
            """The positions whose label is drawn at the present width."""
            if self._labelled is None:
                return [p for p, _ in self.real_ticks()]
            return sorted(self._labelled)

        def _spaced(self, ticks, span, size):
            """The positions that get a label: every n-th tick, n the smallest for which two
            neighbouring labels do not touch (0.1, 10, 1000 on a narrow log track). The tick
            marks and the grid lines all stay."""
            if self.orientation not in ("top", "bottom") or span <= 0 or size <= 0:
                return None
            metrics = QFontMetricsF(self.style.get("tickFont") or QApplication.font())
            widths = [metrics.horizontalAdvance(text) for _, text in ticks]
            for step in range(1, len(ticks) + 1):
                kept = range(0, len(ticks), step)
                if all((ticks[b][0] - ticks[a][0]) * size / span
                       >= (widths[a] + widths[b]) / 2 + self.TICK_GAP
                       for a, b in zip(kept, kept[1:])):
                    return {ticks[i][0] for i in kept}
            return None

        def real_ticks(self):
            return list(self._real_ticks) if self._real_ticks else []

        def tickValues(self, minVal, maxVal, size):
            if self._real_ticks is None:
                return super().tickValues(minVal, maxVal, size)
            lo, hi = min(minVal, maxVal), max(minVal, maxVal)
            eps = 1e-9
            shown = [(p, text) for p, text in self._real_ticks if lo - eps <= p <= hi + eps]
            self._labelled = self._spaced(shown, hi - lo, size)
            return [(1.0, [p for p, _ in shown])]

        def tickStrings(self, values, scale, spacing):
            if self._real_ticks is None:
                return super().tickStrings(values, scale, spacing)
            labels = []
            for v in values:
                text = ""
                for pos, label in self._real_ticks:
                    if abs(pos - v) < 1e-6:
                        if self._labelled is None or pos in self._labelled:
                            text = label
                        break
                labels.append(text)
            return labels

else:  # pragma: no cover - pyqtgraph missing
    RealValueAxis = None


FIRST_BUCKETS = 1024       # of a band until the height of the track is known
FILL_ALPHA = 120           # of the fills between two curves: the curves and grid stay visible
# The layers of the Bulk Volume track: volume -> (label, colour)
BULK_LAYERS = {
    "hydrocarbon": ("Hydrocarbon", "BV_HYDROCARBON"),
    "free_water": ("Free water", "BV_FREE_WATER"),
    "bound_water": ("Bound water", "BV_BOUND_WATER"),
    "matrix": ("Matrix", "BV_MATRIX"),
    "clay": ("Shale/Clay", "BV_CLAY"),
}


def _band_brush(color_key: str, opaque: bool):
    color = pg.mkColor(get_plot_color(color_key))
    color.setAlpha(255 if opaque else FILL_ALPHA)
    return pg.mkBrush(color)


# Deprecated module aliases retained for callers that imported these names.
_THEME_BG = get_plot_chrome("light")["figure"]
_THEME_GRID = get_plot_chrome("light")["grid"]

# Compatibility mapping for theme-invariant curve colors. RT is resolved at
# configuration/refresh time because dark mode intentionally overrides it.
CURVE_COLORS = {
    name: get_plot_color(name, "light")
    for name in (
        "GR", "VSH", "RHOB", "NPHI", "DT", "PHIE", "PHID", "PHIN",
        "PHIT", "SW", "PERM", "PAY", "HCPV_FRAC", "dHCPV", "HCPV_CUM",
        "dHCPV_NET_PAY", "HCPV_CUM_NET_PAY", "dHCPV_NET_RES",
        "HCPV_CUM_NET_RES",
    )
}


def _selection_brush():
    """Translucent depth-region brush derived from the theme selection token."""
    color = QColor(get_plot_chrome()["selection"])
    color.setAlpha(50)
    return pg.mkBrush(color)


def _current_curve_color(curve_name: str) -> str:
    """Resolve a curve color against the current theme at draw time."""
    if curve_name not in PLOT_COLORS:
        return get_plot_color("SW_DEFAULT")
    return get_plot_color(curve_name)


def _curve_pen(curve_name: str, dashed: bool = False):
    style = Qt.PenStyle.DashLine if dashed else Qt.PenStyle.SolidLine
    return pg.mkPen(_current_curve_color(curve_name), width=1.5, style=style)


class InteractiveLogPlot(QWidget):
    """
    Interactive multi-track log display using pyqtgraph.

    Features:
    - Multiple synchronized tracks sharing Y-axis (depth), with one depth track at the left
    - A header above each track: its curves with their unit, line and scale
    - The tracks of a template (``track_templates``); Standard Evaluation by default
    - Fills between curves, and bulk volumes as a stack
    - Core plugs on the porosity and permeability tracks
    - Tracks and curves that can be hidden
    - Along the well with the scroll bar, wheel, drag and keys; Ctrl+wheel zooms the depth.
      The horizontal scales stay
    - Crosshair cursor with depth/value readout
    - Region depth selection (interval picking)
    - Formation tops overlay
    - Inverted Y-axis (depth increases downward)
    """

    depth_changed = pyqtSignal(float, float)  # (top, bottom)
    depth_region_changed = pyqtSignal(
        float, float
    )  # (top, bottom) from region selection
    cursor_moved = pyqtSignal(float, dict)  # (depth, {curve: value})
    resized = pyqtSignal()  # the depth axis has another height on the screen
    visibility_changed = pyqtSignal()  # a track or curve was hidden or shown

    # Kind of core plug -> (content of its track, track spec, curve whose scale it uses,
    # label, unit)
    CORE_KINDS = {
        "porosity": ("porosity", "porosity", "PHIE", "Core porosity (v/v)", "v/v"),
        "permeability": ("resistivity", "permeability", "PERM_TIMUR", "Core perm (mD)", "mD"),
    }
    CORE_COLORS = {"porosity": "CORE_POR", "permeability": "CORE_PERM"}
    BAR_STEPS = 100      # steps of the depth scroll bar in one foot
    CORE_REACH_PX = 6    # the readout names a plug this near to the pointer
    # Places in Standard Evaluation. In another template ask ``self.template.index_of``.
    RT_TRACK = tt.STANDARD.index_of("rock_type")
    HCPV_TRACK = tt.STANDARD.index_of("hcpv")
    RESID_TRACK = tt.STANDARD.index_of("shf_residual")

    def __init__(self, n_tracks: int = 6, parent=None):
        super().__init__(parent)
        # Standard Evaluation, or its first ``n_tracks`` tracks.
        self.template = replace(tt.STANDARD, tracks=tt.STANDARD.tracks[:n_tracks])
        self.plot_widgets = []  # the curve tracks; the depth track is not one of them
        self.depth_track = None  # owns the depth axis: every curve track follows it
        self.headers = []  # the header above each curve track
        self.depth_header = None
        self._present = []  # per track, whether the results have something for it
        # Template id -> (ids of hidden tracks, names of hidden curves and fills). Hidden by
        # the user; kept from one well to the next, and each template has its own.
        self._hidden = {}
        self._track_of = {}  # curve name -> track index
        self._name_of = {}  # a curve that is on a second track: its own key -> its name
        self._bands = {}  # fill key -> band of a track, see _add_band
        self._bulk_cut = 0  # samples whose Vsh was cut to fit the Bulk Volume track
        self._scales = {}  # curve name -> (low, high, scale, x is the value itself)
        self._rock_rows = []  # (label, colour) of the rock types drawn
        self._extents = []  # (track, item) telling auto-range how far the curves reach
        self._depth_limits = None
        self._view_limits = None  # the depths the view can reach
        self._core = {}  # kind -> (depths, values, log values, log curve name)
        self._core_items = {}
        self._tops = []  # what set_formation_tops was given, as a list
        self._names_plot = None  # the track the formation names are on
        self.curves_data = {}
        self.curve_items = {}
        self.curve_units = {}  # curve name -> unit, for the crosshair readout
        self.curve_labels = {}  # curve name -> legend label
        self._dashed = set()  # curves drawn dashed (non-primary Sw)
        self.crosshairs = []
        self.depth_region = None  # LinearRegionItem for selection
        self.formation_lines = []  # InfiniteLine items for tops
        self.formation_labels = []  # TextItem items for tops
        self._depth_array = None  # Cached sorted depth array for fast lookup
        self._updating_region = False  # Guard for bi-directional sync
        self._last_mouse_update = 0  # Timestamp for throttling mouse updates
        self._mouse_throttle_ms = 33  # ~30 FPS limit (33ms between updates)
        self._chrome = get_plot_chrome()
        # Rock Type track (the seventh); shown only when the results carry ROCK_TYPE.
        self.rt_margin_min = 0.05  # bands with RT_MARGIN below this are drawn faded
        self.rt_count = None  # number of rock types in the definitions (ramp spacing)
        self._rt_source = None  # (depth, source text array) for the crosshair readout
        self._full = {}  # curve name -> (drawn values, depth) at full resolution
        self._widths = {}  # curve name -> pen width as specified
        self._plot_depth = np.array([])  # the depths of the drawn frame
        self._depth_span = 0.0
        self._depth_rises = False
        self._lod_state = None  # (buckets, covered low, covered high, span) of what is drawn
        self._home_x = []  # per track, the X range as drawn (None: it follows the data)
        self._color_keys = {}  # curve name -> theme colour it is drawn in
        self._fills = {}  # shaded flag -> (curve item, fill, zero line under the fill)
        self._resid_zero = None

        self._setup_ui()
        self.refresh_theme()

    def _setup_ui(self):
        """Setup the UI layout."""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(SP["xs"], SP["xs"], SP["xs"], SP["xs"])
        layout.setSpacing(SP["xxs"])  # Reduce spacing between widgets

        if not HAS_PYQTGRAPH:
            # Fallback if pyqtgraph not installed
            fallback_label = QLabel(
                "pyqtgraph not installed.\n"
                "Install with: pip install pyqtgraph\n"
                "Using static plots instead."
            )
            fallback_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            set_status(fallback_label, "warning")
            layout.addWidget(fallback_label)
            return

        # With an OpenGL viewport, pyqtgraph draws curves through its own OpenGL path only
        # when this option is on; with a plain viewport the option changes nothing.
        # Views start with a plain viewport; set_gpu gives this one an OpenGL viewport.
        pg.setConfigOptions(useOpenGL=False, enableExperimental=True)

        # =====================================================================
        # PLOT AREA
        # =====================================================================
        self.graphics_layout = LogView()
        self.graphics_layout.moved.connect(self.scroll_depth)
        self.graphics_layout.ended.connect(self._scroll_to_end)
        self._gpu = False
        self._lod_timer = QTimer(self)
        self._lod_timer.setSingleShot(True)
        self._lod_timer.setInterval(0)
        self._lod_timer.timeout.connect(self._apply_lod)
        self.set_gpu(rendering().use_gpu())
        rendering().changed.connect(self.set_gpu)
        self.graphics_layout.setBackground(self._chrome["figure"])
        self.graphics_layout.ci.layout.setContentsMargins(0, 0, 0, 0)
        # Where the view is along the well, beside the log it moves
        self.depth_bar = QScrollBar(Qt.Orientation.Vertical)
        self.depth_bar.setToolTip("Move along the well")
        self.depth_bar.setEnabled(False)
        self.depth_bar.valueChanged.connect(self._on_bar_moved)
        self._syncing_bar = False
        view_row = QHBoxLayout()
        view_row.setSpacing(SP["xxs"])
        view_row.addWidget(self.graphics_layout, stretch=1)
        view_row.addWidget(self.depth_bar)
        layout.addLayout(view_row, stretch=1)

        # Create tracks
        self._create_tracks()

        # =====================================================================
        # CONTROLS BAR
        # =====================================================================
        controls = QFrame()
        controls_layout = QHBoxLayout(controls)
        controls_layout.setContentsMargins(SP["xxs"], SP["xxs"], SP["xxs"], SP["xxs"])

        # Depth readout
        self.depth_label = subsection_label("Depth: -")
        self.depth_label.setMinimumWidth(120)
        controls_layout.addWidget(self.depth_label)

        # Value readout
        self.value_label = ReadoutLabel()
        controls_layout.addWidget(self.value_label, stretch=1)

        # Reset view button
        from PyQt6.QtWidgets import QPushButton

        self.reset_btn = QPushButton("Reset View")
        self.reset_btn.setIcon(get_icon("refresh-cw"))
        self.reset_btn.clicked.connect(self.reset_view)
        controls_layout.addWidget(self.reset_btn)

        layout.addWidget(controls)

    def set_gpu(self, gpu: bool):
        """Draw through OpenGL or with the raster painter. Curves are antialiased only on the
        GPU: in software, smooth 1.5 px lines cost about ten times as much as plain ones."""
        gpu = bool(gpu)
        if gpu != self._gpu:
            self._gpu = gpu
            self.graphics_layout.useOpenGL(gpu)         # a new viewport
        self.graphics_layout.setAntialiasing(gpu)
        self._fit_pens()
        self.graphics_layout.viewport().update()

    def _fit_pens(self):
        """Curve lines for the drawing mode: as specified and smooth on the GPU; one pixel
        wide and not smoothed in software, where wider or smooth lines cost several times
        as much."""
        for name in self._full:
            item = self.curve_items.get(name)
            if item is None:
                continue
            pen = pg.mkPen(item.opts["pen"])
            pen.setWidthF(self._widths.get(name, 1.5) if self._gpu else 1.0)
            item.opts["antialias"] = self._gpu
            item.setPen(pen)

    def uses_gpu(self) -> bool:
        return self._gpu

    def _schedule_lod(self, *_):
        self._lod_timer.start()

    def _apply_lod(self):
        """Draw each curve with the samples near the visible depths, and no more points than
        the track can show at this zoom. The full curves stay in ``_full``; the readout under
        the pointer reads ``curves_data``, so it is exact at any zoom."""
        if not (self._full or self._bands) or not self.plot_widgets:
            return
        box = self.depth_track.getViewBox()
        low, high = sorted(box.viewRange()[1])
        rows = max(1, int(box.height()))
        if self._depth_rises:
            depth = self._plot_depth
            start, stop, covered_low, covered_high = covered_window(depth, low, high)
            drawn_span = float(depth[stop - 1] - depth[start]) if stop - start > 1 else 0.0
            fraction = (high - low) / drawn_span if drawn_span > 0 else 1.0
            buckets = buckets_for(rows, fraction)          # over the samples that are drawn
        else:
            start, stop, covered_low, covered_high = 0, None, -np.inf, np.inf
            fraction = (high - low) / self._depth_span if self._depth_span > 0 else 1.0
            buckets = buckets_for(rows, fraction)
        drawn = self._lod_state
        if (drawn is not None and drawn[0] == buckets and drawn[1] <= low and high <= drawn[2]
                and (high - low) * 2 > drawn[3]):
            return                                         # still inside what is drawn
        self._lod_state = (buckets, covered_low, covered_high, high - low)
        for name, (values, depth) in self._full.items():
            item = self.curve_items.get(name)
            if item is None:
                continue
            drawn_values, drawn_depth = envelope(values[start:stop], depth[start:stop], buckets)
            item.setData(drawn_values, drawn_depth)
            if name in self._fills:            # the fill's other edge has the same depths
                self._fills[name][2].setData(np.zeros_like(drawn_depth), drawn_depth)
        for band in self._bands.values():      # on the same samples as the curves
            band["item"].set_band(band["left"][start:stop], band["right"][start:stop],
                                  band["depth"][start:stop], buckets)

    def refresh_theme(self):
        """Apply theme-aware plot chrome while keeping curve colors stable."""
        self._chrome = get_plot_chrome()
        if hasattr(self, "reset_btn"):  # refresh_theme also runs during __init__
            self.reset_btn.setIcon(get_icon("refresh-cw"))
        if not HAS_PYQTGRAPH or not self.plot_widgets:
            return

        self.graphics_layout.setBackground(self._chrome["figure"])
        for plot in [self.depth_track, *self.plot_widgets]:
            plot.getViewBox().setBackgroundColor(self._chrome["axes"])
            for axis_name in ("left", "bottom", "top", "right"):
                axis = plot.getAxis(axis_name)
                axis.setPen(pg.mkPen(self._chrome["spine"]))
                axis.setTextPen(pg.mkPen(self._chrome["text"]))
        for line in self.formation_lines:
            line.setPen(
                pg.mkPen(
                    get_plot_color("FORMATION_TOP"),
                    width=2,
                    style=Qt.PenStyle.DashLine,
                )
            )
        for label in self.formation_labels:
            label.setColor(get_plot_color("FORMATION_TOP"))
        self._depth_cross.setPen(self._cross_pen(dashed=True))
        for v_line, h_line in self.crosshairs:
            v_line.setPen(pg.mkPen(self._chrome["crosshair"], width=1))
            h_line.setPen(
                pg.mkPen(
                    self._chrome["crosshair"], width=1, style=Qt.PenStyle.DashLine
                )
            )
        if self.depth_region is not None:
            self.depth_region.setBrush(_selection_brush())
        for curve_name, key in self._color_keys.items():
            curve_item = self.curve_items.get(curve_name)
            if curve_item is None:
                continue
            color = pg.mkColor(get_plot_color(key))
            pen = pg.mkPen(curve_item.opts["pen"])         # keeps its width and dashes
            pen.setColor(color)
            curve_item.setPen(pen)
            if curve_name in self._fills:
                color.setAlpha(90)
                self._fills[curve_name][1].setBrush(pg.mkBrush(color))
        for band in self._bands.values():
            band["item"].set_brush(_band_brush(band["color"], band["layer"]))
        if self._resid_zero is not None:
            self._resid_zero.setPen(pg.mkPen(self._chrome["crosshair"], width=1))
        self._fit_pens()
        self._draw_core_points()
        self._refresh_headers()

    def _cross_pen(self, dashed: bool = False):
        style = Qt.PenStyle.DashLine if dashed else Qt.PenStyle.SolidLine
        return pg.mkPen(self._chrome["crosshair"], width=1, style=style)

    def _add_plot(self, column: int):
        """A plot in the track row whose plot area is as high as that of every other track:
        its scale axes have a fixed height, and the header above it carries the names."""
        plot = self.graphics_layout.addPlot(
            row=1, col=column,
            axisItems={"bottom": RealValueAxis("bottom"), "top": RealValueAxis("top")},
        )
        height = QFontMetricsF(QApplication.font()).height() + SP["xs"]
        for side in ("bottom", "top"):
            plot.getAxis(side).setHeight(height)
        plot.hideAxis("top")
        plot.showGrid(x=True, y=True, alpha=0.3)
        plot.invertY(True)                             # depth increases downward
        plot.getViewBox().setBackgroundColor(self._chrome["axes"])
        return plot

    def _create_depth_track(self):
        """The depth scale, once for all tracks, with the draggable depth interval beside it.
        It is always shown, so the depths and the zoom do not depend on any curve track."""
        plot = self._add_plot(0)
        axis_width = QFontMetricsF(QApplication.font()).horizontalAdvance("00000.00") + SP["sm"]
        plot.getAxis("left").setWidth(axis_width)
        plot.getAxis("bottom").setTicks([[]])
        plot.getAxis("top").setTicks([[]])
        plot.setMouseEnabled(x=False, y=True)
        plot.setMenuEnabled(False)
        plot.hideButtons()
        plot.setXRange(0, 1, padding=0)
        self.graphics_layout.ci.layout.setColumnFixedWidth(0, axis_width + SP["xl"])
        self._depth_cross = pg.InfiniteLine(angle=0, movable=False,
                                            pen=self._cross_pen(dashed=True))
        plot.addItem(self._depth_cross, ignoreBounds=True)

        self.depth_region = pg.LinearRegionItem(
            orientation="horizontal", brush=_selection_brush(), movable=True)
        # Its edges pick the interval; a drag between them moves the log, as on every track.
        self.depth_region.setMovable(False)
        for line in self.depth_region.lines:
            line.setMovable(True)
            line.setCursor(Qt.CursorShape.SizeVerCursor)
        self.depth_region.setZValue(-10)
        # ignoreBounds: the default [0, 1] region must not pull auto-range to depth 0
        plot.addItem(self.depth_region, ignoreBounds=True)
        self.depth_region.sigRegionChanged.connect(self._on_region_changed)

        # Bound methods, not lambdas: a lambda holding ``self`` makes a reference cycle with
        # the view, and the collector then clears the plot items in an order Qt does not
        # survive quietly.
        box = plot.getViewBox()
        box.sigRangeChanged.connect(self._on_view_range_changed)
        box.sigRangeChanged.connect(self._schedule_lod)
        box.sigRangeChanged.connect(self._sync_bar)
        box.sigResized.connect(self._schedule_lod)
        box.sigResized.connect(self._on_box_resized)
        self.depth_track = plot
        self.depth_header = TrackHeader("Depth")
        self.depth_header.set_rows([HeaderRow("MD (ft)", QColor(Qt.GlobalColor.transparent))])
        self.graphics_layout.addItem(self.depth_header, row=0, col=0)

    def _create_tracks(self):
        """Create the depth track, then the curve tracks, each under its header."""
        if not HAS_PYQTGRAPH:
            return

        self._create_depth_track()
        self.plot_widgets = []
        self._fit_tracks_to_template()

        # Connect mouse move signal ONCE (not per track) - critical for performance
        self.graphics_layout.scene().sigMouseMoved.connect(self._on_mouse_moved)

    def _add_track(self):
        """One more curve track at the right, under an empty header."""
        column = len(self.plot_widgets) + 1
        plot = self._add_plot(column)
        # The depth grid stays; the depth values are on the depth track only.
        plot.getAxis("left").setStyle(showValues=False)
        plot.getAxis("left").setWidth(1)
        plot.setYLink(self.depth_track)
        plot.setMouseEnabled(x=False, y=True)      # a log is read at a fixed scale
        plot.getViewBox().sigXRangeChanged.connect(self._on_x_range_changed)
        for name in ("left", "bottom", "top", "right"):
            plot.getAxis(name).setPen(pg.mkPen(self._chrome["spine"]))
            plot.getAxis(name).setTextPen(pg.mkPen(self._chrome["text"]))

        v_line = pg.InfiniteLine(angle=90, movable=False, pen=self._cross_pen())
        h_line = pg.InfiniteLine(angle=0, movable=False, pen=self._cross_pen(dashed=True))
        plot.addItem(v_line, ignoreBounds=True)
        plot.addItem(h_line, ignoreBounds=True)
        self.crosshairs.append((v_line, h_line))

        header = TrackHeader("")
        self.graphics_layout.addItem(header, row=0, col=column)
        self.headers.append(header)
        self.plot_widgets.append(plot)
        self._present.append(False)

    def _fit_tracks_to_template(self):
        """A plot for each track of the template. Plots are added when there are too few and
        left hidden when there are too many: taking a plot out of a live view is not safe."""
        tracks = self.template.tracks
        while len(self.plot_widgets) < len(tracks):
            self._add_track()
        for i, header in enumerate(self.headers):
            header.set_title(tracks[i].title if i < len(tracks) else "")
            # Until results with ROCK_TYPE or SW_SHF_RESID are plotted, those have no track
            self._present[i] = (i < len(tracks)
                                and tracks[i].content not in ("rock_type", "shf_residual"))
        self._show_present_tracks()
        self._refresh_headers()

    def set_template(self, template):
        """Show the tracks of ``template``. The log is empty until ``plot_curves``; what was
        hidden in a template is hidden again when it comes back."""
        if template == self.template or not HAS_PYQTGRAPH:
            return
        self.clear()
        self.template = template
        self._fit_tracks_to_template()

    def _content(self, track: int) -> str:
        tracks = self.template.tracks
        return tracks[track].content if track < len(tracks) else ""

    def _core_track(self, kind: str):
        """The track a kind of core plug is drawn on, or None in this template."""
        return self.template.index_of(self.CORE_KINDS[kind][0])

    def has_core_track(self) -> bool:
        return any(self._core_track(kind) is not None for kind in self.CORE_KINDS)

    @property
    def _hidden_tracks(self) -> set:
        """The ids of the tracks hidden in this template."""
        return self._hidden.setdefault(self.template.id, (set(), set()))[0]

    @property
    def _hidden_curves(self) -> set:
        return self._hidden.setdefault(self.template.id, (set(), set()))[1]

    # ---- headers --------------------------------------------------------------------------
    def _on_x_range_changed(self, *_):
        self._refresh_headers()

    def _edge_texts(self, track: int, name: str) -> tuple:
        """The curve's values at the left and right edge of its track, as the track is now."""
        low, high, scale, raw = self._scales[name]
        view = self.plot_widgets[track].getViewBox().viewRange()[0]
        home = self._home_x[track] if track < len(self._home_x) else None
        if low is not None and (home is None or np.allclose(view, home, atol=1e-6)):
            return ts.format_value(low), ts.format_value(high)
        if raw:
            edges = [10.0 ** x if scale == "log" else x for x in view]
        else:
            edges = [ts.denormalize(x, low, high, scale) for x in view]
        return tuple(f"{edge:.3g}" for edge in edges)

    def _header_rows(self, track: int) -> list:
        rows = []
        content = self._content(track)
        if content == tt.CURVES and self._depth_limits and track not in self._track_of.values():
            return [HeaderRow("No curves in this well", QColor(Qt.GlobalColor.transparent))]
        for name, item in self.curve_items.items():
            if self._track_of.get(name) != track or name in self._hidden_curves:
                continue
            pen = item.opts["pen"]
            left, right = self._edge_texts(track, name)
            rows.append(HeaderRow(
                self.curve_labels.get(name, name), QColor(pen.color()), pen.style(),
                FILL if name in self._fills else LINE,
                left, right, self._scales[name][2] == "log"))
        for key, band in self._bands.items():
            if band["track"] == track and key not in self._hidden_curves:
                edges = ("0", "1") if band["layer"] else ("", "")
                rows.append(HeaderRow(band["label"], QColor(get_plot_color(band["color"])),
                                      kind=FILL, left=edges[0], right=edges[1]))
        if content == "bulk_volume" and self._bulk_cut:
            rows.append(HeaderRow(
                f"Vsh cut: {self._bulk_cut:,} samples", QColor(Qt.GlobalColor.transparent),
                hint="Vsh and PHIE add up to more than 1 there. Vsh is cut in this picture "
                     "only; the results are as calculated"))
        if content == "rock_type":
            rows += [HeaderRow(label, QColor(color), kind=FILL)
                     for label, color in self._rock_rows]
        for kind in self._core_items:
            _home, spec, curve, label, _unit = self.CORE_KINDS[kind]
            if self._core_track(kind) == track and kind not in self._hidden_curves:
                cs = ts.curve_spec(spec, curve)
                self._scales[kind] = (cs.lo, cs.hi, cs.scale, False)
                left, right = self._edge_texts(track, kind)
                rows.append(HeaderRow(label, QColor(get_plot_color(self.CORE_COLORS[kind])),
                                      kind=MARKER, left=left, right=right,
                                      log=cs.scale == "log"))
        return rows

    def _refresh_headers(self):
        """Write every header again and give all of them the height of the fullest one."""
        if not self.headers:
            return
        for track, header in enumerate(self.headers):
            header.set_rows(self._header_rows(track))
        shown = [h for i, h in enumerate(self.headers) if self.track_shown(i)]
        height = max(h.needed_height() for h in [self.depth_header, *shown])
        for header in [self.depth_header, *self.headers]:
            if header.minimumHeight() != height or header.maximumHeight() != height:
                header.setFixedHeight(height)
            header.update()

    # ---- tracks and curves that are shown --------------------------------------------------
    def track_shown(self, track: int) -> bool:
        return (bool(self._present[track])
                and self.template.tracks[track].id not in self._hidden_tracks)

    def track_listing(self) -> list:
        """[(track, title, shown, [(curve, label, shown)])] of the tracks with something to
        show, for the Tracks & Curves menu."""
        out = []
        for track, header in enumerate(self.headers):
            if not self._present[track]:
                continue
            curves = [(name, self.curve_labels.get(name, name), name not in self._hidden_curves)
                      for name in self.curve_items if self._track_of.get(name) == track]
            # A layer of a stack cannot be hidden: the others would not add up without it.
            curves += [(key, f"{band['label']} fill", key not in self._hidden_curves)
                       for key, band in self._bands.items()
                       if band["track"] == track and not band["layer"]]
            curves += [(kind, self.CORE_KINDS[kind][3], kind not in self._hidden_curves)
                       for kind in self._core_items if self._core_track(kind) == track]
            out.append((track, header.title, self.track_shown(track), curves))
        return out

    def hidden_count(self) -> int:
        """How many of the tracks and curves of this well are hidden."""
        return sum((not shown) + sum(not on for _n, _l, on in curves)
                   for _track, _title, shown, curves in self.track_listing())

    def set_track_shown(self, track: int, shown: bool):
        ident = self.template.tracks[track].id
        (self._hidden_tracks.discard if shown else self._hidden_tracks.add)(ident)
        self._visibility_changed()

    def set_curve_shown(self, name: str, shown: bool):
        (self._hidden_curves.discard if shown else self._hidden_curves.add)(name)
        self._visibility_changed()

    def show_all(self):
        self._hidden_tracks.clear()
        self._hidden_curves.clear()
        self._visibility_changed()

    def _visibility_changed(self):
        if not HAS_PYQTGRAPH:
            return
        self._show_present_tracks()
        self._show_curves()
        self._set_extents()
        self._fit_data_tracks()
        self._refresh_headers()
        self._reserve_readout()
        self._draw_tops()
        self.visibility_changed.emit()

    def _show_present_tracks(self):
        tracks = self.template.tracks
        for track, plot in enumerate(self.plot_widgets):
            width = tracks[track].width if track < len(tracks) else 1.0
            plot.setVisible(self.track_shown(track))
            self.headers[track].setVisible(self.track_shown(track))
            # A hidden track gives its width to the others.
            layout, shown = self.graphics_layout.ci.layout, self.track_shown(track)
            layout.setColumnStretchFactor(track + 1, round(10 * width) if shown else 0)
            layout.setColumnMinimumWidth(track + 1, 0)
            layout.setColumnPreferredWidth(track + 1, 100 * width if shown else 0)
            layout.setColumnMaximumWidth(track + 1, QWIDGETSIZE_MAX if shown else 0)
            # A plot that the template does not use leaves no gap either (-1: the usual minimum).
            spare = track >= len(tracks)
            plot.setMinimumWidth(0 if spare else -1)
            self.headers[track].setMinimumWidth(0 if spare else -1)
            layout.setColumnSpacing(track, 0 if spare else layout.horizontalSpacing())

    def _show_curves(self):
        for name, item in self.curve_items.items():
            shown = name not in self._hidden_curves
            item.setVisible(shown)
            if name in self._fills:
                self._fills[name][1].setVisible(shown)
        for key, band in self._bands.items():
            band["item"].setVisible(key not in self._hidden_curves)
        for kind, item in self._core_items.items():
            item.setVisible(kind not in self._hidden_curves)

    def names_track(self):
        """The track that carries the names of formations and zones: the first one shown."""
        for track, plot in enumerate(self.plot_widgets):
            if self.track_shown(track):
                return plot
        return self.depth_track

    def _set_extents(self):
        """Tell auto-range how far the full curves reach: the drawn ones are cut to the
        visible depths. The depth track frames the well, whatever the other tracks hold."""
        for plot, item in self._extents:
            plot.removeItem(item)
        self._extents = []
        if self._depth_limits is None:
            return
        top, base = self._depth_limits
        spans = [(self.depth_track, 0.0, 1.0)]
        for track, plot in enumerate(self.plot_widgets):
            reach = [values[np.isfinite(values)] for name, (values, _d) in self._full.items()
                     if self._track_of.get(name) == track and name not in self._hidden_curves]
            reach = np.concatenate(reach) if reach else np.array([])
            if len(reach):
                spans.append((plot, float(reach.min()), float(reach.max())))
        for plot, low, high in spans:
            item = _Extent(low, high, top, base)
            plot.addItem(item)
            self._extents.append((plot, item))

    # ---- core plugs ------------------------------------------------------------------------
    def set_core_points(self, points: dict):
        """Draw core plugs on the log. ``points``: kind ("porosity" or "permeability") ->
        (depths, values, log values at those depths, name of the log curve). Every plug is
        drawn at any zoom; one beyond the scale of the track is a hollow marker at its edge."""
        if not HAS_PYQTGRAPH or not self.plot_widgets:
            return
        self._core = {
            kind: (np.asarray(depth, dtype=float), np.asarray(values, dtype=float),
                   np.asarray(log, dtype=float), curve)
            for kind, (depth, values, log, curve) in (points or {}).items() if len(depth)}
        self._draw_core_points()
        self._refresh_headers()
        self._reserve_readout()

    def _draw_core_points(self):
        for kind, item in self._core_items.items():
            self.plot_widgets[self._core_track(kind)].removeItem(item)
        self._core_items = {}
        for kind, (depth, values, _log, _curve) in self._core.items():
            _home, spec, curve, _label, _unit = self.CORE_KINDS[kind]
            track = self._core_track(kind)
            if track is None:
                continue
            cs = ts.curve_spec(spec, curve)
            x = ts.normalize(values, cs.lo, cs.hi, cs.scale)
            color = pg.mkBrush(get_plot_color(self.CORE_COLORS[kind]))
            hollow = pg.mkBrush(None)
            item = pg.ScatterPlotItem(
                x=np.clip(x, 0.0, 1.0), y=depth, symbol="d", size=SP["sm"] + 2,
                pen=pg.mkPen(self._chrome["text"], width=1),
                brush=[color if 0.0 <= v <= 1.0 else hollow for v in x])
            item.setZValue(10)
            item.setVisible(kind not in self._hidden_curves)
            self.plot_widgets[track].addItem(item, ignoreBounds=True)
            self._core_items[kind] = item

    def core_readout(self, depth: float) -> str:
        """The core plug nearest to ``depth``, when it is near on the screen, with its
        difference from the log curve; for permeability, core divided by log."""
        kinds = [kind for kind in self._core_items if kind not in self._hidden_curves
                 and self.track_shown(self._core_track(kind))]
        if not kinds:
            return ""
        nearest = min((float(d) for kind in kinds for d in self._core[kind][0]),
                      key=lambda d: abs(d - depth))
        box = self.depth_track.getViewBox()
        low, high = box.viewRange()[1]
        reach = self.CORE_REACH_PX * abs(high - low) / max(box.height(), 1.0)
        if abs(nearest - depth) > max(reach, 0.25):
            return ""
        parts = [self._plug_text(kind, i) for kind in kinds
                 for i in np.flatnonzero(self._core[kind][0] == nearest)]
        return f"Core {nearest:.1f} ft: " + ", ".join(parts)

    def _fit_data_tracks(self):
        """Fix the horizontal scale of the tracks that follow their data (HCPV). Left to
        auto-range, it would move a little with every depth zoom."""
        reach = {id(plot): item for plot, item in self._extents}
        for plot, home in zip(self.plot_widgets, self._home_x):
            if home is None and id(plot) in reach:
                plot.setXRange(*reach[id(plot)].dataBounds(0), padding=0.05)

    def _plug_text(self, kind: str, i: int) -> str:
        _depths, values, logs, curve = self._core[kind]
        text = f"{kind} {values[i]:.3f} {self.CORE_KINDS[kind][4]}"
        if np.isfinite(logs[i]):
            if kind == "porosity":
                text += f" (core − {curve} {values[i] - logs[i]:+.3f})"
            elif logs[i] > 0:
                text += f" (core / {curve} {values[i] / logs[i]:.3g})"
        return text

    def _reserve_readout(self):
        """Give the readout the height of the longest text it can hold for this well."""
        parts = []
        for name, (_depth, data) in self.curves_data.items():
            if not self._in_readout(name):
                continue
            data = np.asarray(data, dtype=float)
            data = data[np.isfinite(data)]
            if len(data):
                parts.append(max((ts.readout_text({name: float(v)}, self.curve_units)
                                  for v in (data.min(), data.max())), key=len))
        if self._rt_source is not None and self._in_readout("ROCK_TYPE"):
            parts.append("source: " + max(
                (str(s) for s in pd.unique(pd.Series(self._rt_source[1]))), key=len, default=""))
        plugs = {}
        for kind in self._core_items:
            if kind in self._hidden_curves or not self.track_shown(self._core_track(kind)):
                continue
            for i, depth in enumerate(self._core[kind][0]):
                plugs.setdefault(depth, []).append(self._plug_text(kind, i))
        if plugs:
            parts.append(max((f"Core {depth:.1f} ft: " + ", ".join(texts)
                              for depth, texts in plugs.items()), key=len))
        self.value_label.reserve(" | ".join(parts))
        # The same for the depth beside it, which takes its width from the values.
        digits = len(f"{max(map(abs, self._depth_limits or (0.0,))):.0f}")
        text = self.depth_label.text()
        self.depth_label.setText(f"Depth: -{'0' * digits}.0 ft")
        self.depth_label.setMinimumWidth(max(120, self.depth_label.sizeHint().width()))
        self.depth_label.setText(text)

    def _on_mouse_moved(self, pos):
        """Handle mouse movement for crosshair (throttled for performance)."""
        if not HAS_PYQTGRAPH or not self.plot_widgets:
            return

        # Throttle updates to ~30 FPS to reduce CPU usage
        current_time = time.time() * 1000  # Convert to milliseconds
        if current_time - self._last_mouse_update < self._mouse_throttle_ms:
            return
        self._last_mouse_update = current_time

        # Find which plot contains the mouse
        for i, plot in enumerate([*self.plot_widgets, self.depth_track]):
            if plot.isVisible() and plot.sceneBoundingRect().contains(pos):
                mousePoint = plot.getViewBox().mapSceneToView(pos)
                depth = mousePoint.y()
                x_val = mousePoint.x()

                # Update all crosshairs
                for j, (vLine, hLine) in enumerate(self.crosshairs):
                    if j == i:
                        vLine.setPos(x_val)
                    hLine.setPos(depth)
                self._depth_cross.setPos(depth)

                # Update depth label
                self.depth_label.setText(f"Depth: {depth:.1f} ft")

                # Get values at this depth
                values = self._get_values_at_depth(depth)
                shown = {k: v for k, v in values.items() if self._in_readout(k)}
                # Also when nothing is left: the values of another depth must not stay.
                self.value_label.setText(self.format_readout(shown, depth))

                self.cursor_moved.emit(depth, values)
                break

    def _in_readout(self, name: str) -> bool:
        """Whether the readout names this curve: not when it or its track is hidden. Columns
        that are on no track (HAFWL, VPYR and the like) are always named."""
        if name in ("ROCK_TYPE", "FZI"):
            track = self.template.index_of("rock_type")
            return name not in self._hidden_curves and (track is None or self.track_shown(track))
        keys = [key for key in self._track_of if self._name_of.get(key, key) == name]
        if not keys:
            return name not in self._hidden_curves
        return any(key not in self._hidden_curves and self.track_shown(self._track_of[key])
                   for key in keys)

    def format_readout(self, values: dict, depth: float = None) -> str:
        """Readout of every curve with its unit; the label wraps, nothing is cut."""
        rt_keys = ("ROCK_TYPE", "FZI")
        text = ts.readout_text(
            {k: v for k, v in values.items() if k not in rt_keys}, self.curve_units
        )
        if "ROCK_TYPE" in values:
            rt_text = ts.rock_type_readout(values, self._rock_source_at(depth))
            text = f"{text} | {rt_text}" if text else rt_text
        core = self.core_readout(depth) if depth is not None and self._core_items else ""
        if core:
            text = f"{text} | {core}" if text else core
        return text

    def _rock_source_at(self, depth) -> str:
        """ROCK_TYPE_SOURCE at ``depth`` (empty without the column)."""
        if self._rt_source is None or depth is None:
            return ""
        depths, source = self._rt_source
        if len(depths) == 0:
            return ""
        idx = min(int(np.searchsorted(depths, depth)), len(source) - 1)
        value = source[idx]
        if value is None or (isinstance(value, float) and np.isnan(value)):
            return ""
        return str(value)

    def _plot_rock_type(self, data: pd.DataFrame, depth):
        """Draw the Rock Type track: stepped bands, faded and hatched where weak."""
        plot = self.plot_widgets[self.template.index_of("rock_type")]
        margin = data["RT_MARGIN"].values if "RT_MARGIN" in data.columns else None
        source = data["ROCK_TYPE_SOURCE"].values if "ROCK_TYPE_SOURCE" in data.columns else None
        rt = data["ROCK_TYPE"].values
        bands = ts.rock_type_bands(depth, rt, margin, source, self.rt_margin_min)
        n_types = self.rt_count or int(np.nanmax(np.append(rt.astype(float), 0)))
        brushes = []
        for _top, _base, rock_type, faded in bands:
            color = QColor(get_rock_type_color(rock_type, n_types))
            if faded:
                color.setAlpha(110)
                brushes.append(QBrush(color, Qt.BrushStyle.BDiagPattern))
            else:
                brushes.append(QBrush(color))
        if bands:
            plot.addItem(
                pg.BarGraphItem(
                    x0=[0.0] * len(bands),
                    x1=[1.0] * len(bands),
                    y0=[b[0] for b in bands],
                    y1=[b[1] for b in bands],
                    brushes=brushes,
                    pen=pg.mkPen(None),
                )
            )
        self._rock_rows = [(f"RT {rock_type}", get_rock_type_color(rock_type, n_types))
                           for rock_type in sorted({b[2] for b in bands if b[2] >= 1})]
        plot.setXRange(0, 1, padding=0)
        plot.getAxis("bottom").setTicks([[]])
        self.curves_data["ROCK_TYPE"] = (depth, rt)
        self.curve_units["ROCK_TYPE"] = ""
        if "FZI" in data.columns:
            self.curves_data["FZI"] = (depth, data["FZI"].values)
            self.curve_units["FZI"] = ""
        self._rt_source = (depth, source) if source is not None else None

    def _plot_shf_residual(self, data: pd.DataFrame, depth):
        """Draw the Sw - Sw SHF residual on its fixed range with a zero line."""
        track = self.template.index_of("shf_residual")
        plot = self.plot_widgets[track]
        lo, hi = ts.SHF_RESID_RANGE
        zero = pg.InfiniteLine(
            pos=0.0, angle=90, movable=False,
            pen=pg.mkPen(self._chrome["crosshair"], width=1),
        )
        plot.addItem(zero, ignoreBounds=True)
        self._resid_zero = zero
        raw = data["SW_SHF_RESID"].values
        label = "Sw − Sw SHF (v/v)"
        pen = _curve_pen("SW_SHF_RESID")
        self.curve_items["SW_SHF_RESID"] = plot.plot(
            raw.astype(float), depth, pen=pen
        )
        self._track_of["SW_SHF_RESID"] = track
        self._scales["SW_SHF_RESID"] = (lo, hi, "linear", True)
        self._color_keys["SW_SHF_RESID"] = "SW_SHF_RESID"
        self._full["SW_SHF_RESID"] = (raw.astype(float), np.asarray(depth, dtype=float))
        self._widths["SW_SHF_RESID"] = pen.widthF()
        plot.setXRange(lo, hi, padding=0)
        plot.getAxis("bottom").set_real_ticks(
            [(float(v), ts.format_value(float(v))) for v in np.linspace(lo, hi, 5)])
        self.curves_data["SW_SHF_RESID"] = (depth, raw)
        self.curve_units["SW_SHF_RESID"] = "v/v"
        self.curve_labels["SW_SHF_RESID"] = label

    def plot_curves(self, data: pd.DataFrame, curve_config: dict = None):
        """
        Plot curves on the tracks.

        Args:
            data: DataFrame with DEPTH and curve columns
            curve_config: dict mapping track_index ->
                [(curve_name, color, log_scale, [range], [opts]), ...]
                ``opts`` (dict, optional) carries what the track specs define:
                ``label``, ``unit``, ``lo``, ``hi``, ``scale``, ``axis``
                ("bottom"/"top"), ``axis_label``, ``dashed``, ``sw_primary``,
                ``sw_other``, ``color_key`` (a name in PLOT_COLORS). Curves with
                ``lo``/``hi`` are normalised to 0-1 and their axis shows the real values.
                Without a configuration, the template says what is drawn.
        """
        if not HAS_PYQTGRAPH or "DEPTH" not in data.columns:
            return

        # searchsorted-based cursor lookup requires monotonically increasing depth.
        data = data.sort_values("DEPTH", kind="stable")
        self.clear()
        # A zoom of the last plot is not carried over to the tracks without a fixed X range.
        for plot in self.plot_widgets:
            plot.enableAutoRange(axis="x")

        depth = data["DEPTH"].values
        self._plot_depth = np.asarray(depth, dtype=float)
        self._rt_source = None
        rock_track = self.template.index_of("rock_type")
        has_rt = rock_track is not None and "ROCK_TYPE" in data.columns
        if rock_track is not None:
            self._present[rock_track] = has_rt
        resid_track = self.template.index_of("shf_residual")
        has_resid = resid_track is not None and "SW_SHF_RESID" in data.columns
        if resid_track is not None:
            self._present[resid_track] = has_resid

        # Default configuration if not provided
        if curve_config is None:
            curve_config = self.template_curve_config(data.columns.tolist())
        hcpv_track = self.template.index_of("hcpv")
        if hcpv_track is not None:
            self._present[hcpv_track] = any(
                curve[0] in data.columns for curve in curve_config.get(hcpv_track, ()))
        self._show_present_tracks()

        sw_model = ts.primary_sw_model(data)
        tops_used = False  # some track has a second scale, at its top

        # Plot each track
        for track_idx, curves in curve_config.items():
            if track_idx >= len(self.template.tracks):
                continue

            plot = self.plot_widgets[track_idx]
            axes_used = {}  # "bottom"/"top" -> (lo, hi, scale, label)
            spec_normalised = False

            for curve_info in curves:
                curve_name, color, log_scale = curve_info[:3]
                value_range = curve_info[3] if len(curve_info) > 3 else None
                opts = curve_info[4] if len(curve_info) > 4 else {}

                if "color_key" in opts:
                    color = get_plot_color(opts["color_key"])
                elif curve_name in CURVE_COLORS or curve_name == "RT":
                    color = _current_curve_color(curve_name)

                if curve_name not in data.columns:
                    continue
                column = curve_name
                if curve_name in self.curve_items:       # also on an earlier track
                    curve_name = f"{column}@{self.template.tracks[track_idx].id}"
                    self._name_of[curve_name] = column
                if opts.get("sw_other") and "SW" in data.columns:
                    # The primary's own source column would only repeat the solid line.
                    if np.allclose(
                        data[column].values.astype(float),
                        data["SW"].values.astype(float),
                        equal_nan=True,
                    ):
                        continue

                key = opts.get("color_key") or self._theme_key(curve_name, color)
                if key is not None:
                    self._color_keys[curve_name] = key

                raw = data[column].values
                curve_data = raw.astype(float).copy()
                dashed = bool(opts.get("dashed"))
                label = opts.get("label") or column
                if opts.get("sw_primary"):
                    label = ts.sw_primary_label(sw_model)

                # Store original data for crosshair lookup
                if column == curve_name:
                    self.curves_data[curve_name] = (depth, raw)
                    self.curve_units[curve_name] = opts.get("unit", "")
                self.curve_labels[curve_name] = label
                self._track_of[curve_name] = track_idx
                self._scales[curve_name] = (None, None, "linear", True)

                if "lo" in opts and "hi" in opts:
                    # Normalised display; the axis carries the real scale.
                    scale = opts.get("scale", "linear")
                    curve_data = ts.normalize(curve_data, opts["lo"], opts["hi"], scale)
                    self._scales[curve_name] = (opts["lo"], opts["hi"], scale, False)
                    spec_normalised = True
                    if opts.get("axis", "bottom"):       # a third scale is in the header only
                        axes_used.setdefault(
                            opts.get("axis", "bottom"),
                            (opts["lo"], opts["hi"], scale, opts.get("axis_label", label)),
                        )
                elif log_scale:
                    # Legacy log display (curves without a track spec)
                    curve_data = np.log10(np.maximum(curve_data, 0.001))
                    self._scales[curve_name] = (None, None, "log", True)
                elif value_range is not None:
                    # Normalize to 0-1 range for display
                    vmin, vmax = value_range
                    curve_data = (curve_data - vmin) / (vmax - vmin)
                    self._scales[curve_name] = (float(vmin), float(vmax), "linear", False)
                    axes_used.setdefault("bottom", (vmin, vmax, "linear", ""))

                if opts.get("shade"):
                    # Flag drawn as a translucent filled band (0 to the flag value)
                    shade_vals = np.nan_to_num(curve_data, nan=0.0)
                    qcol = pg.mkColor(color)
                    qcol.setAlpha(90)
                    # pyqtgraph's fillLevel fills toward a horizontal line, which
                    # is wrong for a depth-vertical track, so the band is a
                    # FillBetweenItem between the flag curve and a zero line.
                    curve_item = pg.PlotCurveItem(
                        shade_vals, depth, pen=pg.mkPen(color, width=1.0)
                    )
                    base_item = pg.PlotCurveItem(np.zeros_like(shade_vals), depth)
                    fill = pg.FillBetweenItem(curve_item, base_item, brush=pg.mkBrush(qcol))
                    plot.addItem(curve_item)
                    plot.addItem(fill)
                    self.curve_items[curve_name] = curve_item
                    self._fills[curve_name] = (curve_item, fill, base_item)
                    self._full[curve_name] = (shade_vals, np.asarray(depth, dtype=float))
                    self._widths[curve_name] = 1.0
                    continue

                style = Qt.PenStyle.DashLine if dashed else Qt.PenStyle.SolidLine
                width = 1.5
                if opts.get("dotted"):
                    style, width = Qt.PenStyle.DotLine, 1.0
                if opts.get("thin"):
                    width = 1.0
                pen = pg.mkPen(color, width=width, style=style)
                if dashed:
                    self._dashed.add(curve_name)
                curve_item = plot.plot(curve_data, depth, pen=pen,
                                       antialias=self._gpu)
                self.curve_items[curve_name] = curve_item
                self._full[curve_name] = (curve_data, np.asarray(depth, dtype=float))
                self._widths[curve_name] = width

            self._add_fills(track_idx)
            self._apply_track_axes(plot, axes_used)
            tops_used = tops_used or "top" in axes_used

            # Set X range for normalized tracks (0-1)
            if spec_normalised or self._content(track_idx) in (
                    "gr_vsh", "porosity", "sw", "flags", tt.CURVES):
                plot.setXRange(0, 1, padding=0.02)

        if self.template.index_of("bulk_volume") is not None:
            self._plot_bulk_volume(data)
        if tops_used:
            # The room of the second scale on every track, so all plot areas start level.
            for plot in [self.depth_track, *self.plot_widgets]:
                axis = plot.getAxis("top")
                if not axis.isVisible():
                    axis.setTicks([[]])
                    plot.showAxis("top", True)
        if has_rt:
            self._plot_rock_type(data, depth)
        if has_resid:
            self._plot_shf_residual(data, depth)
        for name, unit in ts.READOUT_ONLY_COLUMNS.items():
            if name in data.columns:
                # Readout only: not drawn
                self.curves_data[name] = (depth, data[name].values)
                self.curve_units[name] = unit
                self.curve_labels[name] = name
        if "HAFWL" in data.columns:
            # Readout only: height above the free water level is not drawn
            self.curves_data["HAFWL"] = (depth, data["HAFWL"].values)
            self.curve_units["HAFWL"] = "ft"
            self.curve_labels["HAFWL"] = "HAFWL"

        finite = np.asarray(depth, dtype=float)
        finite = finite[np.isfinite(finite)]
        self._depth_span = float(finite.max() - finite.min()) if len(finite) else 0.0
        self._depth_rises = rises(depth)
        self._lod_state = None
        self._depth_limits = (float(finite.min()), float(finite.max())) if len(finite) else None
        self._show_curves()
        self._set_extents()
        self._fit_pens()
        self._lod_timer.start()

        self._home_x = [
            None if plot.getViewBox().autoRangeEnabled()[0] is not False
            else tuple(plot.getViewBox().viewRange()[0])
            for plot in self.plot_widgets
        ]
        self._fit_data_tracks()

        self._limit_depth()
        if self._depth_limits:              # the interval of the last log means nothing here
            self.set_region(*self._depth_limits)
            self.depth_region.setVisible(True)
        # Auto-range Y only on the depth track (the others follow it)
        self.depth_track.enableAutoRange(axis="y")
        for plot in self.plot_widgets:
            plot.disableAutoRange(axis="y")
        self._refresh_headers()
        self._reserve_readout()

    # ---- fills and stacks ------------------------------------------------------------------
    def _add_band(self, key: str, track: int, label: str, color: str, left, right,
                  layer: bool = False):
        """A filled band on a track. ``layer``: part of a stack, opaque and always shown."""
        item = BandItem(_band_brush(color, layer), MEAN if layer else REACH)
        left, right = np.asarray(left, dtype=float), np.asarray(right, dtype=float)
        # There from the first picture, as the curves are; _apply_lod fits it to the screen.
        item.set_band(left, right, self._plot_depth, FIRST_BUCKETS)
        self.plot_widgets[track].addItem(item, ignoreBounds=True)
        self._bands[key] = {"item": item, "track": track, "label": label, "color": color,
                            "left": left, "right": right, "depth": self._plot_depth,
                            "layer": layer}

    def _add_fills(self, track: int):
        """The fills of a track of the template whose two curves are both there."""
        spec = self.template.tracks[track]
        drawn = {self._name_of.get(key, key): self._full[key][0]
                 for key, home in self._track_of.items() if home == track and key in self._full}
        for fill in spec.fills:
            if fill.left in drawn and fill.right in drawn:
                self._add_band(f"{fill.name}@{spec.id}", track, fill.name, fill.color,
                               drawn[fill.left], drawn[fill.right])

    def _plot_bulk_volume(self, data: pd.DataFrame):
        """The bulk volumes as layers from 0 to 1. Needs PHIE, SW and VSH."""
        track = self.template.index_of("bulk_volume")
        plot = self.plot_widgets[track]
        plot.setXRange(0, 1, padding=0.02)
        if not {"PHIE", "SW", "VSH"} <= set(data.columns):
            return
        volumes = bulk_volumes(*(data[c] for c in ("VSH", "PHIE", "SW")), data.get("SWIRR"))
        self._bulk_cut = volumes.cut
        edges = volumes.edges()
        for i, name in enumerate(BULK_ORDER):
            label, color = BULK_LAYERS[name]
            self._add_band(f"{name}@bulk_volume", track, f"{label} (v/v)", color,
                           edges[i], edges[i + 1], layer=True)
            # The value under the pointer, beside the curves the volumes are made of
            self.curves_data[label] = (data["DEPTH"].values, getattr(volumes, name))
            self.curve_units[label] = "v/v"
            self._track_of[label] = track
        self._apply_track_axes(plot, {"bottom": (0.0, 1.0, "linear", "Bulk volume (v/v)")})

    @staticmethod
    def _theme_key(name: str, color) -> str:
        """The theme colour ``color`` is, for a curve ``name``; None for any other colour."""
        for key in (name, name.removesuffix("_ML"), "SW", "SW_DEFAULT"):
            if key in PLOT_COLORS and get_plot_color(key) == color:
                return key
        return None

    def _apply_track_axes(self, plot, axes_used: dict):
        """Give a track's axes real-value ticks (or reset them)."""
        for side in ("bottom", "top"):
            axis = plot.getAxis(side)
            if not isinstance(axis, RealValueAxis):
                continue
            if side in axes_used:
                lo, hi, scale, label = axes_used[side]
                axis.set_real_ticks(ts.axis_ticks(lo, hi, scale))
                plot.setLabel(side, label)
                axis.showLabel(False)       # the header above the track says it
                axis.setTicks(None)
                if side == "top":
                    plot.showAxis("top", True)
            else:
                axis.set_real_ticks(None)
                plot.setLabel(side, "")
                if side == "top":
                    plot.hideAxis("top")

    @staticmethod
    def _spec_curve(track: str, name: str, **extra):
        """Curve-config entry for ``name`` of the track spec ``track``."""
        spec = ts.TRACK_SPECS[track]
        cs = ts.curve_spec(track, name)
        opts = {
            "label": f"{name} ({cs.unit})",
            "unit": cs.unit,
            "lo": cs.lo,
            "hi": cs.hi,
            "scale": cs.scale,
            "axis": "top" if cs.secondary else "bottom",
            "axis_label": (
                ts.axis_label(name, cs.unit, cs.scale) if cs.secondary else spec.axis_label
            ),
        }
        opts.update(extra)
        return (name, _current_curve_color(name), cs.scale == "log", (cs.lo, cs.hi), opts)

    @staticmethod
    def _listed_curves(track) -> list:
        """Curve configuration of a track that lists its curves. The first scale is written
        under the track and the second above it; any other is in the header only."""
        entries, scales = [], []
        for curve in track.curves:
            scale = (curve.lo, curve.hi, curve.scale)
            if scale not in scales:
                scales.append(scale)
            place = scales.index(scale)
            entries.append((
                curve.name, get_plot_color(curve.color), curve.scale == "log",
                (curve.lo, curve.hi),
                {"label": curve.label, "unit": curve.unit, "lo": curve.lo, "hi": curve.hi,
                 "scale": curve.scale, "axis": ("bottom", "top")[place] if place < 2 else "",
                 "axis_label": curve.label, "color_key": curve.color,
                 "dashed": curve.style == "dashed", "dotted": curve.style == "dotted"}))
        return entries

    def template_curve_config(self, columns: list, template=None) -> dict:
        """Track -> curve configuration of ``template`` (the present one), for ``plot_curves``
        and for the Classic engine."""
        standard = self._default_curve_config(columns)
        config = {}
        for i, track in enumerate((template or self.template).tracks):
            if track.content == tt.CURVES:
                config[i] = self._listed_curves(track)
            else:
                config[i] = standard.get(tt.STANDARD.index_of(track.content), [])
        return config

    def _default_curve_config(self, columns: list) -> dict:
        """The curves of Standard Evaluation by its track numbers, from the shared specs."""
        config = {}
        cols = list(columns)

        # Track 0: GR (bottom axis, API) and Vsh (top axis, v/v)
        config[0] = [self._spec_curve("gr_vsh", n) for n in ts.present_curves("gr_vsh", cols)]

        # Laminar-shale volume: dotted on the Vsh axis
        for entry in config[0]:
            if entry[0] == "VLAM":
                entry[4]["dotted"] = True

        # Track 1: Porosity, reversed 0.5-0 v/v
        config[1] = [
            self._spec_curve("porosity", n) for n in ts.porosity_plot_curves(cols)
        ]

        # A modelled NPHI / RHOB (ML fill) is drawn dashed and labelled, never as a measurement.
        for ctype in ("NPHI", "RHOB"):
            if f"{ctype}_ML" in cols:
                _, color, log_scale, span, opts = self._spec_curve("porosity", ctype)
                unit = opts["unit"]
                config[1].append((f"{ctype}_ML", color, log_scale, span,
                                  {**opts, "label": f"{ctype} (ML) ({unit})", "dashed": True}))

        # An interpreted property predicted by a model: dashed beside the run's own curve.
        for track_index, track, names in ((0, "gr_vsh", ("VSH",)), (1, "porosity", ("PHIT", "PHIE"))):
            for ctype in names:
                if f"{ctype}_ML" in cols:
                    _, color, log_scale, span, opts = self._spec_curve(track, ctype)
                    config[track_index].append(
                        (f"{ctype}_ML", color, log_scale, span,
                         {**opts, "label": f"{ctype} (ML) ({opts['unit']})", "dashed": True}))

        # Track 2: Sw. SW is the effective (primary) curve; other SW_* are dashed.
        track2 = []
        if "SW" in cols:
            track2.append(self._spec_curve("sw", "SW", sw_primary=True))
        for c in ts.sw_method_columns(cols):
            track2.append(
                (
                    c,
                    _current_curve_color(c),
                    False,
                    (0.0, 1.0),
                    {
                        "label": f"Sw — {ts.sw_method_name(c)}",
                        "unit": "v/v",
                        "lo": 0.0,
                        "hi": 1.0,
                        "scale": "linear",
                        "axis": "bottom",
                        "axis_label": ts.TRACK_SPECS["sw"].axis_label,
                        "dashed": True,
                        "sw_other": True,
                    },
                )
            )
        # Saturation-height Sw (only present when saturation height ran). Drawn
        # explicitly: it is not one of the Sw methods.
        shf_opts = {
            "unit": "v/v", "lo": 0.0, "hi": 1.0, "scale": "linear",
            "axis": "bottom", "axis_label": ts.TRACK_SPECS["sw"].axis_label,
            "dashed": True,
        }
        if "SW_SHF" in cols:
            track2.append(("SW_SHF", _current_curve_color("SW_SHF"), False, (0.0, 1.0),
                           dict(shf_opts, label="Sw SHF")))
        if "SW_ML" in cols:
            track2.append(("SW_ML", _current_curve_color("SW"), False, (0.0, 1.0),
                           dict(shf_opts, label="Sw (ML)")))
        if "SW_PAY" in cols:
            track2.append(("SW_PAY", _current_curve_color("SW_PAY"), False, (0.0, 1.0),
                           dict(shf_opts, label="Sw SHF (pay)", dotted=True)))
        # Baseline Sw (without the Rt corrections): thin dashed, not an Sw method
        if "SW_BASE" in cols:
            track2.append(("SW_BASE", _current_curve_color("SW_BASE"), False, (0.0, 1.0),
                           dict(shf_opts, label="Sw base", thin=True)))
        config[2] = track2

        # Track 3: Resistivity (bottom axis, log) and permeability (top axis, log)
        track3 = [
            self._spec_curve("resistivity", n)
            for n in ts.present_curves("resistivity", cols)
        ]
        for entry in track3:
            if entry[0] in ("RT_CUT", "RT_PYR"):
                entry[4]["dashed"] = True
            elif entry[0] in ("RXO_INV", "RT_DECON"):
                entry[4]["dotted"] = True
        perm_label = ts.TRACK_SPECS["permeability"].axis_label
        for c in ts.present_curves("permeability", cols):
            track3.append(
                self._spec_curve("permeability", c, axis="top", axis_label=perm_label)
            )
        config[3] = track3

        # Track 4: Pay Flags (0-1 range) - use correct column names
        track4 = []
        if "NET_PAY_FLAG" in columns:
            track4.append(("NET_PAY_FLAG", get_plot_color("PAY"), False, (0, 1)))
        if "NET_RES_FLAG" in columns:
            track4.append(("NET_RES_FLAG", get_plot_color("RESERVOIR"), False, (0, 1)))
        for flag, flag_label in (("LRLC_FLAG", "LRLC"), ("ELASTIC_FLAG", "Elastic"),
                                 ("WATER_FREE_FLAG", "Water-free"),
                                 ("BAD_HOLE_FLAG", "Bad hole")):
            if flag in columns:
                track4.append(
                    (flag, get_plot_color(flag), False, (0, 1),
                     {"label": flag_label, "shade": True})
                )
        config[4] = track4

        # Track 5: HCPV (dHCPV + HCPV_CUM)
        # Default: Net Pay version. Toggle available for Gross.
        track5 = []
        # Default curves - Net Pay version
        if "dHCPV_NET_PAY" in columns:
            track5.append(
                ("dHCPV_NET_PAY", get_plot_color("dHCPV_NET_PAY"), False, None)
            )  # Orange Red - auto scale
        if "HCPV_CUM_NET_PAY" in columns:
            track5.append(
                ("HCPV_CUM_NET_PAY", get_plot_color("HCPV_CUM_NET_PAY"), False, None)
            )  # Forest Green - auto scale
        # Fallback to gross if net pay not available
        if not track5:
            if "dHCPV" in columns:
                track5.append(("dHCPV", get_plot_color("dHCPV"), False, None))
            if "HCPV_CUM" in columns:
                track5.append(("HCPV_CUM", get_plot_color("HCPV_CUM"), False, None))
        config[5] = track5

        return config

    def clear(self):
        """Clear all curves from the plot."""
        if not HAS_PYQTGRAPH:
            return

        for i, plot in enumerate(self.plot_widgets):
            plot.clear()
            # Re-add crosshairs
            vLine = pg.InfiniteLine(
                angle=90,
                movable=False,
                pen=pg.mkPen(self._chrome["crosshair"], width=1),
            )
            hLine = pg.InfiniteLine(
                angle=0,
                movable=False,
                pen=pg.mkPen(
                    self._chrome["crosshair"],
                    width=1,
                    style=Qt.PenStyle.DashLine,
                ),
            )
            plot.addItem(vLine, ignoreBounds=True)
            plot.addItem(hLine, ignoreBounds=True)
            self.crosshairs[i] = (vLine, hLine)

        for plot in self.plot_widgets:
            for side in ("bottom", "top"):
                axis = plot.getAxis(side)
                if isinstance(axis, RealValueAxis):
                    axis.set_real_ticks(None)
            plot.hideAxis("top")
        self.depth_track.hideAxis("top")
        for plot, item in self._extents:
            plot.removeItem(item)
        self._extents = []
        self._depth_limits = None
        self._limit_depth()
        self.depth_region.setVisible(False)
        self._home_x = []
        self._core, self._core_items = {}, {}
        self._rock_rows = []
        self._bands.clear()
        self._bulk_cut = 0
        self._name_of.clear()
        self._track_of.clear()
        self._scales.clear()
        self.curves_data.clear()
        self.curve_items.clear()
        self._color_keys.clear()
        self._fills.clear()
        self._resid_zero = None
        self._full.clear()
        self._widths.clear()
        self._lod_state = None
        self.curve_units.clear()
        self.curve_labels.clear()
        self._dashed.clear()
        self._rt_source = None
        self.value_label.setText("")
        self.value_label.reserve("")        # not the height of the last well
        self._depth_array = None
        self.clear_formation_tops()
        self._refresh_headers()

    def reset_view(self):
        """Return every track to its X range as drawn and to the full depth range."""
        if not HAS_PYQTGRAPH or not self.plot_widgets:
            return

        for plot, x_range in zip(self.plot_widgets, self._home_x):
            if x_range is None:
                plot.enableAutoRange(axis="x")
            else:
                plot.setXRange(*x_range, padding=0)
        self._fit_data_tracks()
        self._limit_depth()
        # Y only on the depth track: the others are linked to it.
        self.depth_track.enableAutoRange(axis="y")

    def set_depth_range(self, top: float, bottom: float, padding=None):
        """Set the visible depth range. ``padding`` 0 shows exactly that range; None leaves
        a small margin."""
        if not HAS_PYQTGRAPH or not self.plot_widgets:
            return

        # An exact range may reach past a log that is shorter than the screen at that scale.
        self._limit_depth(*((top, bottom) if padding == 0 else ()))
        self._updating_region = True
        self.depth_track.setYRange(top, bottom, padding=padding)
        self._updating_region = False
        self.depth_changed.emit(top, bottom)

    def _limit_depth(self, *shown):
        """Keep the view on the well: its depths with a small margin, and ``shown``."""
        if self._depth_limits is None:
            low = high = None
        else:
            top, base = self._depth_limits
            margin = min(0.02 * (base - top), 10.0)
            low, high = min([top - margin, *shown]), max([base + margin, *shown])
        self._view_limits = None if low is None or high <= low else (low, high)
        was, self._updating_region = self._updating_region, True
        for plot in [self.depth_track, *self.plot_widgets]:
            plot.getViewBox().setLimits(yMin=low, yMax=high)
        self._updating_region = was
        self._sync_bar()

    def _sync_bar(self, *_):
        """Show the visible depths on the scroll bar."""
        low, high = sorted(self.depth_track.getViewBox().viewRange()[1])
        top, base = self._view_limits or (low, high)
        room = (base - top) - (high - low)
        can_move = bool(room > 0.001 * (base - top))       # Qt refuses a numpy bool
        self._syncing_bar = True
        self.depth_bar.setPageStep(max(1, round((high - low) * self.BAR_STEPS)))
        self.depth_bar.setSingleStep(max(1, round(0.05 * (high - low) * self.BAR_STEPS)))
        self.depth_bar.setRange(0, round(room * self.BAR_STEPS) if can_move else 0)
        self.depth_bar.setValue(round((low - top) * self.BAR_STEPS))
        self.depth_bar.setEnabled(can_move)
        self._syncing_bar = False
        self.graphics_layout.can_move = can_move

    def _on_bar_moved(self, value: int):
        if not self._syncing_bar and self._view_limits is not None:
            self._show_from(self._view_limits[0] + value / self.BAR_STEPS)

    def scroll_depth(self, share: float):
        """Move the view down the well by ``share`` of the visible depths, at the same scale."""
        low, high = sorted(self.depth_track.getViewBox().viewRange()[1])
        self._show_from(low + share * (high - low))

    def _scroll_to_end(self, end: bool):
        if self._view_limits is not None:
            self._show_from(self._view_limits[1 if end else 0])

    def _show_from(self, top: float):
        if self._view_limits is None:
            return
        low, high = sorted(self.depth_track.getViewBox().viewRange()[1])
        first, last = self._view_limits
        top = max(first, min(top, last - (high - low)))
        self.depth_track.setYRange(top, top + high - low, padding=0)

    def set_region(self, top: float, bottom: float):
        """Set the depth region selection programmatically."""
        if not HAS_PYQTGRAPH or not self.depth_region:
            return

        self._updating_region = True
        self.depth_region.setRegion([top, bottom])
        self._updating_region = False

    def get_region(self) -> tuple:
        """Get the current depth region selection."""
        if not HAS_PYQTGRAPH or not self.depth_region:
            return (0, 0)
        region = self.depth_region.getRegion()
        return (float(min(region)), float(max(region)))

    def _on_region_changed(self):
        """Handle depth region drag."""
        if self._updating_region or not self.depth_region:
            return

        region = self.depth_region.getRegion()
        top = float(min(region))
        bottom = float(max(region))
        self.depth_region_changed.emit(top, bottom)

    def _on_box_resized(self, *_):
        self.resized.emit()

    def _on_view_range_changed(self, viewbox, ranges):
        """Handle zoom/pan on viewbox."""
        if self._updating_region:
            return

        # ranges is [[xmin, xmax], [ymin, ymax]]
        if len(ranges) >= 2:
            y_range = ranges[1]
            top = float(min(y_range))
            bottom = float(max(y_range))
            self.depth_changed.emit(top, bottom)

    # =========================================================================
    # FORMATION TOPS OVERLAY (M3)
    # =========================================================================

    def set_formation_tops(self, tops):
        """
        Set formation tops overlay.

        Args:
            tops: FormationTops object or list of dict {name, top_depth, bottom_depth(optional)}
        """
        if not HAS_PYQTGRAPH or not self.plot_widgets:
            return

        self.clear_formation_tops()

        # Convert FormationTops object to list
        tops_list = []
        if hasattr(tops, "formations") and isinstance(tops.formations, list):
            # FormationTops object with formations: List[Formation]
            for fm in tops.formations:
                tops_list.append(
                    {
                        "name": fm.name,
                        "top_depth": fm.top_depth,
                        "bottom_depth": fm.bottom_depth,
                    }
                )
        elif hasattr(tops, "tops") and isinstance(tops.tops, dict):
            # Legacy format: tops dict
            for name, (top_depth, bottom_depth) in tops.tops.items():
                tops_list.append(
                    {"name": name, "top_depth": top_depth, "bottom_depth": bottom_depth}
                )
        elif isinstance(tops, list):
            tops_list = tops
        elif isinstance(tops, dict):
            for name, depths in tops.items():
                if isinstance(depths, tuple) and len(depths) >= 2:
                    tops_list.append(
                        {
                            "name": name,
                            "top_depth": depths[0],
                            "bottom_depth": depths[1],
                        }
                    )

        self._tops = tops_list
        self._draw_tops()

    def _draw_tops(self):
        """The formation lines and names, on the first track that is shown."""
        self._remove_tops()
        plot = self._names_plot = self.names_track()
        for top in self._tops:
            name = top.get("name", "")
            top_depth = top.get("top_depth", 0)

            # Create horizontal line at top_depth
            line = pg.InfiniteLine(
                pos=top_depth,
                angle=0,
                movable=False,
                pen=pg.mkPen(
                    get_plot_color("FORMATION_TOP"),
                    width=2,
                    style=Qt.PenStyle.DashLine,
                ),
            )
            plot.addItem(line)
            self.formation_lines.append(line)

            # Create label
            label = pg.TextItem(
                name, color=get_plot_color("FORMATION_TOP"), anchor=(0, 1)
            )
            label.setPos(0, top_depth)
            plot.addItem(label)
            self.formation_labels.append(label)

    def clear_formation_tops(self):
        """Clear all formation tops overlay."""
        self._tops = []
        if HAS_PYQTGRAPH and self.plot_widgets:
            self._remove_tops()

    def _remove_tops(self):
        for item in [*self.formation_lines, *self.formation_labels]:
            # A cleared plot has let go of its items already.
            if self._names_plot is not None and item in self._names_plot.items:
                self._names_plot.removeItem(item)
        self.formation_lines.clear()
        self.formation_labels.clear()

    # =========================================================================
    # PERFORMANCE OPTIMIZATIONS
    # =========================================================================

    def _get_values_at_depth(self, depth: float) -> dict:
        """Get curve values at specified depth (optimized with searchsorted)."""
        values = {}

        for curve_name, (depth_data, curve_data) in self.curves_data.items():
            if len(depth_data) > 0:
                # Use cached sorted indices for faster lookup
                if self._depth_array is None or len(self._depth_array) != len(
                    depth_data
                ):
                    self._depth_array = np.array(depth_data)

                idx = np.searchsorted(self._depth_array, depth)
                idx = min(idx, len(curve_data) - 1)
                if idx < len(curve_data):
                    values[curve_name] = float(curve_data[idx])

        return values
