"""
Diagnostics Tab for Petrophyter PyQt
Cross-validation, statistics, and warnings.
"""

from PyQt6.QtWidgets import (
    QHeaderView,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QTableView,
    QScrollArea,
    QFrame,
    QComboBox,
    QPushButton,
    QTabWidget,
)
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFont, QIcon
import logging
import pandas as pd
import numpy as np

from ..widgets.info_strip import InfoStrip
from ..widgets.plot_widget import HistogramPlot, CrossPlot, PlotWidget
from ..widgets.table_model import PandasTableModel
from modules.pipeline import (
    INCONSISTENT_POROSITY_SHARE, SW_COLUMN_MAP, SW_MODEL_NAMES, SWIRR_COUNT_SHARE,
    UPPER_BOUND_SHARE, ZONE_NO_SHALE_NOTE,
)
from services.issues import collect_issues, link_target
from themes.colors import get_color, get_plot_chrome, get_plot_color, TITLE_SIZE, LABEL_SIZE
from themes.helpers import set_status
from themes.icon_loader import get_icon
from ui.widgets.reason_line import ReasonLine
from ui.widgets.section import SectionBox
from ui.widgets.status_dot import dot_pixmap
from ui.widgets.tables import style_table


logger = logging.getLogger(__name__)


def make_scrollable(table):
    """Columns sized to their contents, with a horizontal scroll bar when they do not fit."""
    header = table.horizontalHeader()
    header.setStretchLastSection(False)
    header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    table.setHorizontalScrollMode(QTableView.ScrollMode.ScrollPerPixel)


CHECK_STATE_ROLE = Qt.ItemDataRole.UserRole + 1   # "warning" on a cell above its threshold
SW_CHECK_COLUMNS = [
    "Model", "Zone", "Samples", "No porosity", "Sw > 1.05", "At lower bound",
    "BVH capped", "PHIE > PHIT", "No root", "Failed",
]
# column -> (summary key, share of the zone's samples above which the cell is a warning)
_CHECK_KEYS = {
    3: ("no_porosity", None),
    4: ("at_upper_bound", UPPER_BOUND_SHARE),
    5: ("at_lower_bound", None),
    6: ("bvh_exceeds_phie", INCONSISTENT_POROSITY_SHARE),
    7: ("phie_above_phit", INCONSISTENT_POROSITY_SHARE),
}
_SOLVER_MODELS = ("SW_WS", "SW_DW")
_CHECK_TIPS = {
    4: "Sw above 1.05 before clipping. Warning above 10 % of the zone's samples "
       "(the run warning counts clean samples only, in zones with at least 10)",
    6: "Warning above 5 % of the zone's samples: PHIT-based hydrocarbon volume limited to PHIE",
    7: "Warning above 5 % of the zone's samples: effective porosity above total porosity",
}


def build_sw_check_rows(solver_diagnostics, n_samples=None):
    """``(rows, warn_cells)`` for the Sw checks table, one row per computed model and zone.

    A model without formation zones gets a "Whole well" row (``n_samples`` samples).
    ``warn_cells`` holds ``(row, column)`` of cells above their threshold.
    """
    rows, warn = [], set()
    for column in SW_COLUMN_MAP.values():
        entry = (solver_diagnostics or {}).get(column)
        if not entry:
            continue
        zones = entry.get("zones")
        parts = list(zones.items()) if zones else [("Whole well", dict(entry))]
        for zone, counts in parts:
            samples = counts.get("samples", n_samples if not zones else None)
            row = [SW_MODEL_NAMES[column], str(zone), "-" if samples is None else str(samples)]
            r = len(rows)
            for c in range(3, 8):
                key, share = _CHECK_KEYS[c]
                value = int(counts.get(key, 0))
                row.append(str(value))
                if share is not None and samples and value > share * samples:
                    warn.add((r, c))
            if column in _SOLVER_MODELS:
                row += [str(int(counts.get("no_root", 0))), str(int(counts.get("failed", 0)))]
                if counts.get("no_root"):
                    warn.add((r, 8))
                if counts.get("failed"):
                    warn.add((r, 9))
            else:
                row += ["-", "-"]
            rows.append(row)
    return rows, warn


MODELLED_PLUG_LABEL = "log input modelled (not in the statistics)"


def modelled_plugs(core, log_depth, results, values, kind: str) -> pd.DataFrame:
    """Core plugs whose log sample rests on a modelled input: core value and log value.

    These plugs are left out of the core-vs-log statistics; the crossplots show them as
    hollow markers so the reader sees what was left out. Empty without a fill.
    ``kind`` is ``"phie"`` or ``"perm"``.
    """
    from modules.ml.inputs import measured_only, modelled_rows

    core_col, log_col = (("CORE_POROSITY", "LOG_PHIE") if kind == "phie"
                         else ("CORE_PERM", "LOG_PERM"))
    empty = pd.DataFrame(columns=[core_col, log_col])
    if modelled_rows(results) is None:
        return empty
    values = np.asarray(values, dtype=float)
    key = "log_phie" if kind == "phie" else "log_perm"
    full = core.get_matched_data(log_depth, **{key: values})
    kept = core.get_matched_data(log_depth, **{key: measured_only(results, values)})
    if core_col not in full.columns or log_col not in full.columns:
        return empty
    left_out = (full[log_col].notna() & full[core_col].notna()
                & kept[log_col].isna()).to_numpy()
    return full.loc[left_out, [core_col, log_col]].reset_index(drop=True)


# Artists drawn in the plot text colour carry this gid, so a theme switch can recolour them.
CHROME_GID = "chrome-text"
ONE_TO_ONE_LABEL = "1:1"


def recolor_chrome_artists(figure) -> None:
    """Give the 1:1 line, the modelled-plug markers and the bar counts the current colour."""
    color = get_plot_chrome()["text"]
    for ax in figure.axes:
        for line in ax.lines:
            if line.get_gid() == CHROME_GID:
                line.set_color(color)
        for markers in ax.collections:
            if markers.get_gid() == CHROME_GID:
                markers.set_edgecolor(color)
        for text in ax.texts:
            if text.get_gid() == CHROME_GID:
                text.set_color(color)
        legend = ax.get_legend()
        if legend is None:
            continue
        for handle, text in zip(legend.legend_handles, legend.get_texts()):
            if text.get_text() == ONE_TO_ONE_LABEL:
                handle.set_color(color)
            elif text.get_text() == MODELLED_PLUG_LABEL:
                handle.set_edgecolor(color)


def draw_modelled_plugs(ax, x, y) -> None:
    """Hollow markers and a legend entry for the plugs ``modelled_plugs`` returned."""
    if len(x) == 0:
        return
    ax.scatter(x, y, s=36, facecolors="none", edgecolors=get_plot_chrome()["text"],
               linewidths=1.0, label=MODELLED_PLUG_LABEL, zorder=3, gid=CHROME_GID)
    ax.legend(fontsize=8, loc="best")


