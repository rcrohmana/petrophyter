"""
LRLC Workbench tab for Petrophyter PyQt
Opt-in low-resistivity low-contrast (LRLC) analysis: screening, diagnosis (zone causes,
Thomas-Stieber, Pickett, Buckles), remediation (a list of the Rt and saturation corrections
and the selected one's settings, ui/widgets/lrlc_remediation.py), validation (pay before and after). The tab writes only LRLC settings through LrlcService
and asks for a stale re-check (stale_requested); it never runs the analysis.
"""

import logging

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from modules.lrlc.config import (
    AUX_ROLES, LRLC_DEFAULTS, SWIRR_COLUMNS, WELL_ONLY_KEYS, resolve_lrlc, resolve_lrlc_sources)
from modules.lrlc.l2 import zone_active
from modules.lrlc.methods import METHOD_TEXT
from modules.lrlc.screening import CRITERIA
from modules.param_scopes import normalize_zone
from services.lrlc_service import LrlcService as svc
from themes.helpers import set_status
from ..widgets.lrlc_buckles import BucklesPanel
from ..widgets.lrlc_common import fmt as _fmt
from ..widgets.lrlc_common import item as _item
from ..widgets.lrlc_common import make_table as _table
from ..widgets.lrlc_common import note as _note
from ..widgets.lrlc_common import scroll_area as _scroll
from ..widgets.lrlc_diagnosis import ThomasStieberPanel, ZonesPanel
from ..widgets.lrlc_elastic_section import ElasticSection
from ..widgets.lrlc_pickett import PickettPanel
from ..widgets.lrlc_remediation import RemediationForm
from ..widgets.lrlc_validation import ValidationPanel
from ..widgets.lrlc_methods_panel import LrlcMethodsPanel
from ..widgets.method_box import MethodReferenceBox
from .rock_typing_tab import fit_table_height
from ui.widgets.fold_section import FoldSection
from ui.widgets.reason_line import ReasonLine
from ui.widgets.section import SectionBox, section_label, subsection_label
from ui.widgets.status_dot import dot_pixmap

logger = logging.getLogger(__name__)

PANELS = ("screening", "diagnosis", "remediation", "validation", "methods")
DIAGNOSIS_SECTIONS = ("zones", "thomas_stieber", "pickett", "buckles")
SCREENING_SECTIONS = ("rt_cutoff", "curves", "elastic")
REMEDIATION_SECTIONS = ("rt_source", "decon", "laminated", "pyrite", "clay", "sw_basis",
                        "variable_mn", "invasion")
PANEL_TITLES = {"screening": "Screening", "diagnosis": "Diagnosis",
                "remediation": "Remediation", "validation": "Validation",
                "methods": "Methods"}

# The work in its order: each of these panels is a numbered step with a status dot. Methods
# is the reference and is not a step.
STEP_PANELS = ("screening", "diagnosis", "remediation", "validation")
STEP_DOTS = {"done": "success", "attention": "warning", "todo": "off"}
STEP_TIPS = {"done": "Done", "attention": "Needs a run", "todo": "To do"}
DIAGNOSE_TEXT = "Diagnose the cause of each zone on Run"
DIAGNOSE_TIP = ("Adds the Thomas-Stieber laminar shale volume and the cause of the low "
                "resistivity of each zone to a run. It changes no Sw and no pay. Where a well "
                "has no Thomas-Stieber end-points yet, the proposed ones are written for it.")


def panel_tab_text(name: str) -> str:
    """The tab text of a panel: its number first when it is a step."""
    title = PANEL_TITLES[name]
    return f"{STEP_PANELS.index(name) + 1}  {title}" if name in STEP_PANELS else title


SCOPES = (("project_default", "Project default", "project", False),
          ("project_zone", "Project zone", "project", True),
          ("well_default", "Well default", "well", False),
          ("well_zone", "Well zone", "well", True))

CONTROLS_MIN_WIDTH = 320
CONTROLS_MAX_WIDTH = 380
ALL_ZONES = "All zones"
AUTO_KEY = "__auto__"
NONE_KEY = "__none__"
CUT_NONE = 0.04          # cut_sw_target spin minimum: shows "zone Sw cutoff" (None)

# (key, label, kind, lo, hi, decimals, step)
PARAM_ROWS = (
    ("screen_rt_max", "Rt maximum (ohm.m)", "float", 0.2, 100.0, 2, 0.5),
    ("screen_contrast_max", "Rt / Rsh contrast maximum", "float", 0.5, 50.0, 2, 0.5),
    ("screen_min_score", "Minimum criteria met (of 6)", "int", 3, 6, 0, 1),
    ("cut_sw_target", "Rt cutoff Sw target", "cut", CUT_NONE, 0.95, 2, 0.05),
    ("movable_tol", "Movable water tolerance", "float", 0.0, 0.30, 2, 0.01),
)

SCREEN_COLUMNS = ("Zone", "Samples", "Candidate (ft)", "Candidate, not pay (ft)",
                  "% of net reservoir", "Avg PHIE", "Avg VSH", "Avg Sw", "Avg Rt", "Rt cutoff")
CUT_COLUMNS = ("Zone", "Sw target", "Rt cutoff (ohm.m)", "Basis", "Samples")

RUN_FIRST = "Run the analysis first"


