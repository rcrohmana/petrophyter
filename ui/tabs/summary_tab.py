"""
Summary Tab for Petrophyter PyQt
"""

from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QTableView,
    QCheckBox,
    QHeaderView,
    QAbstractItemView,
)
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFont
import numpy as np
import pandas as pd

from ..widgets.info_strip import InfoStrip
from ..widgets.plot_widget import PlotWidget
from ..widgets.table_model import PandasTableModel
from services.export_service import (
    FIELD_TOTAL_LABEL, MIXED_DEFINITIONS, ROCKTYPE_COLUMNS, UNASSIGNED_LABEL, WELL_COLUMNS,
    rock_type_field_total, well_rock_type_rows, wells_summary_frame, wells_with_rock_types,
    well_label,
)
from modules.pipeline import zone_diagnostic_note
from services.issues import collect_issues, issue_counts
from themes.helpers import set_status
from themes.colors import (
    get_color, get_plot_chrome, get_plot_color, get_rock_type_color, TITLE_SIZE, LABEL_SIZE,
)
from ui.widgets.section import SectionBox
from ui.widgets.tables import style_table

ZONE_TABLE_COLUMNS = [
    "Zone", "Top", "Bottom", "Gross", "Net", "N/G", "Avg PHIE", "Avg Sw",
    "HCPV", "a", "m", "n", "Rw", "Cutoffs (Vsh/Phi/Sw)",
]
# Shown only when the zones carry a baseline (the Rt corrections are active).
ZONE_BASE_COLUMNS = ["Net (base)", "Avg Sw (base)", "HCPV (base)"]
WELL_TABLE_COLUMNS = WELL_COLUMNS + ["Issues"]
ROCK_TABLE_COLUMNS = [
    "Rock type", "Samples", "Gross", "Net", "Net pay", "N/G", "Avg PHIE", "Avg Sw", "HCPV",
    "Perm geomean", "FZI", "% core",
]
ROCK_WELLS_COLUMNS = ["Well"] + ROCK_TABLE_COLUMNS
_ROCK_SOURCE = (   # ROCK_TABLE_COLUMNS after "Rock type" -> ROCKTYPE_COLUMNS
    ("Samples", 0), ("Gross", 1), ("Net reservoir", 1), ("Net pay", 1), ("N/G pay", 1, True),
    ("Avg PHIE", 1, True), ("Avg Sw", 1, True), ("HCPV", 4), ("Perm geomean", 1), ("FZI", 2),
    ("% core", 0),
)
CUTOFF_PARAMS = (
    ("vsh_cutoff", "Vsh cutoff"), ("phi_cutoff", "PHIE cutoff"), ("sw_cutoff", "Sw cutoff"),
)
HINT_NO_RUN = "Run to see the parameters used"
HINT_STALE = "Out of date: run the analysis"
_MAX_TABLE_ROWS = 10
STATE_ROLE = Qt.ItemDataRole.UserRole + 1     # "warning" | "info" on a zone row
_STATE_COLORS = {"warning": "warning", "info": "text_muted"}


def _fmt(value, digits=1, percent=False) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return ""
    if not np.isfinite(number):
        return ""
    if percent:
        return f"{number * 100:.{digits}f}%"
    return f"{number:.{digits}f}"


def _entry_value(params: dict, name: str):
    return (params.get(name) or {}).get("value")


