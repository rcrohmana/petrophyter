"""The Parameters window: every analysis parameter, one page per menu item.

It is a dock widget: docked beside the workspace, so the plots stay in view while a value is
changed, or floating as a window of its own (a second screen). Where it is narrow, as when it
is docked, a box takes the place of the page list.

Scopes (multi-well spec §4): a scope bar on top selects what the pages edit.
At Project scope (no zone) the pages read and write the flat project values exactly
as before. At any other scope the pages show ``model.scope_view()``: values set in
that scope look normal, inherited values are muted with a "From …" tooltip, and the
model is only ever written through explicit user intent (an edit, or a choice in a
field's mode menu) — never by comparing a widget value with the inherited one.
"""
import datetime
from contextlib import contextmanager
from typing import Optional

from PyQt6.QtCore import QByteArray, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QApplication, QBoxLayout, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDockWidget,
    QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QMessageBox, QPushButton, QScrollArea, QStackedWidget, QVBoxLayout, QWidget,
)

from modules.hole_size import header_bit_size
from modules.param_scopes import (
    ARCHIE_KEYS, AUTO, AUTO_PARAMS, GR_MANUAL, INHERIT, LITHOLOGY_CUSTOM, LITHOLOGY_PRESETS,
    MANUAL, SPECS, flat_value, gradient_from_header, gradient_header_notes,
    header_with_tvd_td, survey_params, temperature_readout, validate_entry,
)
from .widgets.parameter_groups import (
    AnalysisModeGroup, ArchieParamsGroup, CurveMappingGroup, CutoffParamsGroup,
    FieldModeControl, FluidParamsGroup, GasCorrectionGroup, MatrixParamsGroup,
    PermParamsGroup, PorosityMethodGroup, ResistivityParamsGroup, ShaleParamsGroup,
    SwirEstimationGroup, SwModelsGroup, TemperatureGroup, VShaleParamsGroup,
)
from .widgets.notification_banner import NotificationBanner
from .widgets.scope_bar import ScopeBar
from .widgets.uncertainty_params import UncertaintyParamsPage
from .widgets.zone_grid import ZoneParamGrid
from themes.helpers import set_status
from themes.icon_loader import get_icon
from themes.tokens import METRICS, SPACING as SP
from ui.widgets.section import section_label

# (key, title, group, icon) in page-list order, which is the order of the calculation.
# MainWindow builds its menu from this.
PAGES = (
    ("scope", "Analysis Scope", "Analysis", "crosshair"),
    ("curves", "Curve Mapping", "Analysis", "spline"),
    ("vshale", "VShale", "Parameters", "mountain"),
    ("rock", "Rock Properties", "Parameters", "hexagon"),
    ("porosity", "Porosity Method", "Parameters", "percent"),
    ("sat", "Saturation Models", "Parameters", "droplets"),
    ("perm", "Permeability", "Parameters", "waves-horizontal"),
    ("core", "Core Matching", "Parameters", "cylinder"),
    ("cutoffs", "Cutoffs", "Parameters", "scissors"),
    ("uncertainty", "Uncertainty", "Uncertainty", "sigma"),
)
# Pages reached from the Parameters window only (not in the main menus).
EXTRA_PAGES = (
    ("zones", "Zones", "Scopes", "layers"),
)
_KEY_ROLE = Qt.ItemDataRole.UserRole + 1
PROJECT_ONLY_TIP = "Project-wide setting"
WELL_ONLY_TIP = "Set per well, not per zone"