class LrlcTab(QWidget):
    """LRLC Workbench: Screening, Diagnosis, Remediation, Validation. The screening is always
    on (v2.1): it adds diagnostic columns to a run and changes no result by itself."""

    stale_requested = pyqtSignal(list)   # well keys to re-check for staleness
    run_all_requested = pyqtSignal()     # "Run All Wells" in the guidance
    zone_changed = pyqtSignal(object)    # header zone selector: a zone name or None (all zones)
    guard_toggled = pyqtSignal(bool)     # the shoulder-bed guard was switched here
    navigate_requested = pyqtSignal(str)  # a page of the Parameters window, e.g. "params.sat"

    def __init__(self, model, parent=None):
        super().__init__(parent)
        self.model = model
        self._updating = False
        self._scope = "project_default"
        self._batch_running = False
        self._endpoint_note = ""
        self._setup_ui()
        self.pickett_panel = PickettPanel()
        self.buckles_panel = BucklesPanel()
        self.set_diagnosis_pages(_scroll(self.pickett_panel), _scroll(self.buckles_panel))
        self.pickett_panel.stale_requested.connect(self.stale_requested.emit)
        self.zones_panel.zone_selected.connect(self.select_zone)
        self.zones_panel.prepare_requested.connect(self._on_prepare_remedy)
        self.ts_panel.prepare_requested.connect(self._on_prepare_endpoints)
        self.ts_panel.zone_selected.connect(self.select_zone)
        self.remediation_form.stale_requested.connect(self.stale_requested.emit)
        self.remediation_form.navigate_requested.connect(self.navigate_requested.emit)
        self.remediation_form.guard_changed.connect(self.guard_toggled.emit)
        self.remediation_form.panel_requested.connect(
            lambda name, section: self.show_panel(name, section or None))
        self.remediation_form.manual_provider = self._manual_wet_boxes
        self._method_origin = None       # (panel, section, scroll) a strip opened Methods from
        self.methods_panel.back_requested.connect(self._on_methods_back)
        self.panels.currentChanged.connect(self._on_panel_changed)
        self.zone_changed.connect(lambda _z: self._render_zone_views())
        self.update_display()
        for signal in (model.analysis_complete, model.project.well_updated,
                       model.project.active_well_changed):
            signal.connect(self._render_guidance)

    # ------------------------------------------------------------------ UI
    def _setup_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self._build_content())

    def _build_content(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.addLayout(self._build_header())
        self.guide = ReasonLine()
        self.guide.label.setObjectName("GuideLine")
        self.guide.link_activated.connect(self._on_guide_link)
        v.addWidget(self.guide)
        self.panels = QTabWidget()
        self.panels.setIconSize(QSize(8, 8))
        self.panels.addTab(self._build_screening(), panel_tab_text("screening"))
        self.panels.addTab(self._build_diagnosis(), panel_tab_text("diagnosis"))
        self.panels.addTab(self._build_remediation(), panel_tab_text("remediation"))
        self.panels.addTab(self._build_validation(), panel_tab_text("validation"))
        self.methods_panel = LrlcMethodsPanel()
        self.panels.addTab(self.methods_panel, panel_tab_text("methods"))
        v.addWidget(self.panels, 1)
        return page

    def _build_header(self) -> QHBoxLayout:
        row = QHBoxLayout()
        self.well_label = subsection_label()
        row.addWidget(self.well_label)
        row.addWidget(QLabel("Zone"))
        self.zone_combo = QComboBox()
        self.zone_combo.setMinimumWidth(140)
        self.zone_combo.addItem(ALL_ZONES, None)
        self.zone_combo.currentIndexChanged.connect(self._on_zone_changed)
        row.addWidget(self.zone_combo)
        self.status_label = QLabel("")
        set_status(self.status_label, "muted")
        row.addWidget(self.status_label, 1)
        self.guidance_label = QLabel("")
        set_status(self.guidance_label, "warning")
        self.guidance_label.setVisible(False)
        row.addWidget(self.guidance_label)
        self.run_all_button = QPushButton("Run All Wells")
        self.run_all_button.setToolTip("Out of date: run the analysis for every well.")
        self.run_all_button.setVisible(False)
        self.run_all_button.clicked.connect(self.run_all_requested.emit)
        row.addWidget(self.run_all_button)
        return row

    # ---- screening panel
    def _build_screening(self) -> QWidget:
        """The result of the step first and at full width (the candidates), then what tunes
        it: the settings on the left, the two optional overlays on the right."""
        self.page_scroll_widget = QWidget()
        root = QVBoxLayout(self.page_scroll_widget)
        content = self._build_screening_content()
        root.addWidget(self.candidates_block)
        lower = QHBoxLayout()
        lower.addWidget(self._build_screening_controls(), 0, Qt.AlignmentFlag.AlignTop)
        lower.addWidget(content, 1, Qt.AlignmentFlag.AlignTop)
        root.addLayout(lower)
        root.addStretch(1)
        self.page_scroll = _scroll(self.page_scroll_widget)
        return self.page_scroll

    def _build_screening_controls(self) -> QWidget:
        panel = QWidget()
        panel.setMinimumWidth(CONTROLS_MIN_WIDTH)
        panel.setMaximumWidth(CONTROLS_MAX_WIDTH)
        v = QVBoxLayout(panel)
        v.setContentsMargins(0, 0, 0, 0)

        def section(text):
            v.addWidget(section_label(text))

        section("Scope")
        self.scope_buttons = {}
        group = QButtonGroup(self)
        for key, text, _level, _zone in SCOPES:
            radio = QRadioButton(text)
            group.addButton(radio)
            self.scope_buttons[key] = radio
            v.addWidget(radio)
        self.scope_buttons[self._scope].setChecked(True)
        for key, radio in self.scope_buttons.items():
            radio.toggled.connect(lambda on, k=key: on and self._on_scope_changed(k))
        self.scope_zone_combo = QComboBox()
        self.scope_zone_combo.currentIndexChanged.connect(self._on_scope_zone_changed)
        v.addWidget(self.scope_zone_combo)
        self.scope_reason = ReasonLine()          # why Set here / Inherit are disabled
        self.scope_reason.link_activated.connect(self._on_guide_link)
        v.addWidget(self.scope_reason)

        section("Screening parameters")
        self.param_widgets = {}
        for key, text, kind, lo, hi, decimals, step in PARAM_ROWS:
            v.addWidget(QLabel(text))
            line = QHBoxLayout()
            if kind == "int":
                spin = QSpinBox()
                spin.setRange(int(lo), int(hi))
            else:
                spin = QDoubleSpinBox()
                spin.setRange(lo, hi)
                spin.setDecimals(decimals)
                spin.setSingleStep(step)
                if kind == "cut":
                    spin.setSpecialValueText("zone Sw cutoff")
            set_btn = QPushButton("Set here")
            inherit_btn = QPushButton("Inherit")
            line.addWidget(spin, 1)
            line.addWidget(set_btn)
            line.addWidget(inherit_btn)
            v.addLayout(line)
            source = _note("")
            v.addWidget(source)
            set_btn.clicked.connect(lambda _=False, k=key: self._on_set_here(k))
            inherit_btn.clicked.connect(lambda _=False, k=key: self._on_inherit(k))
            self.param_widgets[key] = {"spin": spin, "source": source, "set": set_btn,
                                       "inherit": inherit_btn, "kind": kind}
        self.cutoffs_label = _note("")
        self.cutoffs_link = QPushButton("Open Cutoffs")
        self.cutoffs_link.setProperty("variant", "link")
        self.cutoffs_link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cutoffs_link.clicked.connect(lambda: self.navigate_requested.emit("params.cutoffs"))
        cutoffs_row = QHBoxLayout()
        cutoffs_row.addWidget(self.cutoffs_label, 1)
        cutoffs_row.addWidget(self.cutoffs_link, 0, Qt.AlignmentFlag.AlignTop)
        v.addLayout(cutoffs_row)

        # The settings that are seldom changed fold away; the header counts what differs from
        # the defaults and the section opens by itself then, so no setting is hidden.
        self.indicators_fold = FoldSection("Indicators")
        iv = self.indicators_fold.body_layout
        self.use_gas_check = QCheckBox("Use the gas flag as a hydrocarbon indicator")
        self.use_rs_check = QCheckBox("Use deep / shallow resistivity separation")
        iv.addWidget(self.use_gas_check)
        iv.addWidget(self.use_rs_check)
        self.use_gas_check.toggled.connect(
            lambda on: self._on_setting("screening", "use_gas_flag", bool(on)))
        self.use_rs_check.toggled.connect(
            lambda on: self._on_setting("screening", "use_rs", bool(on)))
        iv.addWidget(QLabel("Swirr column for the movable-water flag"))
        self.swirr_combo = QComboBox()
        for name in SWIRR_COLUMNS:
            self.swirr_combo.addItem(name, name)
        self.swirr_combo.currentIndexChanged.connect(
            lambda _i: self._on_setting("movable", "swirr_column", self.swirr_combo.currentData()))
        iv.addWidget(self.swirr_combo)
        v.addWidget(self.indicators_fold)

        self.curves_group = FoldSection("Curves")
        grid = QGridLayout()
        self.curves_group.body_layout.addLayout(grid)
        self.curve_combos = {}
        for i, role in enumerate(AUX_ROLES):
            grid.addWidget(QLabel(role), i, 0)
            combo = QComboBox()
            combo.currentIndexChanged.connect(lambda _i, r=role: self._on_curve_changed(r))
            self.curve_combos[role] = combo
            grid.addWidget(combo, i, 1)
        v.addWidget(self.curves_group)
        v.addStretch(1)
        return panel

    def _build_screening_content(self) -> QWidget:
        content = QWidget()
        cl = QVBoxLayout(content)
        cl.setContentsMargins(0, 0, 0, 0)

        self.candidates_block = QWidget()
        bl = QVBoxLayout(self.candidates_block)
        bl.setContentsMargins(0, 0, 0, 0)
        group = SectionBox("Screening candidates (last run)")
        gl = QVBoxLayout(group)
        self.candidate_note = _note("")
        gl.addWidget(self.candidate_note)
        self.candidate_table = _table(SCREEN_COLUMNS)
        gl.addWidget(self.candidate_table)
        bl.addWidget(group)
        self.score_note = _note("")
        gl.addWidget(self.score_note)
        self.screening_box = MethodReferenceBox(compact=True)
        self.screening_box.set_method(METHOD_TEXT["screening"])
        bl.addWidget(self.screening_box)

        self.rt_cutoff_group = SectionBox("Rt cutoff overlay")
        rl = QVBoxLayout(self.rt_cutoff_group)
        self.rt_cut_check = QCheckBox("Compute the Rt cutoff (RT_CUT) on Run")
        self.rt_cut_check.setToolTip(
            "Adds RT_CUT, the Rt at which the primary Sw model returns the Sw target. "
            "An overlay only: it changes no Sw, flag or pay.")
        self.rt_cut_check.toggled.connect(
            lambda on: self._on_setting("rt_cutoff", "enabled", bool(on)))
        rl.addWidget(self.rt_cut_check)
        self.cut_note = _note("")
        rl.addWidget(self.cut_note)
        self.cut_table = _table(CUT_COLUMNS)
        rl.addWidget(self.cut_table)
        cl.addWidget(self.rt_cutoff_group)
        self.rt_cutoff_box = MethodReferenceBox(compact=True)
        self.rt_cutoff_box.set_method(METHOD_TEXT["rt_cutoff"])
        cl.addWidget(self.rt_cutoff_box)
        self.elastic_section = ElasticSection()
        self.elastic_section.enable_check.toggled.connect(
            lambda on: self._on_setting("elastic", "enabled", bool(on)))
        self.elastic_section.set_here_requested.connect(self._on_elastic_set_here)
        self.elastic_section.inherit_requested.connect(self._on_elastic_inherit)
        self.elastic_section.curves_requested.connect(
            lambda: self.show_panel("screening", "curves"))
        self.elastic_section.navigate_requested.connect(self.navigate_requested.emit)
        cl.addWidget(self.elastic_section)
        cl.addStretch(1)
        return content

    # ---- diagnosis panel
    def _build_diagnosis(self) -> QWidget:
        self.zones_panel = ZonesPanel()
        self.ts_panel = ThomasStieberPanel()
        self.diagnosis_tabs = QTabWidget()
        self.diagnosis_tabs.addTab(_scroll(self.zones_panel), "Zones")
        self.diagnosis_tabs.addTab(_scroll(self.ts_panel), "Thomas-Stieber")
        self.diagnosis_tabs.addTab(self._diagnosis_placeholder("pickettPage"), "Pickett")
        self.diagnosis_tabs.addTab(self._diagnosis_placeholder("bucklesPage"), "Buckles")
        # The switch of the diagnosis is on the panel that shows it, not on a later one.
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.diagnose_check = QCheckBox(DIAGNOSE_TEXT)
        self.diagnose_check.setToolTip(DIAGNOSE_TIP)
        self.diagnose_check.toggled.connect(self._on_diagnose_toggled)
        row.addWidget(self.diagnose_check)
        self.diagnose_reason = ReasonLine()
        row.addWidget(self.diagnose_reason, 1)
        v.addLayout(row)
        v.addWidget(self.diagnosis_tabs, 1)
        return page

    @staticmethod
    def _diagnosis_placeholder(name) -> QWidget:
        page = QWidget()
        page.setObjectName(name)
        v = QVBoxLayout(page)
        v.addWidget(_note(RUN_FIRST))
        v.addStretch(1)
        return page

    def set_diagnosis_pages(self, pickett_widget, buckles_widget):
        """Swap the Pickett and Buckles sub-tab pages for the real widgets.

        Each widget gets the object name ``pickettPage`` / ``bucklesPage``; the page it
        replaces is deleted. The current sub-tab is kept.
        """
        current = self.diagnosis_tabs.currentIndex()
        for widget, name, title in ((pickett_widget, "pickettPage", "Pickett"),
                                    (buckles_widget, "bucklesPage", "Buckles")):
            if widget is None:
                continue
            index = next((i for i in range(self.diagnosis_tabs.count())
                          if self.diagnosis_tabs.widget(i).objectName() == name),
                         self.diagnosis_tabs.count())
            old = self.diagnosis_tabs.widget(index) if index < self.diagnosis_tabs.count() else None
            widget.setObjectName(name)
            if old is not None:
                self.diagnosis_tabs.removeTab(index)
            self.diagnosis_tabs.insertTab(index, widget, title)
            if old is not None and old is not widget:
                old.deleteLater()
        self.diagnosis_tabs.setCurrentIndex(max(current, 0))

    # ---- remediation panel
    def _build_remediation(self) -> QWidget:
        """The corrections list and the selected correction's page (the form owns the panel)."""
        self.remediation_form = RemediationForm()
        return self.remediation_form

    # ---- validation panel
    def _build_validation(self) -> QWidget:
        self.validation_panel = ValidationPanel()
        return _scroll(self.validation_panel)

    # ------------------------------------------------------------ model access
    @property
    def _lrlc(self) -> dict:
        return self.model.project.lrlc

    def _ds(self):
        return self.model.active_well

    def _enabled(self) -> bool:
        return bool(self._lrlc.get("enabled"))

    def _all_keys(self):
        return list(self.model.project.keys())

    def _request_stale(self, level="project"):
        if level == "well":
            ds = self._ds()
            self.stale_requested.emit([ds.key] if ds is not None else [])
        else:
            self.stale_requested.emit(self._all_keys())

    def _zones(self):
        """Zone names of the active well plus those either ladder names."""
        ds = self._ds()
        zones = list(self.model.zones_for(ds)) if ds is not None else []
        for params in (self._lrlc.get("params") or {}, (ds.lrlc if ds is not None else None) or {}):
            for z in (params.get("zones") or {}):
                if z not in zones:
                    zones.append(z)
        return zones

    def _ladder_args(self):
        ds = self._ds()
        return (self._lrlc.get("params") or {}), ((ds.lrlc if ds is not None else None) or {})

    # ------------------------------------------------------------ handlers
    def _on_zone_changed(self, *_):
        if self._updating:
            return
        self.zone_changed.emit(self.selected_zone())

    def selected_zone(self):
        """The header zone selector: a zone name, or None for all zones."""
        return self.zone_combo.currentData()

    def _on_scope_changed(self, key):
        self._scope = key
        if not self._updating:
            self._render_params()

    def _on_scope_zone_changed(self, *_):
        if not self._updating:
            self._render_params()

    def _scope_target(self):
        """``(level, zone)`` of the selected scope; ``(None, None)`` when it cannot be written."""
        _key, _text, level, needs_zone = next(s for s in SCOPES if s[0] == self._scope)
        if level == "well" and self._ds() is None:
            return None, None
        zone = None
        if needs_zone:
            zone = self.scope_zone_combo.currentData()
            if not zone:
                return None, None
        return level, zone

    def _scope_reason(self) -> tuple:
        """``(text, link, target)`` of why the selected scope cannot be written, or blanks."""
        if self._scope_target()[0] is not None:
            return "", "", ""
        if self._ds() is None:
            return ("Open a LAS file to set values for a well or a zone.",
                    "Open LAS File(s)…", "action.open_las")
        return ("No zones yet. Load formation tops to set values for a zone.",
                "Open Formation Tops…", "action.open_tops")

    def _on_set_here(self, key):
        level, zone = self._scope_target()
        if level is None:
            return
        w = self.param_widgets[key]
        value = w["spin"].value()
        if w["kind"] == "cut":
            value = None if value <= CUT_NONE + 1e-9 else float(value)
        elif w["kind"] == "int":
            value = int(value)
        if svc.set_param(self.model, level, zone, key, value):
            self._request_stale(level)
            self._render_params()

    def _on_inherit(self, key):
        level, zone = self._scope_target()
        if level is None:
            return
        if svc.clear_param(self.model, level, zone, key):
            self._request_stale(level)
            self._render_params()

    def _elastic_target(self, key):
        """``(level, zone, where)`` an ``el_*`` Set here / Inherit writes to; a well-wide key at
        a zone scope goes to the default of that level."""
        level, zone = self._scope_target()
        if level is None:
            return None, None, ""
        where = "the project default" if level == "project" else "the well default"
        if zone is None:
            return level, None, where
        if key in WELL_ONLY_KEYS:
            return level, None, (f"{where} (a well-wide setting, not zone {zone})")
        return level, zone, (f"zone {zone} of the " + ("project" if level == "project" else "well"))

    def _on_elastic_set_here(self, key, value):
        level, zone, where = self._elastic_target(key)
        if level is None:
            return
        if svc.set_param(self.model, level, zone, key, value):
            self._request_stale(level)
            self._render_params()
            text = f"Elastic setting written to {where}."
            self.elastic_section.show_write_result(text)
            self.set_status(text, "muted")
        else:
            self.elastic_section.show_write_result(
                "That value is not valid, nothing was written.", "warning")

    def _on_elastic_inherit(self, key):
        level, zone, where = self._elastic_target(key)
        if level is None:
            return
        if svc.clear_param(self.model, level, zone, key):
            self._request_stale(level)
            self._render_params()
            text = f"Elastic setting cleared from {where}."
            self.elastic_section.show_write_result(text)
            self.set_status(text, "muted")
        else:
            self.elastic_section.show_write_result(
                f"Nothing to clear at {where}.")

    def _on_setting(self, block, key, value):
        if self._updating:
            return
        if svc.set_setting(self.model, block, key, value):
            self._count_indicators()
            self._request_stale("project")

    # ------------------------------------------------------------ the diagnosis switch
    def _diagnose_on(self) -> bool:
        return bool((self._lrlc.get("thomas_stieber") or {}).get("enabled"))

    def _on_diagnose_toggled(self, on):
        if self._updating:
            return
        on = bool(on)
        written = svc.set_setting(self.model, "thomas_stieber", "enabled", on)
        wells, without = self._write_proposed_endpoints() if on else ([], [])
        notes = []
        if wells:
            notes.append("End-points written from the proposals for " + ", ".join(wells) + ".")
        if without:
            notes.append("No end-points could be proposed for " + ", ".join(without)
                         + ": set them on the Thomas-Stieber sub-tab, or the laminated cause is "
                         "not judged there.")
        self._endpoint_note = " ".join(notes)
        if written or wells:
            self._request_stale("project")
        self.update_display()

    def _write_proposed_endpoints(self):
        """Where a zone of a well has no Thomas-Stieber end-points at any level, write the
        proposed ones for the well. Returns ``(wells written, wells left without)``: the
        second lists the wells with a zone that has neither end-points nor a usable proposal."""
        project = self._lrlc.get("params") or {}
        names, without = [], []
        for ds in self.model.project.wells:
            proposals = svc.ts_proposals(self.model, ds)
            if not proposals:
                continue
            wrote = False
            zones = list(self.model.zones_for(ds))
            for zone, prop in proposals.items():
                key = zone if zone in zones else None     # the unzoned interval: the default
                have = resolve_lrlc(project, getattr(ds, "lrlc", None) or {}, key)
                if have.get("phi_max") is not None and have.get("phi_sh") is not None:
                    continue
                if not prop.ok:
                    if (ds.display_name or ds.key) not in without:
                        without.append(ds.display_name or ds.key)
                    continue
                wrote |= svc.apply_endpoints(self.model, "well", key, float(prop.phi_max),
                                             float(prop.phi_sh), ds)
            if wrote:
                names.append(ds.display_name or ds.key)
        return names, without

    def _render_diagnose(self):
        summary = self._lrlc_summary()
        on, diagnosed = self._diagnose_on(), bool(summary.get("zones"))
        was = self.diagnose_check.blockSignals(True)
        self.diagnose_check.setChecked(on)
        self.diagnose_check.blockSignals(was)
        self.diagnose_check.setEnabled(self._ds() is not None)
        ds = self._ds()
        stale = bool(ds is not None and ds.calculated and ds.stale)
        if ds is None:
            text, status = "", "muted"
        elif on and (stale or not diagnosed):
            text = ("On: run the analysis to refresh the table." if diagnosed
                    else "On: run the analysis to fill the table.")
            status = "warning"
        elif on:
            text, status = "", "muted"
            self._endpoint_note = ""              # said until the run that used them
        elif diagnosed:
            text, status = "Off: the laminated cause is not judged without it.", "muted"
        else:
            text, status = ("Off: tick it, then run the analysis. It changes no Sw and no pay.",
                            "muted")
        note = getattr(self, "_endpoint_note", "")
        self.diagnose_reason.set_reason(" ".join(t for t in (text, note) if t), status=status)

    # ------------------------------------------------------------ steps and guide
    def candidate_zones(self) -> list:
        """Zones of the active well with a candidate interval in the last run."""
        rows = (self._lrlc_summary().get("screening") or {}).get("zones") or []
        return [r.get("zone") for r in rows if (r.get("candidate_ft") or 0) > 0]

    def remediable_zones(self) -> list:
        """Diagnosed zones with a cause whose remedy is a correction of this tool."""
        out = []
        for res in self._lrlc_summary().get("zones") or []:
            for cause in res.get("causes") or []:
                remedy = cause.get("remedy") or {}
                if cause.get("level") == "probable" and (
                        remedy.get("rt_steps") or remedy.get("qv_source") or remedy.get("sw_basis")):
                    out.append(res.get("zone"))
                    break
        return out

    def correction_active(self) -> bool:
        """A correction is stored for the active well (in any of its zones or as a default)."""
        ds = self._ds()
        if ds is None:
            return False
        project, well = self._ladder_args()
        return any(zone_active(resolve_lrlc(project, well, z)) for z in [None, *self._zones()])

    def step_states(self) -> dict:
        """``{panel: "done" | "attention" | "todo"}`` for the four steps."""
        ds, summary = self._ds(), self._lrlc_summary()
        if ds is None or not summary:
            return {name: "todo" for name in STEP_PANELS}
        after = "attention" if (ds.calculated and ds.stale) else "done"
        diagnosed, validated = bool(summary.get("zones")), bool(summary.get("validation"))
        active = self.correction_active()
        return {
            "screening": after,
            "diagnosis": after if diagnosed else ("attention" if self._diagnose_on() else "todo"),
            "remediation": (after if validated else "attention") if active else "todo",
            "validation": after if validated and active else "todo",
        }

    def next_step(self):
        """``(panel or None, text, link text, target, status)``: what to do next."""
        ds, summary = self._ds(), self._lrlc_summary()
        if ds is None:
            return (None, "Open a LAS file: the screening is part of every run.",
                    "Open LAS File(s)…", "action.open_las", "muted")
        name = ds.display_name or ds.key
        if not summary:
            if ds.calculated:
                return ("screening", f"No LRLC output for {name}: map a resistivity curve, then "
                        "run the analysis.", "Open Curve Mapping", "params.curves", "warning")
            return ("screening", "Step 1: run the analysis. The screening is part of every run.",
                    "", "", "muted")
        stale = bool(ds.calculated and ds.stale)
        diagnosed, validated = bool(summary.get("zones")), bool(summary.get("validation"))
        active = self.correction_active()
        if stale:
            if active:
                return ("remediation", "Step 3: run the analysis to apply the corrections.",
                        "", "", "warning")
            if self._diagnose_on() and not diagnosed:
                return ("diagnosis", "Step 2: run the analysis to diagnose the zones.",
                        "", "", "warning")
            return ("screening", "Out of date: run the analysis to refresh the LRLC results.",
                    "", "", "warning")
        if active and validated:
            val = summary["validation"].get("well") or summary["validation"]
            change = ""
            if val.get("net_pay_base") is not None and val.get("net_pay") is not None:
                change = (f" Net pay {_fmt(val['net_pay_base'], 1)} ft before, "
                          f"{_fmt(val['net_pay'], 1)} ft after.")
            return ("validation", f"Step 4: check what the corrections changed in {name}." + change,
                    "Go to step 4", "lrlc.validation", "success")
        if active:
            return ("remediation", "Step 3: run the analysis to apply the corrections.",
                    "", "", "warning")
        if not diagnosed:
            n = len(self.candidate_zones())
            if not n:
                return (None, f"No candidate interval in {name}: nothing to diagnose.",
                        "", "", "success")
            if self._diagnose_on():
                return ("diagnosis", "Step 2: run the analysis to diagnose the zones.",
                        "", "", "warning")
            return ("diagnosis", f"Step 2: {n} zone{'s have' if n != 1 else ' has'} candidate "
                    f"intervals. Tick {DIAGNOSE_TEXT}, then run the analysis.",
                    "Go to step 2", "lrlc.diagnosis.zones", "muted")
        zones = self.remediable_zones()
        if zones:
            return ("diagnosis", f"Step 2: {len(zones)} zone{'s have' if len(zones) != 1 else ' has'} "
                    "a probable cause with a correction. Select the zone and press Apply remedy.",
                    "Go to step 2", "lrlc.diagnosis.zones", "muted")
        return (None, f"No cause in {name} calls for a correction of this tool. The remedies are "
                "under Diagnosis.", "Go to step 2", "lrlc.diagnosis.zones", "muted")

    def _render_steps(self):
        if not hasattr(self, "guide"):
            return
        states = self.step_states()
        for name in STEP_PANELS:
            index = PANELS.index(name)
            self.panels.setTabIcon(index, QIcon(dot_pixmap(STEP_DOTS[states[name]])))
            self.panels.setTabToolTip(index, STEP_TIPS[states[name]])
        panel, text, link, target, status = self.next_step()
        here = PANELS[self.panels.currentIndex()]
        if target.startswith("lrlc.") and target.split(".")[1] == here:
            link, target = "", ""              # the link to a step is not shown on that step
        self.guide.set_reason(text, link, target, status=status)
        self._render_diagnose()

    def _on_guide_link(self, target: str):
        if target.startswith("lrlc."):
            parts = target.split(".")
            self.show_panel(parts[1], parts[2] if len(parts) > 2 else None)
        elif target:
            self.navigate_requested.emit(target)

    def _on_curve_changed(self, role):
        if self._updating:
            return
        ds = self._ds()
        data = self.curve_combos[role].currentData()
        if ds is None:
            return
        if data == AUTO_KEY:
            changed = svc.clear_curve(self.model, ds, role)
        elif data == NONE_KEY:
            changed = svc.set_curve(self.model, ds, role, None)
        else:
            changed = svc.set_curve(self.model, ds, role, data)
        if changed:
            self.curves_group.set_changed_count(len(ds.lrlc_curves or {}))
            self._request_stale("well")
            self._render_elastic()

    def _on_prepare_remedy(self, zone, remedy):
        """A remedy from the zone diagnosis: fill the Remediation panel, write nothing."""
        if zone:
            self.select_zone(zone)
        self.remediation_form.prepare(zone, remedy=remedy)
        steps = remedy.get("rt_steps") or []
        section = ("laminated" if "laminated" in steps else "pyrite" if "pyrite" in steps
                   else "clay" if remedy.get("qv_source") else "sw_basis")
        self.show_panel("remediation", section)

    def _on_prepare_endpoints(self, zone, values):
        """Thomas-Stieber end-points proposed for a zone: store them for this well. The
        page stays open, so the table and the crossplot show the result at once."""
        ds = self._ds()
        if ds is None:
            return
        self.remediation_form.flush()          # a change waiting there is written first
        wrote = svc.apply_endpoints(self.model, "well", zone or None, values["phi_max"],
                                    values["phi_sh"], ds)
        if wrote:
            self._request_stale("well")
        self.update_display()
        self.ts_panel.prepare_reason.setText(
            f"End-points stored for {zone or 'the well'}. Run the analysis to use them."
            if wrote else "These end-points are already stored.")

    # ------------------------------------------------------------ display
    def update_display(self):
        """Rebuild everything from the model."""
        was = self._updating
        self._updating = True
        try:
            if self._enabled():
                self._render_header()
                self._render_zone_combos()
                self._render_params()
                self._render_settings()
                self._render_curves()
                self._render_results()
                self._render_remediation()
                self._render_zone_views()
        finally:
            self._updating = was
        self._render_guidance()
        self._render_steps()

    def _render_zone_views(self):
        """Point the diagnosis, remediation and validation panels at the active well and the
        selected zone."""
        if not self._enabled():
            return
        self._render_diagnosis()
        self._render_remediation_form()
        self._render_elastic()
        self.validation_panel.set_context(self.model, self._ds(), self.selected_zone())

    def _render_diagnosis(self):
        ds, zone = self._ds(), self.selected_zone()
        self.zones_panel.set_context(self.model, ds, zone)
        self.ts_panel.set_context(self.model, ds, zone)
        self.pickett_panel.set_context(self.model, ds, zone)
        self.buckles_panel.set_context(self.model, ds, zone)

    def _render_remediation_form(self):
        self.remediation_form.set_context(self.model, self._ds(), self.selected_zone(),
                                          self._zones())

    def _fill_zone_combo(self, combo, first, zones, keep):
        combo.clear()
        if first is not None:
            combo.addItem(first, None)
        for z in zones:
            combo.addItem(z, z)
        i = combo.findData(keep)
        if i >= 0:
            combo.setCurrentIndex(i)

    def _ensure_zone_item(self, combo, zone):
        if combo.findData(zone) < 0:
            combo.addItem(zone, zone)

    def _render_zone_combos(self):
        zones = self._zones()
        was = self._updating
        self._updating = True
        try:
            self._fill_zone_combo(self.zone_combo, ALL_ZONES, zones, self.selected_zone())
            self._fill_zone_combo(self.scope_zone_combo, None, zones,
                                  self.scope_zone_combo.currentData())
        finally:
            self._updating = was

    def _render_header(self):
        ds = self._ds()
        self.well_label.setText(
            f"Well: {getattr(ds, 'display_name', None) or ds.key}" if ds is not None
            else "No well loaded")
        if ds is None:
            text, status = "Load a well, then run the analysis", "muted"
        elif (getattr(ds, "summary", None) or {}).get("lrlc"):
            text, status = "LRLC results from the last run", "success"
        elif ds.calculated:
            text, status = "Run the analysis to compute LRLC results", "warning"
        else:
            text, status = "Run the analysis to compute LRLC results", "muted"
        self.set_status(text, status)

    def set_status(self, text, status="muted"):
        self.status_label.setText(text)
        set_status(self.status_label, status)

    def _render_guidance(self, *_):
        stale = any(ds.calculated and ds.stale for ds in self.model.project.wells)
        show = self._enabled() and stale
        self.guidance_label.setText("Out of date: run the analysis" if show else "")
        self.guidance_label.setVisible(show)
        self.run_all_button.setVisible(show)
        self.run_all_button.setEnabled(not self._batch_running)
        if self._enabled():
            self._render_header()
        self._render_steps()

    def set_batch_running(self, running: bool):
        """Run All Wells is unavailable while a batch is running."""
        self._batch_running = bool(running)
        self.run_all_button.setEnabled(not self._batch_running)
        # The button itself says why it cannot be pressed.
        self.run_all_button.setText("Analysis is running…" if self._batch_running
                                    else "Run All Wells")

    def _render_params(self):
        ds = self._ds()
        was = self._updating
        self._updating = True
        try:
            for key, radio in self.scope_buttons.items():
                level = next(s[2] for s in SCOPES if s[0] == key)
                radio.setEnabled(level == "project" or ds is not None)
                radio.setChecked(key == self._scope)
            needs_zone = next(s[3] for s in SCOPES if s[0] == self._scope)
            self.scope_zone_combo.setEnabled(needs_zone)
            level, zone = self._scope_target()
            sources = resolve_lrlc_sources(*self._ladder_args(),
                                           zone if needs_zone else None)
            for key, w in self.param_widgets.items():
                value, src = sources[key]
                spin = w["spin"]
                if w["kind"] == "cut":
                    spin.setValue(CUT_NONE if value is None else float(value))
                elif w["kind"] == "int":
                    spin.setValue(int(value))
                else:
                    spin.setValue(float(value))
                shown = "zone Sw cutoff" if value is None else f"{value:g}"
                w["source"].setText(f"Resolved: {shown} ({src})")
                w["set"].setEnabled(level is not None)
                w["inherit"].setEnabled(level is not None)
            reason = self._scope_reason()
            self.scope_reason.set_reason(*reason)
            self._render_cutoffs(zone if needs_zone else None)
            self.elastic_section.set_resolved(sources, level is not None,
                                              bool(needs_zone and zone), reason)
        finally:
            self._updating = was

    def _render_cutoffs(self, zone):
        ds = self._ds()
        text = ""
        if ds is not None:
            try:
                flat = self.model.params_for_well(ds)
                plan = (flat.get("zone_plan") or {}).get(zone) if zone else None
                p = plan["params"] if plan and plan.get("params") else flat
                text = (f"Vsh < {_fmt(p.get('vsh_cutoff'))}, PHIE > {_fmt(p.get('phi_cutoff'))}, "
                        f"Sw >= {_fmt(p.get('sw_cutoff'))} (pay cutoffs of this zone, set on the "
                        "Parameters window)")
            except Exception:                       # a well still loading has no parameters yet
                logger.debug("cutoffs unavailable", exc_info=True)
        if not text:
            text = "Vsh, PHIE and Sw cutoffs are the pay cutoffs of the zone (Parameters window)"
        self.cutoffs_label.setText(text)

    def _render_settings(self):
        was = self._updating
        self._updating = True
        try:
            lrlc = self._lrlc
            self.use_gas_check.setChecked(bool((lrlc.get("screening") or {}).get("use_gas_flag")))
            self.use_rs_check.setChecked(bool((lrlc.get("screening") or {}).get("use_rs")))
            self.rt_cut_check.setChecked(bool((lrlc.get("rt_cutoff") or {}).get("enabled")))
            self.elastic_section.set_enabled_state(
                bool((lrlc.get("elastic") or {}).get("enabled")))
            i = self.swirr_combo.findData((lrlc.get("movable") or {}).get("swirr_column"))
            if i >= 0:
                self.swirr_combo.setCurrentIndex(i)
            if self._count_indicators():
                self.indicators_fold.set_expanded(True)
        finally:
            self._updating = was

    def _count_indicators(self) -> int:
        """Show in the header of Indicators how many values differ from the defaults."""
        screening = self._lrlc.get("screening") or {}
        movable = self._lrlc.get("movable") or {}
        changed = sum((
            screening.get("use_gas_flag") != LRLC_DEFAULTS["screening"]["use_gas_flag"],
            screening.get("use_rs") != LRLC_DEFAULTS["screening"]["use_rs"],
            movable.get("swirr_column") != LRLC_DEFAULTS["movable"]["swirr_column"]))
        self.indicators_fold.set_changed_count(changed)
        return changed

    def _auto_curve(self, ds, role):
        try:
            from modules.las_parser import find_curve
            return find_curve(list(ds.las_data.columns), role)
        except Exception:
            return None

    def _render_curves(self):
        ds = self._ds()
        was = self._updating
        self._updating = True
        try:
            columns = [str(c) for c in ds.las_data.columns] if (
                ds is not None and getattr(ds, "las_data", None) is not None) else []
            assigned = (ds.lrlc_curves if ds is not None else None) or {}
            self.curves_group.set_changed_count(len(assigned))
            if assigned:
                self.curves_group.set_expanded(True)
            for role, combo in self.curve_combos.items():
                combo.setEnabled(ds is not None)
                combo.clear()
                auto = self._auto_curve(ds, role) if ds is not None else None
                combo.addItem(f"Auto ({auto})" if auto else "Auto (none found)", AUTO_KEY)
                combo.addItem("Not used", NONE_KEY)
                for name in columns:
                    combo.addItem(name, name)
                if role not in assigned:
                    combo.setCurrentIndex(0)
                elif assigned[role] is None:
                    combo.setCurrentIndex(1)
                else:
                    i = combo.findData(assigned[role])
                    if i < 0:
                        combo.addItem(assigned[role], assigned[role])
                        i = combo.count() - 1
                    combo.setCurrentIndex(i)
        finally:
            self._updating = was

    def _lrlc_summary(self) -> dict:
        ds = self._ds()
        return ((getattr(ds, "summary", None) or {}).get("lrlc") or {}) if ds is not None else {}

    def _render_results(self):
        summary = self._lrlc_summary()
        screening = summary.get("screening") or {}
        rows = screening.get("zones") or []
        self.candidate_table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            values = (row.get("zone"), row.get("n"), _fmt(row.get("candidate_ft"), 1),
                      _fmt(row.get("candidate_not_pay_ft"), 1), _fmt(row.get("pct_of_net_res"), 1),
                      _fmt(row.get("avg_phie"), 3), _fmt(row.get("avg_vsh"), 3),
                      _fmt(row.get("avg_sw"), 3), _fmt(row.get("avg_rt"), 2),
                      _fmt(row.get("rt_cut"), 2))
            for c, v in enumerate(values):
                self.candidate_table.setItem(r, c, _item(v))
        if rows:
            unavailable = screening.get("unavailable") or []
            self.candidate_note.setText(
                "Criteria not evaluable in this well: " + ", ".join(unavailable)
                if unavailable else "")
        else:
            self.candidate_note.setText(
                "No screening results yet. Run the analysis to list candidate zones.")
        self.candidate_note.setVisible(bool(self.candidate_note.text()))

        cut = summary.get("rt_cutoff") or {}
        cut_rows = cut.get("zones") or []
        self.cut_table.setRowCount(len(cut_rows))
        for r, row in enumerate(cut_rows):
            values = (row.get("zone"), _fmt(row.get("sw_target"), 2), _fmt(row.get("rt_cut"), 2),
                      row.get("basis"), row.get("n"))
            for c, v in enumerate(values):
                self.cut_table.setItem(r, c, _item(v))
        if cut_rows:
            self.cut_note.setText(f"Model: {cut.get('model', '')}")
        elif (self._lrlc.get("rt_cutoff") or {}).get("enabled"):
            self.cut_note.setText("Run the analysis to compute the Rt cutoff.")
        else:
            self.cut_note.setText("Switch the Rt cutoff on, then run the analysis.")
        for table in (self.candidate_table, self.cut_table):
            fit_table_height(table)
        self._render_elastic(summary)

    def score_maximum(self) -> int:
        """Largest LRLC_SCORE of the last run: ``score_max`` of the summary, else the number of
        screening criteria."""
        screening = self._lrlc_summary().get("screening") or {}
        return int(screening.get("score_max", len(CRITERIA)))

    def _render_elastic(self, summary=None):
        """The score note and the Elastic flag section for the active well and zone."""
        summary = self._lrlc_summary() if summary is None else summary
        has_rows = bool((summary.get("screening") or {}).get("zones"))
        top = self.score_maximum()
        self.score_note.setText(
            f"LRLC_SCORE counts the criteria met, 0 to {top}"
            + ("; the elastic flag adds the seventh." if top > len(CRITERIA) else ".")
            if has_rows else "")
        self.score_note.setVisible(has_rows)
        drops = {}
        try:
            sources = resolve_lrlc_sources(*self._ladder_args(), self.selected_zone())
            drops = {k: sources[k][0] for k in ("el_ai_drop", "el_vpvs_drop")}
        except Exception:
            logger.debug("elastic thresholds unavailable", exc_info=True)
        self.elastic_section.set_context(self.model, self._ds(), self.selected_zone(), summary,
                                         drops)
    def _render_remediation(self):
        if self._enabled():
            self._render_remediation_form()

    # ------------------------------------------------------------ navigation
    def show_panel(self, name, section=None):
        """Select a panel ("screening", "diagnosis", "remediation", "validation", "methods")
        and scroll to a section of it (on Remediation, the matching page of the corrections
        list; ``"rt_source"`` is the Overview): ``"rt_cutoff"``, ``"curves"`` or ``"elastic"`` on
        Screening;
        ``"zones"``,
        ``"thomas_stieber"``, ``"pickett"`` or ``"buckles"`` on Diagnosis; ``"rt_source"``,
        ``"laminated"``, ``"pyrite"``, ``"clay"``, ``"sw_basis"``, ``"variable_mn"`` or
        ``"invasion"`` on Remediation; a method key of METHOD_TEXT on Methods."""
        if name == "methods":
            self._method_origin = None
            self.methods_panel.set_back(None)
        if name in PANELS:
            self.panels.setCurrentIndex(PANELS.index(name))
        if name == "screening" and section:
            target = {"rt_cutoff": self.rt_cutoff_group, "curves": self.curves_group,
                      "elastic": self.elastic_section}.get(section)
            if target is self.elastic_section:
                self._scroll_to_top_of(target)
            elif target is not None:
                if target is self.curves_group:
                    target.set_expanded(True)          # a link to it shows its settings
                self.page_scroll.ensureWidgetVisible(target)
        elif name == "methods" and section:
            self.methods_panel.show_method(section)
        elif name == "diagnosis" and section in DIAGNOSIS_SECTIONS:
            self.diagnosis_tabs.setCurrentIndex(DIAGNOSIS_SECTIONS.index(section))
        elif name == "remediation" and section in REMEDIATION_SECTIONS:
            self.remediation_form.show_section(section)

    def _scroll_to_top_of(self, widget):
        """Scroll the Screening page so the top of ``widget`` is at the top of the view."""
        self.page_scroll_widget.layout().activate()
        y = widget.mapTo(self.page_scroll_widget, widget.rect().topLeft()).y()
        self.page_scroll.verticalScrollBar().setValue(max(0, y - 4))

    def _location(self):
        """(panel, section, screening scroll position) of what the panel shows now."""
        panel = PANELS[self.panels.currentIndex()]
        section, scroll = None, None
        if panel == "remediation":
            section = self.remediation_form.current_section()
        elif panel == "diagnosis":
            section = DIAGNOSIS_SECTIONS[max(self.diagnosis_tabs.currentIndex(), 0)]
        elif panel == "screening":
            scroll = self.page_scroll.verticalScrollBar().value()
        return panel, section, scroll

    def open_method(self, key):
        """Open the Methods panel at ``key`` from a Method & Reference strip; its Back link
        returns to the panel and section the strip is on."""
        origin = self._location()
        self.show_panel("methods", key)
        if origin[0] != "methods":
            self._method_origin = origin
            title = PANEL_TITLES[origin[0]]
            if origin[0] == "remediation" and origin[1]:
                from ..widgets.lrlc_remediation import SECTION_TITLES
                title += " > " + SECTION_TITLES.get(origin[1], origin[1])
            self.methods_panel.set_back(f"Back to {title}")

    def _on_methods_back(self):
        origin = self._method_origin
        if origin is None:
            return
        panel, section, scroll = origin
        self.show_panel(panel, section)
        if scroll is not None:
            self.page_scroll.verticalScrollBar().setValue(scroll)

    def _on_panel_changed(self, index):
        self._render_steps()
        if index != PANELS.index("methods") and self._method_origin is not None:
            self._method_origin = None
            self.methods_panel.set_back(None)

    def _manual_wet_boxes(self, zone):
        """Manual wet-point boxes of the Pickett panel for the active well and ``zone``."""
        return self.pickett_panel.manual_boxes_for(getattr(self._ds(), "key", ""), zone)

    def select_zone(self, zone):
        """Select a zone in the zone selectors and the Diagnosis zone table."""
        z = normalize_zone(zone) if zone else None
        if not z or not self._enabled():
            return
        was = self._updating
        self._updating = True
        try:
            for combo in (self.zone_combo, self.scope_zone_combo):
                self._ensure_zone_item(combo, z)
                combo.setCurrentIndex(combo.findData(z))
        finally:
            self._updating = was
        self._render_params()
        self.zone_changed.emit(z)

    # ------------------------------------------------------------ lifecycle
    def cancel_workers(self):
        """Drop background work (the deconvolution proposal): a late result is never shown."""
        self.remediation_form.cancel_decon()

    def refresh_theme(self):
        self._render_guidance()
        self.elastic_section.refresh_theme()
        self.pickett_panel.refresh_theme()
        self.buckles_panel.refresh_theme()
        self.ts_panel.refresh_theme()
        self.remediation_form.refresh_theme()
        self.validation_panel.refresh_theme()
        self.methods_panel.refresh_theme()

    def reset_ui(self):
        """Reset for New Project: empty selections."""
        self.cancel_workers()
        self._endpoint_note = ""
        self._method_origin = None
        self.methods_panel.set_back(None)
        self._scope = "project_default"
        self.panels.setCurrentIndex(0)
        self.update_display()
