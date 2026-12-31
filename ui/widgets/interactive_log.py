"""
Interactive Log Plot Widget for Petrophyter PyQt v1.2
Multi-track log display with zoom, pan, and crosshair features.
Uses pyqtgraph for better interactivity than Matplotlib.
"""

import time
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
    QSizePolicy,
)
from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFontMetricsF, QPen

from themes.colors import get_plot_chrome, get_plot_color, get_rock_type_color
from themes.helpers import set_status
from themes.icon_loader import get_icon
from themes.tokens import PLOT_COLORS, SPACING as SP

from . import track_specs as ts
from .section import subsection_label
from .lod import buckets_for, covered_window, envelope, rises
from ..rendering import rendering

try:
    import pyqtgraph as pg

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


# Interactive track index -> track spec (track 3 shows resistivity on the bottom
# axis and permeability on the top axis).
TRACK_SPEC_KEYS = {0: "gr_vsh", 1: "porosity", 2: "sw", 3: "resistivity"}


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
    - Multiple synchronized tracks sharing Y-axis (depth)
    - Zoom/pan with mouse wheel and drag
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

    RT_TRACK = 6  # index of the Rock Type track; never in the normalised-track list
    RESID_TRACK = 7  # Sw - Sw SHF residual; hidden unless SW_SHF_RESID is present

    def __init__(self, n_tracks: int = 6, parent=None):
        super().__init__(parent)
        self.n_tracks = n_tracks
        self.plot_widgets = []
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
        self.graphics_layout = pg.GraphicsLayoutWidget()
        self._gpu = False
        self._legend_timer = QTimer(self)       # legends are fitted once a resize has ended
        self._legend_timer.setSingleShot(True)
        self._legend_timer.setInterval(60)
        self._legend_timer.timeout.connect(self._fit_legends)
        self._lod_timer = QTimer(self)
        self._lod_timer.setSingleShot(True)
        self._lod_timer.setInterval(0)
        self._lod_timer.timeout.connect(self._apply_lod)
        self.set_gpu(rendering().use_gpu())
        rendering().changed.connect(self.set_gpu)
        self.graphics_layout.setBackground(self._chrome["figure"])
        # Add bottom margin so axis labels don't get cut off by controls bar
        self.graphics_layout.ci.layout.setContentsMargins(0, 0, 0, SP["xl"])
        layout.addWidget(self.graphics_layout, stretch=1)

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
        self.value_label = subsection_label()
        self.value_label.setWordWrap(True)
        self.value_label.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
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

    LEGEND_MARGIN = 8    # px kept free beside a legend inside its track

    def _on_track_resized(self, *_):
        self._legend_timer.start()

    def showEvent(self, event):                                    # noqa: N802 (Qt name)
        """Legends drawn while the log was hidden are fitted now: shown again at the same
        size, no track is resized."""
        super().showEvent(event)
        if HAS_PYQTGRAPH:
            self._legend_timer.start()

    def _fit_legends(self):
        """Shorten the legend labels that are wider than their track: first without the unit,
        then cut with an ellipsis. The whole label stays in the tooltip, and comes back when
        the track is wide enough."""
        if not HAS_PYQTGRAPH or not self.isVisible():
            return          # a widget that is not shown has no track widths yet
        for plot in self.plot_widgets:
            legend = getattr(plot, "legend", None)
            if legend is None or not legend.items:
                continue
            labels = [label for _sample, label in legend.items]
            for label in labels:
                if getattr(label, "full_text", None) is None:
                    label.full_text = label.text
                    label.setToolTip(label.text)
                if label.text != label.full_text:
                    label.setText(label.full_text)

            def text_width(label):
                return label.item.boundingRect().width()

            def shrink():
                # A legend keeps the width it had: take it down to what its rows need now.
                legend.layout.invalidate()
                legend.resize(1, 1)
                legend.layout.activate()
                legend.updateSize()

            shrink()
            # What the legend needs beside its widest label: the sample, margins, spacing.
            frame = legend.boundingRect().width() - max(text_width(label) for label in labels)
            # In a track with no room at all the labels go down to one letter.
            room = plot.getViewBox().width() - self.LEGEND_MARGIN - max(frame, 0.0)
            for label in labels:
                if text_width(label) <= room:
                    continue
                base = label.full_text.split(" (")[0]
                label.setText(base)
                keep = len(base)
                while text_width(label) > room and keep > 1:
                    keep -= 1
                    label.setText(base[:keep] + "…")
            shrink()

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
        if not self._full or not self.plot_widgets:
            return
        box = self.plot_widgets[0].getViewBox()
        low, high = sorted(box.viewRange()[1])
        rows = max(1, int(box.height()))
        if self._depth_rises:
            depth = next(iter(self._full.values()))[1]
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

    def refresh_theme(self):
        """Apply theme-aware plot chrome while keeping curve colors stable."""
        self._chrome = get_plot_chrome()
        if hasattr(self, "reset_btn"):  # refresh_theme also runs during __init__
            self.reset_btn.setIcon(get_icon("refresh-cw"))
        if not HAS_PYQTGRAPH or not self.plot_widgets:
            return

        self.graphics_layout.setBackground(self._chrome["figure"])
        for plot in self.plot_widgets:
            plot.getViewBox().setBackgroundColor(self._chrome["axes"])
            for axis_name in ("left", "bottom", "top", "right"):
                axis = plot.getAxis(axis_name)
                axis.setPen(pg.mkPen(self._chrome["spine"]))
                axis.setTextPen(pg.mkPen(self._chrome["text"]))
        for plot in self.plot_widgets:
            plot.titleLabel.setText(plot.titleLabel.text, color=self._chrome["text"])
            legend = getattr(plot, "legend", None)
            if legend is not None:
                legend.setBrush(pg.mkBrush(self._chrome["axes"]))
                legend.setLabelTextColor(self._chrome["text"])
        for line in self.formation_lines:
            line.setPen(
                pg.mkPen(
                    get_plot_color("FORMATION_TOP"),
                    width=2,
                    style=Qt.PenStyle.DashLine,
                )
            )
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
        if self._resid_zero is not None:
            self._resid_zero.setPen(pg.mkPen(self._chrome["crosshair"], width=1))
        self._fit_pens()

    def _create_tracks(self):
        """Create the plot tracks."""
        if not HAS_PYQTGRAPH:
            return

        # Track titles
        track_titles = ["GR/Vsh", "Porosity", "Sw", "RT/Perm", "Flags", "HCPV",
                        "Rock Type", ts.SHF_RESID_TITLE]

        self.plot_widgets = []

        for i in range(self.n_tracks):
            # Add plot to layout
            plot = self.graphics_layout.addPlot(
                row=0,
                col=i,
                axisItems={
                    "bottom": RealValueAxis("bottom"),
                    "top": RealValueAxis("top"),
                },
            )
            plot.hideAxis("top")
            plot.addLegend(offset=(4, 4))
            # A bound method, not a lambda: a lambda that holds this widget would keep it and
            # its tracks alive in a cycle.
            plot.getViewBox().sigResized.connect(self._on_track_resized)

            # Configure plot
            plot.setTitle(
                track_titles[i] if i < len(track_titles) else f"Track {i + 1}",
                color=self._chrome["text"],
            )
            plot.showGrid(x=True, y=True, alpha=0.3)
            plot.setLabel("left", "")

            # Invert Y-axis (depth increases downward)
            plot.invertY(True)

            # Set background via ViewBox
            plot.getViewBox().setBackgroundColor(self._chrome["axes"])

            # Link Y-axis to first track
            if i > 0 and len(self.plot_widgets) > 0:
                plot.setYLink(self.plot_widgets[0])

            # Add crosshair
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
            self.crosshairs.append((vLine, hLine))

            # Add depth region selector to first track only
            if i == 0:
                self.depth_region = pg.LinearRegionItem(
                    orientation="horizontal",
                    brush=_selection_brush(),
                    movable=True,
                )
                self.depth_region.setZValue(-10)  # Behind curves
                # ignoreBounds: the default [0, 1] region must not pull auto-range to depth 0
                plot.addItem(self.depth_region, ignoreBounds=True)
                self.depth_region.sigRegionChanged.connect(self._on_region_changed)

                # Connect zoom/pan to emit depth_changed
                plot.getViewBox().sigRangeChanged.connect(self._on_view_range_changed)
                # Bound methods, not lambdas: a lambda holding ``self`` makes a reference
                # cycle with the view, and the collector then clears the plot items in an
                # order Qt does not survive quietly.
                plot.getViewBox().sigRangeChanged.connect(self._schedule_lod)
                plot.getViewBox().sigResized.connect(self._schedule_lod)

            if i == self.RT_TRACK:
                plot.setVisible(False)  # until a result with ROCK_TYPE is plotted
            if i == self.RESID_TRACK:
                plot.setVisible(False)  # until a result with SW_SHF_RESID is plotted
            self.plot_widgets.append(plot)

        # Connect mouse move signal ONCE (not per track) - critical for performance
        if self.plot_widgets:
            self.plot_widgets[0].scene().sigMouseMoved.connect(self._on_mouse_moved)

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
        for i, plot in enumerate(self.plot_widgets):
            if plot.isVisible() and plot.sceneBoundingRect().contains(pos):
                mousePoint = plot.getViewBox().mapSceneToView(pos)
                depth = mousePoint.y()
                x_val = mousePoint.x()

                # Update all crosshairs
                for j, (vLine, hLine) in enumerate(self.crosshairs):
                    if j == i:
                        vLine.setPos(x_val)
                    hLine.setPos(depth)

                # Update depth label
                self.depth_label.setText(f"Depth: {depth:.1f} ft")

                # Get values at this depth
                values = self._get_values_at_depth(depth)
                if values:
                    self.value_label.setText(self.format_readout(values, depth))

                self.cursor_moved.emit(depth, values)
                break

    def format_readout(self, values: dict, depth: float = None) -> str:
        """Readout of every curve with its unit; the label wraps, nothing is cut."""
        rt_keys = ("ROCK_TYPE", "FZI")
        text = ts.readout_text(
            {k: v for k, v in values.items() if k not in rt_keys}, self.curve_units
        )
        if "ROCK_TYPE" in values:
            rt_text = ts.rock_type_readout(values, self._rock_source_at(depth))
            text = f"{text} | {rt_text}" if text else rt_text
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
        plot = self.plot_widgets[self.RT_TRACK]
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
        for rock_type in sorted({b[2] for b in bands if b[2] >= 1}):
            color = get_rock_type_color(rock_type, n_types)
            plot.plot([], [], pen=None, symbol="s", symbolBrush=color,
                      symbolPen=pg.mkPen(None), name=f"RT {rock_type}")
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
        plot = self.plot_widgets[self.RESID_TRACK]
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
            raw.astype(float), depth, pen=pen, name=label
        )
        self._color_keys["SW_SHF_RESID"] = "SW_SHF_RESID"
        self._full["SW_SHF_RESID"] = (raw.astype(float), np.asarray(depth, dtype=float))
        self._widths["SW_SHF_RESID"] = pen.widthF()
        plot.setXRange(lo, hi, padding=0)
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
                ``sw_other``. Curves with ``lo``/``hi`` are normalised to 0-1
                and their axis shows the real values.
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
        self._rt_source = None
        has_rt = "ROCK_TYPE" in data.columns and len(self.plot_widgets) > self.RT_TRACK
        if len(self.plot_widgets) > self.RT_TRACK:
            self.plot_widgets[self.RT_TRACK].setVisible(has_rt)
        has_resid = (
            "SW_SHF_RESID" in data.columns and len(self.plot_widgets) > self.RESID_TRACK
        )
        if len(self.plot_widgets) > self.RESID_TRACK:
            self.plot_widgets[self.RESID_TRACK].setVisible(has_resid)

        # Default configuration if not provided
        if curve_config is None:
            curve_config = self._default_curve_config(data.columns.tolist())

        sw_model = ts.primary_sw_model(data)

        # Plot each track
        for track_idx, curves in curve_config.items():
            if track_idx >= len(self.plot_widgets):
                continue

            plot = self.plot_widgets[track_idx]
            axes_used = {}  # "bottom"/"top" -> (lo, hi, scale, label)
            spec_normalised = False

            for curve_info in curves:
                curve_name, color, log_scale = curve_info[:3]
                value_range = curve_info[3] if len(curve_info) > 3 else None
                opts = curve_info[4] if len(curve_info) > 4 else {}

                if curve_name in CURVE_COLORS or curve_name == "RT":
                    color = _current_curve_color(curve_name)

                if curve_name not in data.columns:
                    continue
                if opts.get("sw_other") and "SW" in data.columns:
                    # The primary's own source column would only repeat the solid line.
                    if np.allclose(
                        data[curve_name].values.astype(float),
                        data["SW"].values.astype(float),
                        equal_nan=True,
                    ):
                        continue

                key = self._theme_key(curve_name, color)
                if key is not None:
                    self._color_keys[curve_name] = key

                raw = data[curve_name].values
                curve_data = raw.astype(float).copy()
                dashed = bool(opts.get("dashed"))
                label = opts.get("label") or curve_name
                if opts.get("sw_primary"):
                    label = ts.sw_primary_label(sw_model)

                # Store original data for crosshair lookup
                self.curves_data[curve_name] = (depth, raw)
                self.curve_units[curve_name] = opts.get("unit", "")
                self.curve_labels[curve_name] = label

                if "lo" in opts and "hi" in opts:
                    # Normalised display; the axis carries the real scale.
                    scale = opts.get("scale", "linear")
                    curve_data = ts.normalize(curve_data, opts["lo"], opts["hi"], scale)
                    spec_normalised = True
                    axes_used.setdefault(
                        opts.get("axis", "bottom"),
                        (opts["lo"], opts["hi"], scale, opts.get("axis_label", label)),
                    )
                elif log_scale:
                    # Legacy log display (curves without a track spec)
                    curve_data = np.log10(np.maximum(curve_data, 0.001))
                elif value_range is not None:
                    # Normalize to 0-1 range for display
                    vmin, vmax = value_range
                    curve_data = (curve_data - vmin) / (vmax - vmin)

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
                curve_item = plot.plot(curve_data, depth, pen=pen, name=label,
                                       antialias=self._gpu)
                self.curve_items[curve_name] = curve_item
                self._full[curve_name] = (curve_data, np.asarray(depth, dtype=float))
                self._widths[curve_name] = width

            self._apply_track_axes(plot, axes_used)

            # Set X range for normalized tracks (0-1)
            if spec_normalised or track_idx in [0, 1, 2, 4]:
                plot.setXRange(0, 1, padding=0.02)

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
        if len(finite):
            # The drawn curves are cut to the visible depths, so each track gets an item that
            # tells auto-range how far the full curves reach.
            for track_idx, plot in enumerate(self.plot_widgets):
                reach = [v for name, (v, _d) in self._full.items()
                         if self.curve_items[name].getViewBox() is plot.getViewBox()]
                reach = np.concatenate(reach) if reach else np.array([])
                reach = reach[np.isfinite(reach)]
                if track_idx == 0 and not len(reach):
                    # The first track's auto-range sets the depths of all: frame the well
                    # even when this track has nothing to draw.
                    reach = np.array([0.0, 1.0])
                if len(reach):
                    plot.addItem(_Extent(float(reach.min()), float(reach.max()),
                                         float(finite.min()), float(finite.max())))
        self._fit_pens()
        self._lod_timer.start()
        self._fit_legends()
        self._legend_timer.start()      # again once the tracks have their width

        self._home_x = [
            None if plot.getViewBox().autoRangeEnabled()[0] is not False
            else tuple(plot.getViewBox().viewRange()[0])
            for plot in self.plot_widgets
        ]

        # Auto-range Y only on first track (others are linked)
        if self.plot_widgets:
            self.plot_widgets[0].enableAutoRange(axis="y")
            # Disable Y auto-range on linked tracks to prevent conflicts
            for plot in self.plot_widgets[1:]:
                plot.disableAutoRange(axis="y")

    @staticmethod
    def _theme_key(name: str, color) -> str:
        """The theme colour ``color`` is, for a curve ``name``; None for any other colour."""
        for key in (name, name.removesuffix("_ML"), "SW", "SW_DEFAULT"):
            if key in PLOT_COLORS and get_plot_color(key) == color:
                return key
        return None

    def _apply_track_axes(self, plot, axes_used: dict):
        """Give a track's axes real-value ticks and labels (or reset them)."""
        for side in ("bottom", "top"):
            axis = plot.getAxis(side)
            if not isinstance(axis, RealValueAxis):
                continue
            if side in axes_used:
                lo, hi, scale, label = axes_used[side]
                axis.set_real_ticks(ts.axis_ticks(lo, hi, scale))
                plot.setLabel(side, label)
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

    def _default_curve_config(self, columns: list) -> dict:
        """Generate the default curve configuration from the shared track specs."""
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
                                 ("WATER_FREE_FLAG", "Water-free")):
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

            # Re-add depth region to first track
            if i == 0 and self.depth_region is not None:
                plot.addItem(self.depth_region, ignoreBounds=True)

        for plot in self.plot_widgets:
            for side in ("bottom", "top"):
                axis = plot.getAxis(side)
                if isinstance(axis, RealValueAxis):
                    axis.set_real_ticks(None)
            plot.hideAxis("top")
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
        self._depth_array = None
        self.clear_formation_tops()

    def reset_view(self):
        """Return every track to its X range as drawn and to the full depth range."""
        if not HAS_PYQTGRAPH or not self.plot_widgets:
            return

        for plot, x_range in zip(self.plot_widgets, self._home_x):
            if x_range is None:
                plot.enableAutoRange(axis="x")
            else:
                plot.setXRange(*x_range, padding=0)
        # Y only on the first track: the others are linked to it.
        self.plot_widgets[0].enableAutoRange(axis="y")

    def set_depth_range(self, top: float, bottom: float, padding=None):
        """Set the visible depth range. ``padding`` 0 shows exactly that range; None leaves
        a small margin."""
        if not HAS_PYQTGRAPH or not self.plot_widgets:
            return

        self._updating_region = True
        self.plot_widgets[0].setYRange(top, bottom, padding=padding)
        if self.depth_region:
            self.depth_region.setRegion([top, bottom])
        self._updating_region = False
        self.depth_changed.emit(top, bottom)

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

        if not tops_list:
            return

        # Add lines and labels to first track
        plot = self.plot_widgets[0]

        for top in tops_list:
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
        if not HAS_PYQTGRAPH or not self.plot_widgets:
            return

        plot = self.plot_widgets[0]

        for line in self.formation_lines:
            try:
                plot.removeItem(line)
            except:
                pass

        for label in self.formation_labels:
            try:
                plot.removeItem(label)
            except:
                pass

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
