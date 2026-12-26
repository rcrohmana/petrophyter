"""Validation panel of the LRLC Workbench: pay before and after the corrections.

Reads ``summary["lrlc"]["validation"]`` of the last run (net pay, average Sw and HCPV with the
measured Rt, the single Qv and the bulk basis against the corrected run), the saturation-height
comparison when there is one, and a depth plot of the Sw curves. Read-only.
"""

from typing import Optional

import numpy as np
from PyQt6.QtCore import QEvent
from PyQt6.QtWidgets import QVBoxLayout, QWidget

from themes.colors import get_color, get_plot_chrome, get_plot_color

from ..tabs.rock_typing_tab import fit_table_height
from .lrlc_common import fmt, item, make_table, note, zone_title
from .lrlc_diagnosis import lrlc_summary
from .lrlc_pickett import forward_wheel_to_scroll, zone_labels
from .plot_widget import PlotWidget
from ui.widgets.section import SectionBox

PAY_COLUMNS = ("Zone", "Net pay before (ft)", "Net pay after (ft)", "Change (ft)",
               "Avg Sw before", "Avg Sw after", "HCPV before (ft)", "HCPV after (ft)")
SHF_COLUMNS = ("Zone", "Samples", "Bias before", "Bias after", "RMSE before", "RMSE after")
PLOT_MIN_HEIGHT = 620         # a depth track: tall enough to follow a curve over a zone
SW_CHANGE_MIN = 0.005         # a change of Sw smaller than this is not counted as one
EMPTY_TEXT = ("Run the analysis with a correction step, a Qv estimate or the sand basis switched "
              "on to compare pay before and after.")


