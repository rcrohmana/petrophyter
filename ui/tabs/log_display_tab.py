"""
Log Display Tab for Petrophyter PyQt v2.0
Hybrid log viewer: pyqtgraph for interactive, matplotlib for export.
"""

import logging
from dataclasses import replace

from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QDoubleSpinBox,
    QScrollArea,
    QStackedWidget,
    QComboBox,
    QCheckBox,
    QPushButton,
    QButtonGroup,
    QRadioButton,
    QSizePolicy,
    QToolButton,
)
from PyQt6.QtCore import QEvent, Qt, QTimer, pyqtSignal

import numpy as np

from ..widgets.plot_widget import CompositeLogPlot, CrossPlot
from ..widgets.check_menu import CheckMenu
from ..widgets.reason_line import ReasonLine
from ..widgets import track_templates as tt
from ..widgets.zone_combo import UNZONED, ZoneCombo, current_zone_spans
from ..widgets.interactive_log import InteractiveLogPlot, HAS_PYQTGRAPH
from themes.colors import get_plot_chrome, get_plot_color
from themes.icon_loader import get_icon
from themes.tokens import SPACING as SP
from ui.widgets.section import SectionBox

logger = logging.getLogger(__name__)

# Vertical scales of a log on the screen: 1 ft of paper per N ft of hole; None: the whole log.
VERTICAL_SCALES = (("Fit well", None), ("1:200", 200), ("1:500", 500), ("1:1000", 1000))
PLOT_MIN_HEIGHT = 420       # the log with its headers and the values under it
TEMPLATE_MIN_WIDTH = 120    # the Template list, when the window is narrow
SCALE_FOLLOW_MS = 60        # a resized log gets its vertical scale again after this long
XPLOT_FOLLOW_MS = 150       # the crossplots redraw this long after the last depth change


