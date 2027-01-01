"""Machine Learning tab: log imputation, permeability and rock-type prediction.

Training and prediction run on the ML service's worker; a result is shown first and written to
the project only by Register model, Apply to wells and the switches of the use panel. The tab
never starts an analysis run: a changed setting asks for the usual stale re-check
(``stale_requested``). The work is shown as four numbered steps (design.md 4.20). Without
scikit-learn the tab shows a placeholder only.
"""

import logging
from typing import List, Optional

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QComboBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel,
    QListWidget, QListWidgetItem, QMessageBox, QProgressBar, QPushButton, QSpinBox, QSplitter,
    QStackedWidget, QTableWidget, QVBoxLayout, QWidget)

import modules.ml as ml_pkg
from modules.ml import IMPUTE_TARGETS, PROPERTY_TARGETS, TARGET_TASKS
from modules.ml.dataset import GATES, check_gates
from modules.ml.features import DERIVED_TYPES, EXTRA_TYPES, MAPPED_TYPES, RT_NOTE, FeatureSpec
from modules.ml.models import DEFAULT_FAMILY, DEFAULT_PARAMS, FAMILY_LABELS, families_for
from modules.ml.registry import STATUS_NEEDS_RETRAINING, MLSpec
from modules.ml.validation import BLIND, DEFAULT_BLOCKS, DEFAULT_GAP_FT, SCHEME_LABELS
from modules.ml.workflow import (
    NO_TEST_WELL, NO_TRAIN_WELL, MLRequest, blind_validation_set, build_set)
from services import ml_service as svc
from services.ml_service import MLService
from themes.helpers import set_status
from ..widgets.fold_section import FoldSection
from ..widgets.lrlc_common import item as _item
from ..widgets.lrlc_common import make_table as _table
from ..widgets.lrlc_common import note as _note
from ..widgets.lrlc_common import scroll_area as _scroll
from ..widgets.ml_apply_dialog import ApplyDialog
from ..widgets.ml_card import TASK_TITLES, ModelCardView
from ..widgets.ml_use_panel import UsePanel
from ..widgets.reason_line import ReasonLine
from ..widgets.step_tabs import CONTROLS_MIN_WIDTH, GuidedSteps, at_step, column
from ui.widgets.section import SectionBox, section_label
from themes.tokens import SPACING as SP

logger = logging.getLogger(__name__)

PLACEHOLDER_TITLE = "Machine learning is not available"
PLACEHOLDER_TEXT = "scikit-learn is not available in this installation."
NOT_REGISTERED = "Not registered"
TASKS = (("Log imputation", "impute"), ("Permeability", "perm"), ("Rock type", "rocktype"),
         ("Interpreted property", "property"))
PROPERTY_HINT = ("The model learns the VSH, PHIE, PHIT or SW of the training wells' last run and "
                 "predicts it from the logs. Its output is for display, QC and export.")
MODEL_COLUMNS = ("Model", "Task", "Target", "Family", "Status", "Validation", "Applied to")
# How the model is tested: one choice, made before training.
MODES = (("Each well in turn (LOWO)", "lowo"),
         ("Chosen test wells (blind test)", "blind"),
         ("Depth blocks (one well)", "block"))
MODE_HINTS = {
    "lowo": "Every ticked well is left out once and predicted by a model trained on the others. "
            "The final model is trained on all of them.",
    "blind": "The wells you mark as test wells are never trained on. The model is trained on "
             "the other ticked wells and scored once on the test wells.",
    "block": "The well is cut into depth blocks; each block is predicted by a model trained on "
             "the others. Optimistic: it says nothing about another well.",
}
NEEDS_TWO_WELLS = "needs at least two ticked wells"
ONE_WELL_ONLY = "for a single ticked well; with several wells, test on whole wells"
FOLD_SCHEMES = (("Automatic", None), ("One well per fold", "lowo"),
                ("Grouped K-fold", "group_kfold"))
RISK_TARGETS = ("GR", "RT")      # may feed the analysis; the card and the run say the risk
# family -> (label, parameter, minimum, maximum, decimals)
MAIN_SETTING = {"hgb": ("Maximum iterations", "max_iter", 5, 2000, 0),
                "rf": ("Trees", "n_estimators", 5, 1000, 0),
                "knn": ("Neighbours", "n_neighbors", 1, 100, 0),
                "ridge": ("Alpha", "alpha", 0.0, 1000.0, 3)}
FEATURE_GROUPS = (("curves", MAPPED_TYPES), ("extra", tuple(t for t in EXTRA_TYPES if t not in MAPPED_TYPES)),
                  ("derived", DERIVED_TYPES))
DEFAULT_MATCH_FT = 2.0          # core to log distance
DEFAULT_SEED = 42
RETRAIN_SECONDS = 15
SELECTED = Qt.CheckState.Checked
# The steps of the work, in order (the pages of ``MLTab.steps``).
STEP_DATA, STEP_TRAIN, STEP_MODELS, STEP_USE = range(4)
NO_USE = "Register a model in step 3 to choose where the analysis uses it."


def ml_available() -> bool:
    """True when scikit-learn is installed (read at call time so a test can patch it)."""
    return bool(ml_pkg.HAS_SKLEARN)


_available = ml_available


def retrain_text(count: int) -> str:
    return f"Retrain {count} ML model{'s' if count != 1 else ''} (about {RETRAIN_SECONDS * count} s)"


