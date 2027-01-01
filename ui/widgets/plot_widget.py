"""
Plot Widget for Petrophyter PyQt
Matplotlib/pyqtgraph wrapper for plotting.
"""

from PyQt6.QtWidgets import QWidget, QVBoxLayout, QSizePolicy
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtGui import QPalette, QColor
import matplotlib

matplotlib.use("QtAgg")
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.backends.backend_qtagg import NavigationToolbar2QT as NavigationToolbar
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter
import numpy as np
import pandas as pd
from typing import Optional, List, Tuple, Dict

from themes.colors import (
    get_plot_chrome, get_plot_color, get_rock_type_color, TITLE_SIZE, LABEL_SIZE,
)
from themes.icon_loader import get_icon
from themes.tokens import PLOT_COLORS

from . import track_specs as ts

_TOOLBAR_ICONS = {
    "home": "house",
    "back": "arrow-left",
    "forward": "arrow-right",
    "pan": "move",
    "zoom": "zoom-in",
    "save": "save",
    "tune": "sliders-horizontal",
    "subplots": "settings-2",
}


def ml_segments(flag) -> list:
    """``(first, last)`` row runs where the ML flag is 2 (outside the training range)."""
    flag = np.nan_to_num(np.asarray(flag, dtype=float), nan=0.0) == 2
    runs, start = [], None
    for i, on in enumerate(flag):
        if on and start is None:
            start = i
        elif not on and start is not None:
            runs.append((start, i - 1))
            start = None
    if start is not None:
        runs.append((start, len(flag) - 1))
    return runs


def _has_ml_curve(data, ctype: str) -> bool:
    column = f"{ctype}_ML"
    return column in data.columns and bool(
        np.isfinite(pd.to_numeric(data[column], errors="coerce").to_numpy(dtype=float)).any())


def _plot_ml_curve(ax, data, depth, ctype: str, label: Optional[str] = None) -> bool:
    """Draw ``<ctype>_ML`` dashed in the curve's colour, labelled (ML); hatch flag-2 intervals.

    A modelled curve must never look like a measurement. Returns whether anything was drawn.
    """
    column = f"{ctype}_ML"
    if not _has_ml_curve(data, ctype):
        return False
    values = pd.to_numeric(data[column], errors="coerce").to_numpy(dtype=float)
    depth = np.asarray(depth, dtype=float)
    ax.plot(values, depth, color=get_plot_color(ctype), linewidth=1.0, linestyle="--",
            label=label or f"{ctype} (ML)")
    flag_column = f"{column}_FLAG"
    if flag_column in data.columns:
        for first, last in ml_segments(data[flag_column].to_numpy()):
            ax.axhspan(depth[first], depth[last], facecolor="none", hatch="////",
                       edgecolor=get_plot_color(ctype), alpha=0.35, linewidth=0.0)
    return True

class _ChromeCanvas(FigureCanvas):
    """Canvas that re-applies theme chrome to titles, labels and legends before drawing."""

    def __init__(self, figure, chrome_hook):
        super().__init__(figure)
        self._chrome_hook = chrome_hook

    def draw(self):
        self._chrome_hook()
        super().draw()


class PlotWidget(QWidget):
    """
    Widget for displaying Matplotlib plots.
    Provides a canvas and optional toolbar for interactive plots.
    """

    def __init__(
        self, parent=None, show_toolbar: bool = True, figsize: Tuple[int, int] = (8, 6)
    ):
        super().__init__(parent)

        self._chrome = get_plot_chrome()
        self._bg_color = self._chrome["figure"]
        self._axes_color = self._chrome["axes"]
        self._grid_color = self._chrome["grid"]
        self._text_color = self._chrome["text"]
        self._spine_color = self._chrome["spine"]

        # Set figure with theme background
        self.figure = Figure(figsize=figsize, dpi=100, facecolor=self._bg_color)
        self.canvas = _ChromeCanvas(self.figure, self._apply_text_chrome)
        self.canvas.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )

        # Set canvas palette to the current plot chrome.
        canvas_palette = self.canvas.palette()
        canvas_palette.setColor(QPalette.ColorRole.Window, QColor(self._bg_color))
        canvas_palette.setColor(QPalette.ColorRole.Base, QColor(self._bg_color))
        self.canvas.setPalette(canvas_palette)
        self.canvas.setAutoFillBackground(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        if show_toolbar:
            self.toolbar = NavigationToolbar(self.canvas, self)

            # Set toolbar palette to the current plot chrome.
            toolbar_palette = self.toolbar.palette()
            toolbar_palette.setColor(QPalette.ColorRole.Window, QColor(self._bg_color))
            toolbar_palette.setColor(QPalette.ColorRole.Base, QColor(self._bg_color))
            self.toolbar.setPalette(toolbar_palette)
            self.toolbar.setAutoFillBackground(True)

            # Force toolbar and all actions enabled to prevent pale/disabled icons
            self.toolbar.setEnabled(True)
            for action in self.toolbar.actions():
                action.setEnabled(True)

            # Replace the stock matplotlib icons with themed Lucide icons.
            self._apply_custom_toolbar_icons()

            layout.addWidget(self.toolbar)
        else:
            self.toolbar = None

        layout.addWidget(self.canvas)

    def _style_axes(self, ax):
        """Apply current chrome to an existing Matplotlib axes."""
        ax.set_facecolor(self._axes_color)
        ax.tick_params(axis="both", colors=self._text_color)
        for spine in ax.spines.values():
            spine.set_color(self._spine_color)
        ax.grid(color=self._grid_color)

    def _apply_text_chrome(self):
        """Titles, axis labels and legends follow the plot chrome (curve colors untouched)."""
        text = self._text_color
        for ax in self.figure.axes:
            for title in (ax.title, ax._left_title, ax._right_title):
                title.set_color(text)
            ax.xaxis.label.set_color(text)
            ax.yaxis.label.set_color(text)
            legend = ax.get_legend()
            if legend is not None:
                frame = legend.get_frame()
                frame.set_facecolor(self._axes_color)
                frame.set_edgecolor(self._spine_color)
                for label in legend.get_texts():
                    label.set_color(text)
                if legend.get_title() is not None:
                    legend.get_title().set_color(text)
        if self.figure._suptitle is not None:
            self.figure._suptitle.set_color(text)

    def update_theme_colors(self):
        """Update figure, axes, toolbar and text chrome to match the theme."""
        self._chrome = get_plot_chrome()
        self._bg_color = self._chrome["figure"]
        self._axes_color = self._chrome["axes"]
        self._grid_color = self._chrome["grid"]
        self._text_color = self._chrome["text"]
        self._spine_color = self._chrome["spine"]
        self.figure.set_facecolor(self._bg_color)
        palette = self.canvas.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor(self._bg_color))
        palette.setColor(QPalette.ColorRole.Base, QColor(self._bg_color))
        self.canvas.setPalette(palette)
        if self.toolbar is not None:
            toolbar_palette = self.toolbar.palette()
            toolbar_palette.setColor(QPalette.ColorRole.Window, QColor(self._bg_color))
            toolbar_palette.setColor(QPalette.ColorRole.Base, QColor(self._bg_color))
            self.toolbar.setPalette(toolbar_palette)
            self._apply_custom_toolbar_icons()
        for ax in self.figure.axes:
            self._style_axes(ax)
        self.canvas.draw_idle()

    def refresh_theme(self):
        """Refresh plot chrome for the theme manager callback wiring."""
        self.update_theme_colors()

    def _apply_custom_toolbar_icons(self):
        """Override Matplotlib toolbar icons with themed Lucide icons."""
        if self.toolbar is None:
            return

        for action in self.toolbar.actions():
            action_text = action.text().lower()
            action_tooltip = action.toolTip().lower()

            # Determine which icon to use based on action text/tooltip
            key = None

            if "home" in action_text or "home" in action_tooltip:
                key = "home"
            elif "back" in action_text or "back" in action_tooltip:
                key = "back"
            elif "forward" in action_text or "forward" in action_tooltip:
                key = "forward"
            elif "pan" in action_text or "pan" in action_tooltip:
                key = "pan"
            elif "zoom" in action_text or "zoom" in action_tooltip:
                key = "zoom"
            elif "save" in action_text or "save" in action_tooltip:
                key = "save"
            # "Configure subplots" or "Edit axis, curve and image parameters"
            elif (
                "axis, curve" in action_tooltip
                or "edit axis" in action_tooltip
                or "customize" in action_text
            ):
                key = "tune"
            # Regular "Subplots" button (grid layout)
            elif "subplots" in action_text or "subplot" in action_tooltip:
                key = "subplots"

            if key:
                action.setIcon(get_icon(_TOOLBAR_ICONS[key]))

    def clear(self):
        """Clear the figure."""
        self.figure.clear()
        self.canvas.draw()

    def get_axes(self, rows: int = 1, cols: int = 1, **kwargs):
        """Get axes for plotting."""
        self.figure.clear()
        if rows == 1 and cols == 1:
            ax = self.figure.add_subplot(111, **kwargs)
            self._style_axes(ax)
            return ax
        else:
            axes = self.figure.subplots(rows, cols, **kwargs)
            # Set facecolor for all axes
            if hasattr(axes, "flat"):
                for ax in axes.flat:
                    self._style_axes(ax)
            return axes

    def refresh(self):
        """Refresh the canvas."""
        self.figure.tight_layout()
        self.canvas.draw()