class ParametersWindow(QDockWidget):
    parameters_updated = pyqtSignal()
    calculate_rw_rsh_clicked = pyqtSignal()
    calculate_shale_clicked = pyqtSignal()
    apply_shale_clicked = pyqtSignal()
    calculate_perm_clicked = pyqtSignal()
    revert_applied = pyqtSignal(str)   # well key whose last-run parameters were restored
    apply_perm_clicked = pyqtSignal()
    run_requested = pyqtSignal()       # Run Analysis of the footer
    bit_size_changed = pyqtSignal()    # of the active well
    uncertainty_config_changed = pyqtSignal()   # Monte Carlo setup edited (not a scoped parameter)

    def __init__(self, model, parent=None):
        super().__init__(parent)
        self.model = model
        self.setObjectName("ParametersWindow")       # also its name in the saved window state
        self.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea
                             | Qt.DockWidgetArea.RightDockWidgetArea)
        self._floating_geometry = None    # saveGeometry() of the floating window, kept while docked
        self._docked_width = METRICS["params_dock_width"]
        self._placed = False              # floating and put in its place: its moves are the user's
        self._compact = None
        self._rows = {}
        self._refreshing = False      # programmatic widget refresh: never creates entries
        self._batch = 0               # >0: several entries are being written together
        self._batch_dirty = False
        self._controls = {}           # parameter name -> FieldModeControl
        self._fields = {}             # parameter name -> binding dict
        self._tips = {}               # widget -> its original tooltip
        self._create_widgets()
        self._build_layout()
        self._bind_scoped_fields()
        self._connect_signals()
        self._connect_model()
        self.set_core_available(False)
        self.refresh_scope_view()
        self.topLevelChanged.connect(self._on_floating_changed)
        self._on_floating_changed(False)

    # ---- widgets: same constructors/connections as SidebarPanel had ----
    def _create_widgets(self):
        self.analysis_mode_widget = AnalysisModeGroup()
        self.curve_mapping_widget = CurveMappingGroup()
        self.porosity_method_widget = PorosityMethodGroup()
        self.vsh_params_widget = VShaleParamsGroup()
        self.cutoff_params_widget = CutoffParamsGroup()
        self.matrix_params_widget = MatrixParamsGroup()
        self.fluid_params_widget = FluidParamsGroup()
        self.shale_params_widget = ShaleParamsGroup()
        self.archie_params_widget = ArchieParamsGroup()
        self.sw_models_widget = SwModelsGroup()
        self.res_params_widget = ResistivityParamsGroup()
        self.temperature_widget = TemperatureGroup()
        self.perm_params_widget = PermParamsGroup()
        self.swir_params_widget = SwirEstimationGroup()
        self.gas_correction_widget = GasCorrectionGroup()
        self.scope_bar = ScopeBar(self.model)
        self.uncertainty_page = UncertaintyParamsPage(self.model)
        self.uncertainty_page.config_changed.connect(self.uncertainty_config_changed.emit)
        self.zone_grid = ZoneParamGrid(self.model)
        # Core matching (was under the sidebar's Core Data group)
        self.core_unit_combo = QComboBox()
        self.core_unit_combo.addItems(["Auto", "M", "FT"])
        self.core_dist_spin = QDoubleSpinBox()
        self.core_dist_spin.setRange(0.1, 10.0)
        self.core_dist_spin.setValue(2.0)
        self.core_dist_spin.setSuffix(" ft")
        self.core_note = QLabel("Load core data to set matching options.")
        self.core_note.setObjectName("PlaceholderLabel")

    def _sub(self, text):
        return section_label(text)

    def _page(self, *parts):
        """parts: QWidget or (sub_header, QWidget). Returns a scrollable page."""
        body = QWidget()
        body.setObjectName("ParamsPage")
        layout = QVBoxLayout(body)
        layout.setContentsMargins(SP["xl"], SP["lg"], SP["xl"], SP["lg"])
        layout.setSpacing(SP["sm"])
        for part in parts:
            if isinstance(part, tuple):
                layout.addWidget(self._sub(part[0]))
                part = part[1]
            layout.addWidget(part)
        layout.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(body)
        return scroll

    def _build_layout(self):
        core = QWidget()
        form = QFormLayout(core)
        form.setContentsMargins(0, 0, 0, 0)
        form.addRow("Depth unit", self.core_unit_combo)
        form.addRow("Max dist", self.core_dist_spin)
        bodies = {
            "scope": self._page(self.analysis_mode_widget),
            "curves": self._page(self.curve_mapping_widget),
            "core": self._page(self.core_note, core),
            # Gas correction corrects PHIE, so it is set where the porosity method is chosen.
            "porosity": self._page(("Porosity method", self.porosity_method_widget),
                                   ("Gas correction", self.gas_correction_widget)),
            "vshale": self._page(self.vsh_params_widget),
            "cutoffs": self._page(self.cutoff_params_widget),
            "rock": self._page(("Matrix", self.matrix_params_widget),
                               ("Fluid", self.fluid_params_widget),
                               ("Shale", self.shale_params_widget)),
            "sat": self._page(("Archie", self.archie_params_widget),
                              ("Sw models", self.sw_models_widget),
                              ("Resistivity", self.res_params_widget),
                              ("Temperature", self.temperature_widget)),
            "perm": self._page(("Coefficients", self.perm_params_widget),
                               ("Swirr estimation", self.swir_params_widget)),
            "uncertainty": self._page(self.uncertainty_page),
            "zones": self._page(self.zone_grid),
        }
        self.page_list = QListWidget()
        self.page_list.setObjectName("ParamsPageList")
        self.page_list.setFixedWidth(METRICS["params_page_list_width"])
        self.stack = QStackedWidget()
        self.stack.setObjectName("ParamsStack")
        header_font = QFont()
        header_font.setPointSize(8)
        header_font.setWeight(QFont.Weight.DemiBold)
        last_menu = None
        for key, title, menu, icon in PAGES + EXTRA_PAGES:
            if menu != last_menu:
                header = QListWidgetItem(menu.upper())
                header.setFlags(Qt.ItemFlag.NoItemFlags)   # QSS ::item:disabled → text_muted
                header.setFont(header_font)
                self.page_list.addItem(header)
                last_menu = menu
            item = QListWidgetItem(get_icon(icon), title)
            item.setData(_KEY_ROLE, key)
            self.page_list.addItem(item)
            self._rows[key] = (self.page_list.row(item), self.stack.addWidget(bodies[key]))
        self.page_list.currentItemChanged.connect(self._on_page_changed)
        # In place of the list where the window is narrow. The list stays the one that knows
        # the open page; the box follows it.
        self.page_combo = QComboBox()
        self.page_combo.setObjectName("ParamsPageCombo")
        for index, (key, title, menu, icon) in enumerate(PAGES + EXTRA_PAGES):
            if index and menu != (PAGES + EXTRA_PAGES)[index - 1][2]:
                self.page_combo.insertSeparator(self.page_combo.count())
            self.page_combo.addItem(get_icon(icon), title, key)
        self.page_combo.setMaxVisibleItems(self.page_combo.count())
        self.page_combo.setToolTip("The page of parameters")
        self.page_combo.activated.connect(
            lambda _i: self.open_page(self.page_combo.currentData(), show=False))
        self.page_bar = QWidget()
        bar = QHBoxLayout(self.page_bar)
        bar.setContentsMargins(SP["md"], 0, SP["md"], SP["sm"])
        bar.addWidget(self.page_combo)

        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.hide)
        # U12: what changed since the active well's last run, and Revert
        self.changes_label = QLabel("")
        self.changes_label.setWordWrap(True)
        self.changes_label.setVisible(False)
        self.revert_btn = QPushButton("Revert to last run")
        self.revert_btn.setToolTip(
            "Restore the parameters the active well's last run used. Project values "
            "are shared, so other wells get them back too.")
        self.revert_btn.clicked.connect(self._on_revert)
        self.revert_btn.setVisible(False)
        # The same command as Run > Run Analysis (F5); the accent button stays in the toolbar.
        self.run_btn = QPushButton(get_icon("play"), "Run Analysis")
        self.run_btn.setAutoDefault(False)      # Enter in a number box must not start a run
        self.run_btn.setEnabled(False)
        self.run_btn.clicked.connect(lambda: self.run_requested.emit())
        # The line and the buttons share a row, or stack where the window is narrow.
        self.footer_layout = footer = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        footer.setContentsMargins(SP["md"], SP["sm"], SP["md"], SP["sm"])
        footer.addWidget(self.changes_label, 1)
        buttons = QHBoxLayout()
        buttons.addWidget(self.revert_btn)
        buttons.addWidget(self.run_btn)
        buttons.addStretch()
        buttons.addWidget(close_btn)
        footer.addLayout(buttons, 1)
        main = QHBoxLayout()
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(0)
        main.addWidget(self.page_list)
        main.addWidget(self.stack, 1)
        self.body = QWidget()
        self.body.setObjectName("ParamsBody")
        self.body.setMinimumSize(METRICS["params_dock_min_width"],
                                 METRICS["params_window_min_height"])
        self.setWidget(self.body)
        outer = QVBoxLayout(self.body)
        # Notes about an action started in this window are shown here, not behind it.
        self.banner = NotificationBanner()
        outer.addWidget(self.banner)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self.scope_bar)
        outer.addWidget(self.page_bar)
        outer.addLayout(main, 1)
        footer_frame = QWidget()
        footer_frame.setObjectName("ParamsFooter")
        footer_frame.setLayout(footer)
        outer.addWidget(footer_frame)
        self.open_page("scope", show=False)

    def _on_page_changed(self, item, _previous):
        if item is not None and item.data(_KEY_ROLE):
            key = item.data(_KEY_ROLE)
            self.stack.setCurrentIndex(self._rows[key][1])
            self.page_combo.setCurrentIndex(self.page_combo.findData(key))

    # ---- docked or floating ----
    def _set_compact(self, compact: bool):
        """The page list needs more width than a docked window has; a box takes its place."""
        if compact == self._compact:
            return
        self._compact = compact
        self.page_list.setVisible(not compact)
        self.page_bar.setVisible(compact)
        self.scope_bar.set_compact(compact)
        self.footer_layout.setDirection(QBoxLayout.Direction.TopToBottom if compact
                                        else QBoxLayout.Direction.LeftToRight)

    def is_compact(self) -> bool:
        return bool(self._compact)

    def _take_docked_width(self):
        """As wide as the user left it. Qt would take the size hint, or that of the floating
        window that was docked."""
        window = self.parent()
        if not self.isFloating() and not self.isHidden() and hasattr(window, "resizeDocks"):
            window.resizeDocks([self], [self._docked_width], Qt.Orientation.Horizontal)

    def showEvent(self, event):                          # noqa: N802 (Qt name)
        super().showEvent(event)
        QTimer.singleShot(0, self._take_docked_width)

    def resizeEvent(self, event):                        # noqa: N802 (Qt name)
        super().resizeEvent(event)
        # Only the user's drag of the edge is a choice; a small main window squeezes it too.
        if not self.isFloating() and QApplication.mouseButtons() & Qt.MouseButton.LeftButton:
            self._docked_width = self.width()
        self._set_compact(self.width() < METRICS["params_window_min_width"])
        self._note_geometry()

    def moveEvent(self, event):                          # noqa: N802 (Qt name)
        super().moveEvent(event)
        self._note_geometry()

    def _note_geometry(self):
        if self._placed and self.isFloating():
            self._floating_geometry = self.saveGeometry()

    def _on_floating_changed(self, floating: bool):
        self.setWindowTitle("Parameters — Petrophyter" if floating else "Parameters")
        self._placed = False
        if not floating:
            QTimer.singleShot(0, self._take_docked_width)
            return
        # Dragged out, it stays under the pointer; undocked by a button, it goes where it was.
        if not QApplication.mouseButtons():
            if self._floating_geometry is not None:
                self.restoreGeometry(self._floating_geometry)
            else:
                self.resize(METRICS["params_window_width"], METRICS["params_window_height"])
        self._placed = True
        self._note_geometry()

    def floating_geometry(self):
        """``saveGeometry()`` of the floating window; None while it never floated."""
        return self._floating_geometry

    def docked_width(self) -> int:
        return self._docked_width

    def restore_place(self, floating: bool, geometry: Optional[QByteArray], docked_width: int = 0):
        """Take the place it had when the application was last closed."""
        if docked_width > 0:
            self._docked_width = max(docked_width, METRICS["params_dock_min_width"])
        if geometry is not None:
            self._floating_geometry = QByteArray(geometry)
        if self.isFloating() and floating and geometry is not None:
            self.restoreGeometry(geometry)
            self._placed = True
        else:
            self.setFloating(bool(floating))

    def keyPressEvent(self, event):                      # noqa: N802 (Qt name)
        if event.key() == Qt.Key.Key_Escape and self.isFloating():
            self.hide()
            return
        super().keyPressEvent(event)

    def open_page(self, key: str, show: bool = True):
        row, index = self._rows[key]
        self.page_list.setCurrentRow(row)
        self.page_list.scrollToItem(self.page_list.item(row))
        # A page opens at its top, wherever it was left.
        self.stack.widget(index).verticalScrollBar().setValue(0)
        if show:
            self.show()
            self.bring_to_front()

    def bring_to_front(self):
        """Raise the window and give the keyboard to its list of pages."""
        self.raise_()
        self.activateWindow()
        (self.page_combo if self._compact else self.page_list).setFocus(
            Qt.FocusReason.OtherFocusReason)

    def show_note(self, kind: str, message: str):
        """A note about something done in this window (a Calculate button that found nothing)."""
        self.banner.show_message(kind, message)

    def page_keys(self) -> tuple:
        return tuple(self._rows)

    def current_page(self) -> str:
        item = self.page_list.currentItem()
        return item.data(_KEY_ROLE) if item else "scope"

    def refresh_theme(self):
        """Re-fetch cached icons (groups with calculate/apply buttons)."""
        for group in (self.shale_params_widget, self.res_params_widget,
                      self.perm_params_widget):
            group.refresh_theme()
        icons = {key: icon for key, _t, _m, icon in PAGES + EXTRA_PAGES}
        for key, (row, _index) in self._rows.items():
            self.page_list.item(row).setIcon(get_icon(icons[key]))
            self.page_combo.setItemIcon(self.page_combo.findData(key), get_icon(icons[key]))
        for control in self._controls.values():
            control.refresh_theme()
        self.zone_grid.refresh_theme()
        self.run_btn.setIcon(get_icon("play"))
        self.banner.refresh_theme()

    def refresh_uncertainty(self):
        """Show the project's Monte Carlo setup (session load, New Project)."""
        self.uncertainty_page.load_from_config()

    def set_run_state(self, enabled: bool, reason: str = ""):
        """Follow Run > Run Analysis; ``reason`` says why it is disabled."""
        self.run_btn.setEnabled(enabled)
        self.run_btn.setToolTip("Run the analysis of the active well (F5)" if enabled else reason)

    def set_core_available(self, available: bool):
        self.core_unit_combo.setEnabled(available)
        self.core_dist_spin.setEnabled(available)
        self.core_note.setVisible(not available)

    def _connect_signals(self):
        """Connect internal signals."""
        # Parameter changes
        self.curve_mapping_widget.mapping_changed.connect(self._on_params_changed)
        self.curve_mapping_widget.bit_size_edited.connect(self._on_bit_size_edited)
        self.analysis_mode_widget.mode_changed.connect(self._on_params_changed)
        self.vsh_params_widget.params_changed.connect(self._on_params_changed)
        self.porosity_method_widget.params_changed.connect(self._on_params_changed)
        self.matrix_params_widget.params_changed.connect(self._on_params_changed)
        self.fluid_params_widget.params_changed.connect(self._on_params_changed)
        self.shale_params_widget.params_changed.connect(self._on_params_changed)
        self.archie_params_widget.params_changed.connect(self._on_params_changed)
        self.sw_models_widget.params_changed.connect(self._on_params_changed)
        self.res_params_widget.params_changed.connect(self._on_params_changed)
        self.temperature_widget.params_changed.connect(self._on_params_changed)
        self.perm_params_widget.params_changed.connect(self._on_params_changed)
        self.swir_params_widget.params_changed.connect(self._on_params_changed)
        self.cutoff_params_widget.params_changed.connect(self._on_params_changed)
        self.gas_correction_widget.params_changed.connect(self._on_params_changed)

        self.shale_params_widget.calculate_clicked.connect(self.calculate_shale_clicked.emit)
        self.shale_params_widget.apply_clicked.connect(self._on_shale_apply)
        self.res_params_widget.calculate_clicked.connect(self.calculate_rw_rsh_clicked.emit)
        self.res_params_widget.apply_clicked.connect(self._on_rw_rsh_apply)
        self.perm_params_widget.calculate_clicked.connect(self.calculate_perm_clicked.emit)
        self.perm_params_widget.scoped_apply = self._apply_perm_scoped
        self.perm_params_widget.apply_clicked.connect(self._apply_perm_values)

    def _connect_model(self):
        self.model.scope_changed.connect(self.refresh_scope_view)
        self.model.parameters_changed.connect(self._refresh_rock_type_choice)
        self.model.project.active_well_changed.connect(self.refresh_scope_view)
        self.model.scoped_params_changed.connect(self._on_scoped_params_changed)
        for signal in (self.model.parameters_changed, self.model.scoped_params_changed,
                       self.model.project.active_well_changed,
                       self.model.project.well_updated):
            signal.connect(self.refresh_change_summary)
        for signal in (self.model.scope_changed, self.model.project.active_well_changed,
                       self.model.project.well_updated, self.model.project.wells_changed):
            signal.connect(self.refresh_cutoff_preview)

    def refresh_cutoff_preview(self, *_args):
        """Give the Cutoffs page the active well's last-run Vsh, PHIE and Sw, of the edited
        zone when one is chosen. It previews; it never runs or writes."""
        import numpy as np
        import pandas as pd
        from modules.param_scopes import normalize_zone

        page, ds = self.cutoff_params_widget, self.model.active_well
        res = getattr(ds, "results", None) if ds is not None else None
        if res is None or any(c not in res.columns for c in ("DEPTH", "VSH", "PHIE", "SW")):
            page.set_preview(None)
            return
        depth = pd.to_numeric(res["DEPTH"], errors="coerce").to_numpy(dtype=float)
        keep = np.isfinite(depth)
        zone, where = self.model.edit_zone, "all zones"
        if zone:
            where = f"zone {zone}"
            inside = np.zeros(len(depth), dtype=bool)
            for name, top, bottom in self.model.well_tops(ds):
                if normalize_zone(name) == zone:
                    inside |= (depth >= top) & (depth < bottom)
            keep &= inside
        steps = np.diff(depth[np.isfinite(depth)])
        step = float(np.median(steps)) if len(steps) else 0.0
        curves = {key: pd.to_numeric(res[col], errors="coerce").to_numpy(dtype=float)[keep]
                  for key, col in (("vsh", "VSH"), ("phi", "PHIE"), ("sw", "SW"))}
        page.set_preview(curves, abs(step), f"{ds.display_name or ds.key}, {where}")

    def _refresh_rock_type_choice(self):
        """The "Rock type" primary permeability follows the rock typing switch."""
        self.perm_params_widget.set_rock_typing_available(
            bool(getattr(self.model, "rock_typing_enabled", False)))
        self.perm_params_widget.set_ml_perm_available(self._ml_perm_available())

    def _ml_perm_available(self) -> bool:
        """The active well holds a current model permeability a run may take."""
        from services.ml_service import perm_output_available
        return perm_output_available(self.model, self.model.active_well)

    # ---- U12: changes since the last run, Revert ----
    def current_changes(self):
        """``param_diff.param_changes`` for the active well, or None without a last run."""
        from modules.param_diff import param_changes

        ds = self.model.active_well
        last = getattr(ds, "last_run", None) if ds is not None else None
        if last is None or not ds.calculated:
            return None
        return param_changes(last["params"], self.model.params_for_well(ds),
                             last["tops"], self.model.well_tops(ds))

    def change_lines(self) -> list:
        """One line per change since the active well's last run (empty without one)."""
        from modules.param_diff import describe

        return [describe(c) for c in self.current_changes() or []]

    def refresh_change_summary(self, *_args):
        from modules.param_diff import describe, summary_text

        ds = self.model.active_well
        changes = self.current_changes()
        label, btn = self.changes_label, self.revert_btn
        if changes is None:
            calculated = ds is not None and ds.calculated
            label.setText("Parameters of the last run are not available" if calculated else "")
            label.setToolTip("")
            set_status(label, "muted")
            label.setVisible(calculated)
            btn.setVisible(False)
            return
        if changes:
            label.setText(summary_text(changes))
            label.setToolTip("\n".join(describe(c) for c in changes))
            set_status(label, "warning")
        else:
            label.setText("No changes since the last run")
            label.setToolTip("")
            set_status(label, "muted")
        label.setVisible(True)
        btn.setVisible(True)
        btn.setEnabled(any(c["revertible"] for c in changes))

    def _confirm_revert(self, lines: list, shared: bool) -> bool:
        text = "Restore the parameters of the last run?\n\n" + "\n".join(lines)
        if shared:
            text += ("\n\nProject values are shared: other wells use the restored "
                     "project values too.")
        answer = QMessageBox.question(
            self, "Revert to last run", text,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel)
        return answer == QMessageBox.StandardButton.Yes

    def _on_revert(self):
        from modules.param_diff import describe

        ds = self.model.active_well
        changes = self.current_changes()
        if not changes or ds is None:
            return
        state = ds.last_run["state"]
        if not self._confirm_revert([describe(c) for c in changes],
                                    self.model.project_state_differs(state)):
            return
        self.model.restore_param_state(ds, state)
        self.revert_applied.emit(ds.key)
        self.refresh_change_summary()

    def _on_params_changed(self, *args):
        """Handle parameter changes."""
        if self._refreshing:
            return
        self.update_model_from_ui()
        self.parameters_updated.emit()
        self._update_temperature_readout()
        self.refresh_curve_details()
        self.refresh_change_summary()

    def update_available_curves(self, curves: list, detected: dict = None):
        """Update curve mapping combos."""
        self.curve_mapping_widget.set_available_curves(curves, detected)
        self.refresh_curve_details()

    def refresh_curve_details(self):
        """Unit, coverage, range and auto/manual of the active well's mapped curves (U11)."""
        from services.curve_details import curve_detail_rows
        from services.log_curves import bit_size_curve

        ds = self.model.active_well
        self.curve_mapping_widget.set_details(curve_detail_rows(ds))
        self.curve_mapping_widget.set_bit_size(
            getattr(ds, "bit_size", None), bit_size_curve(ds),
            header_bit_size(getattr(ds, "well_info", None)), has_well=ds is not None)

    def _on_bit_size_edited(self, inches):
        """For the log and the bad-hole rule; the main window checks whether the run is out of
        date."""
        ds = self.model.active_well
        if ds is not None and ds.bit_size != inches:
            ds.bit_size = inches
            self.bit_size_changed.emit()

    def update_formations_list(self, formations: list):
        """Update formation list in analysis mode widget."""
        self.analysis_mode_widget.set_formations(formations)

    def show_calculated_rw_rsh(self, rw: float, rsh: float, warnings=(),
                               water_samples=None, shale_samples=None, quality=None):
        """Show calculated Rw/Rsh values, the samples behind them and the estimate's
        warnings (clamps and fallbacks) in warning style."""
        self.res_params_widget.show_calculated_result(rw, rsh)
        self.res_params_widget.show_counts(water_samples, shale_samples, quality)
        if warnings:
            self.res_params_widget.show_message("\n".join(str(w) for w in warnings))

    def show_calculated_shale(self, result: dict):
        """Show calculated shale parameters."""
        self.shale_params_widget.show_calculated_result(result)

    # Model key -> (page, widget) for focus_field. A second widget is the fallback
    # when the first one cannot take focus (disabled or hidden).
    def _focus_targets(self):
        res, gas = self.res_params_widget, self.gas_correction_widget
        return {
            "rw_value": ("sat", res.rw_spin, res.rw_auto_cb),
            "rw": ("sat", res.rw_spin, res.rw_auto_cb),
            "rsh_value": ("sat", res.rsh_spin, res.rsh_auto_cb),
            "rsh": ("sat", res.rsh_spin, res.rsh_auto_cb),
            "dn_combination": ("porosity", self.porosity_method_widget.dn_combo, None),
            "gas_crossover_min": ("porosity", gas.crossover_spin, gas.enable_check),
            "gas_vsh_max": ("porosity", gas.gas_vsh_spin, gas.enable_check),
            "vsh_primary_method": ("vshale", self.vsh_params_widget.primary_combo, None),
        }

    def focus_field(self, field: str):
        """Open the page of a model key and focus its widget (unknown keys are ignored).

        Call after ``open_page``. A control that cannot take focus (Auto mode, gas
        correction off) hands it to the control that enables it.
        """
        target = self._focus_targets().get(field)
        if target is None:
            return
        page, widget, fallback = target
        if self.current_page() != page:
            self.open_page(page, show=False)
        if not (widget.isEnabled() and widget.isVisibleTo(self)) and fallback is not None:
            widget = fallback
        widget.setFocus(Qt.FocusReason.OtherFocusReason)

    def _apply_perm_values(self):
        """Apply calculated permeability coefficients."""
        self.perm_params_widget.apply_calculated()

    # =====================================================================
    # Scopes
    # =====================================================================
    def is_flat_scope(self) -> bool:
        """True at Project scope without a zone: the flat project values."""
        return self.model.edit_scope == "project" and self.model.edit_zone is None

    def _define_fields(self):
        """name -> (anchor widget, widgets that carry the state, value getter)."""
        a, m, n = (self.archie_params_widget.a_spin, self.archie_params_widget.m_spin,
                   self.archie_params_widget.n_spin)
        res, vsh, sw = self.res_params_widget, self.vsh_params_widget, self.sw_models_widget
        por, gas = self.porosity_method_widget, self.gas_correction_widget
        perm, cut, tmp = self.perm_params_widget, self.cutoff_params_widget, self.temperature_widget
        mat, flu, sha = self.matrix_params_widget, self.fluid_params_widget, self.shale_params_widget
        field = {}

        def spin(name, widget):
            field[name] = ((widget, [widget], widget.value))

        spin("a", a), spin("m", m), spin("n", n)
        field["lithology_preset"] = (self.archie_params_widget.lithology_combo,
                                     [self.archie_params_widget.lithology_combo],
                                     self.archie_params_widget.lithology_combo.currentText)
        spin("rho_matrix", mat.rho_matrix_spin), spin("dt_matrix", mat.dt_matrix_spin)
        spin("rho_fluid", flu.rho_fluid_spin), spin("dt_fluid", flu.dt_fluid_spin)
        spin("rho_shale", sha.rho_shale_spin), spin("dt_shale", sha.dt_shale_spin)
        spin("nphi_shale", sha.nphi_shale_spin)
        field["gas_correction_enabled"] = (self.gas_correction_widget.enable_check,
                                           [self.gas_correction_widget.enable_check],
                                           self.gas_correction_widget.enable_check.isChecked)
        field["dn_combination"] = (por.dn_combo, [por.dn_combo], por.dn_combo.currentData)
        spin("gas_crossover_min", gas.crossover_spin), spin("gas_vsh_max", gas.gas_vsh_spin)
        field["gr_baseline"] = (vsh.baseline_combo,
                                [vsh.baseline_combo, vsh.gr_min_spin, vsh.gr_max_spin],
                                lambda: [vsh.gr_min_spin.value(), vsh.gr_max_spin.value()])
        field["rw"] = (res.rw_auto_cb, [res.rw_spin, res.rw_auto_cb], res.rw_spin.value)
        field["rsh"] = (res.rsh_auto_cb, [res.rsh_spin, res.rsh_auto_cb], res.rsh_spin.value)
        spin("ws_qv", sw.ws_qv_spin), spin("ws_b", sw.ws_b_spin)
        spin("dw_swb", sw.dw_swb_spin), spin("dw_rwb", sw.dw_rwb_spin)
        spin("perm_C", perm.c_spin), spin("perm_P", perm.p_spin), spin("perm_Q", perm.q_spin)
        field["perm_primary"] = (perm.primary_combo, [perm.primary_combo],
                                 perm.primary_combo.currentData)
        field["rt_log_perm"] = (perm.rt_log_combo, [perm.rt_log_combo],
                                perm.rt_log_combo.currentData)
        spin("k_buckles", self.swir_params_widget.k_buckles_spin)
        # The number box is the anchor: slider and box always hold the same value.
        for name, slider, box in (
                ("vsh_cutoff", cut.vsh_slider, cut.vsh_spin),
                ("phi_cutoff", cut.phi_slider, cut.phi_spin),
                ("sw_cutoff", cut.sw_slider, cut.sw_spin)):
            field[name] = (box, [slider, box, cut.histograms[name.split("_")[0]]],
                           lambda k=name: self.cutoff_params_widget.get_params()[k])
        field["temp_correction"] = (tmp.enable_check, [tmp.enable_check], tmp.enable_check.isChecked)
        spin("surface_temp", tmp.surface_spin), spin("rw_ref_temp", tmp.ref_spin)
        spin("temp_datum_depth", tmp.datum_spin)
        field["rsh_ref_temp"] = (tmp.rsh_ref_spin, [tmp.rsh_ref_spin], tmp.rsh_ref_value)
        field["ws_b_auto"] = (tmp.ws_b_check, [tmp.ws_b_check], tmp.ws_b_check.isChecked)
        field["temp_gradient"] = (tmp.grad_auto_cb, [tmp.gradient_spin, tmp.grad_auto_cb],
                                  tmp.gradient_spin.value)
        return field

    def _project_only_widgets(self):
        sha, gas = self.shale_params_widget, self.gas_correction_widget
        return [
            self.porosity_method_widget.combo, self.vsh_params_widget.method_list,
            self.vsh_params_widget.primary_combo,
            sha.approach_combo, sha.selection_mode_combo, sha.vsh_threshold_spin,
            sha.vsh_quantile_spin, sha.sweep_tmin_spin, sha.sweep_tmax_spin,
            sha.sweep_step_spin, sha.min_points_spin, sha.gate_logs_check,
            sha.iqr_filter_check, self.sw_models_widget.methods_list,
            self.sw_models_widget.primary_combo, self.swir_params_widget.method_combo,
            self.swir_params_widget.buckles_combo, gas.nphi_spin, gas.rhob_spin,
        ]

    def _bind_scoped_fields(self):
        """Add a mode control to every scoped field and hook its edit signals."""
        for name, (anchor, widgets, getter) in self._define_fields().items():
            control = FieldModeControl(name, anchor, auto=SPECS[name].auto)
            control.mode_chosen.connect(self._on_mode_chosen)
            control.copy_requested.connect(self.copy_field)
            control.promote_requested.connect(self.promote_field)
            self._controls[name] = control
            self._fields[name] = {"anchor": anchor, "widgets": widgets, "get": getter}
        res, vsh, tmp = self.res_params_widget, self.vsh_params_widget, self.temperature_widget
        arch, swir = self.archie_params_widget, self.swir_params_widget
        # Plain value edits -> Manual in the edited scope.
        for name in ("a", "m", "n"):
            self._on_edit(self._fields[name]["anchor"].valueChanged, name, arch)
        for name in ("rho_matrix", "dt_matrix", "rho_fluid", "dt_fluid", "rho_shale",
                     "dt_shale", "nphi_shale", "ws_qv", "ws_b", "dw_swb", "dw_rwb",
                     "perm_C", "perm_P", "perm_Q", "surface_temp", "rw_ref_temp",
                     "temp_datum_depth", "rsh_ref_temp", "gas_crossover_min", "gas_vsh_max"):
            self._on_edit(self._fields[name]["anchor"].valueChanged, name)
        self._on_edit(self.porosity_method_widget.dn_combo.currentIndexChanged,
                      "dn_combination")
        self._on_edit(self.perm_params_widget.primary_combo.currentIndexChanged, "perm_primary")
        self._on_edit(self.perm_params_widget.rt_log_combo.currentIndexChanged, "rt_log_perm")
        self._on_edit(swir.k_buckles_spin.valueChanged, "k_buckles", swir)
        for name in ("vsh_cutoff", "phi_cutoff", "sw_cutoff"):
            self._on_edit(self._fields[name]["anchor"].valueChanged, name)
        for name in ("gas_correction_enabled", "temp_correction", "ws_b_auto"):
            self._on_edit(self._fields[name]["anchor"].toggled, name)
        # Fields with an Auto mode.
        self._on_edit(res.rw_spin.valueChanged, "rw")
        self._on_edit(res.rsh_spin.valueChanged, "rsh")
        self._on_edit(tmp.gradient_spin.valueChanged, "temp_gradient")
        res.rw_auto_cb.toggled.connect(lambda checked: self._on_auto_toggled("rw", checked))
        res.rsh_auto_cb.toggled.connect(lambda checked: self._on_auto_toggled("rsh", checked))
        res.rsh_auto_cb.toggled.connect(lambda checked: tmp.set_rsh_manual(not checked))
        tmp.grad_auto_cb.toggled.connect(lambda checked: self._on_auto_toggled("temp_gradient", checked))
        vsh.baseline_combo.currentTextChanged.connect(self._on_gr_mode_edit)
        self._on_edit(vsh.gr_min_spin.valueChanged, "gr_baseline")
        self._on_edit(vsh.gr_max_spin.valueChanged, "gr_baseline")
        arch.lithology_combo.currentTextChanged.connect(self._on_lithology_edit)

    def _on_edit(self, signal, name, guard_group=None):
        signal.connect(lambda *_a: self._on_scoped_edit(name, guard_group))

    # ---- explicit-intent writers ----
    @contextmanager
    def _writing(self):
        """Group several entry writes into one refresh and one ``parameters_updated``."""
        self._batch += 1
        try:
            yield
        finally:
            self._batch -= 1
            if self._batch == 0 and self._batch_dirty:
                self._batch_dirty = False
                self._after_entry_change()

    def _set_entry(self, name, mode, value=None, **meta) -> bool:
        try:
            self.model.set_entry(name, mode, value, **meta)
        except ValueError:
            return False
        return True

    def _can_write(self) -> bool:
        return not self._refreshing and not self.is_flat_scope()

    def _on_scoped_edit(self, name, guard_group=None):
        if not self._can_write() or getattr(guard_group, "updating", False):
            return
        if name in ARCHIE_KEYS and self._preset_here():
            # Typing a/m/n over a preset: explicit intent, the preset becomes Custom.
            with self._writing():
                self._set_entry("lithology_preset", MANUAL, LITHOLOGY_CUSTOM)
                for key in ARCHIE_KEYS:
                    self._set_entry(key, MANUAL, self._fields[key]["get"]())
            return
        self._set_entry(name, MANUAL, self._fields[name]["get"]())

    def _on_auto_toggled(self, name, checked):
        if not self._can_write():
            return
        if checked:
            self._set_entry(name, AUTO)
        else:
            self._set_entry(name, MANUAL, self._fields[name]["get"]())

    def _on_gr_mode_edit(self, text):
        if not self._can_write():
            return
        if text == GR_MANUAL:
            self._set_entry("gr_baseline", MANUAL, self._fields["gr_baseline"]["get"]())
        else:
            self._set_entry("gr_baseline", AUTO)

    def _on_lithology_edit(self, text):
        """Write the preset entry only: a, m, n follow it (spec D, section 6).

        A named preset removes explicit a/m/n at this scope (they would win over
        it). "Custom" keeps the values on screen as explicit a/m/n.
        """
        if not self._can_write():
            return
        with self._writing():
            self._set_entry("lithology_preset", MANUAL, text)
            for key in ARCHIE_KEYS:
                if text == LITHOLOGY_CUSTOM:
                    self._set_entry(key, MANUAL, self._fields[key]["get"]())
                else:
                    try:
                        self.model.clear_entry(key)
                    except ValueError:
                        pass

    def _preset_here(self) -> bool:
        """True when a named lithology preset is set in the edited scope itself."""
        try:
            flat, info = self.model.scope_view()
        except ValueError:
            return False
        return (info["lithology_preset"]["here"]
                and flat.get("lithology_preset") in LITHOLOGY_PRESETS)

    def _on_mode_chosen(self, name, mode):
        if self.is_flat_scope():
            return
        if mode == INHERIT:
            try:
                self.model.clear_entry(name)
            except ValueError:
                pass
        elif mode == AUTO:
            self._set_entry(name, AUTO)
        else:
            self._set_entry(name, MANUAL, self._fields[name]["get"]())

    def _on_scoped_params_changed(self, _well_key=""):
        if self._batch:
            self._batch_dirty = True
            return
        self._after_entry_change()

    def _after_entry_change(self):
        self.refresh_scope_view()
        self.parameters_updated.emit()

    # ---- apply buttons ----
    def _today(self) -> str:
        return datetime.date.today().isoformat()

    def _calculated_rsh_ref(self) -> Optional[float]:
        """Temperature the calculated Rsh is at: the Rw reference with correction on.

        The estimate normalises shale RT to the Rw reference temperature, so an
        applied Rsh keeps that temperature and stays corrected per sample.
        """
        try:
            p = self.model.params_for_well()
        except Exception:
            return None
        return float(p["rw_ref_temp"]) if p.get("temp_correction") else None

    def _on_rw_rsh_apply(self):
        calculated = self.res_params_widget.calculated()
        if calculated is None:
            return
        ref = self._calculated_rsh_ref()
        if self.is_flat_scope():
            self.res_params_widget.apply_calculated()
            spin = self.temperature_widget.rsh_ref_spin
            spin.setValue(spin.minimum() if ref is None else ref)
            return
        date = self._today()
        with self._writing():
            for name, value in zip(("rw", "rsh"), calculated):
                self._set_entry(name, MANUAL, value, source="calibrated",
                                method="Rwa", date=date)
            if ref is not None:
                self._set_entry("rsh_ref_temp", MANUAL, ref, source="calibrated",
                                method="Rwa", date=date)
            else:
                try:
                    self.model.clear_entry("rsh_ref_temp")
                except ValueError:
                    pass
        self.res_params_widget.discard_calculated()

    def _on_shale_apply(self):
        if self.is_flat_scope():
            self.apply_shale_clicked.emit()
            return
        calculated = getattr(self.model, "calculated_shale", None)
        if not calculated:
            return
        date = self._today()
        with self._writing():
            for name in ("rho_shale", "dt_shale", "nphi_shale"):
                if name in calculated:
                    self._set_entry(name, MANUAL, calculated[name], source="calibrated",
                                    method="shale estimate", date=date)
        self.model.shale_method_used = "statistical"

    def _apply_perm_scoped(self, C, P, Q) -> bool:
        if self.is_flat_scope():
            return False
        date = self._today()
        with self._writing():
            for name, value in (("perm_C", C), ("perm_P", P), ("perm_Q", Q)):
                self._set_entry(name, MANUAL, value, source="calibrated",
                                method="core calibration", date=date)
        return True

    # ---- per-field menu: copy / promote ----
    def copy_targets(self, name):
        """``[(label, (scope, zone, well_key)), ...]`` where ``name`` can be copied."""
        spec, zone = SPECS[name], self.model.edit_zone
        if self.is_flat_scope() or (zone and not spec.zone):
            return []
        project, targets = self.model.project, []
        if self.model.edit_scope == "well":
            for well in project.wells:
                if well.key != project.active_key:
                    suffix = f" · {zone}" if zone else ""
                    targets.append((f"{well.display_name or well.key}{suffix}",
                                    ("well", zone, well.key)))
            if zone:
                targets.append((f"Project · {zone} (every well)", ("project", zone, None)))
        else:
            for well in project.wells:
                targets.append((f"{well.display_name or well.key} · {zone}",
                                ("well", zone, well.key)))
        return targets

    def copy_field(self, name):
        """Ask for target scopes, then copy the field's entry there."""
        targets = self.copy_targets(name)
        label = SPECS[name].label
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Copy {label} to…")
        layout = QVBoxLayout(dialog)
        boxes = []
        if not targets:
            layout.addWidget(QLabel("No other scope to copy to."))
        for text, target in targets:
            box = QCheckBox(text)
            layout.addWidget(box)
            boxes.append((box, target))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.copy_field_to(name, [t for box, t in boxes if box.isChecked()])

    def copy_field_to(self, name, targets):
        """Copy this scope's entry (or its effective value, as Manual) to ``targets``."""
        if not targets or self.is_flat_scope():
            return
        entry = self.model.get_entry(name)
        if not (isinstance(entry, dict) and entry.get("mode") in (AUTO, MANUAL)):
            entry = {"mode": MANUAL, "value": self._fields[name]["get"]()}
        with self._writing():
            self.model.copy_entry(name, entry, list(targets))

    def promote_field(self, name):
        """Set the value shown for ``name`` as the project default."""
        self.model.promote_to_project(name, self._fields[name]["get"]())

    # ---- model -> widgets ----
    def refresh_scope_view(self, *_args):
        """Show the values in effect at the edited scope (never writes the model)."""
        if self._refreshing:
            return
        flat_scope = self.is_flat_scope()
        try:
            flat, info = self.model.scope_view()
        except ValueError:      # well scope without a well
            return
        self._refreshing = True
        try:
            self._load_widgets(flat, info)
            self._decorate(flat, info, flat_scope)
        finally:
            self._refreshing = False

    def _load_widgets(self, flat, info):
        def num(key, default=None):
            value = flat.get(key)
            return default if value is None else value

        arch, res, vsh = self.archie_params_widget, self.res_params_widget, self.vsh_params_widget
        arch.set_params(num("a", arch.a_spin.value()), num("m", arch.m_spin.value()),
                        num("n", arch.n_spin.value()),
                        lithology=num("lithology_preset", arch.lithology_combo.currentText()))
        mat, flu, sha = self.matrix_params_widget, self.fluid_params_widget, self.shale_params_widget
        mat.set_params(num("rho_matrix", mat.rho_matrix_spin.value()),
                       num("dt_matrix", mat.dt_matrix_spin.value()))
        flu.set_params(num("rho_fluid", flu.rho_fluid_spin.value()),
                       num("dt_fluid", flu.dt_fluid_spin.value()))
        sha.set_params(num("rho_shale", sha.rho_shale_spin.value()),
                       num("dt_shale", sha.dt_shale_spin.value()),
                       num("nphi_shale", sha.nphi_shale_spin.value()))
        vsh.baseline_combo.setCurrentText(num("vsh_baseline_method", vsh.baseline_combo.currentText()))
        vsh.gr_min_spin.setValue(num("gr_min_manual", vsh.gr_min_spin.value()))
        vsh.gr_max_spin.setValue(num("gr_max_manual", vsh.gr_max_spin.value()))
        vsh.set_primary_method(flat.get("vsh_primary_method"))
        por, gas = self.porosity_method_widget, self.gas_correction_widget
        por.dn_combo.setCurrentIndex(max(por.dn_combo.findData(flat.get("dn_combination")), 0))
        gas.crossover_spin.setValue(num("gas_crossover_min", gas.crossover_spin.value()))
        gas.gas_vsh_spin.setValue(num("gas_vsh_max", gas.gas_vsh_spin.value()))
        res.set_params(num("rw", res.rw_spin.value()), num("rsh", res.rsh_spin.value()),
                       flat.get("rw_mode", "manual"), flat.get("rsh_mode", "manual"))
        sw = self.sw_models_widget
        sw.set_params({k: flat[k] for k in ("ws_qv", "ws_b", "dw_swb", "dw_rwb") if flat.get(k) is not None})
        perm = self.perm_params_widget
        perm.set_params(num("perm_C", perm.c_spin.value()), num("perm_P", perm.p_spin.value()),
                        num("perm_Q", perm.q_spin.value()))
        perm.set_perm_choices(flat.get("perm_primary") or "Timur",
                              flat.get("rt_log_perm") or "Timur")
        perm.set_rock_typing_available(bool(getattr(self.model, "rock_typing_enabled", False)))
        perm.set_ml_perm_available(self._ml_perm_available())
        self.swir_params_widget.k_buckles_spin.setValue(
            num("k_buckles", self.swir_params_widget.k_buckles_spin.value()))
        cut = self.cutoff_params_widget
        cut.set_params(num("vsh_cutoff", cut.vsh_slider.value() / 100),
                       num("phi_cutoff", cut.phi_slider.value() / 100),
                       num("sw_cutoff", cut.sw_slider.value() / 100))
        self.gas_correction_widget.enable_check.setChecked(bool(flat.get("gas_correction_enabled", False)))
        tmp = self.temperature_widget
        tmp.set_params(bool(flat.get("temp_correction", False)),
                       num("surface_temp", tmp.surface_spin.value()),
                       num("temp_gradient", tmp.gradient_spin.value()),
                       num("rw_ref_temp", tmp.ref_spin.value()),
                       gradient_auto=info["temp_gradient"]["mode"] == AUTO
                       and not self.is_flat_scope(),
                       datum=num("temp_datum_depth", 0.0),
                       rsh_ref_temp=flat.get("rsh_ref_temp"),
                       ws_b_auto=bool(flat.get("ws_b_auto", False)))
        tmp.set_rsh_manual(flat.get("rsh_mode", "manual") != "auto")
        self._update_temperature_readout()

    def _update_temperature_readout(self):
        """Temperature at the log ends and the header gradient, for the active well."""
        tmp, ds = self.temperature_widget, self.model.active_well
        if ds is None or ds.las_data is None:
            tmp.set_readout([])
            return
        header = ds.well_info
        flat, _info = self.model.effective_params()
        tvd_curve, reference = ds.curve_mapping.get("TVD"), header.get("depth_reference")
        survey = survey_params(ds.survey).get("tvd_survey")
        lines = temperature_readout(ds.las_data, tvd_curve, reference, header, flat, survey)
        warn = False
        if isinstance(header.get("bht"), (int, float)) and isinstance(header.get("td"), (int, float)):
            used = header_with_tvd_td(header, ds.las_data, tvd_curve, reference, survey)
            gradient = gradient_from_header(
                used, float(flat.get("surface_temp") or 0.0),
                float(flat.get("temp_datum_depth") or 0.0))
            if gradient is None:
                lines.append("header BHT and TD not used for the gradient: BHT must exceed "
                             "the surface temperature and TD lie below the temperature datum")
                warn = True
            else:
                warn = bool(gradient_header_notes(used, gradient))
        tmp.set_readout(lines, warning=warn)

    @staticmethod
    def _source_tip(source: str, here: bool, mode: str) -> str:
        if here:
            if source == "calibrated":
                return "Calibrated at this scope"
            return "Auto: estimated from the data" if mode == AUTO else "Set at this scope"
        if source.startswith("auto"):
            return source
        if source == "calibrated":
            return "From calibration"
        return "From " + source.replace("·", " · ")

    def _tip_for(self, widget, text):
        self._tips.setdefault(widget, widget.toolTip())
        widget.setToolTip(self._tips[widget] if text is None else text)

    def _decorate(self, flat, info, flat_scope):
        zone = self.model.edit_zone
        # Project-only controls: editable at Project scope only.
        for widget in self._project_only_widgets():
            widget.setEnabled(flat_scope)
            self._tip_for(widget, None if flat_scope else PROJECT_ONLY_TIP)
        for name, binding in self._fields.items():
            spec, control = SPECS[name], self._controls[name]
            allowed = flat_scope or not (zone and not spec.zone)
            widgets = binding["widgets"]
            for widget in widgets:
                widget.setEnabled(allowed)
            control.set_active(allowed and not flat_scope)
            if flat_scope:
                for widget in widgets:
                    set_status(widget, None)
                    self._tip_for(widget, None)
                continue
            if not allowed:
                for widget in widgets:
                    set_status(widget, "muted")
                    self._tip_for(widget, WELL_ONLY_TIP)
                continue
            entry = info[name]
            here, mode = entry["here"] and not entry.get("preset"), entry["mode"]
            tip = self._source_tip(entry["source"], here, mode)
            warning = None
            if here and mode != AUTO:
                warning = validate_entry(name, flat_value(name, flat))
            control.show_state(here, mode, "set here" if here else "inherited", tip, warning)
            for widget in widgets:
                set_status(widget, "warning" if warning else (None if here else "muted"))
                self._tip_for(widget, warning or tip)
        # Restore the natural enabled state of fields gated by their Auto box.
        res, tmp = self.res_params_widget, self.temperature_widget
        if self._fields["rw"]["widgets"][0].isEnabled():
            res.rw_spin.setEnabled(not res.rw_auto_cb.isChecked())
        if self._fields["rsh"]["widgets"][0].isEnabled():
            res.rsh_spin.setEnabled(not res.rsh_auto_cb.isChecked())
        if flat_scope or zone:
            tmp.grad_auto_cb.setEnabled(False)
            tmp.gradient_spin.setEnabled(not zone)
        else:
            tmp.gradient_spin.setEnabled(not tmp.grad_auto_cb.isChecked())
        if flat_scope:
            tmp.grad_auto_cb.setToolTip("Auto applies per well")

    # =====================================================================
    # Window -> model (Project scope writes the flat values, as before)
    # =====================================================================
    def update_model_from_ui(self):
        """Update model from UI values.

        At non-project scopes the scoped parameters are skipped: they are written
        only by explicit edits (see ``_on_scoped_edit`` and friends).
        """
        flat = self.is_flat_scope()
        # Analysis mode
        self.model.analysis_mode = self.analysis_mode_widget.get_mode()
        self.model.selected_formations = (
            self.analysis_mode_widget.get_selected_formations()
        )

        # Curve mapping
        for ctype, curve in self.curve_mapping_widget.get_mapping().items():
            self.model.set_curve_mapping(ctype, curve)

        # VShale params
        vsh = self.vsh_params_widget.get_params()
        if flat:
            self.model.vsh_baseline_method = vsh["baseline_method"]
            self.model.gr_min_manual = vsh["gr_min"]
            self.model.gr_max_manual = vsh["gr_max"]
        self.model.vsh_methods = vsh["methods"]
        self.model.vsh_primary_method = vsh["primary_method"]

        # Porosity method
        porosity = self.porosity_method_widget.get_params()
        self.model.primary_phie_method = porosity["primary_phie_method"]
        if flat:
            self.model.dn_combination = porosity["dn_combination"]

        # Matrix params
        matrix = self.matrix_params_widget.get_params()
        if flat:
            self.model.rho_matrix = matrix["rho_matrix"]
            self.model.dt_matrix = matrix["dt_matrix"]

        # Fluid params
        fluid = self.fluid_params_widget.get_params()
        if flat:
            self.model.rho_fluid = fluid["rho_fluid"]
            self.model.dt_fluid = fluid["dt_fluid"]

        # Shale params
        shale = self.shale_params_widget.get_params()
        self.model.shale_approach = shale["approach"]
        if flat:
            self.model.rho_shale = shale["rho_shale"]
            self.model.dt_shale = shale["dt_shale"]
            self.model.nphi_shale = shale["nphi_shale"]
        # Shale estimation settings (v2.0)
        self.model.shale_vsh_threshold = shale.get("shale_vsh_threshold", 0.80)
        self.model.shale_gate_logs = shale.get("shale_gate_logs", True)
        self.model.shale_iqr_filter = shale.get("shale_iqr_filter", True)
        # Adaptive shale threshold params (v2.1)
        self.model.shale_selection_mode = shale.get(
            "shale_selection_mode", "fixed_threshold"
        )
        self.model.shale_vsh_quantile = shale.get("shale_vsh_quantile", 0.90)
        self.model.shale_min_points = shale.get("shale_min_points", 50)
        self.model.shale_sweep_tmin = shale.get("shale_sweep_tmin", 0.65)
        self.model.shale_sweep_tmax = shale.get("shale_sweep_tmax", 0.95)
        self.model.shale_sweep_step = shale.get("shale_sweep_step", 0.02)

        # Archie params
        archie_cfg = self.archie_params_widget.get_params()
        if flat:
            self.model.lithology_preset = archie_cfg["lithology"]
            self.model.a = archie_cfg["a"]
            self.model.m = archie_cfg["m"]
            self.model.n = archie_cfg["n"]

        # Sw Models
        sw_cfg = self.sw_models_widget.get_params()
        self.model.sw_methods = sw_cfg["sw_methods"]
        self.model.sw_primary_method = sw_cfg["sw_primary_method"]
        if flat:
            self.model.ws_qv = sw_cfg["ws_qv"]
            self.model.ws_b = sw_cfg["ws_b"]
            self.model.dw_swb = sw_cfg["dw_swb"]
            self.model.dw_rwb = sw_cfg["dw_rwb"]

        # Resistivity params
        if flat:
            res_cfg = self.res_params_widget.get_params()
            self.model.rw = res_cfg["rw"]
            self.model.rsh = res_cfg["rsh"]
            self.model.rw_mode = res_cfg["rw_mode"]
            self.model.rsh_mode = res_cfg["rsh_mode"]

            # Temperature (project defaults)
            temp = self.temperature_widget.get_params()
            self.model.temp_correction = temp["temp_correction"]
            self.model.surface_temp = temp["surface_temp"]
            self.model.temp_gradient = temp["temp_gradient"]
            self.model.rw_ref_temp = temp["rw_ref_temp"]
            self.model.temp_datum_depth = temp["temp_datum_depth"]
            self.model.rsh_ref_temp = temp["rsh_ref_temp"]
            self.model.ws_b_auto = temp["ws_b_auto"]

            # Perm params
            perm = self.perm_params_widget.get_params()
            self.model.perm_C = perm["C"]
            self.model.perm_P = perm["P"]
            self.model.perm_Q = perm["Q"]
            self.model.perm_primary = perm["perm_primary"]
            self.model.rt_log_perm = perm["rt_log_perm"]

        # Swirr params
        swir = self.swir_params_widget.get_params()
        self.model.swirr_method = swir["method"]
        self.model.buckles_preset = swir["buckles_preset"]
        if flat:
            self.model.k_buckles = swir["k_buckles"]

            # Cutoff params
            cutoff = self.cutoff_params_widget.get_params()
            self.model.vsh_cutoff = cutoff["vsh_cutoff"]
            self.model.phi_cutoff = cutoff["phi_cutoff"]
            self.model.sw_cutoff = cutoff["sw_cutoff"]

        # Core settings
        self.model.core_depth_unit = self.core_unit_combo.currentText()
        self.model.core_max_dist = self.core_dist_spin.value()

        # Gas correction (v1.2)
        gas = self.gas_correction_widget.get_params()
        if flat:
            self.model.gas_correction_enabled = gas["enabled"]
            self.model.gas_crossover_min = gas["gas_crossover_min"]
            self.model.gas_vsh_max = gas["gas_vsh_max"]
        self.model.gas_nphi_factor = gas["nphi_factor"]
        self.model.gas_rhob_factor = gas["rhob_factor"]

    def reset_ui(self):
        """Reset the parameter pages to their fresh/initial state."""
        self.banner.clear()
        self.banner.clear_history()     # notes of the closed project
        self.curve_mapping_widget.set_available_curves([], None)
        self.curve_mapping_widget.set_details([])
        self.curve_mapping_widget.set_bit_size(None, has_well=False)
        self.analysis_mode_widget.set_formations([])
        self.analysis_mode_widget.whole_well_radio.setChecked(True)
        self.set_core_available(False)