class MLTab(GuidedSteps, QWidget):
    """Machine Learning tab: four numbered steps (placeholder without scikit-learn). The card of
    a model belongs to its training and to the list of models, so those two steps share it."""

    STEP_TITLES = ("Data and features", "Train and validate", "Register and apply",
                   "Use in analysis")
    stale_requested = pyqtSignal(list)      # well keys to re-check for staleness
    navigate_requested = pyqtSignal(str)    # a Parameters window page, e.g. "params.perm"
    busy_changed = pyqtSignal(bool)         # a machine-learning task starts or ends

    def __init__(self, model, parent=None, service: Optional[MLService] = None):
        super().__init__(parent)
        self.model = model
        self.service = service or MLService(self)
        self.apply_dialog = None
        self._updating = False
        self._batch_running = False
        self._pending = None                 # TrainingResult not registered yet
        self._task_id = None                 # the task this tab started
        self._job = None                     # None, "train", "retrain" or "reapply"
        self._job_model = None
        self._queue: List[str] = []          # model ids still to retrain
        self._reapply: List[str] = []        # retrained ids whose outputs are written again
        self._diffs = {}
        self._predictions = {}               # model id -> held-out table, this session only
        self._training = {}                  # model id -> training set, this session only
        self._importance = {}                # model id -> {feature: importance}
        self._train_reasons: List[str] = []
        self._ready = False                  # the ticked wells and features can be trained on
        self._outdated = False               # an applied output no longer matches its model
        self._test_wells = set()             # well keys marked as test wells (blind test)
        self._gate_timer = QTimer(self)
        self._gate_timer.setSingleShot(True)
        self._gate_timer.setInterval(150)
        self._gate_timer.timeout.connect(self.refresh_gates)
        self._setup_ui()
        s = self.service
        s.progress.connect(self._on_progress)
        s.trained.connect(self._on_trained)
        s.predicted.connect(self._on_predicted)
        s.failed.connect(self._on_failed)
        s.cancelled.connect(self._on_cancelled)
        s.busy_changed.connect(self._on_busy)
        self.update_display()

    # ------------------------------------------------------------------ UI
    def _setup_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_placeholder())
        self.stack.addWidget(self._build_content())
        outer.addWidget(self.stack)

    def _build_placeholder(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.addStretch(1)
        heading = QLabel(PLACEHOLDER_TITLE)
        font = heading.font()
        font.setPointSizeF(font.pointSizeF() * 1.4)
        font.setBold(True)
        heading.setFont(font)
        heading.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        v.addWidget(heading)
        self.placeholder_label = QLabel(PLACEHOLDER_TEXT)
        self.placeholder_label.setWordWrap(True)
        self.placeholder_label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        set_status(self.placeholder_label, "muted")
        v.addWidget(self.placeholder_label)
        self.placeholder_specs = _note("", "warning")
        self.placeholder_specs.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        v.addWidget(self.placeholder_specs)
        v.addStretch(2)
        return page

    def _build_content(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        self._card_slots = {}                # step -> the layout the card is in while it is open
        self.card_view = ModelCardView()
        self.card_view.importance_requested.connect(self.compute_importance)
        self.card_area = _scroll(self.card_view)
        self._build_steps(self._build_data_step, self._build_train_step,
                          self._build_models_step, self._build_use_step)
        self.steps.fills = True              # the checks and Train stay in view under the settings
        v.addWidget(self.guide)
        self.message_label = _note("", "muted")
        v.addWidget(self.message_label)
        self.message_label.setVisible(False)
        v.addWidget(self.steps, 1)
        self._connect_controls()
        return page

    # ---- step 1: what the model learns, from which wells and curves
    def _build_data_step(self) -> QWidget:
        body = QWidget()
        row = QHBoxLayout(body)
        row.setContentsMargins(0, SP["md"], 0, 0)
        row.setSpacing(SP["lg"])
        left, v = column(narrow=True)
        form = QFormLayout()
        self.task_combo = QComboBox()
        for label, key in TASKS:
            self.task_combo.addItem(label, key)
        form.addRow("Task", self.task_combo)
        self.target_combo = QComboBox()
        self._fill_targets("impute")
        self.target_label = QLabel("Target curve")
        form.addRow(self.target_label, self.target_combo)
        v.addLayout(form)
        v.addWidget(section_label("Wells"))
        self.well_list = QListWidget()
        self.well_list.setMinimumHeight(110)
        v.addWidget(self.well_list, 1)
        right, v = column()
        v.addWidget(section_label("Features"))
        self.feature_list = QListWidget()
        self.feature_list.setMinimumHeight(150)
        v.addWidget(self.feature_list, 1)
        self.feature_note = _note("", "muted")
        v.addWidget(self.feature_note)
        row.addWidget(left)
        row.addWidget(right, 1)
        return _scroll(body)

    # ---- step 2: the model, how it is tested, and the result
    def _build_train_step(self) -> QWidget:
        split = QSplitter(Qt.Orientation.Horizontal)
        # The settings scroll; the checks and Train stay below them, always in view.
        left = QWidget()
        left.setMinimumWidth(CONTROLS_MIN_WIDTH)
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, SP["md"], 0, 0)
        self.controls = self._build_controls()
        left_layout.addWidget(_scroll(self.controls), 1)
        left_layout.addWidget(self._build_train_footer())
        split.addWidget(left)
        right, v = column()
        v.addWidget(self.card_area, 1)
        self._card_slots[STEP_TRAIN] = v
        split.addWidget(right)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([380, 760])
        return split

    def _build_controls(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        form = QFormLayout()
        self.family_combo = QComboBox()
        form.addRow("Model", self.family_combo)
        self.mode_combo = QComboBox()
        for label, key in MODES:
            self.mode_combo.addItem(label, key)
        form.addRow("How to test", self.mode_combo)
        v.addLayout(form)
        self.mode_hint = _note("", "muted")
        v.addWidget(self.mode_hint)
        self.test_label = QLabel("Test wells (tick the wells to hold out; the others train)")
        self.test_list = QListWidget()
        self.test_list.setMinimumHeight(70)
        v.addWidget(self.test_label)
        v.addWidget(self.test_list)
        self.advanced = FoldSection("Advanced")
        adv = QFormLayout()
        self.scheme_combo = QComboBox()            # how the wells are grouped, in-turn mode only
        for label, key in FOLD_SCHEMES:
            self.scheme_combo.addItem(label, key)
        self.scheme_label = QLabel("Folds (each well in turn)")
        adv.addRow(self.scheme_label, self.scheme_combo)
        self.blocks_spin = QSpinBox()
        self.blocks_spin.setRange(2, 20)
        self.blocks_spin.setValue(DEFAULT_BLOCKS)
        adv.addRow("Blocks (single well)", self.blocks_spin)
        self.gap_spin = QDoubleSpinBox()
        self.gap_spin.setRange(0.0, 500.0)
        self.gap_spin.setValue(DEFAULT_GAP_FT)
        self.gap_spin.setSuffix(" ft")
        adv.addRow("Gap between blocks", self.gap_spin)
        self.match_spin = QDoubleSpinBox()
        self.match_spin.setRange(0.1, 20.0)
        self.match_spin.setValue(DEFAULT_MATCH_FT)
        self.match_spin.setSuffix(" ft")
        self.match_label = QLabel("Core to log distance")
        adv.addRow(self.match_label, self.match_spin)
        self.setting_label = QLabel("")
        self.setting_spin = QDoubleSpinBox()
        adv.addRow(self.setting_label, self.setting_spin)
        self.seed_spin = QSpinBox()
        self.seed_spin.setRange(0, 99999)
        self.seed_spin.setValue(DEFAULT_SEED)
        adv.addRow("Random seed", self.seed_spin)
        self.advanced.body_layout.addLayout(adv)
        v.addWidget(self.advanced)
        v.addStretch(1)
        return w

    def _build_train_footer(self) -> QWidget:
        self.train_footer = QWidget()
        v = QVBoxLayout(self.train_footer)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(section_label("Checks"))
        self.gate_label = _note("", "muted")
        v.addWidget(self.gate_label)
        row = QHBoxLayout()
        self.train_button = QPushButton("Train")
        self.train_button.setProperty("variant", "primary")
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setEnabled(False)
        row.addWidget(self.train_button)
        row.addWidget(self.cancel_button)
        v.addLayout(row)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setVisible(False)
        v.addWidget(self.progress_bar)
        self.progress_label = _note("", "muted")
        v.addWidget(self.progress_label)
        return self.train_footer

    # ---- step 3: the models of the project, and what is done with one
    def _build_models_step(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, SP["md"], 0, 0)
        box = SectionBox("Models")
        bv = QVBoxLayout(box)
        self.model_table = _table(MODEL_COLUMNS)
        self.model_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.model_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.model_table.setMaximumHeight(150)
        bv.addWidget(self.model_table)
        # Two rows: five buttons in one are cut at the smallest window width
        row = QHBoxLayout()
        second_row = QHBoxLayout()
        self.register_button = QPushButton("Register model")
        self.register_button.setProperty("variant", "primary")
        self.apply_button = QPushButton("Apply to wells...")
        self.retrain_button = QPushButton("Retrain")
        self.retrain_all_button = QPushButton("Retrain all")
        self.discard_button = QPushButton("Discard")
        self.discard_button.setProperty("variant", "ghost")
        for b in (self.register_button, self.apply_button):
            row.addWidget(b)
        for b in (self.retrain_button, self.retrain_all_button, self.discard_button):
            second_row.addWidget(b)
        for buttons_row in (row, second_row):
            buttons_row.addStretch(1)
            bv.addLayout(buttons_row)
        # Why the buttons above cannot be used now, read without hovering.
        self.action_reason = ReasonLine()
        bv.addWidget(self.action_reason)
        v.addWidget(box)
        self.diff_label = _note("", "muted")
        v.addWidget(self.diff_label)
        slot = QVBoxLayout()
        v.addLayout(slot, 1)
        self._card_slots[STEP_MODELS] = slot
        return page

    # ---- step 4: where the analysis uses the model that is selected in step 3
    def _build_use_step(self) -> QWidget:
        body = QWidget()
        v = QVBoxLayout(body)
        v.setContentsMargins(0, SP["md"], 0, 0)
        self.use_model_label = _note("", "muted")
        v.addWidget(self.use_model_label)
        self.use_panel = UsePanel()
        v.addWidget(self.use_panel)
        v.addStretch(1)
        return _scroll(body)

    def _connect_controls(self):
        self.task_combo.currentIndexChanged.connect(self._on_task_changed)
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        self.well_list.itemChanged.connect(self._sync_modes)
        self.test_list.itemChanged.connect(self._on_test_changed)
        self.family_combo.currentIndexChanged.connect(self._on_family_changed)
        for signal in (self.target_combo.currentIndexChanged, self.well_list.itemChanged,
                       self.feature_list.itemChanged, self.scheme_combo.currentIndexChanged,
                       self.blocks_spin.valueChanged, self.gap_spin.valueChanged,
                       self.match_spin.valueChanged, self.setting_spin.valueChanged,
                       self.seed_spin.valueChanged):
            signal.connect(self._schedule_gates)
        self.target_combo.currentIndexChanged.connect(self._refresh_features)
        for signal in (self.scheme_combo.currentIndexChanged, self.blocks_spin.valueChanged,
                       self.gap_spin.valueChanged, self.match_spin.valueChanged,
                       self.setting_spin.valueChanged, self.seed_spin.valueChanged):
            signal.connect(self._count_advanced)
        self.train_button.clicked.connect(self.start_training)
        self.cancel_button.clicked.connect(self.cancel_task)
        self.model_table.itemSelectionChanged.connect(self._on_selection)
        self.register_button.clicked.connect(self.register_pending)
        self.apply_button.clicked.connect(self.open_apply_dialog)
        self.retrain_button.clicked.connect(self.retrain_selected)
        self.retrain_all_button.clicked.connect(self.retrain_all)
        self.discard_button.clicked.connect(self.discard_selected)
        self.use_panel.changed.connect(self._after_settings_change)
        self.use_panel.navigate_requested.connect(self.navigate_requested.emit)
        self._fill_families()
        self._refresh_features()
        self._sync_modes()

    # ------------------------------------------------------------------ steps
    def _on_step_changed(self, index):
        slot = self._card_slots.get(index)
        if slot is not None and slot.indexOf(self.card_area) < 0:
            slot.addWidget(self.card_area, 1)
        super()._on_step_changed(index)

    def showEvent(self, event):
        super().showEvent(event)
        if _available():
            self._open_first_time()

    def _registered(self) -> list:
        return [(mid, spec) for mid, spec, pending in self._rows() if not pending]

    def _used_in_analysis(self) -> bool:
        """Whether a setting of the project lets a model feed the analysis."""
        if getattr(self.model, "perm_primary", None) == svc.PERM_PRIMARY_ML:
            return True
        return any(svc.settings_referring(self.model, mid) for mid, _spec in self._registered())

    def _run_used_a_model(self) -> bool:
        """Whether the last run of a well had the output of a model. A filled curve may be
        meant for one well only, so it need not be the active well."""
        for ds in self.model.project.wells:
            ml = (getattr(ds, "summary", None) or {}).get("ml") or {}
            rows = [*(ml.get("inputs") or {}).values(), ml.get("rock_type"), ml.get("perm")]
            if ds.calculated and any(row and row.get("available") for row in rows):
                return True
        return False

    def step_states(self) -> list:
        """One of ``done``, ``todo`` or ``attention`` for each step, in order."""
        registered = self._registered()
        applied = any((spec.apply or {}).get("wells") for _mid, spec in registered)
        data = "done" if self._ready or registered or self._pending is not None else "todo"
        train = "done" if registered or self._pending is not None else "todo"
        if self._pending is not None or self._outdated or self._needs_retraining():
            models = "attention"
        else:
            models = "done" if applied else "todo"
        use = "todo"
        if self._used_in_analysis():
            ds = self.model.active_well
            if ds is not None and ds.calculated:
                use = "done" if not ds.stale and self._run_used_a_model() else "attention"
        return [data, train, models, use]

    def next_step(self) -> tuple:
        """``(step, text, link text, link target)`` of what to do next (``GuidedSteps``)."""
        registered = self._registered()
        if self._job is not None:
            return at_step(STEP_TRAIN, "wait for the task that is running, or press Cancel.")
        if self._pending is not None:
            return at_step(STEP_MODELS, "review the result, then press Register model.")
        if self._needs_retraining():
            return at_step(STEP_MODELS, "press Retrain all; the models of this session are not "
                                        "trained here yet.")
        if not registered:
            if not self.well_list.count():
                return (STEP_DATA, "Step 1: open the LAS files of the training wells.",
                        "Open LAS File(s)…", "action.open_las")
            if self._train_reasons:
                reason = self._train_reasons[0]
                step = STEP_TRAIN if reason in (NO_TEST_WELL, NO_TRAIN_WELL) else STEP_DATA
                return at_step(step, f"complete the training data: {reason}.")
            return at_step(STEP_TRAIN, "press Train.")
        if self._outdated:
            return at_step(STEP_MODELS, "press Apply to wells again; an output no longer matches "
                                        "its model or its well.")
        if not any((spec.apply or {}).get("wells") for _mid, spec in registered):
            return at_step(STEP_MODELS, "select a model and press Apply to wells.")
        if self._used_in_analysis():
            ds = self.model.active_well
            if ds is None:
                return (STEP_USE, "Step 4: open a LAS file to use the model in a well.",
                        "Open LAS File(s)…", "action.open_las")
            if ds.stale or not ds.calculated:
                return at_step(STEP_USE, "run the analysis to use the model in "
                                         f"{ds.display_name or ds.key}.")
            if not self._run_used_a_model():
                return at_step(STEP_MODELS, "the last run had no output of the model. Apply it to "
                                            f"{ds.display_name or ds.key}, then run again.")
            return None, "The analysis uses a model of this project. The switch is in step 4.", "", ""
        if all(spec.display_only for _mid, spec in registered):
            return None, "The outputs are in the wells, for display, QC and export.", "", ""
        return at_step(STEP_USE, "choose where the analysis uses the model, or keep it for "
                                 "display.")

    def _fill_targets(self, task: str) -> None:
        """Target choices of the task: log curves to impute, or interpreted properties."""
        keep = self.target_combo.currentData()
        self.target_combo.blockSignals(True)
        self.target_combo.clear()
        if task == "property":
            for t in PROPERTY_TARGETS:
                self.target_combo.addItem(t, t)
        else:
            for t in IMPUTE_TARGETS:
                self.target_combo.addItem(
                    t + (" (read the risk on the card)" if t in RISK_TARGETS else ""), t)
        index = self.target_combo.findData(keep)
        self.target_combo.setCurrentIndex(index if index >= 0 else 0)
        self.target_combo.blockSignals(False)
        self.target_combo.setToolTip(PROPERTY_HINT if task == "property" else "")

    # ------------------------------------------------------------------ selections
    def task(self) -> str:
        return self.task_combo.currentData()

    def target(self) -> str:
        return self.target_combo.currentData() if self.task() in TARGET_TASKS else ""

    def selected_keys(self) -> List[str]:
        return [self.well_list.item(i).data(Qt.ItemDataRole.UserRole)
                for i in range(self.well_list.count())
                if self.well_list.item(i).checkState() == SELECTED]

    def mode(self) -> str:
        return self.mode_combo.currentData() or "lowo"

    def set_mode(self, mode: str) -> None:
        i = self.mode_combo.findData(mode)
        if i >= 0 and self.mode_combo.model().item(i).isEnabled():
            self.mode_combo.setCurrentIndex(i)

    def test_keys(self) -> List[str]:
        """The ticked wells held out as test wells (blind test only)."""
        if self.mode() != "blind":
            return []
        return [k for k in self.selected_keys() if k in self._test_wells]

    def set_test_wells(self, keys) -> None:
        self._test_wells = {str(k) for k in keys}
        self._sync_modes()
        self.refresh_gates()

    def _sync_modes(self, *_):
        """Offer only the test methods the ticked wells allow; say why the others are off."""
        n = len(self.selected_keys())
        allowed = {"lowo": n >= 2, "blind": n >= 2, "block": n <= 1}
        model = self.mode_combo.model()
        for i in range(self.mode_combo.count()):
            key = self.mode_combo.itemData(i)
            model.item(i).setEnabled(allowed[key])
            reason = "" if allowed[key] else (ONE_WELL_ONLY if key == "block" else NEEDS_TWO_WELLS)
            self.mode_combo.setItemData(i, reason, Qt.ItemDataRole.ToolTipRole)
        if not allowed[self.mode()]:
            self.mode_combo.blockSignals(True)
            self.mode_combo.setCurrentIndex(self.mode_combo.findData("block" if n <= 1 else "lowo"))
            self.mode_combo.blockSignals(False)
        mode = self.mode()
        self.mode_hint.setText(MODE_HINTS[mode])
        blind = mode == "blind"
        self.test_label.setVisible(blind)
        self.test_list.setVisible(blind)
        self.scheme_combo.setEnabled(mode == "lowo")
        self.blocks_spin.setEnabled(mode != "blind")
        self.gap_spin.setEnabled(mode == "block")
        self._fill_test_list()

    def _fill_test_list(self):
        names = {self.well_list.item(i).data(Qt.ItemDataRole.UserRole):
                 self.well_list.item(i).text().split(":")[0]
                 for i in range(self.well_list.count())}
        self.test_list.blockSignals(True)
        self.test_list.clear()
        for key in self.selected_keys():
            entry = QListWidgetItem(names.get(key, str(key)))
            entry.setData(Qt.ItemDataRole.UserRole, key)
            entry.setFlags(entry.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            entry.setCheckState(SELECTED if key in self._test_wells else Qt.CheckState.Unchecked)
            self.test_list.addItem(entry)
        self.test_list.blockSignals(False)

    def _on_mode_changed(self, *_):
        self._sync_modes()
        self._schedule_gates()

    def _on_test_changed(self, entry):
        key = entry.data(Qt.ItemDataRole.UserRole)
        if entry.checkState() == SELECTED:
            self._test_wells.add(key)
        else:
            self._test_wells.discard(key)
        self._schedule_gates()

    def select_wells(self, keys) -> None:
        """Tick exactly these wells (the Data Browser's "Train ML model from this well")."""
        keys = set(keys)
        self.well_list.blockSignals(True)
        for i in range(self.well_list.count()):
            entry = self.well_list.item(i)
            entry.setCheckState(SELECTED if entry.data(Qt.ItemDataRole.UserRole) in keys
                                else Qt.CheckState.Unchecked)
        self.well_list.blockSignals(False)
        self._sync_modes()
        self.refresh_gates()

    def set_task(self, task: str) -> None:
        i = self.task_combo.findData(task)
        if i >= 0:
            self.task_combo.setCurrentIndex(i)

    def feature_spec(self) -> FeatureSpec:
        groups = {"curves": [], "extra": [], "derived": []}
        for i in range(self.feature_list.count()):
            entry = self.feature_list.item(i)
            if entry.checkState() == SELECTED:
                groups[entry.data(Qt.ItemDataRole.UserRole + 1)].append(
                    entry.data(Qt.ItemDataRole.UserRole))
        return FeatureSpec(curves=tuple(groups["curves"]), extra=tuple(groups["extra"]),
                           derived=tuple(groups["derived"]))

    def family(self) -> str:
        return self.family_combo.currentData() or DEFAULT_FAMILY

    def build_request(self) -> MLRequest:
        family = self.family()
        _, key, *_rest = MAIN_SETTING[family]
        value = self.setting_spin.value()
        params = {} if value == DEFAULT_PARAMS[family][key] else {
            key: int(value) if self.setting_spin.decimals() == 0 else float(value)}
        task = self.task()
        rock_types = self.model.project.rock_types or None
        if task == "rocktype" and not getattr(self.model, "rock_typing_enabled", False):
            rock_types = None
        return MLRequest(
            task=task, target=self.target(), family=family, params=params,
            random_state=self.seed_spin.value(), feature_spec=self.feature_spec(),
            scheme=self._scheme(), blind_wells=tuple(self.test_keys()), k=self.blocks_spin.value(),
            gap_ft=self.gap_spin.value(), max_dist_ft=self.match_spin.value(),
            rock_types=rock_types if task not in TARGET_TASKS else None,
            app_version=_app_version())

    def _scheme(self) -> Optional[str]:
        mode = self.mode()
        return self.scheme_combo.currentData() if mode == "lowo" else mode

    # ------------------------------------------------------------------ control refresh
    def _fill_families(self):
        self._updating = True
        try:
            current = self.family()
            self.family_combo.clear()
            for f in families_for(self.task()):
                self.family_combo.addItem(FAMILY_LABELS[f], f)
            i = self.family_combo.findData(current)
            self.family_combo.setCurrentIndex(max(0, i))
        finally:
            self._updating = False
        self._sync_main_setting()

    def _sync_main_setting(self):
        label, key, lo, hi, decimals = MAIN_SETTING[self.family()]
        self._updating = True
        try:
            self.setting_label.setText(label)
            self.setting_spin.setDecimals(decimals)
            self.setting_spin.setRange(lo, hi)
            self.setting_spin.setValue(float(DEFAULT_PARAMS[self.family()][key]))
        finally:
            self._updating = False
        self._count_advanced()

    def _count_advanced(self, *_):
        """Show in the header of Advanced how many values differ from the defaults."""
        _label, key, _lo, _hi, decimals = MAIN_SETTING[self.family()]
        changed = sum((
            self.scheme_combo.currentIndex() != 0,
            self.blocks_spin.value() != DEFAULT_BLOCKS,
            abs(self.gap_spin.value() - DEFAULT_GAP_FT) > 1e-9,
            self.task() not in TARGET_TASKS
            and abs(self.match_spin.value() - DEFAULT_MATCH_FT) > 1e-9,
            abs(self.setting_spin.value()
                - round(float(DEFAULT_PARAMS[self.family()][key]), decimals)) > 1e-9,
            self.seed_spin.value() != DEFAULT_SEED))
        self.advanced.set_changed_count(changed)

    def _refresh_features(self, *_):
        """Feature checklist: curves ticked by default, resistivity and derived ones opt-in."""
        keep = {self.feature_list.item(i).data(Qt.ItemDataRole.UserRole):
                self.feature_list.item(i).checkState() == SELECTED
                for i in range(self.feature_list.count())}
        target = self.target()
        self.feature_list.blockSignals(True)
        self.feature_list.clear()
        for group, types in FEATURE_GROUPS:
            for t in types:
                entry = QListWidgetItem(t)
                entry.setData(Qt.ItemDataRole.UserRole, t)
                entry.setData(Qt.ItemDataRole.UserRole + 1, group)
                on = keep.get(t, t in ("GR", "RHOB", "NPHI", "DT"))
                entry.setFlags(entry.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                entry.setCheckState(SELECTED if on and t != target else Qt.CheckState.Unchecked)
                if t == target:
                    entry.setFlags(entry.flags() & ~Qt.ItemFlag.ItemIsEnabled)
                    entry.setToolTip("the target curve is never a feature")
                elif t in DERIVED_TYPES and self.task() == "property":
                    entry.setCheckState(Qt.CheckState.Unchecked)
                    entry.setFlags(entry.flags() & ~Qt.ItemFlag.ItemIsEnabled)
                    entry.setToolTip("a property model reads measured curves only")
                elif t == "RT":
                    entry.setToolTip(RT_NOTE)
                elif t in DERIVED_TYPES:
                    entry.setToolTip("read from each well's last run: the model's output goes out of "
                                     "date when the well's parameters change")
                self.feature_list.addItem(entry)
        self.feature_list.blockSignals(False)

    def _on_task_changed(self, *_):
        if self._updating:
            return
        self._fill_targets(self.task())
        self._on_task_changed_visibility()
        self._fill_families()
        self._refresh_features()
        self._refresh_wells()
        self.refresh_gates()

    def _on_family_changed(self, *_):
        if not self._updating:
            self._sync_main_setting()
            self._schedule_gates()

    def _refresh_wells(self):
        keep = {self.well_list.item(i).data(Qt.ItemDataRole.UserRole):
                self.well_list.item(i).checkState() == SELECTED
                for i in range(self.well_list.count())}
        task, target = self.task(), self.target()
        self.well_list.blockSignals(True)
        self.well_list.clear()
        for ds in self.model.project.wells:
            if ds.las_data is None:
                continue
            entry = QListWidgetItem(f"{ds.display_name or ds.key}: {self._well_info(ds, task, target)}")
            entry.setData(Qt.ItemDataRole.UserRole, ds.key)
            entry.setFlags(entry.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            entry.setCheckState(SELECTED if keep.get(ds.key, True) else Qt.CheckState.Unchecked)
            self.well_list.addItem(entry)
        self.well_list.blockSignals(False)
        self._sync_modes()

    @staticmethod
    def _well_info(ds, task: str, target: str) -> str:
        rows = len(ds.las_data)
        if task == "impute":
            name = (ds.curve_mapping or {}).get(target)
            if name and name != "None" and name in ds.las_data.columns:
                n = int(ds.las_data[name].notna().sum())
                return f"{rows} rows, {target} present on {n}"
            return f"{rows} rows, no {target} curve"
        if task == "property":
            res = ds.results
            if res is not None and target in res.columns and len(res) == rows:
                return f"{rows} rows, {target} from the last run on {int(res[target].notna().sum())}"
            return f"{rows} rows, no {target} yet (run the well)"
        from modules.rock_typing import well_core_input
        core = well_core_input(ds)
        if core is None:
            return f"{rows} rows, no core data"
        return f"{rows} rows, {len(core.depth_ft)} plugs" + (" (TVD depth)" if core.depth_is_tvd else "")

    # ------------------------------------------------------------------ gates
    def _schedule_gates(self, *_):
        if not self._updating:
            self._gate_timer.start()

    def evaluate(self):
        """``(reasons, warnings, set)``: why training is refused, cautions, and the dataset."""
        reasons, warns, ts = [], [], None
        if not _available():
            return ["scikit-learn is not installed"], warns, None
        keys = self.selected_keys()
        if not keys:
            reasons.append("select at least one training well")
            return reasons, warns, None
        request = self.build_request()
        if request.scheme == BLIND:
            if not request.blind_wells:
                return [NO_TEST_WELL], warns, None
            if len(request.blind_wells) == len(keys):
                return [NO_TRAIN_WELL], warns, None
        try:
            wells = svc.well_inputs(self.model, keys)
            ts = build_set(request, wells)
            blockers, warns = check_gates(ts, request.rock_types if request.task == "rocktype" else None)
            if request.scheme == BLIND and not blockers:
                scored, folds, notes = blind_validation_set(request, wells, ts)
                if not folds:
                    blockers = list(notes) or [NO_TEST_WELL]
                else:
                    warns = list(warns) + list(notes)
        except Exception as exc:                       # a malformed well must not break the tab
            logger.warning("training set could not be built: %s", exc)
            return reasons + [f"the training set could not be built ({exc})"], warns, None
        reasons += blockers
        return reasons, warns, ts

    def refresh_gates(self):
        self._gate_timer.stop()
        if self.service.is_busy() or not _available():
            self._sync_buttons()
            return
        reasons, warns, ts = self.evaluate()
        lines = []
        if reasons:
            lines.append("Cannot train: " + "; ".join(reasons))
        elif ts is not None:
            g = GATES[ts.task]
            unit = {"impute": "samples", "perm": "plugs", "rocktype": "labelled plugs",
                    "property": "samples"}[ts.task]
            lines.append(f"Ready: {len(ts)} {unit} from {len(ts.wells)} "
                         f"{'training ' if self.mode() == 'blind' else ''}well(s); "
                         f"at least {g['min_rows']} are needed.")
        lines += warns
        self.gate_label.setText("\n".join(lines))
        set_status(self.gate_label, "error" if reasons else "warning" if warns else "muted")
        notes = list(ts.feature_notes) if ts is not None else []
        self.feature_note.setText("\n".join(notes))
        self._mark_dropped(ts)
        self._train_reasons = reasons
        self._ready = ts is not None and not reasons
        self.train_button.setToolTip("; ".join(reasons))
        self._sync_buttons()

    def _mark_dropped(self, ts):
        """Grey the ticked features that no training well can supply, with the reason."""
        kept = set(ts.features) if ts is not None else None
        notes = ts.feature_notes if ts is not None else []
        self.feature_list.blockSignals(True)
        for i in range(self.feature_list.count()):
            entry = self.feature_list.item(i)
            t = entry.data(Qt.ItemDataRole.UserRole)
            dropped = (kept is not None and entry.checkState() == SELECTED and t not in kept)
            entry.setText(f"{t} (dropped)" if dropped else t)
            if dropped:
                reason = next((n for n in notes if n.startswith(t + " ")), "")
                entry.setToolTip(reason)
        self.feature_list.blockSignals(False)

    # ------------------------------------------------------------------ training
    def start_training(self):
        if not self.train_button.isEnabled():
            return
        reasons, _warns, _ts = self.evaluate()
        if reasons:
            self.refresh_gates()
            return
        self._pending = None
        self._job = "train"
        self._task_id = self.service.train(
            self.build_request(), svc.well_inputs(self.model, self.selected_keys()))
        self._set_message("", "muted")

    def cancel_task(self):
        self._queue.clear()
        self._reapply.clear()
        self.service.cancel()

    def _on_busy(self, busy: bool):
        self._sync_buttons()
        self.busy_changed.emit(bool(busy))

    def _on_progress(self, message: str, percent: int):
        if self._task_id is None:
            return
        self.progress_bar.setValue(int(percent))
        self.progress_label.setText(message)

    def _owns(self, task_id) -> bool:
        return self._task_id is not None and task_id == self._task_id

    def _finish_task(self):
        self._task_id, self._job, self._job_model = None, None, None
        self.progress_bar.setVisible(False)
        self.progress_label.setText("")

    def _on_trained(self, task_id, result):
        if not self._owns(task_id):
            return
        job, old_id = self._job, self._job_model
        self._finish_task()
        self._predictions[result.model.spec.model_id] = result.cv.predictions
        self._training[result.model.spec.model_id] = (
            result.validation_set if result.validation_set is not None else result.dataset,
            result.folds)
        if job == "retrain":
            old = svc.spec_of(self.model, old_id)
            new_spec = result.model.spec
            self._diffs[new_spec.model_id] = svc.retrain_diff(old, new_spec) if old else None
            new_id = svc.adopt_retrained(self.model, old_id, result.model)
            self._reapply.append(new_id)
            self._set_message(f"Model {new_id} retrained.", "success")
            self._refresh_models(select=new_id)
            self._next_job()
            return
        self._pending = result
        self._set_message(f"Model {result.model.spec.model_id} trained. Review the result, then "
                          "register it in step 3.", "success")
        self._refresh_models(select=result.model.spec.model_id)

    def _on_failed(self, task_id, message: str):
        if not self._owns(task_id):
            return
        self._queue.clear()
        self._reapply.clear()
        self._finish_task()
        self._set_message(message, "error")
        self.refresh_gates()

    def _on_cancelled(self, task_id):
        if not self._owns(task_id):
            return
        self._queue.clear()
        self._reapply.clear()
        self._finish_task()
        self._set_message("Cancelled; no model was registered.", "muted")
        self.refresh_gates()

    def _set_message(self, text: str, status: str):
        self.message_label.setText(text)
        self.message_label.setVisible(bool(text))
        set_status(self.message_label, status)

    # ------------------------------------------------------------------ models
    def _rows(self):
        """``(model_id, spec, is_pending)`` rows of the model list."""
        rows = []
        if self._pending is not None:
            rows.append((self._pending.model.spec.model_id, self._pending.model.spec, True))
        specs = [MLSpec.from_dict(d) for d in (svc._ml(self.model).get("specs") or {}).values()]
        for spec in sorted(specs, key=lambda s: (s.created, s.model_id)):
            rows.append((spec.model_id, spec, False))
        return rows

    def _refresh_models(self, select: Optional[str] = None):
        keep = select or self.selected_model_id()
        rows = self._rows()
        self._outdated = False
        table = self.model_table
        table.blockSignals(True)
        table.setRowCount(len(rows))
        for r, (mid, spec, pending) in enumerate(rows):
            status = NOT_REGISTERED if pending else svc.status_of(self.model, mid)
            applied = self._applied_text(mid, spec)
            cells = (mid, TASK_TITLES.get(spec.task, spec.task), spec.target if spec.task in TARGET_TASKS else "",
                     FAMILY_LABELS.get(spec.family, spec.family),
                     status, SCHEME_LABELS.get((spec.card or {}).get("scheme"), ""), applied)
            for c, text in enumerate(cells):
                table.setItem(r, c, _item(text))
            table.item(r, 0).setData(Qt.ItemDataRole.UserRole, (mid, pending))
        table.blockSignals(False)
        row = next((i for i, (mid, _s, _p) in enumerate(rows) if mid == keep), None)
        if row is None and rows:
            row = 0
        if row is not None:
            table.selectRow(row)
        self._on_selection()

    def _applied_text(self, model_id: str, spec: MLSpec) -> str:
        names, stale = [], 0
        for key in (spec.apply or {}).get("wells", []):
            ds = self.model.project.get(key)
            if ds is None:
                continue
            names.append(ds.display_name or ds.key)
            prefix = svc.output_prefix(spec)
            if prefix in svc.stale_outputs(self.model, ds):
                stale += 1
        text = ", ".join(names)
        self._outdated = self._outdated or bool(stale)
        return f"{text} (out of date: apply again)" if stale else text

    def selected_model_id(self) -> Optional[str]:
        data = self._selected()
        return data[0] if data else None

    def _selected(self):
        rows = self.model_table.selectionModel().selectedRows() if self.model_table.selectionModel() else []
        if not rows:
            return None
        cell = self.model_table.item(rows[0].row(), 0)
        return cell.data(Qt.ItemDataRole.UserRole) if cell is not None else None

    def _on_selection(self):
        data = self._selected()
        spec, pending = None, False
        if data:
            mid, pending = data
            spec = self._pending.model.spec if pending else svc.spec_of(self.model, mid)
        self._show_card(spec)
        diff = self._diffs.get(spec.model_id) if spec is not None else None
        self.diff_label.setText(self._diff_text(diff) if diff else "")
        chosen = None if pending or spec is None else spec.model_id
        self.use_panel.set_model(self.model, chosen)
        self.use_model_label.setText(f"Model {chosen}, selected in step 3." if chosen else NO_USE)
        self._sync_buttons()

    @staticmethod
    def _diff_text(diff: dict) -> str:
        if diff.get("reproduced"):
            return "Retrained: same data, library version and seed, so the model is reproduced."
        parts = []
        if diff.get("fingerprint_changed"):
            parts.append("the training data changed")
        if diff.get("sklearn_changed"):
            parts.append("the scikit-learn version changed")
        lines = ["Retrained: " + (" and ".join(parts) or "the model changed") + "."]
        for key, old in (diff.get("old_headline") or {}).items():
            new = (diff.get("new_headline") or {}).get(key) or {}
            lines.append(f"{key}: median {_fmt(old.get('median'))} before, "
                         f"{_fmt(new.get('median'))} now")
        return "\n".join(lines)

    def _sync_buttons(self, *_):
        busy = self.service.is_busy()
        available = _available()
        data = self._selected()
        mid, pending = data if data else (None, False)
        registered = bool(data) and not pending
        trained = registered and mid in self.model.project.ml_models
        reasons = self._train_reasons
        self.train_button.setEnabled(available and not busy and not reasons
                                     and not self._batch_running)
        if self._batch_running:
            self.train_button.setToolTip("Wait for the running analysis or Monte Carlo to finish")
        if busy or not available:
            reason = ""                 # the progress line, or the "not available" page, says it
        elif self._batch_running:
            reason = ("Train and Retrain are available when the running analysis or Monte Carlo "
                      "has finished.")
        elif not data:
            reason = "Train a model, or select one in the table, to register, apply or retrain it."
        elif pending:
            reason = "Register this model to apply it to wells or retrain it."
        elif not trained:
            reason = "Retrain this model before applying it to wells."
        else:
            reason = ""
        self.action_reason.set_reason(reason)
        self.cancel_button.setEnabled(busy)
        self.progress_bar.setVisible(busy and self._task_id is not None)
        self.register_button.setEnabled(pending and not busy)
        self.apply_button.setEnabled(trained and not busy)
        self.retrain_button.setEnabled(registered and available and not busy
                                       and not self._batch_running)
        needs = self._needs_retraining()
        self.retrain_all_button.setVisible(bool(needs))
        self.retrain_all_button.setText(retrain_text(len(needs)) if needs else "Retrain all")
        self.retrain_all_button.setEnabled(available and not busy and not self._batch_running)
        self.discard_button.setEnabled(bool(data) and not busy)
        self._render_steps()

    def _needs_retraining(self) -> List[str]:
        return [mid for mid, _s, pending in self._rows()
                if not pending and svc.status_of(self.model, mid) == STATUS_NEEDS_RETRAINING]

    def set_batch_running(self, running: bool):
        """Training is unavailable while an analysis run is active."""
        running = bool(running)
        if running != self._batch_running:
            self._batch_running = running
            self._sync_buttons()

    # ------------------------------------------------------------------ actions
    def register_pending(self):
        if self._pending is None or self.service.is_busy():
            return
        spec = self._pending.model.spec
        svc.register_model(self.model, self._pending.model)
        self._pending = None
        self._set_message(f"Model {spec.model_id} registered. Use Apply to wells to write its "
                          "predictions.", "success")
        self._refresh_models(select=spec.model_id)

    def open_apply_dialog(self):
        mid = self.selected_model_id()
        trained = self.model.project.ml_models.get(mid) if mid else None
        if trained is None or self.service.is_busy():
            return
        self.apply_dialog = ApplyDialog(self.model, self.service, trained, self)
        self.apply_dialog.applied.connect(self._after_settings_change)
        self.apply_dialog.finished.connect(lambda *_: self._refresh_models())
        self.apply_dialog.open()

    def retrain_selected(self):
        mid = self.selected_model_id()
        if mid and not self.service.is_busy():
            self._start_retrain(mid)

    def retrain_all(self):
        if self.service.is_busy():
            return
        self._queue = self._needs_retraining()
        self._next_job()

    def _start_retrain(self, model_id: str) -> bool:
        spec = svc.spec_of(self.model, model_id)
        if spec is None or not _available():
            return False
        missing = svc.missing_wells(self.model, spec)
        if missing:
            self._set_message(f"Cannot retrain {model_id}: {', '.join(missing)} is no longer in "
                              "the project.", "error")
            return False
        self._job, self._job_model = "retrain", model_id
        self._task_id = self.service.train(
            svc.request_from_spec(self.model, spec),
            svc.well_inputs(self.model, svc.all_wells(spec)))
        self._set_message(f"Retraining {model_id}...", "muted")
        return True

    def _next_job(self):
        """Run the next queued step: first the outputs of a retrained model, then the next retrain."""
        while not self.service.is_busy():
            if self._reapply:
                if self._start_reapply(self._reapply.pop(0)):
                    return
            elif self._queue:
                if self._start_retrain(self._queue.pop(0)):
                    return
                self._queue.clear()
            else:
                return

    def _start_reapply(self, model_id: str) -> bool:
        spec = svc.spec_of(self.model, model_id)
        trained = self.model.project.ml_models.get(model_id)
        keys = [k for k in ((spec.apply or {}).get("wells", []) if spec else [])
                if self.model.project.get(k) is not None]
        if spec is None or trained is None or not keys:
            return False
        self._job, self._job_model = "reapply", model_id
        self._task_id = self.service.predict(trained, svc.well_inputs(self.model, keys),
                                             (spec.apply or {}).get("options"))
        return True

    def _on_predicted(self, task_id, results):
        if not self._owns(task_id):
            return
        model_id = self._job_model
        self._finish_task()
        written = []
        for r in results:
            ds = self.model.project.get(r.well_key)
            if ds is None:
                continue
            try:
                svc.store_output(self.model, ds, r)
                written.append(ds.key)
            except ValueError as exc:
                self._set_message(f"{ds.display_name or ds.key}: {exc}", "warning")
        if written:
            self.stale_requested.emit(written)
        self._refresh_models(select=model_id)
        self._next_job()

    def discard_selected(self):
        data = self._selected()
        if not data or self.service.is_busy():
            return
        mid, pending = data
        if pending:
            self._pending = None
            self._refresh_models()
            return
        refs = svc.settings_referring(self.model, mid)
        text = f"Discard model {mid}?"
        if refs:
            text += "\n\nThese settings use it and will be reset:\n- " + "\n- ".join(refs)
        reply = QMessageBox.question(
            self, "Discard model", text,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if reply != QMessageBox.StandardButton.Yes:
            return
        svc.discard_model(self.model, mid)
        self._diffs.pop(mid, None)
        self._refresh_models()
        self.stale_requested.emit([ds.key for ds in self.model.project.wells])

    def _after_settings_change(self, keys):
        self._refresh_models()
        self.stale_requested.emit(list(keys))

    # ------------------------------------------------------------------ lifecycle
    def update_display(self):
        """Rebuild everything from the model (the placeholder without scikit-learn)."""
        if not _available():
            self.stack.setCurrentIndex(0)
            n = len(svc._ml(self.model).get("specs") or {})
            self.placeholder_specs.setText(
                f"This session uses {n} ML model{'s' if n != 1 else ''} that cannot be retrained "
                "here." if n else "")
            return
        self.stack.setCurrentIndex(1)
        self._refresh_wells()
        self._on_task_changed_visibility()
        self._refresh_models()
        self.refresh_gates()

    def _on_task_changed_visibility(self):
        impute = self.task() in TARGET_TASKS
        self.target_label.setText("Target property" if self.task() == "property" else "Target curve")
        self.target_combo.setVisible(impute)
        self.target_label.setVisible(impute)
        self.match_spin.setVisible(not impute)
        self.match_label.setVisible(not impute)
        if self.family_combo.count():
            self._count_advanced()

    def _show_card(self, spec):
        mid = spec.model_id if spec is not None else None
        self.card_view.show_spec(
            spec, predictions=self._predictions.get(mid), importance=self._importance.get(mid),
            can_compute=mid in self._training and not self.service.is_busy())

    def _selected_spec(self):
        data = self._selected()
        if not data:
            return None
        mid, pending = data
        return self._pending.model.spec if pending else svc.spec_of(self.model, mid)

    def compute_importance(self):
        """Permutation importance of the selected model on its held-out folds (on request)."""
        from PyQt6.QtWidgets import QApplication
        from modules.ml.validation import heldout_importance
        spec = self._selected_spec()
        ts, given = self._training.get(spec.model_id, (None, None)) if spec is not None \
            else (None, None)
        if ts is None or self.service.is_busy():
            return
        v = spec.validation or {}
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            folds = {key: v[key] for key in ("scheme", "k", "gap_ft") if v.get(key) is not None}
            if given:
                folds = {"folds": given}       # a blind test: the same test wells again
            self._importance[spec.model_id] = heldout_importance(
                ts, spec.family, spec.params, spec.random_state, **folds)
        except Exception as exc:                      # shown inline; the card stays as it was
            self._set_message(f"Feature importance failed: {exc}", "error")
        finally:
            QApplication.restoreOverrideCursor()
        self._show_card(spec)

    def refresh_theme(self):
        self._sync_buttons()
        self.card_view.refresh_theme()

    def reset_ui(self):
        """New Project or a restored session: drop a running task and the unregistered result."""
        self._queue.clear()
        self._reapply.clear()
        self.service.cancel()
        self._task_id = None
        self._job = self._job_model = None
        self._pending = None
        self._diffs = {}
        self._predictions = {}
        self._training = {}
        self._importance = {}
        self._test_wells = set()
        self.progress_bar.setVisible(False)
        self._set_message("", "muted")
        self.update_display()
        if _available():
            self.open_next_step()
            self.restart_steps()

    def show_retrain_hint(self) -> int:
        """Number of models a restored session still needs to retrain."""
        return len(self._needs_retraining()) if _available() else 0


def _fmt(value) -> str:
    try:
        return f"{float(value):.3g}"
    except (TypeError, ValueError):
        return "n/a"


def _app_version() -> str:
    from version import APP_VERSION

    return APP_VERSION