class LogTrackPlot(PlotWidget):
    """
    Specialized widget for multi-track log display.
    """

    def __init__(self, parent=None, n_tracks: int = 5):
        super().__init__(parent, show_toolbar=True, figsize=(12, 8))
        self.n_tracks = n_tracks
        self.axes = []

    def create_tracks(self, depth: np.ndarray, depth_range: Tuple[float, float] = None):
        """Create the track axes."""
        self.figure.clear()
        self.axes = []

        # Create subplots with shared y-axis
        for i in range(self.n_tracks):
            if i == 0:
                ax = self.figure.add_subplot(1, self.n_tracks, i + 1)
            else:
                ax = self.figure.add_subplot(
                    1, self.n_tracks, i + 1, sharey=self.axes[0]
                )

            ax.grid(True, alpha=0.3)
            self._style_axes(ax)
            self.axes.append(ax)
        self.axes[0].invert_yaxis()                # once: the tracks share the axis

        # Set depth range
        if depth_range:
            self.axes[0].set_ylim(depth_range[1], depth_range[0])

        # Only show y-axis label on first track
        self.axes[0].set_ylabel("Depth (ft)")
        for ax in self.axes[1:]:
            ax.tick_params(labelleft=False)

        return self.axes

    def plot_curve(
        self,
        track_idx: int,
        x_data: np.ndarray,
        y_data: np.ndarray,
        color: str = "black",
        label: str = None,
        x_range: Tuple[float, float] = None,
        log_scale: bool = False,
        linewidth: float = 0.8,
    ):
        """Plot a curve on a specific track."""
        if track_idx >= len(self.axes):
            return

        ax = self.axes[track_idx]
        ax.plot(x_data, y_data, color=color, linewidth=linewidth, label=label)

        if x_range:
            ax.set_xlim(x_range)

        if log_scale:
            ax.set_xscale("log")

        if label:
            ax.legend(loc="upper right", fontsize=8)

    def set_track_title(self, track_idx: int, title: str):
        """Set title for a track."""
        if track_idx < len(self.axes):
            self.axes[track_idx].set_title(title, fontsize=TITLE_SIZE)


class HistogramPlot(PlotWidget):
    """Widget for histogram plots."""

    def __init__(self, parent=None):
        super().__init__(parent, show_toolbar=False, figsize=(4, 3))

    def plot_histogram(
        self,
        data: pd.Series,
        title: str = "Histogram",
        bins: int = 50,
        color: str = None,
        x_label: str = None,
    ):
        """Plot a histogram."""
        self.figure.clear()
        if color is None:
            color = get_plot_color("DEFAULT_HISTOGRAM")
        ax = self.figure.add_subplot(111)
        self._style_axes(ax)

        # Remove NaN
        clean_data = data.dropna()

        ax.hist(
            clean_data,
            bins=bins,
            color=color,
            alpha=0.7,
            edgecolor=self._chrome["figure"],
        )
        ax.set_title(title, fontsize=TITLE_SIZE)

        if x_label:
            ax.set_xlabel(x_label, fontsize=LABEL_SIZE)
        ax.set_ylabel("Frequency", fontsize=LABEL_SIZE)

        # Add mean and median lines
        mean_val = clean_data.mean()
        median_val = clean_data.median()

        ax.axvline(
            mean_val,
            color=get_plot_color("CORE_PERM"),
            linestyle="--",
            linewidth=1,
            label=f"Mean: {mean_val:.3f}",
        )
        ax.axvline(
            median_val,
            color=get_plot_color("MEDIAN_LINE"),
            linestyle=":",
            linewidth=1,
            label=f"Median: {median_val:.3f}",
        )
        ax.legend(fontsize=8)

        self.figure.tight_layout()
        self.canvas.draw()


