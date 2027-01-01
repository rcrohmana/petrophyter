"""
Conditioning Tab for Petrophyter PyQt
Quality steps before the analysis, one page each: which samples were read in bad hole, despiked
copies of curves, and the depth shift of the core. The measured data are never changed.

The bad-hole rule and the despiking settings are written as they are edited, like every other
setting. A core shift moves data that other tools read, so it is written by Apply shift.
"""
import copy
import math

import numpy as np
import pandas as pd
from PyQt6.QtCore import QSignalBlocker, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QFrame, QHBoxLayout,
    QHeaderView, QLabel, QPushButton, QScrollArea, QTableWidget, QTableWidgetItem, QTabWidget,
    QVBoxLayout, QWidget,
)

from modules import conditioning as cond
from modules.las_parser import find_curve
from modules.param_scopes import normalize_zone
from services import conditioning_service as service
from themes.helpers import set_status
from themes.tokens import SPACING as SP
from ui.widgets.conditioning_plots import BadHolePlot, CoreShiftPlot, DespikePlot
from ui.widgets.reason_line import ReasonLine
from ui.widgets.section import section_label, subsection_label
from ui.widgets.status_dot import dot_pixmap
from ui.widgets.step_tabs import CONTROLS_MAX_WIDTH, CONTROLS_MIN_WIDTH
from ui.widgets.tables import style_table

PAGES = (("bad_hole", "Bad hole"), ("despike", "Despike"), ("core_shift", "Core shift"))
AUTOMATIC = "Automatic"
NO_WELL = "Load a LAS file to begin."
EXCLUDE_TEXT = ("The shale point, the automatic Rw, Swirr, the permeability estimate and the "
                "comparison with core are made without these samples. They stay in the results with "
                "their own porosity, Sw and pay, and the GR baseline and Rsh use every sample.")
REPLACE = (("median", "Replace by the local median"), ("blank", "Leave them blank"))


def _spin(low, high, step, decimals, suffix="") -> QDoubleSpinBox:
    spin = QDoubleSpinBox()
    spin.setRange(low, high)
    spin.setSingleStep(step)
    spin.setDecimals(decimals)
    spin.setSuffix(suffix)
    spin.setKeyboardTracking(False)
    return spin


def _note(text="") -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    set_status(label, "muted")
    return label


def _cell(text="", editable=True, tip="") -> QTableWidgetItem:
    item = QTableWidgetItem(text)
    flags = Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled
    item.setFlags(flags | Qt.ItemFlag.ItemIsEditable if editable else flags)
    item.setToolTip(tip)
    return item


def _number(item):
    """The number in a table cell; None when it is empty, NaN when it is no number."""
    text = (item.text() if item is not None else "").strip().replace(",", ".")
    if not text:
        return None
    try:
        value = float(text)
    except ValueError:
        return math.nan
    return value if math.isfinite(value) else math.nan


class _Page(QWidget):
    """A page as high as the tool: the wrapped text on it must not ask the tool for more height
    than its window has, because the action under the controls would then be out of view."""

    def hasHeightForWidth(self):
        return False


