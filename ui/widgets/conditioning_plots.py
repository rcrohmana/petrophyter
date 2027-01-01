"""The depth plots of the Conditioning tool: what the bad-hole rule flags, what despiking
replaces, and where a core depth shift puts the plugs.

They draw what they are given and calculate nothing. A redraw for the same well keeps the
depths in view, so a setting can be tried on one interval.
"""
from typing import Optional

import numpy as np
from PyQt6.QtCore import pyqtSignal

from themes.colors import LABEL_SIZE, get_plot_chrome, get_plot_color
from .plot_widget import PlotWidget

PICK_PIXELS = 14            # how near to a plug a press has to be to take hold of it
DRAG_STEP_FT = 0.1


class DepthPlot(PlotWidget):
    """Tracks side by side on one depth axis, drawn by ``_draw(axes, **what)``."""

    def __init__(self, tracks: int, parent=None):
        super().__init__(parent, show_toolbar=True, figsize=(5, 5))
        self._tracks = tracks
        self._what: Optional[dict] = None
        self._key = None
        self.figure.set_layout_engine("constrained")
        self.setMinimumSize(320, 260)

    def show_data(self, key, **what):
        """Draw ``what``; ``key`` says whose data it is (the view stays while it is the same)."""
        old = self.figure.axes
        view = old[0].get_ylim() if old and key == self._key else None
        self._key, self._what = key, what
        self.figure.clear()
        axes = np.atleast_1d(self.figure.subplots(1, self._tracks, sharey=True))
        for ax in axes:
            self._style_axes(ax)
            ax.tick_params(labelsize=8)
        axes[0].set_ylabel("Depth (ft)", fontsize=LABEL_SIZE)
        self._draw(axes, **what)
        depth = np.asarray(what["depth"], dtype=float)
        depth = depth[np.isfinite(depth)]
        if len(depth):
            axes[0].set_ylim(depth.max(), depth.min())
        self.toolbar.update()
        self.toolbar.push_current()              # Home goes to the whole of what is drawn now
        if view is not None:
            axes[0].set_ylim(view)
            self.toolbar.push_current()
        self.canvas.draw_idle()

    def _draw(self, axes, **what):
        raise NotImplementedError

    def clear(self):
        self._what = self._key = None
        super().clear()

    def refresh_theme(self):
        self.update_theme_colors()
        if self._what is not None:
            self.show_data(self._key, **self._what)

    @staticmethod
    def _curve(ax, values, depth, color, label, **style):
        ax.plot(values, depth, color=get_plot_color(color), label=label,
                **{"linewidth": 1.0, **style})

    @staticmethod
    def _legend(ax):
        """Above the track, where it covers no curve."""
        if ax.get_legend_handles_labels()[1]:
            ax.legend(fontsize=7, loc="lower left", bbox_to_anchor=(0.0, 1.0), ncols=2,
                      frameon=False, borderaxespad=0.2, handlelength=1.5, columnspacing=1.0)

    @staticmethod
    def _note(ax, text):
        ax.text(0.5, 0.5, text, transform=ax.transAxes, ha="center", va="center", wrap=True,
                fontsize=8, color=get_plot_chrome()["text"])


class BadHolePlot(DepthPlot):
    """Caliper with the bit size and its limit, DRHO with its limit on both sides, and the
    flagged depths shaded on both."""

    def __init__(self, parent=None):
        super().__init__(2, parent)

    def _draw(self, axes, depth, flag, caliper, bit, caliper_limit, drho, drho_limit, names):
        cali_ax, drho_ax = axes
        cali_ax.set_xlabel(f"{names[0]} (in)" if caliper is not None else "Caliper",
                           fontsize=LABEL_SIZE)
        drho_ax.set_xlabel(f"{names[1]} (g/cc)" if drho is not None else "DRHO",
                           fontsize=LABEL_SIZE)
        for ax in axes:
            ax.fill_betweenx(depth, 0, 1, where=flag, transform=ax.get_yaxis_transform(),
                             color=get_plot_color("BAD_HOLE_FLAG"), alpha=0.25, linewidth=0,
                             label="Bad hole")
        if caliper is None:
            self._note(cali_ax, "The caliper rule\nis not applied")
        else:
            self._curve(cali_ax, caliper, depth, "CALI", names[0])
            bit = np.broadcast_to(bit, np.shape(depth))
            self._curve(cali_ax, bit, depth, "BIT_SIZE", "Bit size")
            self._curve(cali_ax, bit + caliper_limit, depth, "BIT_SIZE", "Limit", linestyle="--")
            self._legend(cali_ax)
        if drho is None:
            self._note(drho_ax, "The DRHO rule\nis not applied")
        else:
            self._curve(drho_ax, drho, depth, "RHOB", names[1])
            self._curve(drho_ax, drho_limit, depth, "BIT_SIZE", "Limit", linestyle="--")
            self._curve(drho_ax, -drho_limit, depth, "BIT_SIZE", None, linestyle="--")
            self._legend(drho_ax)