class CrossPlot(PlotWidget):
    """Widget for crossplot visualization."""

    def __init__(self, parent=None):
        super().__init__(parent, show_toolbar=True, figsize=(5, 4))

    def plot_crossplot(
        self,
        x_data: pd.Series,
        y_data: pd.Series,
        color_data: pd.Series = None,
        x_label: str = "X",
        y_label: str = "Y",
        title: str = "Crossplot",
        colorbar_label: str = None,
        x_range: tuple = None,
        y_range: tuple = None,
        invert_x: bool = False,
        invert_y: bool = False,
        grid_style: str = "major",
    ):
        """Create a crossplot with professional styling.
        
        Args:
            x_data, y_data: Data series to plot
            color_data: Optional color-by series
            x_label, y_label: Axis labels
            title: Plot title
            colorbar_label: Label for colorbar
            x_range: (min, max) for x-axis, or None for auto
            y_range: (min, max) for y-axis, or None for auto
            invert_x: Invert x-axis (e.g., for NPHI)
            invert_y: Invert y-axis (e.g., for RHOB)
            grid_style: 'major', 'both', or 'none'
        """
        self.figure.clear()
        ax = self.figure.add_subplot(111)
        self._style_axes(ax)

        # Remove NaN from both series
        mask = x_data.notna() & y_data.notna()
        x = x_data[mask]
        y = y_data[mask]

        if color_data is not None:
            c = color_data[mask]
            scatter = ax.scatter(x, y, c=c, cmap="viridis", alpha=0.6, s=8, edgecolors='none')
            cbar = self.figure.colorbar(scatter, ax=ax, pad=0.02)
            if colorbar_label:
                cbar.set_label(colorbar_label, fontsize=LABEL_SIZE)
            cbar.ax.tick_params(labelsize=8)
        else:
            ax.scatter(
                x, y, alpha=0.6, s=8, color=get_plot_color("DEFAULT_SCATTER"), edgecolors="none"
            )

        # Set axis ranges
        if x_range:
            ax.set_xlim(x_range)
        if y_range:
            ax.set_ylim(y_range)
            
        # Invert axes if needed
        if invert_x:
            ax.invert_xaxis()
        if invert_y:
            ax.invert_yaxis()

        ax.set_xlabel(x_label, fontsize=LABEL_SIZE)
        ax.set_ylabel(y_label, fontsize=LABEL_SIZE)
        ax.set_title(title, fontsize=TITLE_SIZE)
        
        # Professional grid styling
        if grid_style == "both":
            ax.grid(True, which='major', alpha=0.5, linestyle='-', linewidth=0.8)
            ax.grid(True, which='minor', alpha=0.2, linestyle=':', linewidth=0.5)
            ax.minorticks_on()
        elif grid_style == "major":
            ax.grid(True, which='major', alpha=0.4, linestyle='-', linewidth=0.6)
        
        # Better tick styling
        ax.tick_params(axis='both', which='major', labelsize=8)

        self.figure.tight_layout()
        self.canvas.draw()

    def plot_neutron_density(
        self,
        nphi: pd.Series,
        rhob: pd.Series,
        color_data: pd.Series = None,
        colorbar_label: str = "Vsh",
        title: str = "Neutron-Density Crossplot",
    ):
        """Standard Neutron-Density crossplot with industry-standard scales.
        
        Standard petrophysics scales:
        - NPHI: 0.45 to -0.15 (reversed, limestone scale)
        - RHOB: 1.95 to 2.95 g/cc
        """
        self.plot_crossplot(
            x_data=nphi,
            y_data=rhob,
            color_data=color_data,
            x_label="NPHI (v/v)",
            y_label="RHOB (g/cc)",
            title=title,
            colorbar_label=colorbar_label,
            x_range=(0.45, -0.15),  # Standard limestone scale, reversed
            y_range=(1.95, 2.95),   # Standard density range
            invert_x=False,  # Already reversed via range
            invert_y=True,   # Low density at top
            grid_style="both",
        )
        
    def plot_porosity_perm(
        self,
        phie: pd.Series,
        perm: pd.Series,
        color_data: pd.Series = None,
        colorbar_label: str = "Vsh",
        title: str = "Porosity-Permeability",
        log_perm: bool = True,
    ):
        """Standard Porosity-Permeability crossplot.
        
        Standard scales:
        - PHIE: 0 to 0.4 (or auto)
        - Perm: log scale, 0.001 to 10000 mD
        """
        if log_perm:
            perm_plot = np.log10(perm.clip(lower=0.001))
            y_label = "log₁₀(K) [mD]"
            y_range = (-3, 4)  # 0.001 to 10000 mD
        else:
            perm_plot = perm
            y_label = "Permeability (mD)"
            y_range = None
            
        self.plot_crossplot(
            x_data=phie,
            y_data=perm_plot,
            color_data=color_data,
            x_label="PHIE (v/v)",
            y_label=y_label,
            title=title,
            colorbar_label=colorbar_label,
            x_range=(0, 0.40),
            y_range=y_range,
            grid_style="both",
        )