class ValidationPanel(QWidget):
    """Before / after tables and the Sw depth plot. Public: ``set_context``, ``refresh_theme``."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.model = None
        self.ds = None
        self.zone: Optional[str] = None
        self._build()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self.status_label = note("")
        root.addWidget(self.status_label)
        self.basis_label = note("")
        root.addWidget(self.basis_label)
        self.pay_label = note("")
        root.addWidget(self.pay_label)

        self.pay_group = SectionBox("Pay before and after the corrections")
        pl = QVBoxLayout(self.pay_group)
        self.pay_table = make_table(PAY_COLUMNS)
        pl.addWidget(self.pay_table)
        root.addWidget(self.pay_group)

        self.shf_group = SectionBox("Resistivity Sw against saturation-height Sw")
        sl = QVBoxLayout(self.shf_group)
        self.shf_note = note("An improvement is a smaller bias and a smaller RMSE after the "
                             "correction.")
        sl.addWidget(self.shf_note)
        self.shf_table = make_table(SHF_COLUMNS)
        sl.addWidget(self.shf_table)
        root.addWidget(self.shf_group)

        self.plot_group = SectionBox("Sw before and after")
        gl = QVBoxLayout(self.plot_group)
        self.plot_note = note("")
        gl.addWidget(self.plot_note)
        self.changed_interval = None      # (top, bottom) the plot shows, None: the whole range
        self.plot = PlotWidget(figsize=(6, 8))
        self.plot.setMinimumHeight(PLOT_MIN_HEIGHT)
        self.plot.canvas.installEventFilter(self)
        gl.addWidget(self.plot)
        root.addWidget(self.plot_group)
        root.addStretch(1)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Wheel and forward_wheel_to_scroll(self, event):
            return True
        return super().eventFilter(obj, event)

    # ----------------------------------------------------------------- context
    def set_context(self, model, ds, zone: Optional[str] = None):
        self.model = model
        self.ds = ds
        self.zone = zone or None
        self._render()

    def refresh_theme(self):
        self.plot.update_theme_colors()
        self._render()

    # ------------------------------------------------------------------ render
    def _render(self):
        val = lrlc_summary(self.ds).get("validation")
        shown = bool(val)
        for w in (self.basis_label, self.pay_label, self.pay_group, self.plot_group):
            w.setVisible(shown)
        self.shf_group.setVisible(bool(shown and val.get("shf")))
        if not shown:
            self.status_label.setText(
                "No well loaded" if self.ds is None else
                (EMPTY_TEXT if getattr(self.ds, "results", None) is not None
                 else "Run the analysis first. " + EMPTY_TEXT))
            self.pay_table.setRowCount(0)
            self.shf_table.setRowCount(0)
            ax = self.plot.get_axes()
            ax.set_xticks([])
            ax.set_yticks([])
            self.plot.canvas.draw_idle()
            return
        self.status_label.setText("Compared with the Sw this well gives without the corrections.")
        self.basis_label.setText(f"Before: {val.get('basis', '')}. After: the current settings.")
        held = int(val.get("n_shf_held") or 0)
        if val.get("pay_sw") == "SHF where available":
            self.pay_label.setText(
                f"Pay Sw: saturation height where available. The correction changes pay only at "
                f"the other samples; {held} sample(s) are held by saturation height.")
        else:
            self.pay_label.setText("Pay Sw: resistivity Sw.")
        self._fill_pay(val)
        self._fill_shf(val.get("shf") or {})
        self._draw_plot()

    def _fill_pay(self, val):
        rows = [(None, val.get("well") or {})] + [(z.get("zone"), z) for z in val.get("zones", [])]
        self.pay_table.setRowCount(len(rows))
        for r, (zone, row) in enumerate(rows):
            delta = row.get("delta")
            values = (zone_title(zone), fmt(row.get("net_pay_base"), 1), fmt(row.get("net_pay"), 1),
                      ("" if delta is None or not np.isfinite(delta) else f"{delta:+.1f}"),
                      fmt(row.get("avg_sw_pay_base"), 3), fmt(row.get("avg_sw_pay"), 3),
                      fmt(row.get("hcpv_net_pay_base"), 3), fmt(row.get("hcpv_net_pay"), 3))
            for c, text in enumerate(values):
                self.pay_table.setItem(r, c, item(text, align_right=c > 0))
        fit_table_height(self.pay_table)

    def _fill_shf(self, shf):
        rows = []
        if shf.get("well"):
            rows.append((None, shf["well"].get("base"), shf["well"].get("corrected")))
        for z in shf.get("zones", []):
            rows.append((z.get("zone"), z.get("base"), z.get("corrected")))
        self.shf_table.setRowCount(len(rows))
        for r, (zone, base, corrected) in enumerate(rows):
            base, corrected = base or {}, corrected or {}
            values = (zone_title(zone), str(base.get("n", "")), fmt(base.get("bias"), 3),
                      fmt(corrected.get("bias"), 3), fmt(base.get("rmse"), 3),
                      fmt(corrected.get("rmse"), 3))
            for c, text in enumerate(values):
                self.shf_table.setItem(r, c, item(text, align_right=c > 0))
        fit_table_height(self.shf_table)

    def _draw_plot(self):
        res = self.ds.results
        ax = self.plot.get_axes()
        chrome = get_plot_chrome()
        if res is None or "SW_BASE" not in res.columns:
            ax.text(0.5, 0.5, "No baseline Sw in the last run", ha="center", va="center",
                    transform=ax.transAxes, color=chrome["text"])
            self.plot.canvas.draw_idle()
            return
        mask = np.ones(len(res), dtype=bool)
        if self.zone is not None and "ZONE" in res.columns:
            mask = np.asarray(zone_labels(res) == self.zone, dtype=bool)
        depth = (res["DEPTH"].to_numpy(dtype=float) if "DEPTH" in res.columns
                 else np.arange(len(res), dtype=float))[mask]
        before = res["SW_BASE"].to_numpy(dtype=float)[mask]
        after = (res["SW"].to_numpy(dtype=float)[mask] if "SW" in res.columns
                 else np.full(len(before), np.nan))
        delta = after - before
        changed = np.isfinite(delta) & (np.abs(delta) >= SW_CHANGE_MIN)
        self.changed_interval = None
        # Two tracks on one depth axis: the two curves with the gap between them filled, and
        # the change by itself, which shows where to look when the curves lie on each other.
        ax, ax_d = self.plot.get_axes(1, 2, sharey=True, gridspec_kw={"width_ratios": [3, 1]})
        lower, higher = get_color("success"), get_color("warning")
        ax.fill_betweenx(depth, before, after, where=changed & (delta < 0), color=lower,
                         alpha=0.30, lw=0, label="Sw lower after")
        ax.fill_betweenx(depth, before, after, where=changed & (delta > 0), color=higher,
                         alpha=0.30, lw=0, label="Sw higher after")
        ax.plot(before, depth, color=get_color("text_secondary"), lw=1.0, label="Sw before")
        ax.plot(after, depth, color=get_plot_color("SW"), lw=1.6, label="Sw after")
        if "SW_SHF" in res.columns:
            ax.plot(res["SW_SHF"].to_numpy(dtype=float)[mask], depth,
                    color=get_plot_color("SW_SHF"), ls="--", lw=1.1, label="Sw saturation height")
        ax.set_xlim(0.0, 1.0)
        ax.set_xlabel("Sw (v/v)")
        ax.set_ylabel("Depth")
        ax.grid(True, alpha=0.3)
        ax.legend(loc="lower right", fontsize=8)
        zero = np.zeros(len(depth))
        shown = np.where(changed, delta, 0.0)
        ax_d.fill_betweenx(depth, zero, shown, where=shown < 0, color=lower, alpha=0.6, lw=0)
        ax_d.fill_betweenx(depth, zero, shown, where=shown > 0, color=higher, alpha=0.6, lw=0)
        ax_d.axvline(0.0, color=chrome["spine"], lw=0.8)
        span = float(np.nanmax(np.abs(shown))) if changed.any() else 0.0
        span = max(0.1, np.ceil(span * 10.0) / 10.0)
        ax_d.set_xlim(-span, span)
        ax_d.set_xlabel("Change of Sw")
        ax_d.grid(True, alpha=0.3)
        where = "this zone" if self.zone is not None else "this well"
        if len(depth) and changed.any():
            # The interval the corrections changed fills the plot: the rest has one curve.
            top, bottom = float(np.nanmin(depth[changed])), float(np.nanmax(depth[changed]))
            pad = max(5.0, 0.08 * (bottom - top))
            top = max(top - pad, float(np.nanmin(depth)))
            bottom = min(bottom + pad, float(np.nanmax(depth)))
            self.changed_interval = (top, bottom)
            ax.set_ylim(bottom, top)
            self.plot_note.setText(
                f"Shown: {top:,.0f} to {bottom:,.0f}, the interval of {where} where the "
                "corrections changed Sw; outside it the two curves are the same. Green: Sw is "
                "lower after the corrections, amber: higher. Use the toolbar to move or zoom.")
        else:
            if len(depth):
                ax.set_ylim(np.nanmax(depth), np.nanmin(depth))
            self.plot_note.setText(f"The corrections change no Sw in {where}: the two curves "
                                   "are the same.")
        self.plot.figure.subplots_adjust(left=0.10, right=0.98, top=0.98, bottom=0.07,
                                         wspace=0.06)
        self.plot.canvas.draw_idle()