class ConditioningTab(QWidget):
    """Conditioning: bad hole, despiked curves, core depth shift."""

    # "bad_hole", "despike" or "core_shift": that part of the active well's recipe changed
    recipe_changed = pyqtSignal(str)
    navigate_requested = pyqtSignal(str)

    def __init__(self, model, parent=None):
        super().__init__(parent)
        self.model = model
        self._filling = False
        self._well = None                       # key of the well the controls were filled for
        self._pending = {"shift": 0.0, "intervals": []}      # the core shift as it is edited
        self._pending_for = None                # (well, core, applied shift) it was started from
        self._build()
        self.update_display()

    # ------------------------------------------------------------------ building
    def _build(self):
        outer = QVBoxLayout(self)
        self.well_label = subsection_label("")
        outer.addWidget(self.well_label)
        self.placeholder = QLabel(NO_WELL)
        self.placeholder.setObjectName("PlaceholderLabel")
        self.placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(self.placeholder, 1)
        self.pages = QTabWidget()
        self.pages.setIconSize(QSize(8, 8))
        for (_key, title), build in zip(PAGES, (self._bad_hole_page, self._despike_page,
                                                self._core_page)):
            self.pages.addTab(build(), title)
        outer.addWidget(self.pages, 1)

    def _page(self, form: QWidget, plot: QWidget, *pinned) -> QWidget:
        """Controls that scroll, what has to stay in view under them, and the plot beside."""
        page = _Page()
        row = QHBoxLayout(page)
        row.setContentsMargins(0, SP["md"], 0, 0)
        row.setSpacing(SP["lg"])
        left = QWidget()
        left.setMinimumWidth(CONTROLS_MIN_WIDTH)
        left.setMaximumWidth(CONTROLS_MAX_WIDTH)
        column = QVBoxLayout(left)
        column.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(form)
        column.addWidget(scroll, 1)
        for item in pinned:
            column.addWidget(item) if isinstance(item, QWidget) else column.addLayout(item)
        row.addWidget(left)
        row.addWidget(plot, 1)
        return page

    def _link_line(self) -> ReasonLine:
        line = ReasonLine()
        line.link_activated.connect(self.navigate_requested.emit)
        return line

    @staticmethod
    def _table(headers, height) -> QTableWidget:
        table = QTableWidget(0, len(headers))
        style_table(table)
        table.setHorizontalHeaderLabels(headers)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setMinimumHeight(height)
        return table

    def _bad_hole_page(self):
        form = QWidget()
        box = QVBoxLayout(form)
        box.setContentsMargins(0, 0, SP["sm"], 0)
        box.addWidget(section_label("Flag a sample when"))
        self.caliper_check = QCheckBox("Caliper exceeds the bit size by more than")
        self.caliper_spin = _spin(*cond.CALIPER_RANGE, 0.25, 2, " in")
        self.drho_check = QCheckBox("The density correction, + or −, is more than")
        self.drho_spin = _spin(*cond.DRHO_RANGE, 0.01, 3, " g/cc")
        for check, spin in ((self.caliper_check, self.caliper_spin),
                            (self.drho_check, self.drho_spin)):
            box.addWidget(check)
            row = QHBoxLayout()
            row.addSpacing(SP["xl"])
            row.addWidget(spin)
            row.addStretch(1)
            box.addLayout(row)
            check.toggled.connect(self._on_rule_edited)
            spin.valueChanged.connect(self._on_rule_edited)
        curve_row = QFormLayout()
        self.drho_curve_combo = QComboBox()
        self.drho_curve_combo.activated.connect(self._on_rule_edited)
        curve_row.addRow("Correction curve:", self.drho_curve_combo)
        box.addLayout(curve_row)
        self.rule_reason = self._link_line()
        box.addWidget(self.rule_reason)

        box.addWidget(section_label("Use"))
        self.exclude_check = QCheckBox("Leave bad hole out of the statistics")
        self.exclude_check.toggled.connect(self._on_rule_edited)
        box.addWidget(self.exclude_check)
        box.addWidget(_note(EXCLUDE_TEXT))

        self.zone_title = section_label("Limits by zone")
        box.addWidget(self.zone_title)
        self.zone_table = self._table(["Zone", "CALI (in)", "DRHO (g/cc)", "Flagged"], 130)
        for column in (1, 2, 3):
            self.zone_table.horizontalHeader().setSectionResizeMode(
                column, QHeaderView.ResizeMode.ResizeToContents)
        self.zone_table.setToolTip("An empty limit is the one of the well. Flagged counts samples")
        self.zone_table.itemChanged.connect(self._on_zone_edited)
        box.addWidget(self.zone_table)
        box.addStretch(1)

        self.flag_label = QLabel("")
        self.flag_label.setWordWrap(True)
        self.bad_hole_plot = BadHolePlot()
        return self._page(form, self.bad_hole_plot, self.flag_label)

    def _despike_page(self):
        form = QWidget()
        box = QVBoxLayout(form)
        box.setContentsMargins(0, 0, SP["sm"], 0)
        box.addWidget(section_label("Curve"))
        fields = QFormLayout()
        self.curve_combo = QComboBox()
        self.curve_combo.activated.connect(self._on_curve_chosen)
        fields.addRow("Measured curve:", self.curve_combo)
        ranges = cond.DESPIKE_RANGES
        self.window_spin = _spin(*ranges["window_ft"], 0.5, 1, " ft")
        self.threshold_spin = _spin(*ranges["threshold"], 0.5, 1)
        self.width_spin = _spin(*ranges["max_width_ft"], 0.5, 1, " ft")
        self.window_spin.setToolTip("The length of the well that a sample is compared with")
        self.threshold_spin.setToolTip(
            "How far from the median a spike is, in robust standard deviations (1.4826 x MAD)")
        self.width_spin.setToolTip("A wider departure is a bed and is kept")
        self.log_check = QCheckBox("Judge in log10 (resistivity)")
        self.replace_combo = QComboBox()
        for key, text in REPLACE:
            self.replace_combo.addItem(text, key)
        fields.addRow("Window:", self.window_spin)
        fields.addRow("Threshold:", self.threshold_spin)
        fields.addRow("Widest spike:", self.width_spin)
        fields.addRow("Spikes:", self.replace_combo)
        fields.addRow("", self.log_check)
        for signal in (self.window_spin.valueChanged, self.threshold_spin.valueChanged,
                       self.width_spin.valueChanged, self.log_check.toggled,
                       self.replace_combo.activated):
            signal.connect(self._on_despike_edited)
        box.addLayout(fields)
        box.addWidget(_note("The measured curve is kept. Missing samples stay missing, and no "
                            "value is written into a gap."))
        self.made_title = section_label("Despiked curves of this well")
        box.addWidget(self.made_title)
        self.made_table = self._table(["Curve", "Changed", "Used as"], 110)
        self.made_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.made_table.cellClicked.connect(self._on_made_clicked)
        box.addWidget(self.made_table)
        box.addStretch(1)

        self.despike_label = QLabel("")
        self.despike_label.setWordWrap(True)
        self.use_reason = self._link_line()
        self.add_btn = QPushButton("Add Despiked Curve")
        self.add_btn.clicked.connect(self._on_add_despiked)
        self.remove_btn = QPushButton("Remove")
        self.remove_btn.clicked.connect(self._on_remove_despiked)
        buttons = QHBoxLayout()
        buttons.addWidget(self.add_btn, 1)
        buttons.addWidget(self.remove_btn)
        self.despike_plot = DespikePlot()
        return self._page(form, self.despike_plot, self.despike_label, self.use_reason, buttons)

    def _core_page(self):
        form = QWidget()
        box = QVBoxLayout(form)
        box.setContentsMargins(0, 0, SP["sm"], 0)
        box.addWidget(section_label("Shift of the core"))
        fields = QFormLayout()
        self.shift_spin = _spin(*cond.SHIFT_RANGE_FT, 0.5, 2, " ft")
        self.shift_spin.valueChanged.connect(self._on_shift_edited)
        fields.addRow("Whole core:", self.shift_spin)
        box.addLayout(fields)
        box.addWidget(_note("Positive is deeper. Type the shift, or drag a plug on the plot."))
        box.addWidget(section_label("Intervals with their own shift"))
        self.interval_table = self._table(["Top (ft)", "Bottom (ft)", "Shift (ft)"], 110)
        self.interval_table.setToolTip("Depths of the core file. Intervals must not overlap")
        self.interval_table.itemChanged.connect(self._on_intervals_edited)
        box.addWidget(self.interval_table)
        row = QHBoxLayout()
        self.add_interval_btn = QPushButton("Add Interval")
        self.add_interval_btn.clicked.connect(self._on_add_interval)
        self.remove_interval_btn = QPushButton("Remove Interval")
        self.remove_interval_btn.clicked.connect(self._on_remove_interval)
        row.addWidget(self.add_interval_btn)
        row.addWidget(self.remove_interval_btn)
        box.addLayout(row)
        box.addStretch(1)

        self.match_label = _note()
        self.shift_reason = self._link_line()
        self.apply_btn = QPushButton("Apply shift")
        self.apply_btn.clicked.connect(self._on_apply_shift)
        self.clear_btn = QPushButton("Remove shift")
        self.clear_btn.setToolTip("Put the core back at the depths of its file")
        self.clear_btn.clicked.connect(self._on_clear_shift)
        buttons = QHBoxLayout()
        buttons.addWidget(self.apply_btn, 1)
        buttons.addWidget(self.clear_btn)
        self.core_plot = CoreShiftPlot()
        self.core_plot.plug_dragged.connect(self._on_plug_dragged)
        return self._page(form, self.core_plot, self.match_label, self.shift_reason, buttons)

    # ------------------------------------------------------------------- filling
    def show_page(self, key: str):
        keys = [k for k, _title in PAGES]
        if key in keys:
            self.pages.setCurrentIndex(keys.index(key))

    def refresh_theme(self):
        for plot in (self.bad_hole_plot, self.despike_plot, self.core_plot):
            plot.refresh_theme()
        self._render_dots()

    def reset_ui(self):
        self._well = self._pending_for = None
        for plot in (self.bad_hole_plot, self.despike_plot, self.core_plot):
            plot.clear()
        self.update_display()

    def update_display(self):
        """Show the recipe of the active well."""
        ds = self._dataset()
        self.placeholder.setVisible(ds is None)
        self.pages.setVisible(ds is not None)
        self.well_label.setVisible(ds is not None)
        if ds is None:
            return
        self.well_label.setText(f"Well: {ds.display_name}")
        new_well = ds.key != self._well
        self._well = ds.key
        self._filling = True
        try:
            self._fill_rule(ds, new_well)
            self._fill_curves(ds, new_well)
            self._fill_shift(ds)
        finally:
            self._filling = False
        self._show_bad_hole()
        self._show_despike()
        self._show_core()
        self._render_dots()

    def _dataset(self):
        ds = self.model.active_well
        return ds if ds is not None and ds.las_data is not None else None

    def _render_dots(self):
        ds = self._dataset()
        if ds is None:
            return
        recipe = ds.conditioning
        problems = bool(self.rule_reason.text()) and bool(recipe.get("bad_hole"))
        unapplied = ds.core_original is not None and self._wanted_shift() != recipe.get("core_shift")
        states = (("warning", "a rule is not applied") if problems else
                  ("success", "a rule is set") if recipe.get("bad_hole") else ("off", "not used"),
                  ("success", "a curve was made") if recipe.get("despike") else ("off", "not used"),
                  ("warning", "the shift is not applied") if unapplied else
                  ("success", "the core is shifted") if recipe.get("core_shift") else
                  ("off", "not used"))
        for i, (status, words) in enumerate(states):
            self.pages.setTabIcon(i, QIcon(dot_pixmap(status)))
            self.pages.setTabToolTip(i, f"{PAGES[i][1]}: {words}")

    def _changed(self, part: str):
        self._render_dots()
        self.recipe_changed.emit(part)

    # ------------------------------------------------------------------ bad hole
    def _fill_rule(self, ds, new_well):
        rule = ds.conditioning.get("bad_hole")
        if rule is None and not new_well:
            # Both rules are off: the limits stay on the screen for when one is switched on.
            self.caliper_check.setChecked(False)
            self.drho_check.setChecked(False)
        else:
            shown = rule or {**cond.default_bad_hole(), "caliper_on": False, "drho_on": False}
            self.caliper_check.setChecked(shown["caliper_on"])
            self.drho_check.setChecked(shown["drho_on"])
            self.caliper_spin.setValue(shown["caliper_limit"])
            self.drho_spin.setValue(shown["drho_limit"])
            self.exclude_check.setChecked(shown["exclude"])
        curves = service.measured_curves(ds)
        found = cond.density_correction_curve(ds)
        chosen = (rule or {}).get("drho_curve")
        self.drho_curve_combo.clear()
        self.drho_curve_combo.addItem(f"{AUTOMATIC} ({found or 'none found'})", None)
        for curve in curves:
            self.drho_curve_combo.addItem(curve, curve)
        self.drho_curve_combo.setCurrentIndex(max(0, self.drho_curve_combo.findData(chosen)))
        own = (rule or {}).get("zones") or {}
        zones = []
        for name in (ds.formation_tops.get_formation_list() if ds.formation_tops else []):
            if normalize_zone(name) not in zones:
                zones.append(normalize_zone(name))
        zones += [z for z in own if z not in zones]
        self.zone_table.setRowCount(len(zones))
        for row, zone in enumerate(zones):
            self.zone_table.setItem(row, 0, _cell(zone, editable=False, tip=zone))
            for column, key in ((1, "caliper_limit"), (2, "drho_limit")):
                value = own.get(zone, {}).get(key)
                self.zone_table.setItem(row, column, _cell("" if value is None else f"{value:g}"))
            self.zone_table.setItem(row, 3, _cell("", editable=False))
        for widget in (self.zone_title, self.zone_table):
            widget.setVisible(bool(zones))

    def _rule_on_screen(self) -> dict:
        zones = {}
        for row in range(self.zone_table.rowCount()):
            own = {}
            for column, key, (low, high) in ((1, "caliper_limit", cond.CALIPER_RANGE),
                                             (2, "drho_limit", cond.DRHO_RANGE)):
                value = _number(self.zone_table.item(row, column))
                if value is not None and low <= value <= high:
                    own[key] = value
            zones[self.zone_table.item(row, 0).text()] = own
        rule = {**cond.default_bad_hole(),
                "caliper_on": self.caliper_check.isChecked(),
                "caliper_limit": self.caliper_spin.value(),
                "drho_on": self.drho_check.isChecked(), "drho_limit": self.drho_spin.value(),
                "exclude": self.exclude_check.isChecked(), "zones": zones}
        if self.drho_curve_combo.currentData():
            rule["drho_curve"] = self.drho_curve_combo.currentData()
        return rule

    def _on_rule_edited(self, *_):
        ds = self._dataset()
        if self._filling or ds is None:
            return
        before = copy.deepcopy(ds.conditioning.get("bad_hole"))
        service.set_bad_hole(ds, self._rule_on_screen())
        self._show_bad_hole()
        if ds.conditioning.get("bad_hole") != before:
            self._changed("bad_hole")

    def _on_zone_edited(self, item):
        if self._filling or item.column() not in (1, 2):
            return
        low, high = cond.CALIPER_RANGE if item.column() == 1 else cond.DRHO_RANGE
        value = _number(item)
        wrong = value is not None and not low <= value <= high
        with QSignalBlocker(self.zone_table):
            if wrong:
                item.setText("")
            item.setToolTip(f"A limit is a number from {low:g} to {high:g}" if wrong else "")
        self._on_rule_edited()

    def _show_bad_hole(self):
        ds = self._dataset()
        shown = service.preview_bad_hole(ds)
        for check, spin in ((self.caliper_check, self.caliper_spin),
                            (self.drho_check, self.drho_spin)):
            spin.setEnabled(check.isChecked())
        self.drho_curve_combo.setEnabled(self.drho_check.isChecked())
        self.exclude_check.setEnabled(shown is not None)
        self.zone_table.setEnabled(shown is not None)
        depth = ds.las_data["DEPTH"].to_numpy(dtype=float)
        with QSignalBlocker(self.zone_table):
            for row in range(self.zone_table.rowCount()):
                inside = (None if shown is None or shown["labels"] is None else
                          (shown["labels"] == self.zone_table.item(row, 0).text()).to_numpy())
                item = self.zone_table.item(row, 3)
                item.setText("" if inside is None else str(int((shown["found"].flag & inside).sum())))
                item.setToolTip("" if inside is None else f"of {int(inside.sum())} samples")
        if shown is None:
            self.rule_reason.set_reason("")
            self.flag_label.setText("No rule is on: no sample is flagged.")
            set_status(self.flag_label, "muted")
            self.bad_hole_plot.show_data(
                ds.key, depth=depth, flag=np.zeros(len(depth), dtype=bool), caliper=None, bit=None,
                caliper_limit=None, drho=None, drho_limit=None, names=("CALI", "DRHO"))
            return
        found, inputs, block = shown["found"], shown["inputs"], shown["block"]
        needs_bit = any("bit size" in p for p in shown["problems"])
        self.rule_reason.set_reason(
            " ".join(shown["problems"]), "Open Curve Mapping" if needs_bit else "",
            "params.curves" if needs_bit else "", "warning")
        n, flagged = len(depth), int(found.flag.sum())
        text = f"{flagged} of {n} samples flagged ({100 * flagged / max(n, 1):.1f} %)"
        parts = [f"caliper {int(found.by_caliper.sum())}"] if inputs["caliper_in"] is not None else []
        parts += [f"DRHO {int(found.by_drho.sum())}"] if inputs["drho_gcc"] is not None else []
        if len(parts) == 2:
            text += f": {', '.join(parts)}"
        unchecked = int(found.unchecked.sum())
        if unchecked and parts:
            text += f". {unchecked} samples have no value to check"
        self.flag_label.setText(text + ".")
        set_status(self.flag_label, None)
        names = ((block.get("caliper") or {}).get("curve") or "CALI",
                 (block.get("drho") or {}).get("curve") or "DRHO")
        self.bad_hole_plot.show_data(
            ds.key, depth=depth, flag=found.flag, caliper=inputs["caliper_in"], bit=inputs["bit_in"],
            caliper_limit=inputs["caliper_limit"], drho=inputs["drho_gcc"],
            drho_limit=inputs["drho_limit"], names=names)

    # ------------------------------------------------------------------- despike
    def _fill_curves(self, ds, new_well):
        curves = service.measured_curves(ds)
        mapped = ds.curve_mapping.get("RHOB")
        wanted = self.curve_combo.currentText() if not new_well else ""
        if wanted not in curves:
            source = next((e["curve"] for e in ds.conditioning.get("despike") or []), None)
            wanted = source or (mapped if mapped in curves else (curves or [""])[0])
        self.curve_combo.clear()
        self.curve_combo.addItems(curves)
        self.curve_combo.setCurrentText(wanted)
        if new_well or self._entry(ds) is not None:
            self._fill_despike_settings(ds)

    def _entry(self, ds):
        """The recipe entry of the chosen curve, None when it was not despiked."""
        curve = self.curve_combo.currentText()
        return next((e for e in ds.conditioning.get("despike") or [] if e["curve"] == curve), None)

    def _fill_despike_settings(self, ds):
        curve = self.curve_combo.currentText()
        info = getattr(ds.las_parser, "curve_info", None) or {}
        entry = self._entry(ds) or cond.despike_entry(
            curve, "", cond.is_log_curve(curve, (info.get(curve) or {}).get("unit") or ""))
        self.window_spin.setValue(entry["window_ft"])
        self.threshold_spin.setValue(entry["threshold"])
        self.width_spin.setValue(entry["max_width_ft"])
        self.log_check.setChecked(entry["log10"])
        self.replace_combo.setCurrentIndex(self.replace_combo.findData(entry["replace"]))

    def _despike_settings(self) -> dict:
        return {"window_ft": self.window_spin.value(), "threshold": self.threshold_spin.value(),
                "max_width_ft": self.width_spin.value(), "log10": self.log_check.isChecked(),
                "replace": self.replace_combo.currentData()}

    def _on_curve_chosen(self, *_):
        ds = self._dataset()
        if self._filling or ds is None:
            return
        self._filling = True
        try:
            self._fill_despike_settings(ds)
        finally:
            self._filling = False
        self._show_despike()

    def _on_made_clicked(self, row, _column):
        item = self.made_table.item(row, 0)
        source = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        if source:
            self.curve_combo.setCurrentText(source)
            self._on_curve_chosen()

    def _on_despike_edited(self, *_):
        """A curve that was made follows its settings at once; before that they are a preview."""
        ds = self._dataset()
        if self._filling or ds is None:
            return
        entry, settings = self._entry(ds), self._despike_settings()
        if entry is not None and any(entry[k] != v for k, v in settings.items()):
            service.update_despiked(ds, entry["name"], **settings)
            self._show_despike()
            self._changed("despike")
        else:
            self._show_despike()

    def _on_add_despiked(self):
        ds = self._dataset()
        if ds is None or self._entry(ds) is not None or not self.curve_combo.currentText():
            return
        service.add_despiked(ds, self.curve_combo.currentText(), **self._despike_settings())
        self._show_despike()
        self._changed("despike")

    def _on_remove_despiked(self):
        ds = self._dataset()
        entry = self._entry(ds) if ds is not None else None
        if entry is None:
            return
        service.remove_despiked(ds, entry["name"])
        self._show_despike()
        self._changed("despike")

    def _show_despike(self):
        ds = self._dataset()
        curve, entry = self.curve_combo.currentText(), self._entry(ds)
        self.add_btn.setVisible(entry is None)
        self.add_btn.setEnabled(bool(curve))
        self.remove_btn.setVisible(entry is not None)
        made = ds.conditioning.get("despike") or []
        for widget in (self.made_title, self.made_table):
            widget.setVisible(bool(made))
        self.made_table.setRowCount(len(made))
        for row, item in enumerate(made):
            name = _cell(item["name"], tip=cond.despike_text(item))
            name.setData(Qt.ItemDataRole.UserRole, item["curve"])
            self.made_table.setItem(row, 0, name)
            changed = sum(samples for _top, _bottom, samples in cond.changed_runs(ds.las_data, item))
            self.made_table.setItem(row, 1, _cell(str(changed)))
            self.made_table.setItem(
                row, 2, _cell(", ".join(service.curve_uses(ds, item["name"])) or "not used"))
        if not curve:
            self.despike_label.setText("This well has no curve to despike.")
            self.use_reason.set_reason("")
            return
        name = entry["name"] if entry else cond.despiked_name(curve, ds.las_data.columns)
        self.add_btn.setText(f"Add {name}")
        self.remove_btn.setText(f"Remove {name}")
        shown = cond.run_despike(
            ds.las_data, entry or {"name": name, "curve": curve, **self._despike_settings()})
        count = int(shown.replaced.sum())
        verb = "blanked" if self.replace_combo.currentData() == "blank" else "replaced"
        text = f"{count} of {shown.n_finite} samples {verb if entry else f'would be {verb}'}."
        if shown.n_wide:
            text += f" {shown.n_wide} in wider departures are kept."
        self.despike_label.setText(text)
        uses = service.curve_uses(ds, name) if entry else []
        if entry is None:
            self.use_reason.set_reason("")
        elif uses:
            self.use_reason.set_reason(f"The analysis uses {name} as {', '.join(uses)}.")
        else:
            self.use_reason.set_reason(
                f"The analysis does not use {name} until you map it.", "Open Curve Mapping",
                "params.curves")
        info = getattr(ds.las_parser, "curve_info", None) or {}
        color = next((t for t in ("GR", "RHOB", "NPHI", "DT", "RT", "CALI")
                      if find_curve([curve], t)), "RT" if self.log_check.isChecked() else "SW_DEFAULT")
        self.despike_plot.show_data(
            (ds.key, curve), depth=ds.las_data["DEPTH"].to_numpy(dtype=float),
            measured=pd.to_numeric(ds.las_data[curve], errors="coerce").to_numpy(dtype=float),
            despiked=shown.values, replaced=shown.replaced, name=name, curve=curve,
            unit=(info.get(curve) or {}).get("unit") or "", color=color,
            log10=self.log_check.isChecked())

    # ---------------------------------------------------------------- core shift
    def _fill_shift(self, ds):
        """Start from the shift in use; what is being edited stays while nothing under it changed."""
        applied = ds.conditioning.get("core_shift")
        source = (ds.key, ds.core_original, repr(applied))
        if source == self._pending_for:
            return
        self._pending_for = source
        self._pending = copy.deepcopy(applied) or {"shift": 0.0, "intervals": []}
        self._shift_to_widgets()

    def _shift_to_widgets(self):
        rows = self._pending["intervals"]
        with QSignalBlocker(self.shift_spin), QSignalBlocker(self.interval_table):
            self.shift_spin.setValue(self._pending["shift"])
            self.interval_table.setRowCount(len(rows))
            for i, row in enumerate(rows):
                for column, key in enumerate(("top", "bottom", "shift")):
                    self.interval_table.setItem(i, column, _cell(f"{row[key]:g}"))

    def _wanted_shift(self):
        """The edited shift as a recipe has it: None when nothing moves or it is not valid."""
        return cond.clean_shift(self._pending)

    def _shift_problems(self, ds):
        for row in range(self.interval_table.rowCount()):
            values = [_number(self.interval_table.item(row, c)) for c in range(3)]
            if any(v is None or math.isnan(v) for v in values):
                return [f"Interval {row + 1} needs a top, a bottom and a shift."]
        return cond.shift_problems(self._pending, ds.core_original.get_core_depths())

    def _on_shift_edited(self, value):
        self._pending["shift"] = float(value)
        self._show_core()
        self._render_dots()

    def _on_intervals_edited(self, *_):
        if self._filling:
            return
        rows = []
        for row in range(self.interval_table.rowCount()):
            values = [_number(self.interval_table.item(row, c)) for c in range(3)]
            if not any(v is None or math.isnan(v) for v in values):
                rows.append(dict(zip(("top", "bottom", "shift"), values)))
        self._pending["intervals"] = rows
        self._show_core()
        self._render_dots()

    def _on_add_interval(self):
        """A new interval takes the plugs below the last one."""
        ds = self._dataset()
        depths = np.sort(ds.core_original.get_core_depths().astype(float))
        below = max((r["bottom"] for r in self._pending["intervals"]), default=None)
        left = depths if below is None else depths[depths > below]
        top, bottom = (left[0], left[-1]) if len(left) > 1 else (depths[-1], depths[-1] + 1.0)
        row = self.interval_table.rowCount()
        with QSignalBlocker(self.interval_table):
            self.interval_table.insertRow(row)
            for column, value in enumerate((top, bottom, self._pending["shift"])):
                self.interval_table.setItem(row, column, _cell(f"{value:g}"))
        self.interval_table.selectRow(row)
        self._on_intervals_edited()

    def _on_remove_interval(self):
        row = self.interval_table.currentRow()
        if row < 0:
            row = self.interval_table.rowCount() - 1
        if row >= 0:
            self.interval_table.removeRow(row)
            self._on_intervals_edited()

    def _on_plug_dragged(self, depth: float, shift: float):
        """Dragging a plug moves its interval, or the whole core when it is in none."""
        low, high = cond.SHIFT_RANGE_FT
        shift = min(max(shift, low), high)
        rows = [r for r in self._pending["intervals"] if r["top"] <= depth <= r["bottom"]]
        if rows:
            max(rows, key=lambda r: r["top"])["shift"] = shift
        else:
            self._pending["shift"] = shift
        self._shift_to_widgets()
        self._show_core()
        self._render_dots()

    def _on_apply_shift(self):
        ds = self._dataset()
        if ds is None or ds.core_original is None or self._shift_problems(ds):
            return
        if service.set_core_shift(ds, self._pending["shift"], self._pending["intervals"]):
            return
        self._after_shift(ds)

    def _on_clear_shift(self):
        ds = self._dataset()
        if ds is None or ds.core_original is None:
            return
        had = bool(ds.conditioning.get("core_shift"))
        service.set_core_shift(ds)
        self._after_shift(ds, had)

    def _after_shift(self, ds, changed=True):
        self._pending_for = None
        self._fill_shift(ds)
        self._show_core()
        self._render_dots()
        if changed:
            self._changed("core_shift")

    def _show_core(self):
        ds = self._dataset()
        if ds is None:
            return
        core, applied = ds.core_original, ds.conditioning.get("core_shift")
        for widget in (self.shift_spin, self.interval_table, self.add_interval_btn):
            widget.setEnabled(core is not None)
        self.remove_interval_btn.setEnabled(core is not None and self.interval_table.rowCount() > 0)
        depth = ds.las_data["DEPTH"].to_numpy(dtype=float)
        if core is None:
            self.apply_btn.setEnabled(False)
            self.clear_btn.setEnabled(False)
            self.match_label.setText("")
            self.shift_reason.set_reason("Load core data to shift it.", "Open Core Data…",
                                         "action.open_core")
            self.core_plot.clear()
            return
        problems, wanted = self._shift_problems(ds), self._wanted_shift()
        waiting = bool(problems) or wanted != applied
        self.apply_btn.setEnabled(waiting and not problems)
        self.clear_btn.setEnabled(bool(applied) or wanted is not None or bool(problems))
        in_use = f"In use: {cond.shift_text(applied)}." if applied else "In use: no shift."
        if problems:
            self.shift_reason.set_reason(" ".join(problems), status="warning")
        else:
            self.shift_reason.set_reason(
                f"{in_use} The shift on the screen is not applied yet." if waiting else in_use,
                status="warning" if waiting else "muted")
        pending = copy.deepcopy(self._pending)
        self._show_match(ds, None if problems else wanted)
        if self.core_plot.held():
            self.core_plot.move_plugs(lambda depths: cond.shift_at(depths, pending))
            return
        self.core_plot.show_data((ds.key, id(core)), depth=depth, **self._logs_beside_core(ds),
                                 core_porosity=core.get_core_porosity(),
                                 core_permeability=core.get_core_permeability(),
                                 shift_of=lambda depths: cond.shift_at(depths, pending))

    def _show_match(self, ds, wanted):
        if ds.results is None or "PHIE" not in ds.results.columns:
            self.match_label.setText("Run the analysis to compare the core with PHIE.")
            return
        limit = self.model.core_max_dist
        before = service.shift_match(ds, None, limit)
        after = service.shift_match(ds, wanted, limit) if wanted else before
        if before is None or after is None:
            self.match_label.setText("Too few plugs beside a log value to compare with PHIE.")
            return
        text = f"Rank correlation with PHIE: {before['rho']:.2f} at the depths of the file"
        if wanted:
            text += f", {after['rho']:.2f} with this shift"
        self.match_label.setText(f"{text} ({after['n']} plugs).")

    @staticmethod
    def _logs_beside_core(ds) -> dict:
        """PHIE and permeability of the last run on the depths of the data, else the mapped
        neutron, which shows the same beds."""
        data, results = ds.las_data, ds.results
        logs = {"porosity": None, "porosity_name": "", "permeability": None,
                "permeability_name": ""}
        if results is not None and "DEPTH" in results.columns:
            at = results["DEPTH"].to_numpy(dtype=float)
            order = np.argsort(at)
            depth = data["DEPTH"].to_numpy(dtype=float)
            for key, names in (("porosity", ("PHIE",)),
                               ("permeability", ("PERM_TIMUR", "PERM_WR"))):
                name = next((c for c in names if c in results.columns), None)
                if name and len(at):
                    values = pd.to_numeric(results[name], errors="coerce").to_numpy(dtype=float)
                    near = np.clip(np.searchsorted(at[order], depth), 0, len(at) - 1)
                    same = np.abs(at[order][near] - depth) < 1e-3
                    logs[key] = np.where(same, values[order][near], np.nan)
                    logs[f"{key}_name"] = name
        neutron = ds.curve_mapping.get("NPHI")
        if logs["porosity"] is None and neutron in data.columns:
            logs["porosity"] = pd.to_numeric(data[neutron], errors="coerce").to_numpy(dtype=float)
            logs["porosity_name"] = neutron
        return logs