class CompositeLogPlot(PlotWidget):
    """Widget for composite petrophysics log display."""

    def __init__(self, parent=None):
        super().__init__(parent, show_toolbar=True, figsize=(14, 10))

    def _plot_rock_type_track(self, ax, depth, results, margin_min, n_types=None):
        """Stepped rock-type bands with fill_betweenx; weak bands are hatched."""
        margin = results["RT_MARGIN"].values if "RT_MARGIN" in results.columns else None
        source = (results["ROCK_TYPE_SOURCE"].values
                  if "ROCK_TYPE_SOURCE" in results.columns else None)
        rt = results["ROCK_TYPE"].values
        bands = ts.rock_type_bands(depth, rt, margin, source, margin_min)
        n_types = n_types or int(np.nanmax(np.append(np.asarray(rt, dtype=float), 0)))
        # One PolyCollection for all solid bands (per-face colours) and one hatched
        # collection per colour for the weak bands: a bounded artist count however
        # many bands there are.
        from matplotlib.collections import PolyCollection
        from matplotlib.patches import Patch
        from matplotlib.colors import to_rgba
        order = []
        solid_verts, solid_colors = [], []
        weak = {}
        for top, base, rock_type, faded in bands:
            if rock_type not in order:
                order.append(rock_type)
            rect = ((0, top), (1, top), (1, base), (0, base))
            color = get_rock_type_color(rock_type, n_types)
            if faded:
                weak.setdefault(color, []).append(rect)
            else:
                solid_verts.append(rect)
                solid_colors.append(to_rgba(color))
        if solid_verts:
            ax.add_collection(PolyCollection(
                solid_verts, facecolors=solid_colors, edgecolors="none", linewidths=0))
        for color, verts in weak.items():
            ax.add_collection(PolyCollection(
                verts, facecolors=[to_rgba(color, 0.45)], edgecolors=[to_rgba(color)],
                linewidths=0, hatch="///"))
        if bands:
            ax.autoscale_view(scalex=False)
        seen = set(order)
        handles = [Patch(facecolor=get_rock_type_color(rt_, n_types), label=f"RT {rt_}")
                   for rt_ in order if rt_ >= 1]
        ax.set_xlim(0, 1)
        ax.set_xticks([])
        ax.set_title("Rock Type", fontsize=TITLE_SIZE)
        if handles:
            ax.legend(handles=handles, loc="upper right", fontsize=6)

    @staticmethod
    def _label_depth_with_tvd(ax, depth, tvd):
        """Each depth label gets the TVD of the deviation survey under it."""
        md, t = np.asarray(depth, dtype=float), np.asarray(tvd, dtype=float)
        ok = np.isfinite(md) & np.isfinite(t)
        if ok.sum() < 2:
            return
        order = np.argsort(md[ok])
        md, t = md[ok][order], t[ok][order]

        def text(value, _pos=None):
            if not md[0] <= value <= md[-1]:
                return f"{value:g}"
            return f"{value:g}\n({np.interp(value, md, t):.0f})"

        ax.yaxis.set_major_formatter(FuncFormatter(text))
        ax.set_ylabel("Depth (ft), TVD in brackets", fontsize=LABEL_SIZE)

    @staticmethod
    def _plot_core(ax, points, kind: str, color_key: str, spec, depth):
        """Core plugs within the drawn depths, as diamonds; one beyond the scale of the track
        is a hollow marker at its edge, as in the Interactive view."""
        if not points or kind not in points or len(depth) == 0:
            return
        plug_depth, values = (np.asarray(a, dtype=float) for a in points[kind][:2])
        shown = (np.isfinite(values) & (plug_depth >= np.nanmin(depth))
                 & (plug_depth <= np.nanmax(depth)))
        if not shown.any():
            return
        plug_depth, values = plug_depth[shown], values[shown]
        low, high = sorted((spec.lo, spec.hi))
        inside = (values >= low) & (values <= high)
        order = np.argsort(~inside, kind="stable")     # the legend shows the first marker
        plug_depth, values, inside = plug_depth[order], values[order], inside[order]
        color = get_plot_color(color_key)
        ax.scatter(
            np.clip(values, low, high), plug_depth, s=20, marker="D", zorder=5, label="Core",
            facecolors=[color if ok else "none" for ok in inside],
            edgecolors=get_plot_chrome()["text"], linewidths=0.6,
        )

    @staticmethod
    def _plot_flags(ax, filtered, depth):
        """Net pay, the rest of the net reservoir and the screening flags as shaded bands."""
        if "NET_PAY_FLAG" in filtered.columns:
            pay = filtered["NET_PAY_FLAG"].values
            ax.fill_betweenx(
                depth, 0, pay, color=get_plot_color("PAY"), alpha=0.7, label="Pay"
            )
        if "NET_RES_FLAG" in filtered.columns:
            res = filtered["NET_RES_FLAG"].values
            # Only show reservoir where not already pay
            res_only = res.copy()
            if "NET_PAY_FLAG" in filtered.columns:
                res_only = res - filtered["NET_PAY_FLAG"].values
                res_only = np.clip(res_only, 0, 1)
            ax.fill_betweenx(
                depth, 0, res_only, color=get_plot_color("RES_FILL"), alpha=0.5, label="Res"
            )
        lrlc_flags = [
            (c, lbl)
            for c, lbl in (("LRLC_FLAG", "LRLC"), ("ELASTIC_FLAG", "Elastic"),
                          ("WATER_FREE_FLAG", "Water-free"), ("BAD_HOLE_FLAG", "Bad hole"))
            if c in filtered.columns
        ]
        for col, lbl in lrlc_flags:
            ax.fill_betweenx(
                depth,
                0,
                np.nan_to_num(filtered[col].values.astype(float)),
                color=get_plot_color(col),
                alpha=0.35,
                label=lbl,
            )
        ax.set_xlim(0, 1)
        ax.set_title("Pay Flags", fontsize=TITLE_SIZE)
        ax.set_xlabel("Flag", fontsize=LABEL_SIZE)
        if (
            "NET_PAY_FLAG" in filtered.columns
            or "NET_RES_FLAG" in filtered.columns
            or lrlc_flags
        ):
            ax.legend(loc="upper right", fontsize=6)

    @staticmethod
    def _plot_hcpv(ax, filtered, depth, hcpv_curves):
        """HCPV curves, given as (column, colour, log, x_range); the cumulative ones dashed."""
        hcpv_drawn = False
        for name, color, _log, x_range in hcpv_curves:
            if name not in filtered.columns:
                continue
            cumulative = name.startswith("HCPV_CUM")
            ax.plot(
                filtered[name].values,
                depth,
                color=color or get_plot_color(name),
                linewidth=1.0 if cumulative else 0.8,
                linestyle="--" if cumulative else "-",
                label=name,
            )
            if x_range:
                ax.set_xlim(*x_range)
            hcpv_drawn = True

        ax.set_title("HCPV", fontsize=TITLE_SIZE)
        ax.set_xlabel("Volume (ft)", fontsize=LABEL_SIZE)
        if hcpv_drawn:
            ax.legend(loc="upper right", fontsize=6)

    @staticmethod
    def _plot_residual(ax, filtered, depth):
        """Sw minus the saturation-height Sw on its fixed range, with a zero line."""
        r_lo, r_hi = ts.SHF_RESID_RANGE
        ax.plot(
            filtered["SW_SHF_RESID"].values,
            depth,
            color=get_plot_color("SW_SHF_RESID"),
            linewidth=0.8,
            label="Sw − Sw SHF",
        )
        ax.axvline(0.0, color=get_plot_color("grid"), linewidth=0.8)
        ax.set_xlim(r_lo, r_hi)
        ax.set_title(ts.SHF_RESID_TITLE, fontsize=TITLE_SIZE)
        ax.set_xlabel("Sw − Sw SHF (v/v)", fontsize=LABEL_SIZE)

    @staticmethod
    def _plot_tops(axes, formation_tops, depth_range=None):
        """A line on every track at each formation top, with its name on the first track."""
        if formation_tops is not None:
            tops_list = []
            if hasattr(formation_tops, "formations") and isinstance(
                formation_tops.formations, list
            ):
                for fm in formation_tops.formations:
                    tops_list.append({"name": fm.name, "top_depth": fm.top_depth})

            for top in tops_list:
                top_depth = top.get("top_depth", 0)
                name = top.get("name", "")
                if depth_range and not depth_range[0] <= top_depth <= depth_range[1]:
                    continue                 # a line there would stretch the depth axis

                # Draw horizontal line on all axes
                for ax in axes:
                    ax.axhline(
                        y=top_depth,
                        color=get_plot_color("FORMATION_TOP"),
                        linestyle="--",
                        linewidth=1,
                        alpha=0.8,
                    )

                # Add label on first axis
                axes[0].text(
                    0.02,
                    top_depth,
                    name,
                    fontsize=6,
                    color=get_plot_color("FORMATION_TOP"),
                    verticalalignment="bottom",
                    clip_on=True,
                    transform=axes[0].get_yaxis_transform(),
                )

    def _finish(self, axes, depth_range=None, top=0.95):
        """The depths asked for, and the room around the tracks."""
        if depth_range:
            # Exactly these depths, with room above for the name of a top at the first one.
            margin = 0.02 * (depth_range[1] - depth_range[0])
            axes[0].set_ylim(depth_range[1] + margin, depth_range[0] - margin)
        # Explicitly set margins to ensure x-axis labels visible
        # Revert bottom margin to normal since we use single scale
        self.figure.subplots_adjust(
            left=0.06, right=0.98, top=top, bottom=0.08, wspace=0.15
        )
        self.canvas.draw()

    def plot_petrophysics_summary(
        self,
        results: pd.DataFrame,
        depth_range: Tuple[float, float] = None,
        formation_tops=None,
        hcpv_curves: list = None,
        rt_margin_min: float = 0.05,
        rt_count: int = None,
        rt_curve: str = "RT",
        core_points: dict = None,
    ):
        """
        Create a 5-track petrophysics summary log:
        Track 1: GR + Vsh
        Track 2: Porosity (PHIE, PHID, PHIN)
        Track 3: Water Saturation (SW methods)
        Track 4: Permeability (log scale)
        Track 5: Pay flags

        Args:
            results: DataFrame with petrophysics results
            depth_range: Optional tuple (top, bottom) for depth filtering
            formation_tops: Optional FormationTops object for overlay
            hcpv_curves: Optional HCPV track curves as (column, colour, log,
                x_range) tuples; the track is left out when the results have none
                of them, as with ``[]``. ``None`` keeps the Net Pay default.
            rt_margin_min: bands with RT_MARGIN below this are drawn hatched
                (Rock Type track, only when the results have ROCK_TYPE).
            rt_count: number of rock types in the definitions (colour spacing).
            rt_curve: mapped resistivity mnemonic; the Resistivity track is drawn
                only when LRLC columns (RT_SW, RT_CUT, LRLC_FLAG) are present.
            core_points: core plugs as ``InteractiveLogPlot.set_core_points`` takes them.
        """
        self.figure.clear()

        if "DEPTH" not in results.columns:
            return

        depth = results["DEPTH"].values

        # Apply depth filter
        if depth_range:
            mask = (depth >= depth_range[0]) & (depth <= depth_range[1])
            depth = depth[mask]
            filtered = results[mask]
        else:
            filtered = results
            mask = np.ones(len(depth), dtype=bool)

        # Create 6 tracks, and a seventh for the rock types when the results have them
        has_rock = "ROCK_TYPE" in filtered.columns
        has_resid = "SW_SHF_RESID" in filtered.columns
        has_lrlc_rt = rt_curve in filtered.columns and any(
            c in filtered.columns
            for c in ("RT_SW", "RT_CUT", "LRLC_FLAG", "RT_SAND", "RT_PYR", "RT_INV", "RXO_INV",
                      "RT_DECON")
        )
        has_hcpv = hcpv_curves is None or any(c[0] in filtered.columns for c in hcpv_curves)
        n_axes = 5 + int(has_hcpv) + int(has_rock) + int(has_resid) + int(has_lrlc_rt)
        # Axis index map; the Resistivity track sits after Sw and shifts the rest
        idx = {"gr": 0, "phi": 1, "sw": 2}
        nxt = 3
        if has_lrlc_rt:
            idx["rt"] = nxt
            nxt += 1
        for key in ("perm", "flags", *(("hcpv",) if has_hcpv else ())):
            idx[key] = nxt
            nxt += 1
        if has_rock:
            idx["rock"] = nxt
            nxt += 1
        resid_idx = n_axes - 1  # the residual track is last, after Rock Type
        axes = []
        for i in range(n_axes):
            if i == 0:
                ax = self.figure.add_subplot(1, n_axes, i + 1)
            else:
                ax = self.figure.add_subplot(1, n_axes, i + 1, sharey=axes[0])
            ax.grid(True, alpha=0.3)
            self._style_axes(ax)
            axes.append(ax)
        # Once: the tracks share the axis, so a second call would turn it back.
        axes[0].invert_yaxis()

        axes[0].set_ylabel("Depth (ft)", fontsize=LABEL_SIZE)
        if "TVD_CALC" in filtered.columns:
            self._label_depth_with_tvd(axes[0], depth, filtered["TVD_CALC"].values)
        for ax in axes[1:]:
            ax.tick_params(labelleft=False)

        # Apply global tick params for smaller scale numbers
        for ax in axes:
            ax.tick_params(axis="both", labelsize=6)

        # Track 1: GR (primary axis, API) + Vsh (secondary axis, v/v)
        gr_spec = ts.TRACK_SPECS["gr_vsh"]
        if "GR" in filtered.columns:
            gr_cs = ts.curve_spec("gr_vsh", "GR")
            axes[0].plot(
                filtered["GR"].values,
                depth,
                color=get_plot_color("GR"),
                linewidth=0.8,
                label=f"GR ({gr_cs.unit})",
            )
        axes[0].set_xlim(gr_spec.lo, gr_spec.hi)
        axes[0].set_title(gr_spec.title, fontsize=TITLE_SIZE)
        axes[0].set_xlabel(gr_spec.axis_label, fontsize=LABEL_SIZE)
        has_vsh = "VSH" in filtered.columns
        has_vlam = "VLAM" in filtered.columns
        vsh_axis = has_vsh or has_vlam or _has_ml_curve(filtered, "VSH")
        if vsh_axis:
            vsh_cs = ts.curve_spec("gr_vsh", "VSH")
            vsh_ax = axes[0].twiny()
            vsh_ax.patch.set_visible(False)
            self._style_axes(vsh_ax)
            vsh_ax.patch.set_visible(False)
            vsh_ax.tick_params(axis="both", labelsize=6)
        if has_vlam:
            vsh_ax.plot(
                filtered["VLAM"].values,
                depth,
                color=get_plot_color("VLAM"),
                linewidth=0.9,
                linestyle=":",
                label="Vlam (v/v)",
            )
        if has_vsh:
            vsh_ax.plot(
                filtered["VSH"].values,
                depth,
                color=get_plot_color("VSH"),
                linewidth=0.8,
                label=f"Vsh ({vsh_cs.unit})",
            )
            vsh_ax.fill_betweenx(
                depth, 0, filtered["VSH"].values, color=get_plot_color("VSH"), alpha=0.3
            )
        if vsh_axis:
            # A Vsh predicted by a model: dashed beside the run's own curve.
            _plot_ml_curve(vsh_ax, filtered, depth, "VSH", f"Vsh (ML) ({vsh_cs.unit})")
            vsh_ax.set_xlim(vsh_cs.lo, vsh_cs.hi)
            vsh_ax.set_xlabel(
                ts.axis_label("Vsh", vsh_cs.unit), fontsize=LABEL_SIZE
            )
            vsh_ax.grid(False)
        if "GR" in filtered.columns or vsh_axis:
            gr_lines, gr_labels = axes[0].get_legend_handles_labels()
            if vsh_axis:
                v_lines, v_labels = vsh_ax.get_legend_handles_labels()
                gr_lines, gr_labels = gr_lines + v_lines, gr_labels + v_labels
            axes[0].legend(gr_lines, gr_labels, loc="upper right", fontsize=6)

        # Track 2: Porosity
        por_spec = ts.TRACK_SPECS["porosity"]
        for curve in ts.porosity_plot_curves(filtered.columns):
            if ts.curve_spec("porosity", curve).secondary:
                continue
            axes[idx["phi"]].plot(
                filtered[curve].values,
                depth,
                color=get_plot_color(curve),
                linewidth=0.8,
                label=curve,
            )
        # Modelled curves (an ML fill of NPHI / RHOB, a predicted PHIT / PHIE): dashed and
        # labelled (ML), as in the Interactive view. RHOB keeps its own scale on a second axis.
        for ctype in ("NPHI", "PHIT", "PHIE"):
            _plot_ml_curve(axes[idx["phi"]], filtered, depth, ctype)
        self._plot_core(axes[idx["phi"]], core_points, "porosity", "CORE_POR", por_spec, depth)
        phi_lines, phi_labels = axes[idx["phi"]].get_legend_handles_labels()
        if _has_ml_curve(filtered, "RHOB"):
            rhob_cs = ts.curve_spec("porosity", "RHOB")
            rhob_ax = axes[idx["phi"]].twiny()
            self._style_axes(rhob_ax)
            rhob_ax.patch.set_visible(False)
            rhob_ax.tick_params(axis="both", labelsize=6)
            _plot_ml_curve(rhob_ax, filtered, depth, "RHOB")
            rhob_ax.set_xlim(rhob_cs.lo, rhob_cs.hi)
            rhob_ax.set_xlabel(ts.axis_label("RHOB", rhob_cs.unit), fontsize=LABEL_SIZE)
            rhob_ax.grid(False)
            r_lines, r_labels = rhob_ax.get_legend_handles_labels()
            phi_lines, phi_labels = phi_lines + r_lines, phi_labels + r_labels
        axes[idx["phi"]].set_xlim(por_spec.lo, por_spec.hi)
        axes[idx["phi"]].set_title(por_spec.title, fontsize=TITLE_SIZE)
        axes[idx["phi"]].set_xlabel(por_spec.axis_label, fontsize=LABEL_SIZE)
        if phi_lines:
            axes[idx["phi"]].legend(phi_lines, phi_labels, loc="upper right", fontsize=6)

        # Track 3: Water Saturation. SW is the effective (primary) curve, drawn
        # solid; every other SW_* method present is dashed.
        sw_spec = ts.TRACK_SPECS["sw"]
        if "SW" in filtered.columns:
            axes[idx["sw"]].plot(
                filtered["SW"].values,
                depth,
                color=get_plot_color("SW"),
                linewidth=1.0,
                label=ts.sw_primary_label(ts.primary_sw_model(filtered)),
            )
        for curve in ts.sw_method_columns(filtered.columns):
            if "SW" in filtered.columns and np.allclose(
                filtered[curve].values.astype(float),
                filtered["SW"].values.astype(float),
                equal_nan=True,
            ):
                continue  # the primary's source column repeats the solid line
            color_key = curve if curve in PLOT_COLORS else "SW_DEFAULT"
            axes[idx["sw"]].plot(
                filtered[curve].values,
                depth,
                color=get_plot_color(color_key),
                linewidth=0.8,
                linestyle="--",
                label=curve.replace("SW_", ""),
            )
        # Saturation-height Sw: its own dashed curve (not an Sw method); the pay
        # variant, when selected, is a thin dotted line in a muted tone.
        if "SW_SHF" in filtered.columns:
            axes[idx["sw"]].plot(
                filtered["SW_SHF"].values,
                depth,
                color=get_plot_color("SW_SHF"),
                linewidth=0.9,
                linestyle="--",
                label="Sw SHF",
            )
        if "SW_PAY" in filtered.columns:
            axes[idx["sw"]].plot(
                filtered["SW_PAY"].values,
                depth,
                color=get_plot_color("SW_PAY"),
                linewidth=0.7,
                linestyle=":",
                label="Sw SHF (pay)",
            )
        if "SW_BASE" in filtered.columns:
            axes[idx["sw"]].plot(
                filtered["SW_BASE"].values,
                depth,
                color=get_plot_color("SW_BASE"),
                linewidth=0.6,
                linestyle="--",
                label="Sw base",
            )
        _plot_ml_curve(axes[idx["sw"]], filtered, depth, "SW", "Sw (ML)")
        axes[idx["sw"]].set_xlim(sw_spec.lo, sw_spec.hi)
        axes[idx["sw"]].set_title(sw_spec.title, fontsize=TITLE_SIZE)
        axes[idx["sw"]].set_xlabel(sw_spec.axis_label, fontsize=LABEL_SIZE)
        axes[idx["sw"]].legend(loc="upper right", fontsize=6)

        # Resistivity track (LRLC): RT, RT_SW (solid) and RT_CUT (dashed), log scale
        if has_lrlc_rt:
            rt_spec = ts.TRACK_SPECS["resistivity"]
            rax_ = axes[idx["rt"]]
            for col, lbl, style, lw in (
                (rt_curve, "RT", "-", 0.8),
                ("RT_SW", "RT_SW", "-", 1.0),
                ("RT_CUT", "RT_CUT", "--", 0.9),
                ("RT_SAND", "RT_SAND", "-", 1.0),
                ("RT_PYR", "RT_PYR", "--", 0.9),
                ("RT_INV", "RT_INV", "-", 1.0),
                ("RXO_INV", "RXO_INV", ":", 1.0),
                ("RT_DECON", "RT_DECON", ":", 1.0),
            ):
                if col not in filtered.columns:
                    continue
                key = "RT" if col == rt_curve else col
                rax_.plot(
                    np.clip(filtered[col].values.astype(float), 1e-3, None),
                    depth,
                    color=get_plot_color(key),
                    linewidth=lw,
                    linestyle=style,
                    label=lbl,
                )
            rax_.set_xscale("log")
            rax_.set_xlim(rt_spec.lo, rt_spec.hi)
            rax_.set_title("Resistivity", fontsize=TITLE_SIZE)
            rax_.set_xlabel(rt_spec.axis_label, fontsize=LABEL_SIZE)
            rax_.legend(loc="upper right", fontsize=6)

        # Track 4: Permeability (log scale)
        perm_spec = ts.TRACK_SPECS["permeability"]
        for curve in ts.present_curves("permeability", filtered.columns):
            perm_data = np.clip(filtered[curve].values, 0.001, 100000)
            axes[idx["perm"]].plot(
                perm_data,
                depth,
                color=get_plot_color(curve),
                linewidth=0.8,
                label=curve.replace("PERM_", ""),
            )
        self._plot_core(axes[idx["perm"]], core_points, "permeability", "CORE_PERM", perm_spec,
                        depth)
        axes[idx["perm"]].set_xscale("log")
        axes[idx["perm"]].set_xlim(perm_spec.lo, perm_spec.hi)
        axes[idx["perm"]].set_title(perm_spec.title, fontsize=TITLE_SIZE)
        axes[idx["perm"]].set_xlabel(perm_spec.axis_label, fontsize=LABEL_SIZE)
        axes[idx["perm"]].legend(loc="upper right", fontsize=6)

        # Track 5: Pay flags (if available)
        self._plot_flags(axes[idx["flags"]], filtered, depth)

        # Track 6: HCPV (Net Pay by default; the Log Display tab passes its mode)
        if hcpv_curves is None:
            hcpv_curves = [("dHCPV_NET_PAY", None, False, None),
                           ("HCPV_CUM_NET_PAY", None, False, None)]
        if has_hcpv:
            self._plot_hcpv(axes[idx["hcpv"]], filtered, depth, hcpv_curves)

        # Track 7: Rock Type (categorical bands; hatched where weak)
        if has_rock:
            self._plot_rock_type_track(axes[idx["rock"]], depth, filtered, rt_margin_min, rt_count)

        # Residual track: Sw - Sw SHF on a fixed range with a zero line
        if has_resid:
            self._plot_residual(axes[resid_idx], filtered, depth)

        self._plot_tops(axes, formation_tops, depth_range)
        self._finish(axes, depth_range)