class SwChecksTableModel(PandasTableModel):
    """Sw checks table; cells above their threshold carry the warning state."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.warn_cells = set()

    def has_warning(self) -> bool:
        return bool(self.warn_cells)

    def set_checks(self, rows, warn_cells):
        self.warn_cells = set(warn_cells)
        self.set_dataframe(pd.DataFrame(rows, columns=SW_CHECK_COLUMNS))

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if index.isValid():
            cell = (index.row(), index.column())
            warn = cell in self.warn_cells
            if role == CHECK_STATE_ROLE:
                return "warning" if warn else None
            if role == Qt.ItemDataRole.ForegroundRole and warn:
                return QBrush(QColor(get_color("warning")))
            if role == Qt.ItemDataRole.ToolTipRole and warn:
                return _CHECK_TIPS.get(index.column(), "Above the warning threshold")
        return super().data(index, role)


def swirr_summary_lines(summary):
    """``(lines, warn)`` describing the Swirr method used and its limits; empty without a method.

    Warning style on the run's rule: any Buckles fallback, or floor / 0.60 hits above
    ``SWIRR_COUNT_SHARE`` of the samples. Samples limited to Sw never warn (that is
    the method's ``min(Swirr, Sw)``).
    """
    method = (summary or {}).get("swirr_method")
    diag = (summary or {}).get("swirr_diagnostics") or {}
    if not method and not diag:
        return [], False
    lines = [f"Swirr method used: {diag.get('method_used') or method}"]
    warn = False
    if diag:
        total = int(diag.get("samples", 0))
        for key, text in (
            ("floor_samples", "raised to the 0.05 floor"),
            ("limited_by_sw", "limited to Sw"),
            ("limited_to_max", "limited to 0.60"),
            ("fallback_samples", "taken from Buckles (fallback)"),
        ):
            n = int(diag.get(key, 0))
            lines.append(f"{n} of {total} samples {text}")
            if key == "fallback_samples":
                warn = warn or n > 0
            elif key != "limited_by_sw":
                warn = warn or n > SWIRR_COUNT_SHARE * total
    return lines, warn


class SelectedMethodTableModel(PandasTableModel):
    """Stats table that marks one row (the selected method) with a bold name and check icon."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._selected_row = None

    def set_selected_row(self, row):
        self._selected_row = row
        if self.rowCount():
            self.dataChanged.emit(self.index(0, 0), self.index(self.rowCount() - 1, 0))

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if index.isValid() and index.column() == 0 and index.row() == self._selected_row:
            if role == Qt.ItemDataRole.FontRole:
                font = QFont()
                font.setBold(True)
                return font
            if role == Qt.ItemDataRole.DecorationRole:
                return get_icon("check", "accent")
            if role == Qt.ItemDataRole.ToolTipRole:
                return "Selected porosity method"
        return super().data(index, role)


# The pages of the tool, in the order of the work: what the run reported, then each result
# from shale volume to pay, then the comparison with core. (key, tab text)
PAGES = (
    ("issues", "Issues"),
    ("shale", "Shale"),
    ("porosity", "Porosity"),
    ("sw", "Saturation"),
    ("perm", "Permeability"),
    ("pay", "Net pay"),
    ("core", "Core"),
)
PAGE_STATE_TIPS = {
    "success": "Nothing to look at",
    "warning": "Has a warning",
    "error": "Has an error",
    "off": "No verdict for this well",
}
NO_CORE = "This well has no core data. The comparison of the log results with core is shown here."


class DiagnosticsTab(QWidget):
    """Diagnostics Tab - cross-validation, statistics, and warnings, one page per subject."""

    # A Run issues "Go to" request for a target the main window handles
    # ("params.rw", "params.porosity", "tops").
    goto_requested = pyqtSignal(str)

    _SEVERITY_LABELS = {"error": "Error", "warning": "Warning", "info": "Info"}
    _SEVERITY_STATUS = {"error": "error", "warning": "warning", "info": "accent"}

    def __init__(self, model, parent=None):
        super().__init__(parent)
        self.model = model
        self._issues = []
        self._has_run = False
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)

        self.placeholder = QLabel("Run analysis to view diagnostics")
        self.placeholder.setObjectName("PlaceholderLabel")
        self.placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.placeholder, 1)

        self.pages = QTabWidget()
        self.pages.setDocumentMode(True)
        self.pages.tabBar().setObjectName("PageTabs")     # narrow tabs: seven of them fit
        self._page_scrolls = {}
        self._page_layouts = {}
        for key, title in PAGES:
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            content = QWidget()
            self._page_layouts[key] = QVBoxLayout(content)
            scroll.setWidget(content)
            self._page_scrolls[key] = scroll
            self.pages.addTab(scroll, title)
        self.pages.setVisible(False)
        layout.addWidget(self.pages, 1)

        content_layout = self._page_layouts["issues"]
        # =====================================================================
        # RUN ISSUES (top of the tab, active well)
        # =====================================================================
        self.run_issues_group = SectionBox("Run issues")
        self.run_issues_layout = QVBoxLayout(self.run_issues_group)
        self.run_issues_empty = QLabel("No issues in the last run.")
        self.run_issues_empty.setObjectName("PlaceholderLabel")
        self.run_issues_layout.addWidget(self.run_issues_empty)
        self._issue_rows = []
        self.run_issues_group.setVisible(False)
        content_layout.addWidget(self.run_issues_group)

        # =====================================================================
        # SHALE PARAMETERS CROSS-VALIDATION
        # =====================================================================
        content_layout = self._page_layouts["shale"]
        shale_group = SectionBox("Shale Parameters Cross-Validation")
        shale_layout = QHBoxLayout(shale_group)

        # Current values
        current_frame = QFrame()
        current_layout = QVBoxLayout(current_frame)
        current_layout.addWidget(QLabel("<b>Used in last run:</b>"))
        self.shale_current_label = QLabel("-")
        current_layout.addWidget(self.shale_current_label)
        self.shale_hint = QLabel("")
        set_status(self.shale_hint, "muted")
        current_layout.addWidget(self.shale_hint)
        self.model.project.well_updated.connect(self._update_shale_hint)
        shale_layout.addWidget(current_frame)

        # Statistical values
        stat_frame = QFrame()
        stat_layout = QVBoxLayout(stat_frame)
        stat_layout.addWidget(QLabel("<b>Statistical Values:</b>"))
        self.shale_stat_label = QLabel("-")
        stat_layout.addWidget(self.shale_stat_label)
        shale_layout.addWidget(stat_frame)

        # Deviation
        dev_frame = QFrame()
        dev_layout = QVBoxLayout(dev_frame)
        dev_layout.addWidget(QLabel("<b>Deviation:</b>"))
        self.shale_dev_label = QLabel("-")
        dev_layout.addWidget(self.shale_dev_label)
        shale_layout.addWidget(dev_frame)

        content_layout.addWidget(shale_group)

        self.shale_warnings = QLabel("")
        self.shale_warnings.setWordWrap(True)
        content_layout.addWidget(self.shale_warnings)

        # =====================================================================
        # POROSITY CROSS-VALIDATION
        # =====================================================================
        content_layout = self._page_layouts["porosity"]
        por_group = SectionBox("Porosity (PHIE) Cross-Validation")
        por_layout = QVBoxLayout(por_group)

        # Control row: dropdown + update button
        control_layout = QHBoxLayout()
        control_layout.addWidget(QLabel("Method:"))

        self.phie_method_combo = QComboBox()
        self.phie_method_combo.addItems(
            ["PHIE_DN", "PHIE_D", "PHIE_N", "PHIE_S", "PHIE_GAS"]
        )
        self.phie_method_combo.setMinimumWidth(120)
        control_layout.addWidget(self.phie_method_combo)

        self.phie_update_btn = QPushButton("Update Plot")
        self.phie_update_btn.clicked.connect(self._on_phie_update)
        control_layout.addWidget(self.phie_update_btn)

        control_layout.addStretch()
        por_layout.addLayout(control_layout)

        # Plot and stats row
        plot_stats_layout = QHBoxLayout()

        self.phie_hist = HistogramPlot()
        self.phie_hist.setMinimumHeight(250)
        plot_stats_layout.addWidget(self.phie_hist, stretch=2)

        self.phie_stats_table = QTableView()
        style_table(self.phie_stats_table)
        self.phie_stats_model = SelectedMethodTableModel()
        self.phie_stats_table.setModel(self.phie_stats_model)
        self.phie_stats_table.setMaximumWidth(300)
        make_scrollable(self.phie_stats_table)
        plot_stats_layout.addWidget(self.phie_stats_table, stretch=1)

        por_layout.addLayout(plot_stats_layout)

        content_layout.addWidget(por_group)

        self.phie_warnings = QLabel("")
        self.phie_warnings.setWordWrap(True)
        content_layout.addWidget(self.phie_warnings)

        # =====================================================================
        # WATER SATURATION CROSS-VALIDATION
        # =====================================================================
        content_layout = self._page_layouts["sw"]
        sw_group = SectionBox("Water Saturation (Sw) Cross-Validation")
        sw_layout = QHBoxLayout(sw_group)

        self.sw_hist = HistogramPlot()
        self.sw_hist.setMinimumHeight(250)
        sw_layout.addWidget(self.sw_hist, stretch=2)

        self.sw_stats_table = QTableView()
        style_table(self.sw_stats_table)
        self.sw_stats_model = PandasTableModel()
        self.sw_stats_table.setModel(self.sw_stats_model)
        self.sw_stats_table.setMaximumWidth(300)
        make_scrollable(self.sw_stats_table)
        sw_layout.addWidget(self.sw_stats_table, stretch=1)

        content_layout.addWidget(sw_group)

        self.sw_warnings = QLabel("")
        self.sw_warnings.setWordWrap(True)
        content_layout.addWidget(self.sw_warnings)

        # Sw solver and porosity checks per model and zone (C3, C6, C14), Swirr (C7, C15)
        self.sw_checks_group = SectionBox("Sw Solver and Porosity Checks")
        sw_checks_layout = QVBoxLayout(self.sw_checks_group)
        self.sw_checks_empty = QLabel("No Sw model diagnostics in this run")
        set_status(self.sw_checks_empty, "muted")
        sw_checks_layout.addWidget(self.sw_checks_empty)
        self.sw_checks_table = QTableView()
        style_table(self.sw_checks_table)
        self.sw_checks_model = SwChecksTableModel()
        self.sw_checks_table.setModel(self.sw_checks_model)
        self.sw_checks_table.setMinimumHeight(260)
        make_scrollable(self.sw_checks_table)
        sw_checks_layout.addWidget(self.sw_checks_table)
        self.swirr_summary = QLabel("")
        self.swirr_summary.setWordWrap(True)
        sw_checks_layout.addWidget(self.swirr_summary)
        self.zone_notes_table = QTableView()
        style_table(self.zone_notes_table)
        self.zone_notes_model = PandasTableModel()
        self.zone_notes_table.setModel(self.zone_notes_model)
        self.zone_notes_table.setMaximumHeight(120)
        make_scrollable(self.zone_notes_table)
        sw_checks_layout.addWidget(self.zone_notes_table)
        self.sw_checks_group.setVisible(False)
        content_layout.addWidget(self.sw_checks_group)

        # =====================================================================
        # PERMEABILITY VALIDATION
        # =====================================================================
        content_layout = self._page_layouts["perm"]
        perm_group = SectionBox("Permeability (k) Validation")
        perm_layout = QHBoxLayout(perm_group)

        self.perm_crossplot = CrossPlot()
        self.perm_crossplot.setMinimumHeight(250)
        perm_layout.addWidget(self.perm_crossplot, stretch=2)

        self.perm_stats_table = QTableView()
        style_table(self.perm_stats_table)
        self.perm_stats_model = PandasTableModel()
        self.perm_stats_table.setModel(self.perm_stats_model)
        self.perm_stats_table.setMaximumWidth(300)
        make_scrollable(self.perm_stats_table)
        perm_layout.addWidget(self.perm_stats_table, stretch=1)

        content_layout.addWidget(perm_group)

        self.perm_warnings = QLabel("")
        self.perm_warnings.setWordWrap(True)
        content_layout.addWidget(self.perm_warnings)

        # =====================================================================
        # NET PAY VALIDATION
        # =====================================================================
        content_layout = self._page_layouts["pay"]
        pay_group = SectionBox("Net Pay Validation")
        pay_layout = QHBoxLayout(pay_group)

        self.pay_strip = InfoStrip()
        self.pay_strip.add_block("net_pay", "Net Pay")
        self.pay_strip.add_block("gross_sand", "Gross Sand")
        self.pay_strip.add_block("ng_pay", "N/G Pay")
        for key, text in (("net_pay", "- ft"), ("gross_sand", "- ft"), ("ng_pay", "- %")):
            self.pay_strip.set_value(key, text)
        pay_layout.addWidget(self.pay_strip)
        pay_layout.addStretch()

        content_layout.addWidget(pay_group)

        self.pay_warnings = QLabel("")
        self.pay_warnings.setWordWrap(True)
        content_layout.addWidget(self.pay_warnings)

        # =====================================================================
        # CORE DATA VALIDATION (conditional)
        # =====================================================================
        content_layout = self._page_layouts["core"]
        # Said on the page while there is no core: the page is where the comparison is looked
        # for, so it does not disappear with the data.
        self.core_reason = ReasonLine()
        self.core_reason.link_activated.connect(self.goto_requested.emit)
        self.core_reason.set_reason(NO_CORE, "Open Core Data…", "action.open_core")
        content_layout.addWidget(self.core_reason)
        self.core_group = SectionBox("Core Data Validation")
        core_layout = QVBoxLayout(self.core_group)

        # Core summary metrics
        self.core_strip = InfoStrip()
        self.core_strip.add_block("samples", "Core Samples")
        self.core_strip.add_block("depth", "Core Depth Range")
        self.core_strip.add_block("props", "Properties")
        core_layout.addWidget(self.core_strip)

        # Porosity validation
        por_valid_layout = QHBoxLayout()

        self.core_por_crossplot = CrossPlot()
        self.core_por_crossplot.setMinimumHeight(280)
        por_valid_layout.addWidget(self.core_por_crossplot, stretch=2)

        self.core_por_stats = QTableView()
        style_table(self.core_por_stats)
        self.core_por_stats_model = PandasTableModel()
        self.core_por_stats.setModel(self.core_por_stats_model)
        self.core_por_stats.setMaximumWidth(280)
        make_scrollable(self.core_por_stats)
        por_valid_layout.addWidget(self.core_por_stats, stretch=1)

        core_layout.addLayout(por_valid_layout)

        # Permeability validation
        perm_valid_layout = QHBoxLayout()

        self.core_perm_crossplot = CrossPlot()
        self.core_perm_crossplot.setMinimumHeight(280)
        perm_valid_layout.addWidget(self.core_perm_crossplot, stretch=2)

        self.core_perm_stats = QTableView()
        style_table(self.core_perm_stats)
        self.core_perm_stats_model = PandasTableModel()
        self.core_perm_stats.setModel(self.core_perm_stats_model)
        self.core_perm_stats.setMaximumWidth(280)
        make_scrollable(self.core_perm_stats)
        perm_valid_layout.addWidget(self.core_perm_stats, stretch=1)

        core_layout.addLayout(perm_valid_layout)

        # Depth tracks with core overlay
        depth_track_label = QLabel("<b>Depth Track with Core Points</b>")
        core_layout.addWidget(depth_track_label)

        depth_track_layout = QHBoxLayout()

        self.core_phie_depth_plot = PlotWidget(show_toolbar=True, figsize=(5, 4))
        self.core_phie_depth_plot.setMinimumHeight(350)
        depth_track_layout.addWidget(self.core_phie_depth_plot)

        self.core_perm_depth_plot = PlotWidget(show_toolbar=True, figsize=(5, 4))
        self.core_perm_depth_plot.setMinimumHeight(350)
        depth_track_layout.addWidget(self.core_perm_depth_plot)

        core_layout.addLayout(depth_track_layout)

        self.core_warnings = QLabel("")
        self.core_warnings.setWordWrap(True)
        core_layout.addWidget(self.core_warnings)

        self.core_group.setVisible(False)
        content_layout.addWidget(self.core_group)

        for page_layout in self._page_layouts.values():
            page_layout.addStretch()
        self._render_page_states()

    # ------------------------------------------------------------------ pages
    def page_index(self, key: str) -> int:
        return [k for k, _ in PAGES].index(key)

    def open_page(self, key: str):
        """Show the page ``key`` (see ``PAGES``) from its top."""
        self.pages.setCurrentIndex(self.page_index(key))
        self._page_scrolls[key].verticalScrollBar().setValue(0)

    def current_page(self) -> str:
        return PAGES[self.pages.currentIndex()][0]

    def _show_pages(self, show: bool):
        self.pages.setVisible(show)
        self.placeholder.setVisible(not show)

    def page_states(self) -> dict:
        """The verdict of each page: ``success``, ``warning``, ``error`` or ``off``."""
        def of(*labels):
            found = {str(label.property("status") or "") for label in labels if label.text()}
            for status in ("error", "warning", "success"):
                if status in found:
                    return status
            return "off"

        severities = {issue.severity for issue in self._issues}
        if "error" in severities:
            issues = "error"
        elif "warning" in severities:
            issues = "warning"
        else:
            issues = "success" if self._has_run and not self._issues else "off"
        sw = of(self.sw_warnings, self.swirr_summary)
        if sw != "warning" and self.sw_checks_model.has_warning():
            sw = "warning"
        elif sw == "off" and self.sw_stats_model.rowCount():
            sw = "success"             # saturations computed and nothing to flag
        return {
            "issues": issues,
            "shale": of(self.shale_warnings),
            "porosity": of(self.phie_warnings),
            "sw": sw,
            "perm": of(self.perm_warnings),
            "pay": of(self.pay_warnings),
            "core": of(self.core_warnings) if not self.core_group.isHidden() else "off",
        }

    def _render_page_states(self):
        states = self.page_states()
        for index, (key, title) in enumerate(PAGES):
            if key == "issues" and self._issues:
                title = f"{title} ({len(self._issues)})"
            self.pages.setTabText(index, title)
            self.pages.setTabIcon(index, QIcon(dot_pixmap(states[key])))
            self.pages.setTabToolTip(index, PAGE_STATE_TIPS[states[key]])

    def refresh_theme(self):
        for plot in (
            self.phie_hist,
            self.sw_hist,
            self.perm_crossplot,
            self.core_por_crossplot,
            self.core_perm_crossplot,
            self.core_phie_depth_plot,
            self.core_perm_depth_plot,
        ):
            plot.refresh_theme()
            recolor_chrome_artists(plot.figure)
        self._render_page_states()                  # the status dots on the page tabs

    def update_display(self):
        """Update display with analysis results."""
        self._fill()
        self._render_page_states()

    def _fill(self):

        ds = self.model.active_well
        issues = collect_issues(ds) if ds is not None else []
        if not self.model.calculated or self.model.results is None:
            self.reset_ui()
            # A failed run has no results but still has its error to show.
            self._show_run_issues(issues, has_run=bool(issues))
            return

        self._show_pages(True)
        self._show_run_issues(issues, has_run=True)

        results = self.model.results
        summary = self.model.summary

        # =====================================================================
        # SHALE PARAMETERS
        # =====================================================================
        # The run's snapshot (summary["param_sources"]), not the live settings.
        snapshot = ((summary or {}).get("param_sources") or {}).get("(well)") or {}

        def used(name, live):
            value = (snapshot.get(name) or {}).get("value")
            return float(value) if value is not None else live

        rho_shale = used("rho_shale", self.model.rho_shale)
        nphi_shale = used("nphi_shale", self.model.nphi_shale)
        dt_shale = used("dt_shale", self.model.dt_shale)
        method = (snapshot.get("rho_shale") or {}).get("source") or self.model.shale_method_used
        self._update_shale_hint()

        self.shale_current_label.setText(
            f"ρ shale: {rho_shale:.2f} g/cc\n"
            f"NPHI shale: {nphi_shale:.2f}\n"
            f"DT shale: {dt_shale:.1f} µs/ft\n"
            f"Source: {method}"
        )

        # Get statistical values from calculated_shale
        calculated_shale = getattr(self.model, "calculated_shale", None)
        if calculated_shale and "shale_stats" in calculated_shale:
            shale_stats = calculated_shale["shale_stats"]

            # Extract statistical values (using mean as the standard comparison)
            stat_rhob = shale_stats.get("RHOB", {}).get("mean")
            stat_nphi = shale_stats.get("NPHI", {}).get("mean")
            stat_dt = shale_stats.get("DT", {}).get("mean")

            stat_lines = []
            dev_lines = []

            if stat_rhob is not None:
                stat_lines.append(f"ρ shale: {stat_rhob:.2f} g/cc")
                dev_lines.append(f"Δρ: {rho_shale - stat_rhob:+.3f}")
            if stat_nphi is not None:
                stat_lines.append(f"NPHI shale: {stat_nphi:.2f}")
                dev_lines.append(f"ΔNPHI: {nphi_shale - stat_nphi:+.3f}")
            if stat_dt is not None:
                stat_lines.append(f"DT shale: {stat_dt:.1f} µs/ft")
                dev_lines.append(f"ΔDT: {dt_shale - stat_dt:+.1f}")

            self.shale_stat_label.setText("\n".join(stat_lines) if stat_lines else "-")
            self.shale_dev_label.setText("\n".join(dev_lines) if dev_lines else "-")

            # Add dynamic warning if deviation is high
            has_high_dev = False
            if stat_rhob is not None and abs(rho_shale - stat_rhob) > 0.1:
                has_high_dev = True
            if stat_nphi is not None and abs(nphi_shale - stat_nphi) > 0.05:
                has_high_dev = True

            if has_high_dev:
                self.shale_warnings.setText("High deviation in shale parameters")
                set_status(self.shale_warnings, "warning")
            else:
                self.shale_warnings.setText("Shale parameters within expected range")
                set_status(self.shale_warnings, "success")
        else:
            self.shale_stat_label.setText("(No shale stats available)")
            self.shale_dev_label.setText("-")
            self.shale_warnings.setText("Shale parameters set")
            set_status(self.shale_warnings, "success")

        # =====================================================================
        # POROSITY VALIDATION
        # =====================================================================
        phie_cols = ["PHIE_D", "PHIE_N", "PHIE_S", "PHIE_DN", "PHIE_GAS"]
        available_phie = [
            c
            for c in phie_cols
            if c in results.columns and results[c].notna().sum() > 0
        ]

        if available_phie:
            # Update combo box with available methods
            self.phie_method_combo.blockSignals(True)
            self.phie_method_combo.clear()
            self.phie_method_combo.addItems(available_phie)
            # Default to PHIE_DN if available
            if "PHIE_DN" in available_phie:
                self.phie_method_combo.setCurrentText("PHIE_DN")
            self.phie_method_combo.blockSignals(False)

            # Call update plot to show initial histogram
            self._update_phie_plot()
        else:
            self._clear_phie_section()

        # =====================================================================
        # WATER SATURATION VALIDATION
        # =====================================================================
        # Solver lines come from the same issue list the Run issues section shows;
        # a summary without warnings (older runs) falls back to its diagnostics.
        solver_warnings = [
            i.text for i in issues if i.target == "diagnostics" and i.zone is None
        ]
        if not solver_warnings:
            for method, diagnostics in (summary or {}).get("solver_diagnostics", {}).items():
                no_root = int(diagnostics.get("no_root", 0))
                failed = int(diagnostics.get("failed", 0))
                if no_root or failed:
                    solver_warnings.append(
                        f"{method}: {no_root} no-root, {failed} failed solver points"
                    )
        self.sw_warnings.setText("\n".join(solver_warnings))
        set_status(self.sw_warnings, "warning" if solver_warnings else None)

        self._update_sw_checks(results, summary)

        sw_cols = ["SW_ARCHIE", "SW_INDO", "SW_SIMAN", "SW_WS", "SW_DW"]
        available_sw = [
            c for c in sw_cols if c in results.columns and results[c].notna().sum() > 0
        ]

        if available_sw:
            # Statistics table
            stats_data = []
            for col in available_sw:
                data = results[col].dropna()
                stats_data.append(
                    {
                        "Method": col.replace("SW_", ""),
                        "Mean": f"{data.mean():.3f}",
                        "Std": f"{data.std():.3f}",
                        "Min": f"{data.min():.3f}",
                        "Max": f"{data.max():.3f}",
                    }
                )
            self.sw_stats_model.set_dataframe(pd.DataFrame(stats_data))

            # Histogram - overlay all available Sw methods (density mode)
            self.sw_hist.figure.clear()
            ax = self.sw_hist.figure.add_subplot(111)
            self.sw_hist._style_axes(ax)

            # Resolve colors only for methods present in this result set.
            method_labels = {
                "SW_ARCHIE": "Archie",
                "SW_INDO": "Indonesian",
                "SW_SIMAN": "Simandoux",
                "SW_WS": "Waxman-Smits",
                "SW_DW": "Dual-Water",
            }
            method_config = {
                col: {"color": get_plot_color(col), "label": method_labels[col]}
                for col in available_sw
            }

            # Use consistent bins for all methods
            bins = np.linspace(0, 1, 31)  # 30 bins from 0 to 1

            # Plot density histogram for each available method
            all_patches = []
            all_counts = []
            for col in available_sw:
                data = results[col].dropna()
                config = method_config.get(col) or {
                    "color": get_plot_color("SW_DEFAULT"),
                    "label": col,
                }

                # Calculate counts first (for labels)
                counts, bin_edges = np.histogram(data, bins=bins)

                # Plot density histogram
                n, _, patches = ax.hist(
                    data,
                    bins=bins,
                    density=True,
                    color=config["color"],
                    alpha=0.6,
                    label=config["label"],
                    edgecolor="white",
                    linewidth=0.5,
                )

                all_patches.append(patches)
                all_counts.append(counts)

            # Add count labels on top of bars (only for single method to avoid clutter)
            if len(available_sw) == 1 and all_patches:
                patches = all_patches[0]
                counts = all_counts[0]
                for patch, count in zip(patches, counts):
                    if count > 0:  # Only label non-zero bars
                        height = patch.get_height()
                        x = patch.get_x() + patch.get_width() / 2
                        ax.annotate(
                            f"{count}",
                            xy=(x, height),
                            xytext=(0, 2),
                            textcoords="offset points",
                            ha="center",
                            va="bottom",
                            fontsize=6,
                            color=get_plot_chrome()["text"],
                            gid=CHROME_GID,
                        )

            # Styling
            ax.set_xlabel("Water Saturation (Sw)", fontsize=LABEL_SIZE)
            ax.set_ylabel("Density", fontsize=LABEL_SIZE)
            ax.set_title(
                "Water Saturation Distribution", fontsize=TITLE_SIZE
            )
            ax.set_xlim(0, 1)

            # Adjust Y-axis limit with 10% margin for compact display
            if ax.patches:
                y_max = max([patch.get_height() for patch in ax.patches])
                ax.set_ylim(0, y_max * 1.15)  # Extra margin for count labels

            ax.grid(True, alpha=0.3, linestyle="--")
            ax.legend(loc="upper right", fontsize=8, framealpha=0.9)

            self.sw_hist.figure.tight_layout()
            self.sw_hist.canvas.draw()
        else:
            self._clear_sw_section()

        # =====================================================================
        # PERMEABILITY VALIDATION
        # =====================================================================
        perm_cols = ["PERM_TIMUR", "PERM_WR"]
        available_perm = [
            c
            for c in perm_cols
            if c in results.columns and results[c].notna().sum() > 0
        ]

        if available_perm:
            # Statistics table
            stats_data = []
            for col in available_perm:
                data = results[col].dropna()
                stats_data.append(
                    {
                        "Method": col.replace("PERM_", ""),
                        "Mean": f"{data.mean():.2f}",
                        "Std": f"{data.std():.2f}",
                        "Min": f"{data.min():.4f}",
                        "Max": f"{data.max():.2f}",
                    }
                )
            self.perm_stats_model.set_dataframe(pd.DataFrame(stats_data))

            # Crossplot
            if "PHIE" in results.columns and "PERM_TIMUR" in results.columns:
                perm_log = np.log10(results["PERM_TIMUR"].clip(0.001, 50000))
                self.perm_crossplot.plot_crossplot(
                    results["PHIE"],
                    perm_log,
                    color_data=results.get("VSH"),
                    x_label="PHIE (v/v)",
                    y_label="log10(k) [mD]",
                    title="Permeability vs Porosity",
                )
            else:
                self.perm_crossplot.clear()      # nothing of the previous well stays

            # Warnings
            warnings = []
            for col in available_perm:
                k = results[col].dropna()
                high_k = (k > 50000).sum()
                low_k = (k < 0.001).sum()
                if high_k > 0:
                    warnings.append(f"{col}: {high_k} points with k > 50,000 mD")
                if low_k > 0:
                    warnings.append(f"{col}: {low_k} points with k < 0.001 mD")

            if warnings:
                self.perm_warnings.setText("\n".join(warnings))
                set_status(self.perm_warnings, "warning")
            else:
                self.perm_warnings.setText("No permeability outliers detected")
                set_status(self.perm_warnings, "success")
        else:
            self._clear_perm_section()

        # =====================================================================
        # NET PAY VALIDATION
        # =====================================================================
        if summary:
            net_pay = summary.get("net_pay", 0)
            gross_sand = summary.get("gross_sand", 0)
            ng_pay = summary.get("ng_pay", 0) * 100

            self.pay_strip.set_value("net_pay", f"{net_pay:.1f} ft")
            self.pay_strip.set_value("gross_sand", f"{gross_sand:.1f} ft")
            self.pay_strip.set_value("ng_pay", f"{ng_pay:.1f}%")

            # Warnings
            warnings = []
            if net_pay < 1:
                warnings.append(
                    f"Net Pay ({net_pay:.1f} ft) < 1 ft - may be too thin"
                )
            if gross_sand > 0 and ng_pay > 50:
                warnings.append(f"N/G Pay ({ng_pay:.1f}%) > 50% - verify cutoffs")

            if warnings:
                self.pay_warnings.setText("\n".join(warnings))
                set_status(self.pay_warnings, "warning")
            else:
                self.pay_warnings.setText("Net Pay values within expected range")
                set_status(self.pay_warnings, "success")

        # =====================================================================
        # CORE DATA VALIDATION
        # =====================================================================
        self.core_reason.setVisible(self.model.core_data is None)
        if self.model.core_data is not None:
            self.core_group.setVisible(True)
            core = self.model.core_data
            self._clear_core_validation()      # filled again below where the core matches

            # Summary metrics
            summary_core = core.get_summary()
            self.core_strip.set_value("samples", str(summary_core.get("n_samples", 0)))

            depth_range = summary_core.get("depth_range", (0, 0))
            self.core_strip.set_value("depth", 
                f"{depth_range[0]:.0f} - {depth_range[1]:.0f} ft"
            )

            props = summary_core.get("properties", [])
            self.core_strip.set_value("props", ", ".join(props))

            # Validation
            if "DEPTH" in results.columns and "PHIE" in results.columns:
                log_depth = results["DEPTH"].values
                # Core is compared with measured log samples only (an imputed input is left out).
                from modules.ml.inputs import measured_only
                log_phie = measured_only(results, results["PHIE"].values)

                # Porosity validation
                por_result = core.validate_porosity(
                    log_depth,
                    log_phie,
                    max_dist_ft=self.model.core_max_dist,
                )
                if por_result:
                    # Stats table
                    stats_data = [
                        {"Metric": "N Points", "Value": str(por_result.n_points)},
                        {"Metric": "Bias", "Value": f"{por_result.bias:.4f}"},
                        {"Metric": "MAE", "Value": f"{por_result.mae:.4f}"},
                        {"Metric": "RMSE", "Value": f"{por_result.rmse:.4f}"},
                        {
                            "Metric": "R²",
                            "Value": f"{por_result.r_squared:.3f}"
                            if por_result.r_squared
                            else "N/A",
                        },
                        {
                            "Metric": "Spearman ρ",
                            "Value": f"{por_result.spearman_rho:.3f}",
                        },
                    ]
                    self.core_por_stats_model.set_dataframe(pd.DataFrame(stats_data))

                    # Crossplot
                    matched = core.get_matched_data(log_depth, log_phie=log_phie)
                    if (
                        "CORE_POROSITY" in matched.columns
                        and "LOG_PHIE" in matched.columns
                    ):
                        valid = matched.dropna(subset=["CORE_POROSITY", "LOG_PHIE"])
                        if len(valid) > 0:
                            self.core_por_crossplot.plot_crossplot(
                                valid["CORE_POROSITY"],
                                valid["LOG_PHIE"],
                                x_label="Core Porosity",
                                y_label="Log PHIE",
                                title="Core vs Log Porosity",
                            )
                            # Add 1:1 line (access existing axes, don't call get_axes which clears)
                            if self.core_por_crossplot.figure.axes:
                                ax = self.core_por_crossplot.figure.axes[0]
                                lims = [
                                    0,
                                    max(
                                        valid["CORE_POROSITY"].max(),
                                        valid["LOG_PHIE"].max(),
                                    )
                                    * 1.1,
                                ]
                                ax.plot(lims, lims, "--", color=get_plot_chrome()["text"], alpha=0.5,
                                        label=ONE_TO_ONE_LABEL, gid=CHROME_GID)
                                left = modelled_plugs(core, log_depth, results,
                                                      results["PHIE"].values, "phie")
                                draw_modelled_plugs(ax, left["CORE_POROSITY"], left["LOG_PHIE"])
                                self.core_por_crossplot.refresh()

                # Permeability validation
                perm_result = None
                if "PERM_TIMUR" in results.columns:
                    log_perm = measured_only(results, results["PERM_TIMUR"].values)
                    perm_result = core.validate_permeability(
                        log_depth,
                        log_perm,
                        max_dist_ft=self.model.core_max_dist,
                    )
                    if perm_result:
                        # Stats table
                        stats_data = [
                            {"Metric": "N Points", "Value": str(perm_result.n_points)},
                            {
                                "Metric": "Bias (linear)",
                                "Value": f"{perm_result.bias_linear:.2f}",
                            },
                            {
                                "Metric": "MAE (linear)",
                                "Value": f"{perm_result.mae_linear:.2f}",
                            },
                            {
                                "Metric": "RMSE (linear)",
                                "Value": f"{perm_result.rmse_linear:.2f}",
                            },
                            {
                                "Metric": "MAE (log10)",
                                "Value": f"{perm_result.mae_log10:.3f}",
                            },
                            {
                                "Metric": "Spearman ρ",
                                "Value": f"{perm_result.spearman_rho:.3f}",
                            },
                        ]
                        self.core_perm_stats_model.set_dataframe(
                            pd.DataFrame(stats_data)
                        )

                        # Crossplot
                        matched = core.get_matched_data(log_depth, log_perm=log_perm)
                        if (
                            "CORE_PERM" in matched.columns
                            and "LOG_PERM" in matched.columns
                        ):
                            valid = matched.dropna(subset=["CORE_PERM", "LOG_PERM"])
                            if len(valid) > 0:
                                # Log scale
                                core_log = np.log10(valid["CORE_PERM"].clip(0.001))
                                log_log = np.log10(valid["LOG_PERM"].clip(0.001))
                                self.core_perm_crossplot.plot_crossplot(
                                    core_log,
                                    log_log,
                                    x_label="Core Perm (log10 mD)",
                                    y_label="Log Perm (log10 mD)",
                                    title="Core vs Log Permeability",
                                )
                                # Add 1:1 line (access existing axes, don't call get_axes which clears)
                                if self.core_perm_crossplot.figure.axes:
                                    ax = self.core_perm_crossplot.figure.axes[0]
                                    lims = [
                                        min(core_log.min(), log_log.min()),
                                        max(core_log.max(), log_log.max()),
                                    ]
                                    ax.plot(lims, lims, "--", color=get_plot_chrome()["text"],
                                            alpha=0.5, label=ONE_TO_ONE_LABEL, gid=CHROME_GID)
                                    left = modelled_plugs(core, log_depth, results,
                                                          results["PERM_TIMUR"].values, "perm")
                                    draw_modelled_plugs(
                                        ax, np.log10(left["CORE_PERM"].astype(float).clip(0.001)),
                                        np.log10(left["LOG_PERM"].astype(float).clip(0.001)))
                                    self.core_perm_crossplot.refresh()

                # ===============================================================
                # DEPTH TRACK WITH CORE POINTS
                # ===============================================================
                overlay_warnings = self._plot_depth_track_with_core(core, results) or []

                # Warnings
                warnings = list(overlay_warnings)
                if por_result and por_result.r_squared and por_result.r_squared < 0.5:
                    warnings.append(
                        f"Porosity R² = {por_result.r_squared:.2f} (low correlation)"
                    )
                if por_result and abs(por_result.bias) > 0.05:
                    warnings.append(f"Porosity bias = {por_result.bias:.3f} (>0.05)")
                n_gaps = max(
                    (int(getattr(res, "n_in_log_gaps", 0) or 0)
                     for res in (por_result, perm_result) if res),
                    default=0,
                )
                if n_gaps > 0:
                    noun = "sample" if n_gaps == 1 else "samples"
                    warnings.append(f"{n_gaps} core {noun} beside a log gap excluded")

                if warnings:
                    self.core_warnings.setText("\n".join(warnings))
                    set_status(self.core_warnings, "warning")
                else:
                    self.core_warnings.setText(
                        "Core validation within acceptable range"
                    )
                    set_status(self.core_warnings, "success")
        else:
            self.core_group.setVisible(False)

    def _update_sw_checks(self, results, summary):
        """Fill the Sw checks table, the Swirr lines and the no-shale zone notes."""
        summary = summary or {}
        rows, warn = build_sw_check_rows(summary.get("solver_diagnostics"), len(results))
        self.sw_checks_group.setVisible(True)
        self.sw_checks_empty.setVisible(not rows)
        self.sw_checks_table.setVisible(bool(rows))
        self.sw_checks_model.set_checks(rows, warn)

        lines, swirr_warn = swirr_summary_lines(summary)
        self.swirr_summary.setText("\n".join(lines))
        self.swirr_summary.setVisible(bool(lines))
        set_status(self.swirr_summary, "warning" if swirr_warn else None)

        notes = [
            [str(zone), diag["note"]]
            for zone, diag in (summary.get("zone_diagnostics") or {}).items()
            if diag.get("note") == ZONE_NO_SHALE_NOTE
        ]
        self.zone_notes_model.set_dataframe(pd.DataFrame(notes, columns=["Zone", "Note"]))
        self.zone_notes_table.setVisible(bool(notes))

    def _plot_depth_track_with_core(self, core, results):
        """Plot depth tracks with log curves and report unavailable overlays."""
        overlay_warnings = []
        # Get log data
        log_depth = results["DEPTH"].values

        # ===================================================================
        # PHIE vs Depth with Core Porosity
        # ===================================================================
        self.core_phie_depth_plot.figure.clear()
        ax1 = self.core_phie_depth_plot.figure.add_subplot(111)
        self.core_phie_depth_plot._style_axes(ax1)

        # Plot log PHIE
        if "PHIE" in results.columns:
            log_phie = results["PHIE"].values
            ax1.plot(
                log_phie,
                log_depth,
                color=get_plot_color("LOG_PHIE"),
                linewidth=1,
                label="Log PHIE",
            )

        # Overlay core porosity
        try:
            core_depths, core_por = core.get_core_porosity()
            if len(core_depths) > 0:
                ax1.scatter(
                    core_por,
                    core_depths,
                    c=get_plot_color("CORE_POR"),
                    marker="D",
                    s=40,
                    zorder=5,
                    label="Core Porosity",
                    edgecolors="white",
                    linewidths=0.5,
                )
        except Exception as exc:
            logger.warning("Core porosity overlay unavailable: %s", exc, exc_info=True)
            overlay_warnings.append("Core porosity overlay unavailable")

        ax1.set_xlim(0, 0.4)
        ax1.set_xlabel("Porosity (v/v)", fontsize=LABEL_SIZE)
        ax1.set_ylabel("Depth (ft)", fontsize=LABEL_SIZE)
        ax1.set_title("PHIE vs Depth", fontsize=TITLE_SIZE)
        ax1.invert_yaxis()
        ax1.grid(True, alpha=0.3)
        ax1.legend(loc="upper right", fontsize=8)

        self.core_phie_depth_plot.figure.tight_layout()
        self.core_phie_depth_plot.canvas.draw()

        # ===================================================================
        # Permeability vs Depth with Core Permeability
        # ===================================================================
        self.core_perm_depth_plot.figure.clear()
        ax2 = self.core_perm_depth_plot.figure.add_subplot(111)
        self.core_perm_depth_plot._style_axes(ax2)

        # Plot log permeability
        if "PERM_TIMUR" in results.columns:
            log_perm = np.clip(results["PERM_TIMUR"].values, 0.01, 50000)
            ax2.plot(
                log_perm,
                log_depth,
                color=get_plot_color("LOG_PERM"),
                linewidth=1,
                label="Log Perm",
            )

        # Overlay core permeability
        try:
            core_depths, core_perm = core.get_core_permeability()
            if len(core_depths) > 0:
                ax2.scatter(
                    core_perm,
                    core_depths,
                    c=get_plot_color("CORE_PERM"),
                    marker="D",
                    s=40,
                    zorder=5,
                    label="Core Perm",
                    edgecolors="white",
                    linewidths=0.5,
                )
        except Exception as exc:
            logger.warning(
                "Core permeability overlay unavailable: %s", exc, exc_info=True
            )
            overlay_warnings.append("Core permeability overlay unavailable")

        ax2.set_xscale("log")
        ax2.set_xlim(0.1, 50000)
        ax2.set_xlabel("Permeability (mD)", fontsize=LABEL_SIZE)
        ax2.set_ylabel("Depth (ft)", fontsize=LABEL_SIZE)
        ax2.set_title("Permeability vs Depth", fontsize=TITLE_SIZE)
        ax2.invert_yaxis()
        ax2.grid(True, alpha=0.3, which="both")
        ax2.legend(loc="upper right", fontsize=8)

        self.core_perm_depth_plot.figure.tight_layout()
        self.core_perm_depth_plot.canvas.draw()

        if overlay_warnings:
            self.core_warnings.setText("" + "; ".join(overlay_warnings))
            set_status(self.core_warnings, "warning")
        return overlay_warnings

    def _update_phie_plot(self):
        """Update PHIE histogram and stats based on selected method."""
        if not self.model.calculated or self.model.results is None:
            return

        results = self.model.results
        selected_method = self.phie_method_combo.currentText()

        # Check if selected method exists in results
        if selected_method not in results.columns:
            self.phie_warnings.setText(f"{selected_method} not available in results")
            set_status(self.phie_warnings, "warning")
            return

        data = results[selected_method].dropna()
        if len(data) == 0:
            self.phie_warnings.setText(f"{selected_method} has no valid data")
            set_status(self.phie_warnings, "warning")
            return

        # Update histogram
        self.phie_hist.plot_histogram(data, f"{selected_method} Distribution")

        # Update statistics table
        phie_cols = ["PHIE_D", "PHIE_N", "PHIE_S", "PHIE_DN", "PHIE_GAS"]
        available_phie = [
            c
            for c in phie_cols
            if c in results.columns and results[c].notna().sum() > 0
        ]

        stats_data = []
        selected_row = None
        for col in available_phie:
            col_data = results[col].dropna()
            # Highlight selected method
            if col == selected_method:
                selected_row = len(stats_data)
            method_name = col
            stats_data.append(
                {
                    "Method": method_name,
                    "Mean": f"{col_data.mean():.3f}",
                    "Std": f"{col_data.std():.3f}",
                    "Min": f"{col_data.min():.3f}",
                    "Max": f"{col_data.max():.3f}",
                }
            )
        self.phie_stats_model.set_dataframe(pd.DataFrame(stats_data))
        self.phie_stats_model.set_selected_row(selected_row)

        # Update warnings
        warnings = []
        high_phie = (data > 0.45).sum()
        low_phie = (data < 0).sum()
        if high_phie > 0:
            warnings.append(f"{high_phie} points with {selected_method} > 0.45")
        if low_phie > 0:
            warnings.append(
                f"{low_phie} points with {selected_method} < 0 (negative)"
            )

        if warnings:
            self.phie_warnings.setText("\n".join(warnings))
            set_status(self.phie_warnings, "warning")
        else:
            self.phie_warnings.setText(f"No {selected_method} outliers detected")
            set_status(self.phie_warnings, "success")

    def _on_phie_update(self):
        self._update_phie_plot()
        self._render_page_states()

    def _show_run_issues(self, issues, has_run: bool):
        """Fill the Run issues section; hidden before the well has run."""
        for row in self._issue_rows:
            self.run_issues_layout.removeWidget(row)
            row.deleteLater()
        self._issue_rows = []
        self._issues = list(issues)
        self._has_run = bool(has_run)
        if has_run:
            self._show_pages(True)
        self.run_issues_group.setVisible(has_run)
        self.run_issues_empty.setVisible(not issues)
        for issue in issues:
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            badge = QLabel(self._SEVERITY_LABELS[issue.severity])
            set_status(badge, self._SEVERITY_STATUS[issue.severity])
            row_layout.addWidget(badge)
            if issue.zone:
                zone = QLabel(str(issue.zone))
                set_status(zone, "muted")
                row_layout.addWidget(zone)
            text = QLabel(issue.text)
            text.setWordWrap(True)
            row_layout.addWidget(text, stretch=1)
            target = link_target(issue)
            if target:
                go = QPushButton("Go to")
                go.setProperty("variant", "ghost")
                go.clicked.connect(lambda _=False, t=target: self._on_goto(t))
                row_layout.addWidget(go)
            self.run_issues_layout.addWidget(row)
            self._issue_rows.append(row)
        self._render_page_states()

    def _on_goto(self, target: str):
        if target == "diagnostics":                   # an Sw solver issue: its page here
            self.open_page("sw")
        else:
            self.goto_requested.emit(target)

    def show_run_issues(self):
        """Refresh the Run issues section for the active well and scroll to it."""
        ds = self.model.active_well
        issues = collect_issues(ds) if ds is not None else []
        has_run = bool(issues) or (ds is not None and ds.summary is not None)
        self._show_run_issues(issues, has_run=has_run)
        self.open_page("issues")

    def _update_shale_hint(self, *_):
        """Muted hint when the current settings differ from the last run."""
        active = self.model.project.active
        stale = bool(self.model.calculated and active is not None and active.stale)
        self.shale_hint.setText("Out of date: run the analysis" if stale else "")

    # A section that the active well cannot fill is emptied, so it never shows the plots and
    # tables of the well that was active before.
    def _clear_phie_section(self):
        self.phie_method_combo.clear()
        self.phie_hist.clear()
        self.phie_stats_model.set_dataframe(pd.DataFrame())
        self.phie_warnings.setText("")

    def _clear_sw_section(self):
        self.sw_hist.clear()
        self.sw_stats_model.set_dataframe(pd.DataFrame())

    def _clear_perm_section(self):
        self.perm_crossplot.clear()
        self.perm_stats_model.set_dataframe(pd.DataFrame())
        self.perm_warnings.setText("")

    def _clear_core_validation(self):
        self.core_por_crossplot.clear()
        self.core_por_stats_model.set_dataframe(pd.DataFrame())
        self.core_perm_crossplot.clear()
        self.core_perm_stats_model.set_dataframe(pd.DataFrame())
        self.core_phie_depth_plot.clear()
        self.core_perm_depth_plot.clear()
        self.core_warnings.setText("")

    def reset_ui(self):
        """Reset UI to fresh state for New Project."""
        self._show_run_issues([], has_run=False)
        # Reset shale parameters section
        self.shale_current_label.setText("-")
        self.shale_hint.setText("")
        self.shale_stat_label.setText("-")
        self.shale_dev_label.setText("-")
        self.shale_warnings.setText("")

        # Reset porosity section
        self._clear_phie_section()

        # Reset Sw section
        self._clear_sw_section()
        self.sw_warnings.setText("")
        set_status(self.sw_warnings, None)
        self.sw_checks_model.set_checks([], set())
        self.zone_notes_model.set_dataframe(pd.DataFrame())
        self.swirr_summary.setText("")
        set_status(self.swirr_summary, None)
        self.sw_checks_group.setVisible(False)

        # Reset permeability section
        self._clear_perm_section()

        # Reset net pay section
        self.pay_strip.set_value("net_pay", "- ft")
        self.pay_strip.set_value("gross_sand", "- ft")
        self.pay_strip.set_value("ng_pay", "- %")
        self.pay_warnings.setText("")

        # Reset core validation section
        self.core_strip.set_value("samples", "-")
        self.core_strip.set_value("depth", "-")
        self.core_strip.set_value("props", "-")
        self._clear_core_validation()
        self.core_group.setVisible(False)
        self.core_reason.setVisible(True)

        self._show_pages(False)
        self.pages.setCurrentIndex(0)
        self._render_page_states()