class LogDisplayTab(QWidget):
    """Log Display Tab - composite log and crossplots with hybrid viewer."""

    # Signals
    depth_selection_changed = pyqtSignal(float, float)  # (top, bottom)
    template_problem = pyqtSignal(str)  # a template could not be used; the log shows another
    template_changed = pyqtSignal()  # another template, or other curves to choose from

    def __init__(self, model, parent=None):
        super().__init__(parent)
        self.model = model
        self._updating_xplot = False  # Guard for the crossplot interval
        self._updating_depth = False  # Guard for the depth widgets only (not the crossplot sync)
        self._scale_span = None  # the depths on the screen at the chosen vertical scale
        self._classic_drawing = False  # True while Classic redraws itself (ignore its zoom events)
        self.template = tt.STANDARD
        self.track_editor = None  # made when it is first opened
        self._user_templates, self._template_notes = tt.load_user()
        self._session_template = None  # a template that came with the session
        self._setup_ui()
        self._fill_template_combo()
        self._refresh_control_states()

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)

        # Create scroll area for the entire content
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QScrollArea.Shape.NoFrame)

        # Container widget inside scroll area
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(SP["sm"], SP["sm"], SP["sm"], SP["sm"])

        # =====================================================================
        # CONTROLS BAR
        # =====================================================================
        # Three rows, so that all of it fits the smallest log window: what the log shows,
        # the zone and scale, then the HCPV track and the advanced options.
        controls_layout = QHBoxLayout()
        track_layout = QHBoxLayout()

        # Engine selector: an advanced option, in a row the Advanced button shows (U13)
        self.advanced_row = QWidget()
        advanced_layout = QHBoxLayout(self.advanced_row)
        advanced_layout.setContentsMargins(0, 0, 0, 0)
        advanced_layout.addWidget(QLabel("Plot Engine:"))
        self.engine_combo = QComboBox()

        self.engine_combo.addItems(["Interactive (pyqtgraph)", "Classic (matplotlib)"])

        if not HAS_PYQTGRAPH:
            # Be honest: interactive engine is unavailable, so disable it
            # and default to Classic (no modal dialogs).
            self.engine_combo.setItemText(0, "Interactive (requires pyqtgraph)")
            self.engine_combo.model().item(0).setEnabled(False)
            self.engine_combo.setCurrentIndex(1)
            self.engine_combo.setToolTip(
                "pyqtgraph not detected - install it to enable the interactive engine"
            )

        self.engine_combo.currentIndexChanged.connect(self._on_engine_changed)
        advanced_layout.addWidget(self.engine_combo)
        advanced_layout.addStretch()
        self.advanced_row.setVisible(False)

        # Depth range controls
        controls_layout.addWidget(QLabel("Top Depth:"))
        self.top_spin = QDoubleSpinBox()
        self.top_spin.setRange(0, 100000)
        self.top_spin.setDecimals(1)
        self.top_spin.setSuffix(" ft")
        controls_layout.addWidget(self.top_spin)

        controls_layout.addWidget(QLabel("Bottom Depth:"))
        self.bottom_spin = QDoubleSpinBox()
        self.bottom_spin.setRange(0, 100000)
        self.bottom_spin.setDecimals(1)
        self.bottom_spin.setSuffix(" ft")
        controls_layout.addWidget(self.bottom_spin)

        controls_layout.addSpacing(SP["sm"])

        # Show Formation Tops checkbox
        self.show_tops_check = QCheckBox("Show Formation Tops")
        self.show_tops_check.setChecked(True)
        self.show_tops_check.stateChanged.connect(self._on_show_tops_changed)
        controls_layout.addWidget(self.show_tops_check)

        # Zone shading: alternating subtle fills with zone labels (off by default)
        self.show_zones_check = QCheckBox("Zone shading")
        self.show_zones_check.setChecked(False)
        self.show_zones_check.toggled.connect(self._on_show_zones_changed)
        controls_layout.addWidget(self.show_zones_check)

        controls_layout.addStretch()

        # Where to look: a zone, and the vertical scale on the screen
        view_layout = QHBoxLayout()
        view_layout.addWidget(QLabel("Template:"))
        self.template_combo = QComboBox()
        self.template_combo.setMinimumContentsLength(20)
        self.template_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.template_combo.setMinimumWidth(TEMPLATE_MIN_WIDTH)     # in the smallest window
        self.template_combo.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.template_combo.activated.connect(self._on_template_chosen)
        view_layout.addWidget(self.template_combo)
        self.edit_btn = QToolButton()
        self.edit_btn.setIcon(get_icon("sliders-horizontal"))
        self.edit_btn.setAccessibleName("Track Editor")
        self.edit_btn.setToolTip(
            "Track Editor: make templates of your own (tracks, curves, scales and fills)")
        self.edit_btn.clicked.connect(self.open_track_editor)
        view_layout.addWidget(self.edit_btn)
        view_layout.addSpacing(SP["sm"])
        view_layout.addWidget(QLabel("Zone:"))
        self.zone_combo = ZoneCombo()
        self.zone_combo.zone_chosen.connect(self._on_zone_chosen)
        view_layout.addWidget(self.zone_combo)
        view_layout.addSpacing(SP["sm"])
        view_layout.addWidget(QLabel("Vertical scale:"))
        self.scale_combo = QComboBox()
        self.scale_combo.setPlaceholderText("Custom")
        for text, ratio in VERTICAL_SCALES:
            self.scale_combo.addItem(text, ratio)
        self.scale_combo.setToolTip(
            "Fit well shows the whole log. A ratio is approximate: it uses the size the "
            "screen reports, and starts at the depth now at the top")
        self.scale_combo.activated.connect(self._on_scale_chosen)
        view_layout.addWidget(self.scale_combo)
        view_layout.addStretch()

        # HCPV Display Options
        track_layout.addWidget(QLabel("HCPV:"))

        # Checkbox for show/hide HCPV track
        self.show_hcpv_check = QCheckBox("Show")
        self.show_hcpv_check.setChecked(True)
        self.show_hcpv_check.stateChanged.connect(self._on_show_hcpv_changed)
        track_layout.addWidget(self.show_hcpv_check)

        # ComboBox for HCPV mode
        self.hcpv_mode_combo = QComboBox()
        self.hcpv_mode_combo.addItems(
            [
                "Net Pay",  # Default: dHCPV_NET_PAY + HCPV_CUM_NET_PAY
                "Net Reservoir",  # dHCPV_NET_RES + HCPV_CUM_NET_RES
                "Gross",  # dHCPV + HCPV_CUM
                "Fraction Only",  # HCPV_FRAC only
            ]
        )
        self.hcpv_mode_combo.setToolTip("Select HCPV display mode")
        self.hcpv_mode_combo.currentIndexChanged.connect(self._on_hcpv_mode_changed)
        track_layout.addWidget(self.hcpv_mode_combo)
        track_layout.addSpacing(SP["sm"])

        # Core plugs on the porosity and permeability tracks
        self.core_check = QCheckBox("Core Points")
        self.core_check.setChecked(True)
        self.core_check.toggled.connect(lambda _on: self._update_core_points())
        track_layout.addWidget(self.core_check)
        track_layout.addSpacing(SP["sm"])

        # Which tracks and curves are shown
        self.tracks_btn = QToolButton()
        self.tracks_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.tracks_menu = CheckMenu(self.tracks_btn)
        self.tracks_menu.aboutToShow.connect(self._fill_tracks_menu)
        self.tracks_btn.setMenu(self.tracks_menu)
        track_layout.addWidget(self.tracks_btn)

        track_layout.addStretch()
        self.advanced_btn = QToolButton()
        self.advanced_btn.setText("Advanced")
        self.advanced_btn.setCheckable(True)
        self.advanced_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.advanced_btn.setArrowType(Qt.ArrowType.RightArrow)
        self.advanced_btn.toggled.connect(self._on_advanced_toggled)
        track_layout.addWidget(self.advanced_btn)
        layout.addLayout(controls_layout)
        layout.addLayout(view_layout)
        layout.addLayout(track_layout)
        layout.addWidget(self.advanced_row)
        self._update_advanced_tip()

        # Why the log is empty, and the template that can be shown already
        self.placeholder = ReasonLine()
        self.placeholder.link_activated.connect(self._open_raw)
        layout.addWidget(self.placeholder)

        # =====================================================================
        # STACKED PLOT AREA (interactive / classic)
        # =====================================================================
        self.plot_stack = QStackedWidget()
        self.plot_stack.setMinimumHeight(PLOT_MIN_HEIGHT)      # _fit_plot_height

        # Page 0: Interactive (pyqtgraph)
        self.interactive_log = InteractiveLogPlot(n_tracks=8)
        if HAS_PYQTGRAPH:
            self.interactive_log.depth_changed.connect(
                self._on_interactive_depth_changed
            )
            self.interactive_log.depth_region_changed.connect(
                self._on_region_selection_changed
            )
            self.interactive_log.visibility_changed.connect(self._on_visibility_changed)
            self._scale_timer = QTimer(self)
            self._scale_timer.setSingleShot(True)
            self._scale_timer.setInterval(SCALE_FOLLOW_MS)
            self._scale_timer.timeout.connect(self._hold_scale)
            self.interactive_log.resized.connect(self._scale_timer.start)
        self.plot_stack.addWidget(self.interactive_log)

        # Page 1: Classic (matplotlib)
        self.classic_log = CompositeLogPlot()
        self.plot_stack.addWidget(self.classic_log)

        # Default to interactive if available
        self.plot_stack.setCurrentIndex(0 if HAS_PYQTGRAPH else 1)

        layout.addWidget(self.plot_stack, stretch=1)

        # =====================================================================
        # CROSSPLOTS SECTION (Expands BELOW - not taking log space)
        # =====================================================================
        # Open from the start. A click on the title folds the section (no tick box); the
        # choice is remembered.
        self.xplot_group = SectionBox("Crossplots")
        xplot_main_layout = QVBoxLayout(self.xplot_group)
        # Zooming the log fires many range changes: the crossplots follow the last one.
        self._xplot_timer = QTimer(self)
        self._xplot_timer.setSingleShot(True)
        self._xplot_timer.setInterval(XPLOT_FOLLOW_MS)
        self._xplot_timer.timeout.connect(self._update_crossplots)

        # So does the interval on the depth track, without slowing the scrolling down.
        self._interval_timer = QTimer(self)
        self._interval_timer.setSingleShot(True)
        self._interval_timer.setInterval(SCALE_FOLLOW_MS)
        self._interval_timer.timeout.connect(self._show_xplot_interval)

        # Crossplot depth filter controls
        xplot_controls = QHBoxLayout()
        xplot_controls.addWidget(QLabel("Crossplot Depth Filter:"))

        xplot_controls.addWidget(QLabel("Top:"))
        self.xplot_top_spin = QDoubleSpinBox()
        self.xplot_top_spin.setRange(0, 100000)
        self.xplot_top_spin.setDecimals(1)
        self.xplot_top_spin.setSuffix(" ft")
        self.xplot_top_spin.setMinimumWidth(100)
        xplot_controls.addWidget(self.xplot_top_spin)

        xplot_controls.addWidget(QLabel("Bottom:"))
        self.xplot_bottom_spin = QDoubleSpinBox()
        self.xplot_bottom_spin.setRange(0, 100000)
        self.xplot_bottom_spin.setDecimals(1)
        self.xplot_bottom_spin.setSuffix(" ft")
        self.xplot_bottom_spin.setMinimumWidth(100)
        xplot_controls.addWidget(self.xplot_bottom_spin)

        xplot_controls.addStretch()
        xplot_actions = QHBoxLayout()          # a second row, for the narrowest window

        self.xplot_update_btn = QPushButton("Update Crossplots")
        self.xplot_update_btn.clicked.connect(self._update_crossplots)
        xplot_actions.addWidget(self.xplot_update_btn)

        # Sync with log depth checkbox
        self.xplot_sync_check = QCheckBox("Sync with Log Depth")
        self.xplot_sync_check.setChecked(True)
        self.xplot_sync_check.stateChanged.connect(self._on_xplot_sync_changed)
        xplot_actions.addWidget(self.xplot_sync_check)

        xplot_actions.addStretch()
        xplot_main_layout.addLayout(xplot_controls)
        xplot_main_layout.addLayout(xplot_actions)

        # Crossplot widgets
        xplot_layout = QHBoxLayout()

        self.nd_crossplot = CrossPlot()
        self.nd_crossplot.setFixedHeight(320)  # Slightly taller
        self.pk_crossplot = CrossPlot()
        self.pk_crossplot.setFixedHeight(320)

        xplot_layout.addWidget(self.nd_crossplot)
        xplot_layout.addWidget(self.pk_crossplot)
        xplot_main_layout.addLayout(xplot_layout)

        self.xplot_group.set_foldable("log_crossplots")
        self.xplot_group.folded_changed.connect(self._on_crossplots_folded)

        layout.addWidget(self.xplot_group)

        # Spacer to push content up when crossplots hidden
        layout.addStretch()

        # Set container to scroll area
        scroll_area.setWidget(container)
        main_layout.addWidget(scroll_area)
        self._page = scroll_area
        scroll_area.viewport().installEventFilter(self)

        # Connect depth spinboxes
        self.top_spin.valueChanged.connect(self._on_spinbox_depth_changed)
        self.bottom_spin.valueChanged.connect(self._on_spinbox_depth_changed)
        for spin in (self.xplot_top_spin, self.xplot_bottom_spin):
            spin.valueChanged.connect(self._on_xplot_box_edited)

    def refresh_theme(self):
        for plot in (
            self.interactive_log,
            self.classic_log,
            self.nd_crossplot,
            self.pk_crossplot,
        ):
            if hasattr(plot, "refresh_theme"):
                plot.refresh_theme()
        # Zone fills and names take the theme's text colour. Classic is drawn again for it:
        # its own refresh_theme restyles the axes only.
        if self.is_interactive_mode():
            self._apply_zone_shading()
        elif self.can_draw():
            self._redraw_classic()
        self.edit_btn.setIcon(get_icon("sliders-horizontal"))
        if self.track_editor is not None:
            self.track_editor.refresh_theme()

    def crossplots_open(self) -> bool:
        return not self.xplot_group.is_folded()

    def _on_crossplots_folded(self, folded: bool):
        """A folded section is not drawn; it is brought up to date when it opens."""
        if folded:
            self._xplot_timer.stop()
        elif self.model.calculated and self.model.results is not None:
            self._update_crossplots()

    def _on_xplot_sync_changed(self, state: int):
        """Handle sync checkbox change."""
        if state and self.model.calculated:
            # Sync with main log depth
            self._set_xplot_boxes(self.top_spin.value(), self.bottom_spin.value())
            self._update_crossplots()

    def _on_advanced_toggled(self, shown: bool):
        """Show or hide the advanced options row (plot engine)."""
        self.advanced_row.setVisible(shown)
        self.advanced_btn.setArrowType(
            Qt.ArrowType.DownArrow if shown else Qt.ArrowType.RightArrow)
        QTimer.singleShot(0, self._fit_plot_height)

    def eventFilter(self, watched, event):                    # noqa: N802 (Qt name)
        if event.type() == QEvent.Type.Resize and watched is self._page.viewport():
            QTimer.singleShot(0, self._fit_plot_height)
        return super().eventFilter(watched, event)

    def _fit_plot_height(self):
        """The log with the values under it fills the tab, whatever its height; only the title
        of the crossplots shows below. The page scrolls to them."""
        title = self.fontMetrics().height() + 2 * SP["sm"]
        room = self._page.viewport().height() - self.plot_stack.y() - title
        self.plot_stack.setMinimumHeight(max(PLOT_MIN_HEIGHT, room))

    def _update_advanced_tip(self):
        self.advanced_btn.setToolTip(
            f"Advanced options · plot engine: {self.engine_combo.currentText()}")

    def _on_engine_changed(self, index: int):
        """Switch between interactive and classic plot engines."""
        if HAS_PYQTGRAPH:
            self.plot_stack.setCurrentIndex(index)
        else:
            self.plot_stack.setCurrentIndex(1)  # Always classic if no pyqtgraph
        self._update_advanced_tip()
        self._refresh_control_states()

        self._show_template_choice()

        # The other engine is drawn now, at the depths that were on the screen
        if self.can_draw():
            self._update_plot()
            self._return_to_depths()
        else:
            self.update_display()

    # ---- template ----
    def has_results(self) -> bool:
        return bool(self.model.calculated) and self.model.results is not None

    def active_template(self):
        """The template the log shows, in both plot engines."""
        return self.template

    def can_draw(self) -> bool:
        """Whether there is something to draw: results, or the loaded logs for a template that
        shows nothing else."""
        return self.has_results() or (
            not self.active_template().needs_run and self.model.las_data is not None
            and "DEPTH" in self.model.las_data.columns)

    def _source_frame(self):
        """The results, or the loaded logs before a run; None without either."""
        return self.model.results if self.has_results() else self.model.las_data

    def templates(self) -> list:
        """Every template that can be chosen, the built-in ones first."""
        extra = [self._session_template] if self._session_template is not None else []
        return [*tt.BUILTINS, *self._user_templates, *extra]

    def _fill_template_combo(self):
        self._fill_combo_items()
        self._show_template_choice()

    def _fill_combo_items(self):
        combo = self.template_combo
        combo.clear()
        for template in self.templates():
            if template.id not in tt.BUILTIN_IDS and combo.count() == len(tt.BUILTINS):
                combo.insertSeparator(combo.count())
            name = template.name
            if template is self._session_template:
                name += " (from the session)"
            combo.addItem(name, template.id)

    def _show_template_choice(self):
        self.template_combo.setCurrentIndex(
            self.template_combo.findData(self.active_template().id))
        self.template_combo.setToolTip("Which tracks the log shows")
        self.template_changed.emit()

    def _on_template_chosen(self, index: int):
        ident = self.template_combo.itemData(index)
        found = next((t for t in self.templates() if t.id == ident), None)
        if found is not None:
            self.set_template(found)

    def _open_raw(self, _target: str = ""):
        self.set_template(tt.RAW)

    def set_template(self, template):
        """Show the log with the tracks of ``template``, at the depths that are on the screen."""
        if template == self.template:
            self._show_template_choice()
            return
        drawn = self.can_draw() and self.top_spin.value() < self.bottom_spin.value()
        self.template = template
        self._show_template_choice()
        if drawn and self.can_draw():
            self._refresh_control_states()
            self._redraw_here()
        else:
            self.update_display()

    # ---- templates of the user ----
    def open_track_editor(self):
        """The Track Editor beside the log: it edits the template the log shows."""
        if self.track_editor is None:
            from ui.widgets.track_editor import TrackEditor
            self.track_editor = TrackEditor(self)
        self.track_editor.show()
        self.track_editor.raise_()
        self.track_editor.activateWindow()

    def is_user_template(self, template) -> bool:
        return any(t.id == template.id for t in self._user_templates)

    def is_session_template(self, template) -> bool:
        return self._session_template is not None and template.id == self._session_template.id

    def add_template(self, template):
        """Keep a copy of ``template`` on this computer, under a name and an id of its own, and
        show it. A template of the session becomes one of the user."""
        keep = self.is_session_template(template)
        others = [t for t in self.templates() if not (keep and t is self._session_template)]
        added = replace(template, name=tt.unique_name(template.name, [t.name for t in others]),
                        id=tt.unique_id(template.name, {t.id for t in others}), builtin=False)
        if keep:
            self._session_template = None
        self._user_templates.append(added)
        tt.save_user(self._user_templates)
        self._list_templates_and_show(added)
        return added

    def store_template(self, template):
        """Write a changed template of the user; the log follows when it shows that one."""
        self._user_templates = [template if t.id == template.id else t
                                for t in self._user_templates]
        tt.save_user(self._user_templates)
        self._list_templates_and_show(
            template if self.template.id == template.id else self.template)

    def delete_template(self, template):
        self._user_templates = [t for t in self._user_templates if t.id != template.id]
        tt.save_user(self._user_templates)
        self._list_templates_and_show(
            tt.STANDARD if self.template.id == template.id else self.template)

    def _list_templates_and_show(self, template):
        """The Template list after a change of the templates, then the log."""
        if template == self.template:
            self._fill_template_combo()
            return
        self.template_combo.blockSignals(True)
        try:
            self._fill_combo_items()
        finally:
            self.template_combo.blockSignals(False)
        self.set_template(template)

    def clear_session_template(self):
        """Another project: the template that came with the last session goes with it. The log
        shows Standard Evaluation when that one was in use."""
        if self._session_template is None:
            return
        used = self.is_session_template(self.template)
        self._session_template = None
        self._list_templates_and_show(tt.STANDARD if used else self.template)

    def available_curves(self) -> list:
        """The curves a track can list: the common names, then those of the well's frame."""
        frame = self._source_frame()
        columns = [] if frame is None else [
            str(c) for c in frame.columns
            if c != "DEPTH" and np.issubdtype(frame[c].dtype, np.number)]
        return list(dict.fromkeys([*tt.RAW.curve_names(), *columns]))

    def curve_for(self, name: str):
        """A curve of a track for ``name``, on a scale that fits it in this well."""
        frame, ds = self._source_frame(), self.model.active_well
        info = getattr(getattr(ds, "las_parser", None), "curve_info", None) or {}
        values = None
        if frame is not None and name in frame.columns:
            values = frame[name].to_numpy(dtype=float)
        return tt.default_curve(name, values, (info.get(name) or {}).get("unit") or "")

    def template_state(self) -> dict:
        """What a session keeps: the template in use, with a copy of one that is not built in."""
        state = {"id": self.template.id}
        if self.template.id not in tt.BUILTIN_IDS:
            state["template"] = tt.to_dict(self.template)
        return state

    def apply_template_state(self, state):
        """Show the template a session was saved with. One that is not on this computer, or is
        another version of it, is shown from the copy in the session. A broken one leaves
        Standard Evaluation and a warning. Without ``state`` (an older session) the template
        in use stays, except one that came with the session before."""
        if state is None:
            self.clear_session_template()
            return
        self._session_template, problem = None, ""
        ident = state.get("id") if isinstance(state, dict) else None
        found = next((t for t in tt.BUILTINS if t.id == ident), None)
        if found is None:
            try:
                copy = tt.from_dict(state.get("template") if isinstance(state, dict) else None)
                found = next((t for t in self._user_templates if t == copy), None)
                if found is None:
                    taken = {t.id for t in self._user_templates}
                    found = self._session_template = replace(
                        copy, id=tt.unique_id(copy.name, taken))
            except tt.TemplateError as error:
                problem = str(error)
        template = found or tt.STANDARD
        changed = template != self.template
        self.template = template
        self._fill_template_combo()
        if changed:
            self.update_display()
        if problem:
            self._report_problem(f"The log template of the session could not be used: {problem}. "
                                 "The log shows Standard Evaluation.")

    def _report_problem(self, message: str):
        logger.warning(message)
        self.template_problem.emit(message)

    def report_saved_problems(self):
        """Say once which saved templates could not be read."""
        notes, self._template_notes = self._template_notes, []
        if notes:
            self._report_problem(" ".join(notes))

    def curves_changed(self):
        """The bit size of the well, or the curve mapping before a run: the log is drawn again
        when it shows the loaded curves."""
        if self.can_draw() and self.active_template().curve_names():
            self._redraw_here()

    def _on_spinbox_depth_changed(self):
        """Handle depth spinbox changes."""
        if self._updating_depth:
            return

        top = self.top_spin.value()
        bottom = self.bottom_spin.value()

        if top >= bottom:
            return
        self._depth_moved(top, bottom)

        # Update current viewer
        if self.plot_stack.currentIndex() == 0 and HAS_PYQTGRAPH:
            self._updating_depth = True
            self.interactive_log.set_depth_range(top, bottom)
            self._updating_depth = False
        else:
            self._update_classic_log()
            self._apply_zone_shading()      # the redraw cleared the bands

        self._sync_crossplot(top, bottom)

        self.depth_selection_changed.emit(top, bottom)

    def _sync_crossplot(self, top: float, base: float):
        """Point the crossplots at ``top``-``base`` when "Sync with Log Depth" is on.

        Called from every view change (Classic zoom, Interactive zoom and the
        depth boxes). The ``_updating_depth`` guard protects the depth widgets
        only, never this sync.
        """
        if not self.xplot_sync_check.isChecked():
            return
        self._set_xplot_boxes(top, base)
        if self.crossplots_open():
            self._xplot_timer.start()

    def _set_xplot_boxes(self, top: float, base: float):
        """The interval of the crossplots, in its boxes and as the two edges on the depth
        track of the log."""
        self._updating_xplot = True
        try:
            self.xplot_top_spin.setValue(top)
            self.xplot_bottom_spin.setValue(base)
        finally:
            self._updating_xplot = False
        self._interval_timer.start()

    def _show_xplot_interval(self):
        top, base = self.xplot_top_spin.value(), self.xplot_bottom_spin.value()
        if top < base:
            self.interactive_log.set_region(top, base)

    def _on_xplot_box_edited(self, _value=None):
        """An interval of its own: it no longer follows the log, which would replace it."""
        if self._updating_xplot or self._updating_depth:
            return
        self.xplot_sync_check.setChecked(False)
        self._show_xplot_interval()

    # ---- zone and vertical scale ----
    def _depth_moved(self, top: float, bottom: float, span: float = None):
        """The depths changed without the Zone or Vertical scale list: they show what fits.
        ``span``: the depths on the screen; while it is that of the chosen scale, the log was
        only moved along the well and the scale still holds."""
        self.zone_combo.follow(top, bottom)
        if (span is not None and self._scale_span and self.scale_combo.currentData()
                and abs(span - self._scale_span) < 0.002 * self._scale_span):
            return
        self.scale_combo.setCurrentIndex(0 if self.zone_combo.currentIndex() == 0 else -1)

    def show_zone(self, zone: str) -> bool:
        """Show the depths of ``zone`` of the active well; False when it has none here."""
        found = self.zone_combo.span_of(zone)
        if found is None:
            return False
        index, top, bottom = found
        self.zone_combo.setCurrentIndex(index)
        self._on_zone_chosen(top, bottom)
        return True

    def _on_zone_chosen(self, top: float, bottom: float):
        whole = self.zone_combo.currentIndex() == 0
        self.scale_combo.setCurrentIndex(0 if whole else -1)
        self._go_to(top, bottom)

    def _on_scale_chosen(self, index: int):
        ratio = self.scale_combo.itemData(index)
        low, high = self.top_spin.minimum(), self.top_spin.maximum()
        if high <= low:
            return
        if not ratio:
            self.zone_combo.setCurrentIndex(0)
            self._go_to(low, high)
            return
        span = self._track_height_inches() * ratio / 12.0
        self._scale_span = span
        # From the depth now at the top, moved up when the log ends before the screen does.
        start = max(low, min(self.top_spin.value(), high - span))
        self.zone_combo.set_custom()
        self._go_to(start, start + span, exact=True)

    def _hold_scale(self):
        """The log has another height: the chosen scale then shows more or fewer depths."""
        ratio = self.scale_combo.currentData()
        if (ratio and self._scale_span and self.is_interactive_mode() and self.isVisible()
                and self.can_draw()):
            span = self._track_height_inches() * ratio / 12.0
            if abs(span - self._scale_span) > 0.002 * self._scale_span:
                self._on_scale_chosen(self.scale_combo.currentIndex())

    def _track_height_inches(self) -> float:
        """The height of the depth axis on the screen, by the size the screen reports."""
        screen = self.screen()
        dpi = screen.physicalDotsPerInchY() if screen is not None else 0.0
        if not 40.0 <= dpi <= 400.0:            # a screen that reports no usable size
            dpi = float(self.logicalDpiY())
        if self.is_interactive_mode() and self.interactive_log.depth_track is not None:
            pixels = self.interactive_log.depth_track.getViewBox().height()
        else:
            axes = self.classic_log.figure.axes
            share = axes[0].get_position().height if axes else 0.8
            pixels = share * self.classic_log.canvas.height()
        return max(float(pixels), 50.0) / dpi

    def _go_to(self, top: float, bottom: float, exact: bool = False):
        """Show ``top``-``bottom`` in the log. ``exact``: without the small margin, and past
        the end of a log that is shorter, so that a scale is the scale."""
        self._set_depth_boxes(top, bottom)
        if self.is_interactive_mode():
            self._updating_depth = True
            try:
                self.interactive_log.set_depth_range(top, bottom, padding=0 if exact else None)
            finally:
                self._updating_depth = False
        elif self.can_draw():
            self._update_classic_log()
            axes = self.classic_log.figure.axes
            if exact and axes:
                self._classic_drawing = True
                try:
                    axes[0].set_ylim(bottom, top)
                    self.classic_log.canvas.draw_idle()
                finally:
                    self._classic_drawing = False
            self._apply_zone_shading()      # the redraw cleared the bands
        shown = self.top_spin.value(), self.bottom_spin.value()
        self._sync_crossplot(*shown)
        self.depth_selection_changed.emit(*shown)

    def _set_depth_boxes(self, top: float, bottom: float):
        """Show ``top``-``bottom`` in the depth boxes without re-plotting the log."""
        self._updating_depth = True
        try:
            self.top_spin.setValue(top)
            self.bottom_spin.setValue(bottom)
        finally:
            self._updating_depth = False

    def _on_interactive_depth_changed(self, top: float, bottom: float):
        """Handle depth changes from interactive viewer."""
        if self._updating_depth:
            return

        self._set_depth_boxes(top, bottom)
        # The boxes stop at the ends of the log: the whole log with the margin the view
        # leaves around it is still the whole log.
        self._depth_moved(self.top_spin.value(), self.bottom_spin.value(), bottom - top)
        self._sync_crossplot(top, bottom)

        self.depth_selection_changed.emit(top, bottom)

    def _on_region_selection_changed(self, top: float, bottom: float):
        """An edge on the depth track was dragged: the crossplots get that interval. The log
        itself has not moved, so its depth boxes, zone and scale stay, and the interval no
        longer follows the log."""
        if self._updating_depth:
            return
        self.xplot_sync_check.setChecked(False)
        self._interval_timer.stop()
        self._updating_xplot = True          # the edges are in the hand of the user
        try:
            self.xplot_top_spin.setValue(top)
            self.xplot_bottom_spin.setValue(bottom)
        finally:
            self._updating_xplot = False
        if self.crossplots_open():
            self._xplot_timer.start()

    def _on_classic_ylim_changed(self, axes):
        """Classic zoom, pan or home: follow the visible depth range."""
        if self._updating_depth or self._classic_drawing:
            return
        lo, hi = sorted(axes.get_ylim())
        if hi <= lo:
            return
        self._set_depth_boxes(lo, hi)
        top, bottom = self.top_spin.value(), self.bottom_spin.value()
        self._depth_moved(top, bottom, hi - lo)
        self._sync_crossplot(top, bottom)
        self.depth_selection_changed.emit(top, bottom)

    def _on_show_tops_changed(self, state: int):
        """Toggle formation tops overlay in whichever engine is showing."""
        if self.plot_stack.currentIndex() == 0 and HAS_PYQTGRAPH:
            if state and self.model.formation_tops:
                self.interactive_log.set_formation_tops(self.model.formation_tops)
            else:
                self.interactive_log.clear_formation_tops()
        elif self.can_draw():
            self._redraw_classic()

    def _on_show_zones_changed(self, _on: bool):
        """The bands lie over the log: the log itself is not drawn again for them."""
        if not self.can_draw():
            return
        if self.is_interactive_mode():
            self._apply_zone_shading()
        else:
            self._redraw_classic()

    def _on_show_hcpv_changed(self, state: int):
        """Toggle HCPV track visibility."""
        self._refresh_control_states()
        self._redraw_here()

    def _refresh_control_states(self):
        """Disable a control that cannot act, with a tooltip saying why."""
        results = self.model.results
        template, drawn = self.active_template(), self.can_draw()
        columns = [] if results is None else list(getattr(results, "columns", []))
        has_hcpv = any(str(c).startswith(("dHCPV", "HCPV")) for c in columns)
        has_tops = bool(self.model.formation_tops)

        self.show_tops_check.setEnabled(has_tops)
        self.show_tops_check.setToolTip(
            "Overlay the formation tops on the log" if has_tops
            else "No formation tops are loaded for this well")

        self.scale_combo.setEnabled(drawn)

        interactive = self.is_interactive_mode()
        only = "Only the Interactive plot engine has this (Advanced)"
        core = self.model.core_data
        has_core = core is not None and bool(core.porosity_col or core.perm_col)
        core_track = any(template.index_of(c) is not None for c in ("porosity", "resistivity"))
        self.core_check.setEnabled(has_core and core_track)
        self.core_check.setToolTip(
            f"{template.name} has no porosity or permeability track" if not core_track
            else "Draw the core plugs on the porosity and permeability tracks" if has_core
            else "No core porosity or permeability is loaded for this well")
        self.tracks_btn.setEnabled(interactive and drawn)
        self.tracks_btn.setToolTip(
            only if not interactive
            else "Choose the tracks and curves to show" if drawn
            else "Run the analysis first")
        self._name_tracks_button()

        hcpv_track = template.index_of("hcpv") is not None
        no_track = f"{template.name} has no HCPV track"
        self.show_hcpv_check.setEnabled(has_hcpv and hcpv_track)
        self.show_hcpv_check.setToolTip(
            no_track if not hcpv_track
            else "Show or hide the HCPV track" if has_hcpv
            else "The results have no HCPV curves yet - run the analysis first")

        mode_on = has_hcpv and hcpv_track and self.show_hcpv_check.isChecked()
        self.hcpv_mode_combo.setEnabled(mode_on)
        if mode_on:
            self.hcpv_mode_combo.setToolTip("Select HCPV display mode")
        elif not hcpv_track:
            self.hcpv_mode_combo.setToolTip(no_track)
        elif not has_hcpv:
            self.hcpv_mode_combo.setToolTip(
                "The results have no HCPV curves yet - run the analysis first")
        else:
            self.hcpv_mode_combo.setToolTip("Turn on HCPV Show to choose a mode")

    # ---- tracks and curves ----
    def _name_tracks_button(self):
        hidden = self.interactive_log.hidden_count() if self.is_interactive_mode() else 0
        self.tracks_btn.setText(
            f"Tracks && Curves ({hidden} hidden)" if hidden else "Tracks && Curves")

    def _on_visibility_changed(self):
        self._name_tracks_button()
        self._apply_zone_shading()          # the zone names go with the first track shown

    def _fill_tracks_menu(self):
        """A submenu for each track of the log: the track, then its curves."""
        log, menu = self.interactive_log, self.tracks_menu
        menu.clear()
        for submenu in menu.findChildren(CheckMenu):
            submenu.deleteLater()
        for track, title, shown, curves in log.track_listing():
            submenu = CheckMenu(title, menu)
            menu.addMenu(submenu)
            whole = submenu.addAction("Show track")
            whole.setCheckable(True)
            whole.setChecked(shown)
            whole.toggled.connect(lambda on, t=track: log.set_track_shown(t, on))
            if curves:
                submenu.addSeparator()
            for name, label, on in curves:
                action = submenu.addAction(label)
                action.setCheckable(True)
                action.setChecked(on)
                action.setEnabled(shown)
                whole.toggled.connect(action.setEnabled)
                action.toggled.connect(lambda on, n=name: log.set_curve_shown(n, on))
        menu.addSeparator()
        everything = menu.addAction("Show All")
        everything.setEnabled(log.hidden_count() > 0)
        everything.triggered.connect(log.show_all)

    # ---- core plugs ----
    def core_changed(self):
        """Core data were loaded for the active well: its plugs are drawn, the view stays."""
        self._refresh_control_states()
        self._update_core_points()

    def _core_points(self) -> dict:
        """The plugs of the active well with the log at their depths, matched as Diagnostics
        matches them (Core Matching)."""
        core, results = self.model.core_data, self.model.results
        if (core is None or not self.has_results() or not self.core_check.isChecked()
                or "DEPTH" not in results.columns):
            return {}
        columns = results.columns
        perm = next((c for c in ("PERM_TIMUR", "PERM_WR") if c in columns), None)
        logs = {"porosity": "PHIE" if "PHIE" in columns else None, "permeability": perm}
        values = {kind: results[c].to_numpy(dtype=float) if c else None
                  for kind, c in logs.items()}
        matched = core.get_matched_data(
            results["DEPTH"].to_numpy(dtype=float), log_phie=values["porosity"],
            log_perm=values["permeability"], max_dist_ft=self.model.core_max_dist)
        points = {}
        for kind, column, log_column in (("porosity", "CORE_POROSITY", "LOG_PHIE"),
                                         ("permeability", "CORE_PERM", "LOG_PERM")):
            if column not in matched.columns or "DEPTH" not in matched.columns:
                continue
            rows = matched[matched[column].notna() & matched["DEPTH"].notna()]
            log = (rows[log_column].to_numpy(dtype=float) if log_column in rows.columns
                   else np.full(len(rows), np.nan))
            points[kind] = (rows["DEPTH"].to_numpy(dtype=float),
                            rows[column].to_numpy(dtype=float), log, logs[kind])
        return points

    def _update_core_points(self):
        if self.is_interactive_mode():
            self.interactive_log.set_core_points(self._core_points())
            self._name_tracks_button()
        elif self.can_draw():
            self._redraw_classic()

    def _on_hcpv_mode_changed(self, index: int):
        """Handle HCPV mode change."""
        self._redraw_here()

    def _get_hcpv_curve_config(self, columns: list) -> list:
        """Get HCPV curve configuration based on selected mode."""
        if not self.show_hcpv_check.isChecked():
            return []

        mode = self.hcpv_mode_combo.currentText()

        if mode == "Net Pay":
            curves = []
            if "dHCPV_NET_PAY" in columns:
                curves.append(
                    (
                        "dHCPV_NET_PAY",
                        get_plot_color("dHCPV_NET_PAY"),
                        False,
                        None,
                    )
                )
            if "HCPV_CUM_NET_PAY" in columns:
                curves.append(
                    (
                        "HCPV_CUM_NET_PAY",
                        get_plot_color("HCPV_CUM_NET_PAY"),
                        False,
                        None,
                    )
                )
            return curves

        elif mode == "Net Reservoir":
            curves = []
            if "dHCPV_NET_RES" in columns:
                curves.append(
                    (
                        "dHCPV_NET_RES",
                        get_plot_color("dHCPV_NET_RES"),
                        False,
                        None,
                    )
                )
            if "HCPV_CUM_NET_RES" in columns:
                curves.append(
                    (
                        "HCPV_CUM_NET_RES",
                        get_plot_color("HCPV_CUM_NET_RES"),
                        False,
                        None,
                    )
                )
            return curves

        elif mode == "Gross":
            curves = []
            if "dHCPV" in columns:
                curves.append(("dHCPV", get_plot_color("dHCPV"), False, None))
            if "HCPV_CUM" in columns:
                curves.append(
                    ("HCPV_CUM", get_plot_color("HCPV_CUM"), False, None)
                )
            return curves

        else:  # Fraction Only
            if "HCPV_FRAC" in columns:
                return [
                    (
                        "HCPV_FRAC",
                        get_plot_color("HCPV_FRAC"),
                        False,
                        (0, 0.5),
                    )
                ]
            return []

    def _update_plot(self):
        """Update the current plot engine with data."""
        if self.plot_stack.currentIndex() == 0 and HAS_PYQTGRAPH:
            self._update_interactive_log()
        else:
            self._update_classic_log()
        self._apply_zone_shading()

    # ---- drawn again at the depths on the screen ----
    def _redraw_here(self):
        """Other curves, the same depths: the log is drawn again where it is."""
        if not self.can_draw():
            return
        if not self.is_interactive_mode():
            self._redraw_classic()
            return
        whole = self._whole_log_shown()
        low, high = self.interactive_log.depth_track.getViewBox().viewRange()[1]
        self._update_plot()
        if not whole:
            self._updating_depth = True
            try:
                self.interactive_log.set_depth_range(low, high, padding=0)
            finally:
                self._updating_depth = False

    def _redraw_classic(self):
        """Draw the Classic log again with the depths it shows, which can reach past the end
        of a log shorter than the chosen scale."""
        axes = self.classic_log.figure.axes
        limits = axes[0].get_ylim() if axes else None
        self._update_classic_log()
        axes = self.classic_log.figure.axes
        if limits and axes:
            self._classic_drawing = True
            try:
                axes[0].set_ylim(limits)
            finally:
                self._classic_drawing = False
            self.classic_log.canvas.draw_idle()
        self._apply_zone_shading()          # the redraw cleared the bands

    def _whole_log_shown(self) -> bool:
        return self.zone_combo.currentIndex() == 0 and not self.scale_combo.currentData()

    def _return_to_depths(self):
        """After a change of engine: the chosen scale, or the depths in the boxes."""
        if self.scale_combo.currentData():
            self._on_scale_chosen(self.scale_combo.currentIndex())
        elif self.is_interactive_mode() and not self._whole_log_shown():
            self._go_to(self.top_spin.value(), self.bottom_spin.value())

    # ---- zone shading ----
    def _zone_spans(self) -> list:
        """[(zone, top, bottom)] of the active well."""
        return [span for span in current_zone_spans(
                    self._source_frame(), self.model.formation_tops) if span[0] != UNZONED]

    def _clear_zone_items(self):
        plots = getattr(self.interactive_log, "plot_widgets", None) or []
        for plot, item in getattr(self, "_zone_items", []):
            try:
                plot.removeItem(item)
            except Exception:
                pass
        self._zone_items = []
        return plots

    def _apply_zone_shading(self):
        """Draw (or remove) zone shading on whichever log viewer is showing."""
        interactive = self.plot_stack.currentIndex() == 0 and HAS_PYQTGRAPH
        plots = self._clear_zone_items()
        if not self.show_zones_check.isChecked() or not self.can_draw():
            return
        spans = self._zone_spans()
        if not spans:
            return
        chrome = get_plot_chrome()
        if interactive:
            from PyQt6.QtGui import QColor
            import pyqtgraph as pg

            fill = QColor(chrome["text"])
            fill.setAlpha(22)
            for i, (name, top, bottom) in enumerate(spans):
                if i % 2:
                    continue
                for plot in plots:
                    region = pg.LinearRegionItem(
                        values=(top, bottom), orientation="horizontal",
                        brush=fill, movable=False)
                    for line in region.lines:
                        line.setPen(pg.mkPen(None))
                    region.setZValue(-20)
                    plot.addItem(region, ignoreBounds=True)
                    self._zone_items.append((plot, region))
            for name, top, bottom in spans:
                if plots:
                    plot = self.interactive_log.names_track()
                    label = pg.TextItem(name, color=chrome["text"], anchor=(1, 0))
                    label.setPos(plot.getViewBox().viewRange()[0][1], top)
                    plot.addItem(label, ignoreBounds=True)
                    self._zone_items.append((plot, label))
        else:
            axes = self.classic_log.figure.axes
            if not axes:
                return
            self._classic_drawing = True
            limits = [ax.get_ylim() for ax in axes]
            for i, (name, top, bottom) in enumerate(spans):
                if i % 2 == 0:
                    for ax in axes:
                        ax.axhspan(top, bottom, facecolor=chrome["text"],
                                   alpha=0.08, edgecolor="none", zorder=0)
                axes[0].text(0.98, top, name, fontsize=6, color=chrome["text"],
                             ha="right", va="top",
                             transform=axes[0].get_yaxis_transform())
            for ax, lim in zip(axes, limits):
                ax.set_ylim(lim)
            self._classic_drawing = False
            self.classic_log.canvas.draw()

    def _rock_type_options(self) -> tuple:
        """(margin_min, number of rock types) for the Rock Type track."""
        from modules.rock_typing import DEFAULT_SETTINGS

        defs = getattr(self.model.project, "rock_types", None) or {}
        margin_min = (defs.get("settings") or {}).get(
            "margin_min", DEFAULT_SETTINGS["margin_min"])
        counts = [int(s.get("n_rt", 0)) for s in (defs.get("sets") or {}).values()]
        return float(margin_min), (max(counts) if counts else None)

    def _display_results(self):
        """The frame both views draw: the results with the mapped GR, RT, NPHI and RHOB under
        their standard names, plus the well's interpreted-property predictions (drawn beside
        the run's own curves, never written to the results)."""
        from modules.ml.provenance import with_property_columns
        from ui.widgets.track_specs import with_standard_names
        return with_property_columns(
            self.model.active_well,
            with_standard_names(self.model.results, self.model.curve_mapping))

    def _template_frame(self):
        """The frame a template is drawn from: the results, or the loaded logs before a run,
        with the curves the template asks for under their common names."""
        from services.log_curves import with_template_curves
        from ui.widgets.track_specs import with_standard_names

        frame = (self._display_results() if self.has_results() else
                 with_standard_names(self.model.las_data, self.model.curve_mapping))
        names = self.template.curve_names()
        return with_template_curves(frame, self.model.active_well, names) if names else frame

    def _update_interactive_log(self):
        """Update interactive pyqtgraph viewer."""
        if self.can_draw():
            self._draw_or_fall_back(self._draw_template)

    def _draw_or_fall_back(self, draw):
        """``draw()``; a template that cannot be drawn gives way to Standard Evaluation, with a
        warning."""
        try:
            draw()
        except Exception as error:
            if self.template.id == tt.STANDARD.id:
                raise
            logger.exception("The log template %s could not be drawn", self.template.name)
            name, self.template = self.template.name, tt.STANDARD
            self._show_template_choice()
            self._report_problem(f"The log template {name} could not be drawn ({error}). "
                                 "The log shows Standard Evaluation.")
            if not self.has_results():
                self.reset_ui()
                return
            self._refresh_control_states()
            draw()

    def _draw_template(self):
        log = self.interactive_log
        log.rt_margin_min, log.rt_count = self._rock_type_options()
        log.set_template(self.template)
        frame = self._template_frame()
        columns = frame.columns.tolist()
        config = log.template_curve_config(columns)
        hcpv_track = self.template.index_of("hcpv")
        if hcpv_track is not None:
            config[hcpv_track] = self._get_hcpv_curve_config(columns)     # empty if unchecked
        log.plot_curves(frame, config)

        # Add formation tops if enabled
        if self.show_tops_check.isChecked() and self.model.formation_tops:
            self.interactive_log.set_formation_tops(self.model.formation_tops)
        else:
            self.interactive_log.clear_formation_tops()
        self._update_core_points()
        self._show_xplot_interval()

    def _update_classic_log(self):
        """Update classic matplotlib viewer."""
        if self.can_draw():
            self._draw_or_fall_back(self._draw_classic)

    def _draw_classic_template(self, depth_range, formation_tops):
        from ui.widgets.classic_template import draw_template

        frame = self._template_frame()
        columns = frame.columns.tolist()
        config = self.interactive_log.template_curve_config(columns, self.template)
        hcpv_track = self.template.index_of("hcpv")
        if hcpv_track is not None:
            config[hcpv_track] = self._get_hcpv_curve_config(columns)
        margin_min, rt_count = self._rock_type_options()
        self._classic_drawing = True
        try:
            draw_template(self.classic_log, frame, self.template, config,
                          depth_range=depth_range, formation_tops=formation_tops,
                          rt_margin_min=margin_min, rt_count=rt_count,
                          core_points=self._core_points())
            axes = self.classic_log.figure.axes
            if axes:
                axes[0].callbacks.connect("ylim_changed", self._on_classic_ylim_changed)
        finally:
            self._classic_drawing = False

    def _draw_classic(self):
        top = self.top_spin.value()
        bottom = self.bottom_spin.value()

        # Get formation tops if checkbox enabled
        formation_tops = None
        if self.show_tops_check.isChecked() and self.model.formation_tops:
            formation_tops = self.model.formation_tops

        if self.template.id != tt.STANDARD.id:
            self._draw_classic_template((top, bottom) if top < bottom else None, formation_tops)
            return

        # Same HCPV show and mode as the interactive engine
        hcpv_curves = self._get_hcpv_curve_config(self.model.results.columns.tolist())

        margin_min, rt_count = self._rock_type_options()
        rt_curve = (self.model.curve_mapping or {}).get("RT") or "RT"
        results = self._display_results()
        core_points = self._core_points()
        self._classic_drawing = True
        try:
            if top < bottom:
                self.classic_log.plot_petrophysics_summary(
                    results,
                    depth_range=(top, bottom),
                    formation_tops=formation_tops,
                    hcpv_curves=hcpv_curves,
                    rt_margin_min=margin_min,
                    rt_count=rt_count,
                    rt_curve=rt_curve,
                    core_points=core_points,
                )
            else:
                self.classic_log.plot_petrophysics_summary(
                    results,
                    formation_tops=formation_tops,
                    hcpv_curves=hcpv_curves,
                    rt_margin_min=margin_min,
                    rt_count=rt_count,
                    rt_curve=rt_curve,
                    core_points=core_points,
                )
            axes = self.classic_log.figure.axes
            if axes:
                axes[0].callbacks.connect("ylim_changed", self._on_classic_ylim_changed)
        finally:
            self._classic_drawing = False

    def update_display(self):
        """Draw the log of the active well: its results, or the loaded curves before a run."""
        if not self.can_draw():
            self.reset_ui()
            return

        self.placeholder.set_reason("")
        QTimer.singleShot(0, self._fit_plot_height)

        results = self._source_frame()

        # Update depth range from data
        if "DEPTH" in results.columns:
            depth_min = float(results["DEPTH"].min())
            depth_max = float(results["DEPTH"].max())

            self._updating_depth = True
            self.top_spin.setRange(depth_min, depth_max)
            self.bottom_spin.setRange(depth_min, depth_max)
            self.top_spin.setValue(depth_min)
            self.bottom_spin.setValue(depth_max)

            # Also set crossplot depth range
            self.xplot_top_spin.setRange(depth_min, depth_max)
            self.xplot_bottom_spin.setRange(depth_min, depth_max)
            self.xplot_top_spin.setValue(depth_min)
            self.xplot_bottom_spin.setValue(depth_max)
            self._updating_depth = False
            self.zone_combo.set_spans(
                current_zone_spans(results, self.model.formation_tops), depth_min, depth_max)
            self.zone_combo.setCurrentIndex(0)
            self.scale_combo.setCurrentIndex(0)

        # Update current plot engine
        self._refresh_control_states()
        self._update_plot()
        self.template_changed.emit()        # the Track Editor offers the curves of this well

        if not self.has_results():
            self.nd_crossplot.clear()       # the crossplots are made of results
            self.pk_crossplot.clear()
        elif self.crossplots_open():
            self._update_crossplots()

    def _update_crossplots(self):
        """Update crossplots with depth filtering."""
        if not self.model.calculated or self.model.results is None:
            return

        results = self.model.results

        # Get depth range from crossplot controls
        top = self.xplot_top_spin.value()
        bottom = self.xplot_bottom_spin.value()

        # Filter data by depth
        if "DEPTH" in results.columns and bottom > top:
            mask = (results["DEPTH"] >= top) & (results["DEPTH"] <= bottom)
            filtered = results[mask]
        else:
            filtered = results

        # Check if we have data after filtering
        if len(filtered) == 0:
            return

        # Neutron-Density crossplot (use raw NPHI and RHOB if available)
        if "NPHI" in filtered.columns and "RHOB" in filtered.columns:
            # Standard N-D crossplot with raw logs
            self.nd_crossplot.plot_neutron_density(
                nphi=filtered["NPHI"],
                rhob=filtered["RHOB"],
                color_data=filtered.get("VSH"),
                colorbar_label="Vsh",
                title=f"N-D Crossplot ({top:.0f}-{bottom:.0f} ft)",
            )
        elif "PHIE_N" in filtered.columns and "PHIE_D" in filtered.columns:
            # Porosity-derived crossplot - PHIE_N vs PHIE_D
            self.nd_crossplot.plot_crossplot(
                filtered["PHIE_N"],
                filtered["PHIE_D"],
                color_data=filtered.get("VSH"),
                x_label="PHIE_N (v/v)",
                y_label="PHIE_D (v/v)",
                title=f"N-D Porosity ({top:.0f}-{bottom:.0f} ft)",
                colorbar_label="Vsh",
                x_range=(0, 0.45),  # Porosity range
                y_range=(0, 0.45),  # Porosity range
                grid_style="both",
            )
        elif "PHIN" in filtered.columns and "PHID" in filtered.columns:
            # Alternative column names
            self.nd_crossplot.plot_crossplot(
                filtered["PHIN"],
                filtered["PHID"],
                color_data=filtered.get("VSH"),
                x_label="PHIN (v/v)",
                y_label="PHID (v/v)",
                title=f"N-D Porosity ({top:.0f}-{bottom:.0f} ft)",
                colorbar_label="Vsh",
                x_range=(0, 0.45),
                y_range=(0, 0.45),
                grid_style="both",
            )

        # Porosity-Permeability crossplot
        if "PHIE" in filtered.columns and "PERM_TIMUR" in filtered.columns:
            self.pk_crossplot.plot_porosity_perm(
                phie=filtered["PHIE"],
                perm=filtered["PERM_TIMUR"],
                color_data=filtered.get("VSH"),
                colorbar_label="Vsh",
                title=f"Phi-K ({top:.0f}-{bottom:.0f} ft)",
            )
        elif "PHIE" in filtered.columns and "PERM_WR" in filtered.columns:
            self.pk_crossplot.plot_porosity_perm(
                phie=filtered["PHIE"],
                perm=filtered["PERM_WR"],
                color_data=filtered.get("VSH"),
                colorbar_label="Vsh",
                title=f"Phi-K WR ({top:.0f}-{bottom:.0f} ft)",
            )

    def get_current_depth_window(self) -> tuple:
        """Get the current depth selection for export."""
        return (self.top_spin.value(), self.bottom_spin.value())

    def is_interactive_mode(self) -> bool:
        """Check if interactive mode is active."""
        return HAS_PYQTGRAPH and self.plot_stack.currentIndex() == 0

    def reset_ui(self):
        """Reset UI to fresh state for New Project."""
        # Reset the depth boxes: nobody moved the log or chose an interval, so neither is drawn
        # again and "Sync with Log Depth" stays as the user left it. The range first: the box
        # would stop at the top of the old well.
        self._updating_depth = self._updating_xplot = True
        try:
            for spin in (self.top_spin, self.bottom_spin,
                         self.xplot_top_spin, self.xplot_bottom_spin):
                spin.setRange(0, 100000)
                spin.setValue(0)
        finally:
            self._updating_depth = self._updating_xplot = False

        # Clear interactive log if available
        if hasattr(self, "interactive_log") and self.interactive_log:
            self.interactive_log.clear()

        # Clear classic matplotlib plot
        if hasattr(self, "classic_log") and self.classic_log:
            self.classic_log.clear()

        # Clear crossplots
        if hasattr(self, "nd_crossplot"):
            self.nd_crossplot.clear()
        if hasattr(self, "pk_crossplot"):
            self.pk_crossplot.clear()

        # Nothing of the old well is redrawn later or remembered
        self._xplot_timer.stop()
        self._interval_timer.stop()
        self._scale_span = None
        self._clear_zone_items()
        self.zone_combo.set_spans([], 0.0, 0.0)
        self.zone_combo.setCurrentIndex(0)
        self.scale_combo.setCurrentIndex(0)

        # Show placeholder
        self._say_why_empty()
        self._refresh_control_states()

    def _say_why_empty(self):
        """What to do to see the log, with a link to the template that needs no run."""
        name = self.active_template().name
        if self.model.las_data is None:
            self.placeholder.set_reason("Load a LAS file to view its log.")
        else:
            self.placeholder.set_reason(
                f"Run the analysis to view {name}. Raw Triple-Combo shows the loaded curves now.",
                "Open Raw Triple-Combo", tt.RAW.id)
        QTimer.singleShot(0, self._fit_plot_height)