class TripleComboPlot(PlotWidget):
    """Widget for triple combo log display (raw input data)."""

    def __init__(self, parent=None):
        super().__init__(parent, show_toolbar=True, figsize=(12, 8))
        self._last_triple_data = None
        self._last_curve_mapping = None

    def clear(self):
        """Clear the figure and forget the data, so a theme switch cannot redraw it."""
        self._last_triple_data = None
        self._last_curve_mapping = None
        super().clear()

    def refresh_theme(self):
        """Refresh chrome and redraw the active triple-combo curves."""
        self.update_theme_colors()
        if self._last_triple_data is not None and self._last_curve_mapping is not None:
            self.plot_triple_combo(self._last_triple_data, self._last_curve_mapping)

    def plot_triple_combo(self, data: pd.DataFrame, curve_mapping: Dict[str, str]):
        """
        Plot triple combo log with professional layout:
        Track 1: GR (0-150 API) - green
        Track 2: RT (log scale 0.2-2000) - theme-aware contrast
        Track 3: RHOB (1.95-2.95), NPHI (0.45--0.15), DT (optional) overlay

        Features:
        - Depth inverted (increasing downward)
        - RHOB and NPHI scaled for gas crossover visualization
        - Interactive toolbar for zoom/pan/reset
        """
        self._last_triple_data = data
        self._last_curve_mapping = dict(curve_mapping)
        self.figure.clear()

        if "DEPTH" not in data.columns:
            return

        depth = data["DEPTH"].values

        # Get curves from mapping
        gr_curve = curve_mapping.get("GR", "None")
        rt_curve = curve_mapping.get("RT", "None")
        rhob_curve = curve_mapping.get("RHOB", "None")
        nphi_curve = curve_mapping.get("NPHI", "None")
        dt_curve = curve_mapping.get("DT", "None")

        # Count available tracks
        has_gr = gr_curve != "None" and gr_curve in data.columns
        has_rt = rt_curve != "None" and rt_curve in data.columns
        has_rhob = rhob_curve != "None" and rhob_curve in data.columns
        has_nphi = nphi_curve != "None" and nphi_curve in data.columns
        has_dt = dt_curve != "None" and dt_curve in data.columns

        # Need at least one track
        if not (has_gr or has_rt or has_rhob or has_nphi or has_dt):
            return

        # Create 3 tracks
        n_tracks = 3
        axes = []

        for i in range(n_tracks):
            if i == 0:
                ax = self.figure.add_subplot(1, n_tracks, i + 1)
            else:
                ax = self.figure.add_subplot(1, n_tracks, i + 1, sharey=axes[0])
            self._style_axes(ax)
            axes.append(ax)

        # Set depth range (inverted - increasing downward)
        depth_min, depth_max = depth.min(), depth.max()
        axes[0].set_ylim(depth_max, depth_min)  # Inverted!

        # =====================================================================
        # TRACK 1: GR (Gamma Ray)
        # =====================================================================
        ax1 = axes[0]
        ax1.set_ylabel("Depth (ft)", fontsize=LABEL_SIZE)
        ax1.set_xlabel("GR (API)", fontsize=LABEL_SIZE, color=get_plot_color("GR"))
        ax1.set_title("Track 1: GR", fontsize=TITLE_SIZE)
        ax1.grid(True, alpha=0.3, linestyle="--")
        self._style_axes(ax1)

        if has_gr:
            gr_data = data[gr_curve].values
            ax1.plot(gr_data, depth, color=get_plot_color("GR"), linewidth=0.8, label="GR")
            ax1.fill_betweenx(depth, 0, gr_data, color=get_plot_color("GR_FILL"), alpha=0.4)
            ax1.set_xlim(0, 150)
            ax1.axvline(75, color=get_plot_color("GR"), linestyle=":", alpha=0.5)
        else:
            ax1.set_xlim(0, 150)
            ax1.text(
                75,
                (depth_max + depth_min) / 2,
                "No GR",
                ha="center",
                va="center",
                fontsize=12,
                alpha=0.5,
            )

        # =====================================================================
        # TRACK 2: RT (Resistivity - Log Scale)
        # =====================================================================
        ax2 = axes[1]
        ax2.tick_params(labelleft=False)
        ax2.set_xlabel("RT (ohm.m)", fontsize=LABEL_SIZE, color=get_plot_color("RT"))
        ax2.set_title("Track 2: RT", fontsize=TITLE_SIZE)
        ax2.grid(True, alpha=0.3, linestyle="--", which="both")
        self._style_axes(ax2)

        if has_rt:
            rt_data = np.clip(data[rt_curve].values, 0.1, 10000)
            ax2.plot(rt_data, depth, color=get_plot_color("RT"), linewidth=1.0, label="RT")
            ax2.set_xscale("log")
            ax2.set_xlim(0.2, 2000)
        else:
            ax2.set_xscale("log")
            ax2.set_xlim(0.2, 2000)
            ax2.text(
                10,
                (depth_max + depth_min) / 2,
                "No RT",
                ha="center",
                va="center",
                fontsize=12,
                alpha=0.5,
            )

        # =====================================================================
        # TRACK 3: RHOB + NPHI + DT (Density-Neutron-Sonic Overlay)
        # =====================================================================
        ax3 = axes[2]
        ax3.tick_params(labelleft=False)
        ax3.set_title("Track 3: ρ-N-DT", fontsize=TITLE_SIZE)
        ax3.grid(True, alpha=0.3, linestyle="--")
        self._style_axes(ax3)

        # We want overlay:
        # NPHI: 0.45 (Left) -> -0.15 (Right) (High porosity left)
        # RHOB: 1.95 (Left) -> 2.95 (Right) (Low density/High porosity left)

        # Plot NPHI on primary axis (Blue)
        if has_nphi:
            nphi_data = data[nphi_curve].values
            ax3.plot(
                nphi_data,
                depth,
                color=get_plot_color("NPHI"),
                linewidth=1.0,
                linestyle="-",
                label="NPHI",
            )
            _plot_ml_curve(ax3, data, depth, "NPHI")
            ax3.set_xlim(0.45, -0.15)  # Reversed scale
            ax3.set_xlabel("NPHI (v/v)", fontsize=LABEL_SIZE, color=get_plot_color("NPHI"))
            ax3.tick_params(axis="x", colors=get_plot_color("NPHI"))
        else:
            ax3.set_xlim(0.45, -0.15)

        # Plot RHOB on twin axis (Red)
        if has_rhob:
            ax3_rhob = ax3.twiny()
            rhob_data = data[rhob_curve].values
            ax3_rhob.plot(
                rhob_data,
                depth,
                color=get_plot_color("RHOB"),
                linewidth=1.0,
                linestyle="-",
                label="RHOB",
            )
            _plot_ml_curve(ax3_rhob, data, depth, "RHOB")
            ax3_rhob.set_xlim(1.95, 2.95)  # Standard scale
            ax3_rhob.set_xlabel("RHOB (g/cc)", fontsize=LABEL_SIZE, color=get_plot_color("RHOB"))
            ax3_rhob.tick_params(axis="x", colors=get_plot_color("RHOB"))

            if has_nphi:
                # Normalize to 0-1 range (0 = Left, 1 = Right)
                # NPHI ax: 0.45 -> -0.15.  Value x. Norm = (0.45 - x) / (0.45 - (-0.15)) = (0.45 - x) / 0.6
                nphi_norm = (0.45 - nphi_data) / 0.60

                # RHOB ax: 1.95 -> 2.95. Value y. Norm = (y - 1.95) / (2.95 - 1.95) = y - 1.95
                rhob_norm = rhob_data - 1.95

                # Crossover: RHOB is LEFT of NPHI
                # In normalized space (0=Left), this means rhob_norm < nphi_norm

                # We need to handle NaNs for fill_between
                valid_mask = ~np.isnan(nphi_norm) & ~np.isnan(rhob_norm)
                d_valid = depth[valid_mask]
                n_valid = nphi_data[
                    valid_mask
                ]  # Use original NPHI data for plotting fill on ax3

                # Calculate corresponding RHOB values in NPHI scale for fill
                # rhob_norm = nphi_norm_equivalent
                # rhob_val - 1.95 = (0.45 - nphi_eq) / 0.6
                # nphi_eq = 0.45 - (rhob_val - 1.95) * 0.6
                rhob_on_nphi_scale = 0.45 - (rhob_data[valid_mask] - 1.95) * 0.6

                # Fill where RHOB (on NPHI scale) is LEFT of NPHI
                # i.e., rhob_on_nphi_scale > nphi_data (Keep in mind axis is 0.45 -> -0.15)
                # Left means LARGER value on NPHI axis.
                # So if rhob_on_nphi_scale > nphi_data, RHOB is to the Left.

                ax3.fill_betweenx(
                    d_valid,
                    n_valid,
                    rhob_on_nphi_scale,
                    where=(rhob_on_nphi_scale > n_valid),
                    interpolate=True,
                    color=get_plot_color("GAS_CROSSOVER"),
                    alpha=0.5,
                    label="Gas X-over",
                )

        # DT axis (if available) - typically dashed
        if has_dt:
            ax3_dt = ax3.twiny()
            ax3_dt.spines["top"].set_position(("outward", 35))
            dt_data = data[dt_curve].values
            ax3_dt.plot(
                dt_data,
                depth,
                color=get_plot_color("DT"),
                linewidth=0.8,
                linestyle=":",
                label="DT",
            )
            ax3_dt.set_xlim(140, 40)  # Inverted
            ax3_dt.set_xlabel("DT (µs/ft)", fontsize=LABEL_SIZE, color=get_plot_color("DT"))
            ax3_dt.tick_params(axis="x", colors=get_plot_color("DT"), labelsize=8)

        # Add legend
        legend_items = []
        if has_rhob:
            legend_items.append("RHOB (red)")
        if has_nphi:
            legend_items.append("NPHI (blue)")
        if has_dt:
            legend_items.append("DT (magenta)")
        if legend_items:
            ax3.text(
                0.02,
                0.98,
                "  ".join(legend_items),
                transform=ax3.transAxes,
                fontsize=7,
                verticalalignment="top",
                bbox=dict(boxstyle="round", facecolor=self._chrome["figure"], alpha=0.8),
            )

        # Final layout
        self.figure.suptitle(
            "Triple Combo Log (Input QC)", fontsize=TITLE_SIZE, y=0.98
        )
        self.figure.tight_layout(rect=[0, 0, 1, 0.96])
        self.canvas.draw()