def _as_float(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if np.isfinite(number) else None


class _AnnotatedTableModel(PandasTableModel):
    """PandasTableModel plus per-cell tooltips and bold rows/cells."""

    def __init__(self, df=None, parent=None):
        super().__init__(df, parent)
        self.tooltips = {}
        self.bold_rows = set()
        self.bold_cells = set()
        self.row_states = {}
        self.swatches = {}

    def set_table(self, df, tooltips=None, bold_rows=(), bold_cells=(), row_states=None,
                  swatches=None):
        self.tooltips = dict(tooltips or {})
        self.swatches = dict(swatches or {})
        self.row_states = dict(row_states or {})
        self.bold_rows = set(bold_rows)
        self.bold_cells = set(bold_cells)
        self.set_dataframe(df)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if index.isValid():
            cell = (index.row(), index.column())
            if role == Qt.ItemDataRole.ToolTipRole:
                return self.tooltips.get(cell)
            if role == Qt.ItemDataRole.DecorationRole and cell in self.swatches:
                return QColor(self.swatches[cell])
            state = self.row_states.get(index.row())
            if role == STATE_ROLE:
                return state
            if role == Qt.ItemDataRole.ForegroundRole and state:
                return QBrush(QColor(get_color(_STATE_COLORS[state])))
            if role == Qt.ItemDataRole.FontRole and (
                index.row() in self.bold_rows or cell in self.bold_cells
            ):
                font = super().data(index, role) or QFont()
                font.setBold(True)
                return font
        return super().data(index, role)


def _fit_table(table: QTableView, rows: int):
    """Size a table to its rows (up to a cap) so the page scrolls, not the table."""
    shown = min(max(rows, 1), _MAX_TABLE_ROWS)
    header = table.horizontalHeader().height() or 28
    table.setFixedHeight(header + shown * table.verticalHeader().defaultSectionSize() + 6)


def _issues_cell(ds) -> str:
    """Warning count of the well's last run, or the error text of a failed well."""
    if ds.status == "error":
        return " ".join(str(ds.error).split())[:80]
    warnings = issue_counts(collect_issues(ds))["warning"]
    if not warnings:
        return ""
    return f"{warnings} warning" if warnings == 1 else f"{warnings} warnings"


def _make_table() -> tuple:
    table = QTableView()
    style_table(table)
    model = _AnnotatedTableModel()
    table.setModel(model)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.verticalHeader().setVisible(False)
    table.horizontalHeader().setHighlightSections(False)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    table.horizontalHeader().setStretchLastSection(True)
    return table, model


ROCK_HINT_NO_DEFS = ("Rock typing is on but no definitions are applied. Fit and apply them in the "
                     "Rock Typing tab.")
ROCK_HINT_RUN = ("Rock typing is on. Run the analysis for this well (or Run All Wells) to see "
                 "pay and HCPV per rock type here.")


class SummaryTab(QWidget):
    """Summary Tab - analysis summary and net pay."""

    well_activated = pyqtSignal(str)  # key of the well whose row was clicked
    navigate_requested = pyqtSignal(str)  # the tool a warning is about

    def __init__(self, model, parent=None):
        super().__init__(parent)
        self.model = model
        self._row_keys = []
        self._setup_ui()
        project = self.model.project
        project.wells_changed.connect(self._refresh_multi)
        project.active_well_changed.connect(lambda _key: self._refresh_multi())
        project.well_updated.connect(lambda _key: self._refresh_multi())
        self._refresh_multi()

    def _setup_ui(self):
        layout = QVBoxLayout(self)

        # Scroll area
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        content_layout = QVBoxLayout(content)

        # =====================================================================
        # ANALYSIS SCOPE
        # =====================================================================
        scope_group = SectionBox("Analysis Scope")
        scope_group.set_foldable("summary.analysis_scope")
        scope_layout = QVBoxLayout(scope_group)

        self.scope_label = QLabel("Mode: - | Data Points: -")
        scope_layout.addWidget(self.scope_label)

        content_layout.addWidget(scope_group)

        # =====================================================================
        # NET PAY ANALYSIS
        # =====================================================================
        pay_group = SectionBox("Net Pay Analysis")
        pay_group.set_foldable("summary.net_pay_analysis")
        pay_layout = QGridLayout(pay_group)

        self._strips = {}
        for row, blocks in enumerate(
            (
                (("gross_sand", "Gross Sand"), ("net_reservoir", "Net Reservoir"), ("net_pay", "Net Pay")),
                (("ng_reservoir", "N/G Reservoir"), ("ng_pay", "N/G Pay"), ("avg_phie", "Avg PHIE (Pay)")),
                (("avg_sw", "Avg Sw (Pay)"), ("avg_vsh", "Avg Vsh (Pay)")),
            )
        ):
            strip = InfoStrip()
            for key, label in blocks:
                strip.add_block(key, label)
                self._strips[key] = strip
            pay_layout.addWidget(strip, row, 0)

        content_layout.addWidget(pay_group)

        # =====================================================================
        # HCPV SUMMARY
        # =====================================================================
        hcpv_group = SectionBox("HCPV Summary")
        hcpv_group.set_foldable("summary.hcpv_summary")
        hcpv_layout = QGridLayout(hcpv_group)

        hcpv_strip = InfoStrip()
        for key, label in (
            ("hcpv_gross", "HCPV Gross"),
            ("hcpv_net_res", "HCPV Net Reservoir"),
            ("hcpv_net_pay", "HCPV Net Pay"),
        ):
            hcpv_strip.add_block(key, label)
            self._strips[key] = hcpv_strip
        hcpv_layout.addWidget(hcpv_strip, 0, 0)

        content_layout.addWidget(hcpv_group)

        # =====================================================================
        # BAR CHART
        # =====================================================================
        chart_group = SectionBox("Thickness Summary")
        chart_group.set_foldable("summary.thickness_summary")
        chart_layout = QVBoxLayout(chart_group)

        self.bar_chart = PlotWidget(show_toolbar=False, figsize=(8, 4))
        self.bar_chart.setMinimumHeight(300)
        chart_layout.addWidget(self.bar_chart)

        content_layout.addWidget(chart_group)

        # =====================================================================
        # CUTOFF PARAMETERS
        # =====================================================================
        cutoff_group = SectionBox("Used in last run")
        cutoff_group.set_foldable("summary.used_in_last_run")
        cutoff_box = QVBoxLayout(cutoff_group)
        cutoff_layout = QHBoxLayout()

        self.vsh_cutoff_label = QLabel("Vsh cutoff: —")
        self.phi_cutoff_label = QLabel("PHIE cutoff: —")
        self.sw_cutoff_label = QLabel("Sw cutoff: —")

        cutoff_layout.addWidget(self.vsh_cutoff_label)
        cutoff_layout.addWidget(self.phi_cutoff_label)
        cutoff_layout.addWidget(self.sw_cutoff_label)
        cutoff_layout.addStretch()
        cutoff_box.addLayout(cutoff_layout)

        self.cutoff_hint = QLabel(HINT_NO_RUN)
        set_status(self.cutoff_hint, "muted")
        cutoff_box.addWidget(self.cutoff_hint)

        content_layout.addWidget(cutoff_group)

        # =====================================================================
        # ZONES (active well)
        # =====================================================================
        self.zones_group = SectionBox("Zones")
        self.zones_group.set_foldable("summary.zones")
        zones_layout = QVBoxLayout(self.zones_group)
        self.zones_table, self.zones_model = _make_table()
        zones_layout.addWidget(self.zones_table)
        self.zones_group.setVisible(False)
        content_layout.addWidget(self.zones_group)

        # =====================================================================
        # ROCK TYPES (only when a run carries summary["rock_types"])
        # =====================================================================
        self.rock_group = SectionBox("Rock types")
        self.rock_group.set_foldable("summary.rock_types")
        rock_layout = QVBoxLayout(self.rock_group)
        self.rock_note = QLabel("")
        self.rock_note.setWordWrap(True)
        rock_layout.addWidget(self.rock_note)
        self.rock_link = QPushButton("Open Rock Typing")
        self.rock_link.setProperty("variant", "link")
        self.rock_link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.rock_link.setVisible(False)
        self.rock_link.clicked.connect(lambda: self.navigate_requested.emit("tool.rock"))
        rock_layout.addWidget(self.rock_link, 0, Qt.AlignmentFlag.AlignLeft)
        self.rock_table, self.rock_model = _make_table()
        rock_layout.addWidget(self.rock_table)
        self.rock_wells_label = QLabel("Wells by rock type")
        rock_layout.addWidget(self.rock_wells_label)
        self.rock_wells_note = QLabel("")
        self.rock_wells_note.setWordWrap(True)
        rock_layout.addWidget(self.rock_wells_note)
        self.rock_wells_table, self.rock_wells_model = _make_table()
        rock_layout.addWidget(self.rock_wells_table)
        self.rock_group.setVisible(False)
        content_layout.addWidget(self.rock_group)

        # =====================================================================
        # WELLS (project, 2+ wells)
        # =====================================================================
        self.wells_group = SectionBox("Wells")
        self.wells_group.set_foldable("summary.wells")
        wells_layout = QVBoxLayout(self.wells_group)
        self.wells_zone_check = QCheckBox("Show zones per well")
        self.wells_zone_check.toggled.connect(lambda _on: self._refresh_multi())
        wells_layout.addWidget(self.wells_zone_check)
        self.wells_table, self.wells_model = _make_table()
        self.wells_table.clicked.connect(self._on_well_row_clicked)
        wells_layout.addWidget(self.wells_table)
        self.wells_group.setVisible(False)
        content_layout.addWidget(self.wells_group)

        # Placeholder
        self.placeholder = QLabel("Run analysis to view summary")
        self.placeholder.setObjectName("PlaceholderLabel")
        self.placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        content_layout.addWidget(self.placeholder)

        content_layout.addStretch()

        scroll.setWidget(content)
        layout.addWidget(scroll)

    def refresh_theme(self):
        self.bar_chart.refresh_theme()
        # The value labels and bar edges were coloured when the chart was drawn
        chrome = get_plot_chrome()
        for ax in self.bar_chart.figure.axes:
            for label in ax.texts:
                label.set_color(chrome["text"])
            for bar in ax.patches:
                bar.set_edgecolor(chrome["figure"])

    # ---- zones and multi-well tables ----
    def _refresh_multi(self):
        self._update_cutoffs()
        self._update_zones()
        self._update_rock_types()
        self._update_wells()

    def _update_cutoffs(self):
        """Cutoffs of the last run (the run's snapshot, never the live settings)."""
        labels = (self.vsh_cutoff_label, self.phi_cutoff_label, self.sw_cutoff_label)
        summary = self.model.summary if self.model.calculated else None
        sources = (summary or {}).get("param_sources") or {}
        if not sources:
            for label, (_key, text) in zip(labels, CUTOFF_PARAMS):
                label.setText(f"{text}: —")
            self.cutoff_hint.setText(HINT_NO_RUN)
            return
        well = sources.get("(well)") or {}
        zones = [t for name, t in sources.items() if name not in ("(well)", "temperature")]
        for label, (key, text) in zip(labels, CUTOFF_PARAMS):
            value = _as_float(_entry_value(well, key))
            zone_values = [v for v in (_as_float(_entry_value(t, key)) for t in zones)
                           if v is not None]
            reference = value if value is not None else (zone_values or [None])[0]
            if reference is not None and any(abs(v - reference) > 1e-12 for v in zone_values):
                span = f"{min(zone_values):.2f}–{max(zone_values):.2f}"
                label.setText(f"{text}: varies by zone ({span})")
            else:
                label.setText(f"{text}: {value:.2f}" if value is not None else f"{text}: —")
        active = self.model.project.active
        self.cutoff_hint.setText(HINT_STALE if active is not None and active.stale else "")

    def _update_zones(self):
        summary = self.model.summary if self.model.calculated else None
        zones = (summary or {}).get("zones") or []
        self.zones_group.setVisible(bool(zones))
        if not zones:
            self.zones_model.set_table(pd.DataFrame(columns=ZONE_TABLE_COLUMNS))
            return
        with_base = any("net_pay_base" in z for z in zones)
        table_columns = ZONE_TABLE_COLUMNS + (ZONE_BASE_COLUMNS if with_base else [])
        rows, tooltips, bold_cells, row_states = [], {}, set(), {}
        diagnostics = summary.get("zone_diagnostics") or {}
        for r, zone in enumerate(zones):
            params = zone.get("params") or {}
            cutoffs = " / ".join(
                _fmt(_entry_value(params, key), 2)
                for key in ("vsh_cutoff", "phi_cutoff", "sw_cutoff")
            )
            rows.append([
                str(zone.get("zone", "")), _fmt(zone.get("top")), _fmt(zone.get("bottom")),
                _fmt(zone.get("gross_sand")), _fmt(zone.get("net_pay")),
                _fmt(zone.get("ng_pay"), 1, True), _fmt(zone.get("avg_phie_pay"), 1, True),
                _fmt(zone.get("avg_sw_pay"), 1, True), _fmt(zone.get("hcpv_net_pay"), 4),
                _fmt(_entry_value(params, "a"), 2), _fmt(_entry_value(params, "m"), 2),
                _fmt(_entry_value(params, "n"), 2), _fmt(_entry_value(params, "rw"), 4),
                cutoffs,
            ] + ([
                _fmt(zone.get("net_pay_base")), _fmt(zone.get("avg_sw_pay_base"), 1, True),
                _fmt(zone.get("hcpv_net_pay_base"), 4),
            ] if with_base else []))
            columns = {"a": 9, "m": 10, "n": 11, "rw": 12}
            for name, c in columns.items():
                self._annotate(params, name, r, c, tooltips, bold_cells)
            parts = []
            for name in ("vsh_cutoff", "phi_cutoff", "sw_cutoff"):
                entry = params.get(name) or {}
                parts.append(f"{name}: {entry.get('source', '-')}")
                if entry.get("source") not in (None, "", "project"):
                    bold_cells.add((r, 13))
            tooltips[(r, 13)] = "Source - " + "; ".join(parts)
            diag = diagnostics.get(zone.get("zone"))
            note = zone_diagnostic_note(diag) if diag else None
            if note:
                row_states[r] = note[0]
                for c in (0, 3, 4):
                    tooltips[(r, c)] = note[1]
        self.zones_model.set_table(
            pd.DataFrame(rows, columns=table_columns), tooltips, bold_cells=bold_cells,
            row_states=row_states)
        _fit_table(self.zones_table, len(rows))

    @staticmethod
    def _rock_cells(line) -> list:
        """Display cells (after the rock-type column) of one ROCKTYPE_COLUMNS row."""
        cells = []
        for name, *rest in _ROCK_SOURCE:
            digits = rest[0]
            cells.append(_fmt(line[name], digits, bool(len(rest) > 1)))
        return cells

    @staticmethod
    def _rock_note_text(rock: dict) -> str:
        """One compact line: sources, exclusions, flags and core-vs-log agreement."""
        counts = rock.get("counts") or {}
        parts = [f"core-labelled {counts.get('core', 0)}", f"log-derived {counts.get('log', 0)}"]
        excluded = {"Vsh": "x_vsh", "PHIE": "x_phie", "permeability": "x_perm", "no data": "x_nan"}
        skipped = [f"{label} {counts[key]}" for label, key in excluded.items() if counts.get(key)]
        if skipped:
            parts.append("unassigned: " + ", ".join(skipped))
        for label, key in (("near a boundary", "near_boundary"),
                           ("outside the fitted range", "outside_range"),
                           ("without a rock-type permeability", "perm_rt_missing")):
            if counts.get(key):
                parts.append(f"{counts[key]} {label}")
        agreement = rock.get("agreement") or {}
        if agreement.get("n") and agreement.get("fraction") is not None:
            parts.append(f"core vs log agreement {agreement['fraction'] * 100:.0f}% "
                         f"(n={agreement['n']})")
        method = rock.get("method")
        head = f"{'Winland R35' if method == 'r35' else 'FZI'} rock types"
        if rock.get("fit_scope"):
            head += f", fit scope {rock['fit_scope']}"
        return head + ". Samples: " + "; ".join(parts) + "."

    def refresh_rock_types(self):
        """Redraw only the Rock types group, and only when what it shows changed.

        Called when the rock typing switch or the applied definitions change; a full
        ``update_display`` is not needed for that.
        """
        if not self.model.calculated or self.model.summary is None:
            return
        rock = self.model.summary.get("rock_types")
        enabled = bool(getattr(self.model, "rock_typing_enabled", False))
        hint = ""
        if not rock and enabled:
            hint = ROCK_HINT_NO_DEFS if not self.model.project.rock_types else ROCK_HINT_RUN
        key = (bool(hint), hint, id(rock), len(wells_with_rock_types(self.model.project.wells)))
        if key != getattr(self, "_rock_key", None):
            self._update_rock_types()

    def _update_rock_types(self):
        """Rock types of the active well, and wells by rock type with a field total.

        Hidden when rock typing is off and no well has ``summary["rock_types"]``. When it is on
        but the active well has none, the group shows a hint saying what to do next.
        The field total exists only when every contributing well has fit scope
        ``project``; otherwise the table says "mixed definitions".
        """
        summary = self.model.summary if self.model.calculated else None
        rock = (summary or {}).get("rock_types")
        wells = wells_with_rock_types(self.model.project.wells)
        hint = ""
        if not rock and getattr(self.model, "rock_typing_enabled", False):
            hint = ROCK_HINT_NO_DEFS if not self.model.project.rock_types else ROCK_HINT_RUN
        self._rock_key = (bool(hint), hint, id(rock), len(wells))
        self.rock_group.setVisible(bool(rock) or bool(wells) or bool(hint))
        empty = pd.DataFrame(columns=ROCK_TABLE_COLUMNS)
        self.rock_model.set_table(empty)
        self.rock_wells_model.set_table(pd.DataFrame(columns=ROCK_WELLS_COLUMNS))
        self.rock_note.setText("")
        self.rock_wells_note.setText("")
        self.rock_link.setVisible(bool(hint))
        if not (rock or wells or hint):
            return
        n_types = len(rock.get("by_rt") or []) if rock else 0

        # ---- active well ----
        self.rock_table.setVisible(bool(rock))
        self.rock_note.setVisible(bool(rock) or bool(hint))
        if hint:
            self.rock_note.setText(hint)
            set_status(self.rock_note, "warning")
        if rock:
            frame = pd.DataFrame(well_rock_type_rows(rock, ""), columns=ROCKTYPE_COLUMNS)
            rows, tooltips, swatches, states = [], {}, {}, {}
            for r, (_i, line) in enumerate(frame.iterrows()):
                label = line["Rock type"]
                unassigned = label == UNASSIGNED_LABEL
                rows.append([("Unassigned" if unassigned else f"RT {int(label)}")]
                            + self._rock_cells(line))
                swatches[(r, 0)] = get_rock_type_color(0 if unassigned else int(label), n_types)
                if unassigned:
                    states[r] = "info"
                    tooltips[(r, 0)] = (
                        "Samples with no rock type: not reservoir, PHIE below the minimum, "
                        "no usable permeability or missing data (counts in the note above).")
                else:
                    tooltips[(r, 0)] = str(rock.get("basis") or "")
                    tooltips[(r, 5)] = "N/G = net pay / gross sand of the well."
            self.rock_model.set_table(
                pd.DataFrame(rows, columns=ROCK_TABLE_COLUMNS), tooltips, row_states=states,
                swatches=swatches)
            _fit_table(self.rock_table, len(rows))
            self.rock_note.setText(self._rock_note_text(rock))
            set_status(self.rock_note, "muted")

        # ---- wells by rock type ----
        show_wells = len(wells) >= 2
        self.rock_wells_label.setVisible(show_wells)
        self.rock_wells_note.setVisible(show_wells)
        self.rock_wells_table.setVisible(show_wells)
        if not show_wells:
            return
        field = rock_type_field_total(self.model.project.wells)
        rows, tooltips, bold_rows, swatches = [], {}, set(), {}
        n_all = max([len((ds.summary["rock_types"].get("by_rt") or [])) for ds in wells] + [0])

        def add(line, well):
            label = line["Rock type"]
            unassigned = label == UNASSIGNED_LABEL
            code = 0 if unassigned else int(label)
            rows.append([well, "Unassigned" if unassigned else f"RT {code}"]
                        + self._rock_cells(line))
            swatches[(len(rows) - 1, 1)] = get_rock_type_color(code, n_all)

        for ds in wells:
            for row in well_rock_type_rows(ds.summary["rock_types"], well_label(ds)):
                add(pd.Series(row), well_label(ds))
        for row in field["rows"]:
            add(pd.Series(row), FIELD_TOTAL_LABEL)
            bold_rows.add(len(rows) - 1)
            tooltips[(len(rows) - 1, 0)] = (
                "Thickness and HCPV are summed over wells. Avg PHIE is weighted by net pay "
                "thickness; Avg Sw by pore thickness in pay (sum of PHIE x dz).")
        if field["state"] == "mixed":
            self.rock_wells_note.setText(
                f"Field total: {MIXED_DEFINITIONS} (wells were fitted with different "
                "definitions, so rock type numbers are not comparable between them).")
            set_status(self.rock_wells_note, "warning")
        else:
            self.rock_wells_note.setText(
                "Rock type numbers share one project-wide definition, so the field total "
                "adds the same rock type across wells.")
            set_status(self.rock_wells_note, "muted")
        self.rock_wells_model.set_table(
            pd.DataFrame(rows, columns=ROCK_WELLS_COLUMNS), tooltips, bold_rows,
            swatches=swatches)
        _fit_table(self.rock_wells_table, len(rows))

    @staticmethod
    def _annotate(params, name, row, col, tooltips, bold_cells):
        """Tooltip with the value's source; bold when it differs from the project value."""
        source = (params.get(name) or {}).get("source")
        if source:
            tooltips[(row, col)] = f"Source: {source}"
            if source != "project":
                bold_cells.add((row, col))

    def _update_wells(self):
        wells = self.model.project.wells
        self.wells_group.setVisible(len(wells) >= 2)
        self._row_keys = []
        if len(wells) < 2:
            self.wells_model.set_table(pd.DataFrame(columns=WELL_TABLE_COLUMNS))
            return
        frame = wells_summary_frame(wells)
        show_zones = self.wells_zone_check.isChecked()
        rows, keys, bold_rows, tooltips = [], [], set(), {}
        for i, line in frame.iterrows():
            is_total = line["Well"] == FIELD_TOTAL_LABEL and i >= len(wells)
            ds = None if is_total else wells[i]
            rows.append([
                line["Well"], line["Status"], _fmt(line["Gross"]), _fmt(line["Net"]),
                _fmt(line["N/G"], 1, True), _fmt(line["Avg PHIE"], 1, True),
                _fmt(line["Avg Sw"], 1, True), _fmt(line["HCPV"], 4),
                _fmt(line["Rw"], 4), line["Rw source"], _fmt(line["Rsh"], 2),
                line["Rsh source"], _fmt(line["QC score"], 0),
                "" if ds is None else _issues_cell(ds),
            ])
            keys.append(ds.key if ds is not None else None)
            if is_total:
                bold_rows.add(len(rows) - 1)
                tooltips[(len(rows) - 1, 0)] = (
                    "Gross, Net and HCPV are summed over wells whose results are "
                    "current or out of date; wells whose latest run failed are "
                    "left out. N/G = total Net / total Gross; Avg PHIE and Avg Sw "
                    "are weighted by each well's net pay thickness.")
            elif ds is not None and ds.stale:
                tooltips[(len(rows) - 1, 1)] = "Out of date: run the analysis."
            elif ds is not None and ds.error:
                tooltips[(len(rows) - 1, 1)] = str(ds.error)
            if show_zones and ds is not None and ds.summary and ds.calculated:
                for zone in ds.summary.get("zones") or []:
                    params = zone.get("params") or {}
                    rows.append([
                        f"    {zone.get('zone', '')}", "", _fmt(zone.get("gross_sand")),
                        _fmt(zone.get("net_pay")), _fmt(zone.get("ng_pay"), 1, True),
                        _fmt(zone.get("avg_phie_pay"), 1, True),
                        _fmt(zone.get("avg_sw_pay"), 1, True),
                        _fmt(zone.get("hcpv_net_pay"), 4),
                        _fmt(_entry_value(params, "rw"), 4),
                        str((params.get("rw") or {}).get("source", "")),
                        _fmt(_entry_value(params, "rsh"), 2),
                        str((params.get("rsh") or {}).get("source", "")), "", "",
                    ])
                    keys.append(ds.key)
        self._row_keys = keys
        self.wells_model.set_table(
            pd.DataFrame(rows, columns=WELL_TABLE_COLUMNS), tooltips, bold_rows)
        _fit_table(self.wells_table, len(rows))

    def _on_well_row_clicked(self, index):
        row = index.row()
        if 0 <= row < len(self._row_keys) and self._row_keys[row]:
            self.well_activated.emit(self._row_keys[row])

    def _set(self, key: str, value: str):
        self._strips[key].set_value(key, value)

    def update_display(self):
        """Update display with analysis results."""

        if not self.model.calculated or self.model.summary is None:
            self.reset_ui()
            return

        self.placeholder.setVisible(False)

        summary = self.model.summary

        def numeric(key: str, default: float = 0.0) -> float:
            value = summary.get(key, default)
            try:
                number = float(value)
            except (TypeError, ValueError):
                return default
            return number if np.isfinite(number) else default

        # Update scope
        analysis_mode = summary.get("analysis_mode", "Whole Well")
        selected_fms = summary.get("selected_formations", [])
        data_points = summary.get("data_points", 0)

        if analysis_mode == "Per-Formation" and selected_fms:
            self.scope_label.setText(
                f"<b>Mode:</b> Per-Formation | "
                f"<b>Formation(s):</b> {', '.join(selected_fms)} | "
                f"<b>Data Points:</b> {data_points:,}"
            )
        else:
            self.scope_label.setText(
                f"<b>Mode:</b> Whole Well | <b>Data Points:</b> {data_points:,}"
            )

        # Update net pay metrics
        self._set("gross_sand", f"{numeric('gross_sand'):.1f} ft")
        self._set("net_reservoir", f"{numeric('net_reservoir'):.1f} ft")
        self._set("net_pay", f"{numeric('net_pay'):.1f} ft")

        self._set("ng_reservoir", f"{numeric('ng_reservoir') * 100:.1f}%")
        self._set("ng_pay", f"{numeric('ng_pay') * 100:.1f}%")

        for key, card_key in (
            ("avg_phie_pay", "avg_phie"),
            ("avg_sw_pay", "avg_sw"),
            ("avg_vsh_pay", "avg_vsh"),
        ):
            value = summary.get(key)
            try:
                value = float(value)
            except (TypeError, ValueError):
                value = np.nan
            self._set(card_key, f"{value * 100:.1f}%" if np.isfinite(value) else "N/A")

        # Update HCPV metrics
        hcpv_gross = numeric("hcpv_gross")
        hcpv_net_res = numeric("hcpv_net_res")
        hcpv_net_pay = numeric("hcpv_net_pay")

        self._set("hcpv_gross", f"{hcpv_gross:.4f} ft")
        self._set("hcpv_net_res", f"{hcpv_net_res:.4f} ft")
        self._set("hcpv_net_pay", f"{hcpv_net_pay:.4f} ft")

        # Update bar chart
        self._update_bar_chart(summary)

        self._refresh_multi()

    def _update_bar_chart(self, summary: dict):
        """Create thickness summary bar chart including HCPV."""
        ax = self.bar_chart.get_axes()

        labels = ["Gross Sand", "Net Reservoir", "Net Pay", "HCPV Net Pay"]
        values = []
        for key in ("gross_sand", "net_reservoir", "net_pay", "hcpv_net_pay"):
            try:
                value = float(summary.get(key, 0) or 0)
            except (TypeError, ValueError):
                value = 0.0
            values.append(value if np.isfinite(value) else 0.0)
        colors = [
            get_plot_color("GROSS_SAND"),
            get_plot_color("NET_RESERVOIR"),
            get_plot_color("NET_PAY"),
            get_plot_color("HCPV"),
        ]

        chrome = get_plot_chrome()
        bars = ax.bar(
            labels, values, color=colors, edgecolor=chrome["figure"], linewidth=1.2
        )

        # Add value labels on bars
        for bar, value in zip(bars, values):
            height = bar.get_height()
            # Format based on magnitude
            if value < 0.01:
                label_text = f"{value:.4f} ft"
            elif value < 1:
                label_text = f"{value:.3f} ft"
            else:
                label_text = f"{value:.1f} ft"

            ax.text(
                bar.get_x() + bar.get_width() / 2.0,
                height,
                label_text,
                ha="center",
                va="bottom",
                fontsize=9,
                color=chrome["text"],
            )

        ax.set_ylabel("Thickness / Volume (ft)", fontsize=LABEL_SIZE)
        ax.set_title("Thickness & HCPV Summary", fontsize=TITLE_SIZE)
        ax.grid(axis="y", alpha=0.3)
        ax.tick_params(axis="x", rotation=15)

        self.bar_chart.refresh()

    def reset_ui(self):
        """Reset UI to fresh state for New Project."""
        # Reset scope label
        self.scope_label.setText("Mode: - | Data Points: -")

        # Reset net pay cards
        self._set("gross_sand", "- ft")
        self._set("net_reservoir", "- ft")
        self._set("net_pay", "- ft")
        self._set("ng_reservoir", "- %")
        self._set("ng_pay", "- %")
        self._set("avg_phie", "- %")
        self._set("avg_sw", "- %")
        self._set("avg_vsh", "- %")

        # Reset HCPV cards
        self._set("hcpv_gross", "- ft")
        self._set("hcpv_net_res", "- ft")
        self._set("hcpv_net_pay", "- ft")

        # Clear bar chart
        self.bar_chart.clear()

        self._refresh_multi()

        # Show placeholder
        self.placeholder.setVisible(True)