class DespikePlot(DepthPlot):
    """The measured curve under the despiked one, with a ring on each sample that changes."""

    def __init__(self, parent=None):
        super().__init__(1, parent)

    def _draw(self, axes, depth, measured, despiked, replaced, name, curve, unit, color, log10):
        ax = axes[0]
        if log10:
            ax.set_xscale("log")
            measured = np.where(measured > 0, measured, np.nan)
        text = get_plot_chrome()["text"]
        ax.plot(measured, depth, color=text, linewidth=0.8, alpha=0.6, label=f"{curve} (measured)")
        self._curve(ax, despiked, depth, color, name)
        if np.any(replaced):
            ax.scatter(measured[replaced], depth[replaced], s=24, facecolors="none",
                       edgecolors=text, linewidths=1.0, zorder=3, label="Replaced")
        ax.set_xlabel(f"{curve} ({unit})" if unit else curve, fontsize=LABEL_SIZE)
        self._legend(ax)


class CoreShiftPlot(DepthPlot):
    """Log porosity and permeability with the plugs: hollow where the file has them, filled
    where the shift puts them. A plug can be dragged along the well."""

    # (original depth of the plug, its new shift in ft)
    plug_dragged = pyqtSignal(float, float)

    def __init__(self, parent=None):
        super().__init__(2, parent)
        self._held = None                 # (original depth, shift - depth under the pointer)
        self._moving = {}                 # axes -> (original depths, collection)
        self.canvas.mpl_connect("button_press_event", self._on_press)
        self.canvas.mpl_connect("motion_notify_event", self._on_move)
        self.canvas.mpl_connect("button_release_event", self._on_release)

    def _draw(self, axes, depth, porosity, porosity_name, permeability, permeability_name,
              core_porosity, core_permeability, shift_of):
        self._moving = {}
        rows = ((axes[0], porosity, porosity_name, "PHIE", core_porosity, "CORE_POR", "Porosity (v/v)"),
                (axes[1], permeability, permeability_name, "PERM_TIMUR", core_permeability,
                 "CORE_PERM", "Permeability (mD)"))
        for ax, log, log_name, log_color, (plugs, values), core_color, title in rows:
            ax.set_xlabel(title, fontsize=LABEL_SIZE)
            if title.startswith("Perm"):
                ax.set_xscale("log")
                positive = np.asarray(values, dtype=float) > 0
                plugs, values = np.asarray(plugs)[positive], np.asarray(values)[positive]
                if log is not None:
                    log = np.where(log > 0, log, np.nan)
            if log is not None:
                self._curve(ax, log, depth, log_color, log_name)
            if not len(plugs):
                if log is None:
                    self._note(ax, "No data")
                continue
            plugs = np.asarray(plugs, dtype=float)
            moved = plugs + shift_of(plugs)
            text = get_plot_chrome()["text"]
            if np.any(moved != plugs):
                ax.scatter(values, plugs, s=18, marker="D", facecolors="none", edgecolors=text,
                           linewidths=0.6, alpha=0.6, label="Core as in the file")
            dots = ax.scatter(values, moved, s=22, marker="D", color=get_plot_color(core_color),
                              edgecolors=text, linewidths=0.6, zorder=4, label="Core")
            self._moving[ax] = (plugs, dots)
            self._legend(ax)

    def held(self) -> bool:
        return self._held is not None

    def _on_press(self, event):
        if event.button != 1 or self.toolbar.mode or event.inaxes not in self._moving:
            return
        plugs, dots = self._moving[event.inaxes]
        places = dots.get_offsets()
        at = event.inaxes.transData.transform(np.column_stack([places[:, 0], places[:, 1]]))
        distance = np.hypot(at[:, 0] - event.x, at[:, 1] - event.y)
        i = int(np.nanargmin(distance)) if np.isfinite(distance).any() else -1
        if i >= 0 and distance[i] <= PICK_PIXELS * self.devicePixelRatioF():
            self._held = (float(plugs[i]), float(places[i, 1] - plugs[i]) - float(event.ydata))

    def _on_move(self, event):
        if self._held is None or event.ydata is None or event.inaxes not in self._moving:
            return
        depth, offset = self._held
        shift = round((offset + float(event.ydata)) / DRAG_STEP_FT) * DRAG_STEP_FT
        self.plug_dragged.emit(depth, round(shift, 3))

    def _on_release(self, _event):
        if self._held is not None:
            self._held = None
            if self._what is not None:             # the hollow marks of the file's depths
                self.show_data(self._key, **self._what)

    def move_plugs(self, shift_of):
        """Put the plugs where ``shift_of(depths)`` says, without drawing the logs again."""
        if self._what is None:
            return
        self._what["shift_of"] = shift_of
        if not self.held():
            self.show_data(self._key, **self._what)
            return
        for plugs, dots in self._moving.values():
            places = np.array(dots.get_offsets())
            places[:, 1] = plugs + shift_of(plugs)
            dots.set_offsets(places)
        self.canvas.draw_idle()
