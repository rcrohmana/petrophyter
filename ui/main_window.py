"""
Main Window for Petrophyter PyQt
The main application window.
"""

from PyQt6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QStatusBar,
    QSizePolicy,
    QSplitter,
    QMessageBox,
    QMenu,
    QProgressBar,
    QDialog,
    QToolButton,
)
from PyQt6.QtCore import QEvent, Qt, QSettings, QElapsedTimer, QThreadPool, QTimer, pyqtSignal
from datetime import datetime, timezone
from contextlib import contextmanager
import functools
import logging

import sys
import json
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models.app_model import AppModel
from services.analysis_service import AnalysisService, BatchRunner
from services.uncertainty_service import UncertaintyRunner
from services.merge_service import MergeService
from services.conditioning_service import carry_over
from services.load_service import (
    LoadWorker,
    build_well,
    parse_file,
    sanitize_error_detail,
)
from services.export_service import ExportService
from services.issues import collect_issues, issue_counts
from services.session_service import (
    SessionService, is_project_session, relocate_missing_sources, session_level_notes,
    validate_session,
)
from modules.fingerprint import fingerprint_file
from services.restore_service import RestoreWorker
from .widgets.about_dialog import AboutDialog
from .widgets.eliding import ElidingLabel
from .widgets.notification_banner import NotificationBanner
from .widgets.status_chip import StatusChip
from .parameters_window import PAGES, ParametersWindow
from .workspace import (
    PRESET_BY_ID, PRESETS, TOOL_GROUPS, TOOLS, VIEW_TABBED, VIEW_WINDOWS, Workspace,
)
from .start_page import StartPage
from .recent_files import add_recent, clear_recent, remove_recent
from .rendering import AUTO, GPU, SOFTWARE, rendering
from .data_browser import DataBrowserPanel
from themes.tokens import METRICS, SPACING as SP
from .widgets.load_summary_dialog import LoadSummaryDialog

try:  # provided by the multi-well data-browser work
    from .widgets.well_selector import WellSelector
except ImportError:  # pragma: no cover - until that module lands
    WellSelector = None
from .tabs.conditioning_tab import ConditioningTab
from .tabs.qc_tab import QCTab
from .tabs.petrophysics_tab import PetrophysicsTab
from .tabs.log_display_tab import LogDisplayTab
from .tabs.diagnostics_tab import DiagnosticsTab
from .tabs.rock_typing_tab import RockTypingTab
from .tabs.lrlc_tab import LrlcTab
from .tabs.ml_tab import MLTab, ml_available, retrain_text
from .tabs.shf_tab import ShfTab
from .tabs.summary_tab import SummaryTab
from .tabs.uncertainty_tab import UncertaintyTab
from .tabs.export_tab import ExportTab

from modules.formation_tops import FormationTops, extend_last_bottom
from modules.core_handler import CoreDataHandler
from modules.deviation_survey import read_survey
from modules.pc_handler import PC_UNIT_LABELS, SYSTEM_LABELS, PcDataHandler
from modules.well_import import ImportOptions, build_parts, import_record, parse_import_file, well_refs
from modules.well_matching import assign_to_wells
from ui.widgets.survey_dialog import SurveyDialog
from .widgets.well_import_dialog import MultiWellImportDialog


logger = logging.getLogger(__name__)


def _restoring_guard(method):
    """Programmatic widget updates emit parameters_updated; don't mark results stale."""

    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        previous = getattr(self, "_restoring", False)
        self._restoring = True
        try:
            return method(self, *args, **kwargs)
        finally:
            self._restoring = previous

    return wrapper


_sanitize_error_detail = sanitize_error_detail


@contextmanager
def _wait_cursor():
    """A wait cursor around a file read or write that runs on the GUI thread. Nothing that
    asks the user a question belongs inside: the cursor would sit over the dialog."""
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        yield
    finally:
        QApplication.restoreOverrideCursor()


def _failure_message(generic: str, detail=None) -> str:
    """Build a concise user-facing failure message with optional detail."""
    safe_detail = _sanitize_error_detail(detail)
    return f"{generic}:\n{safe_detail}" if safe_detail else generic


WIDE_TOOLBAR = 1360      # window width from which the Layouts button shows its name


class _PrimaryToolButton(QToolButton):
    """A toolbar button on the accent colour: its icon takes the button's text colour, while
    the menu entry of the same action keeps the usual icon."""

    def __init__(self, icon_name: str, parent=None):
        super().__init__(parent)
        self._icon_name = icon_name
        self.setProperty("variant", "primary")

    def setDefaultAction(self, action):              # noqa: N802 (Qt name)
        super().setDefaultAction(action)
        self._recolor()

    def actionEvent(self, event):                    # noqa: N802 (Qt name)
        super().actionEvent(event)                   # copies the action's icon on a change
        self._recolor()

    def _recolor(self):
        from themes.icon_loader import get_icon

        self.setIcon(get_icon(self._icon_name, "text_on_accent"))


class _WellIndicator(QWidget):
    """Toolbar-right widget: status dot + well summary text."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("WellIndicator")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(SP["sm"], 0, SP["sm"], 0)
        layout.setSpacing(SP["xs"])
        from ui.widgets.status_dot import StatusDot

        self.dot = StatusDot("off")
        self.label = QLabel("No data loaded")
        layout.addWidget(self.dot)
        layout.addWidget(self.label)

    def set_well(self, name: str, rows: int, curves: int):
        self.dot.set_kind("ok")
        self.label.setText(f"{name} · {rows:,} rows · {curves} curves")

    def set_empty(self):
        self.dot.set_kind("off")
        self.label.setText("No data loaded")


def classic_tabs_setting() -> bool:
    """Whether the tools are shown in the former tab widget instead of the workspace windows.

    Only the environment variable PETROPHYTER_WORKSPACE=tabs asks for it: a support fallback,
    and the way the test suite runs with either presentation. There is no menu entry.
    """
    return os.environ.get("PETROPHYTER_WORKSPACE", "").strip().lower() == "tabs"


# How long closing the window waits for the wells that are being analysed (ms).
QUIT_WAIT_MS = 15000


class MainWindow(QMainWindow):
    """
    Main application window for Petrophyter PyQt.
    """

    def __init__(self, theme_manager=None):
        super().__init__()

        # Store theme manager
        self.theme_manager = theme_manager

        # Initialize model
        self.model = AppModel()

        # Initialize services
        self.analysis_service = AnalysisService()
        self.batch_runner = BatchRunner(self)
        self.uncertainty_runner = UncertaintyRunner(self)
        self.merge_service = MergeService()
        self.export_service = ExportService()
        self.session_service = SessionService()

        # Multi-file load state (see _begin_load)
        self._load_queue = []
        self._load_current = None
        self._load_notes = []
        self._load_added = []
        self._load_multi_file = False
        self._load_step = 0.5
        self._load_gap = 5.0
        self._bulk_loading = False
        self._load_worker = None
        # Session restore on a worker thread (see _start_restore): the current
        # worker, its generation token and workers still winding down.
        self._restore_worker = None
        self._restore_generation = 0
        self._restore_retired = []
        self._restore_active_key = None
        self._restore_path = ""
        self._restore_pool = None
        # Batch analysis: number of wells in the current run, wells finished,
        # the stage percent of every running well and the throttled status text.
        self._batch_total = 0
        self._batch_done = 0
        self._batch_pct = {}
        self._batch_last = None  # (key, message) of the most recent stage report
        self._progress_timer = QElapsedTimer()
        # (key, data_version) the UI was last refreshed for; see _on_data_loaded.
        self._refreshed_for = None
        # Busy state: see _set_busy. Analysis runs are not a busy state; the
        # batch runner gates Run per well and New Project / Load Session cancel it.
        self._busy = None  # None, "load" or "restore"
        self._busy_status_tips = {}

        # Setup UI
        self._build_actions()
        self._setup_ui()
        self._setup_connections()

        # Listen for theme changes
        if self.theme_manager:
            self.theme_manager.on_theme_changed(self._handle_theme_change)

        # Set window properties
        self.setWindowTitle("Petrophyter")

        # Fits a 1366 x 768 screen with the task bar; the tools scroll or fold below that.
        self.setMinimumSize(METRICS["window_min_width"], METRICS["window_min_height"])
        self.setAcceptDrops(True)                # LAS files dropped on the window are opened
        self._restore_ui_state()
        self._refresh_run_action()      # the toolbar says from the start why Run is off

        # Set initial theme action state
        if self.theme_manager:
            current = self.theme_manager.get_current_theme()
            self.actions_["theme_dark" if current == "dark" else "theme_light"].setChecked(True)
            self._handle_theme_change(current)

    def _setup_ui(self):
        """Setup the main UI layout."""
        self._build_menus()
        self._build_toolbar()

        # Central widget with splitter
        central = QWidget()
        self.setCentralWidget(central)

        main_layout = QHBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)

        # Create splitter with proper configuration
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setObjectName("MainSplitter")
        splitter.setHandleWidth(5)  # a 1 px line with 2 px to grab on each side (stylesheet)
        splitter.setChildrenCollapsible(False)  # Prevent accidental collapse

        # =====================================================================
        # LEFT DATA BROWSER
        # =====================================================================
        self.data_browser = DataBrowserPanel(self.model)
        splitter.addWidget(self.data_browser)
        self.data_browser.set_actions(self.actions_)
        self.data_browser.action_requested.connect(self._on_browser_action)
        self.params_window = ParametersWindow(self.model, self)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.params_window)
        self.params_window.hide()
        self.params_window.topLevelChanged.connect(
            lambda floating: self.actions_["params_docked"].setChecked(not floating))

        # =====================================================================
        # MAIN CONTENT (TABS)
        # =====================================================================
        content_widget = QWidget()
        content_layout = QVBoxLayout(content_widget)
        content_layout.setContentsMargins(SP["sm"], SP["sm"], SP["sm"], SP["sm"])

        # Notes pop up as a small card over the bottom of the Data Browser (not in a
        # layout: nothing moves when one comes or goes). _place_banner puts it there.
        self.banner = NotificationBanner(central, card=True)
        self.banner.shown.connect(self._place_banner)
        central.installEventFilter(self)

        # The workspace shows the tools; nothing else knows how (ui/workspace.py)
        self.workspace = Workspace(classic=classic_tabs_setting())

        # Create the tools
        self.qc_tab = QCTab(self.model)
        self.cond_tab = ConditioningTab(self.model)
        self.petro_tab = PetrophysicsTab(self.model)
        self.log_tab = LogDisplayTab(self.model)
        self.diag_tab = DiagnosticsTab(self.model)
        self.rock_tab = RockTypingTab(self.model)
        self.shf_tab = ShfTab(self.model)
        self.lrlc_tab = LrlcTab(self.model)
        self.ml_tab = MLTab(self.model)
        self.summary_tab = SummaryTab(self.model)
        self.uncertainty_tab = UncertaintyTab(self.model)
        self.export_tab = ExportTab(self.model)

        for tool in TOOLS:
            self.workspace.add_tool(tool.id, getattr(self, f"{tool.id}_tab"))

        content_layout.addWidget(self.workspace)
        self.start_page = StartPage()
        self.workspace.set_start_page(self.start_page)
        self.start_page.open_las_requested.connect(self._open_las_dialog)
        self.start_page.load_session_requested.connect(self._on_load_session)
        self.start_page.recent_requested.connect(self._open_recent)
        self.start_page.clear_recent_requested.connect(self._clear_recent)
        self.workspace.layout_changed.connect(self._refresh_window_actions)
        self._refresh_window_actions()

        splitter.addWidget(content_widget)

        # Use stretch factors for responsive sizing
        splitter.setStretchFactor(0, 0)  # Data Browser: fixed width, don't stretch
        splitter.setStretchFactor(1, 1)  # Content: stretch to fill available space

        # Set initial sizes (data browser : content)
        splitter.setSizes([METRICS["panel_default_width"], 1140])

        # Store reference for potential later use
        self.main_splitter = splitter
        splitter.splitterMoved.connect(lambda *_: self._place_banner())

        main_layout.addWidget(splitter)

        # =====================================================================
        # STATUS BAR
        # =====================================================================
        self.statusBar = QStatusBar()
        self.setStatusBar(self.statusBar)
        self.statusBar.showMessage("Ready. Load a LAS file to begin.")
        self.status_progress = QProgressBar()
        self.status_progress.setFixedWidth(120)
        self.status_progress.setTextVisible(False)
        self.status_progress.setVisible(False)
        self.qc_chip = StatusChip()
        self.qc_chip.setToolTip("Quality score of the active well. Click to open Data QC")
        self.qc_chip.clicked.connect(lambda: self.workspace.open("qc"))
        self.qc_chip.setObjectName("QcChip")
        self.qc_chip.setVisible(False)
        self.issues_chip = StatusChip()
        self.issues_chip.setObjectName("IssuesChip")
        self.issues_chip.setToolTip(
            "Warnings of the active well's last run. Click to open them in Diagnostics")
        self.issues_chip.clicked.connect(self._on_issues_chip)
        self.issues_chip.setVisible(False)
        self.stale_label = StatusChip("Out of date: run the analysis (F5)")
        self.stale_label.clicked.connect(self._run_from_shortcut)
        self.stale_label.setObjectName("StaleLabel")
        self.stale_label.setVisible(False)
        self.statusBar.addPermanentWidget(self.stale_label)
        self.statusBar.addPermanentWidget(self.issues_chip)
        self.statusBar.addPermanentWidget(self.status_progress)
        self.statusBar.addPermanentWidget(self.qc_chip)
        self._restoring = False
        # True while a session is being installed: its signals are not user edits.
        self._session_swap = False

    def _setup_connections(self):
        """Connect signals and slots."""
        # Data browser refresh on any data change
        for signal in (
            self.model.formation_tops_loaded,
            self.model.core_data_loaded,
            self.params_window.curve_mapping_widget.mapping_changed,
        ):
            signal.connect(lambda *_: self.data_browser.rebuild())
        self.model.project.pc_changed.connect(lambda _keys: self.data_browser.rebuild())
        self.params_window.run_requested.connect(self._run_from_shortcut)
        self.params_window.calculate_rw_rsh_clicked.connect(self._on_calculate_rw_rsh)
        self.params_window.calculate_shale_clicked.connect(self._on_calculate_shale)
        self.params_window.apply_shale_clicked.connect(self._on_apply_shale)
        self.params_window.calculate_perm_clicked.connect(self._on_calculate_perm)

        self.params_window.parameters_updated.connect(self._on_parameters_updated)
        self.params_window.revert_applied.connect(self._on_params_reverted)
        self.params_window.uncertainty_config_changed.connect(self._refresh_uncertainty_actions)
        self.params_window.bit_size_changed.connect(self._on_bit_size_changed)
        self.params_window.curve_mapping_widget.mapping_changed.connect(
            self._on_mapping_changed_before_run)
        self.log_tab.template_problem.connect(
            lambda message: self.show_banner("warning", message))
        self.uncertainty_runner.started.connect(self._refresh_uncertainty_actions)
        self.uncertainty_runner.started.connect(self._on_uncertainty_started)
        self.uncertainty_runner.finished.connect(self._refresh_uncertainty_actions)
        self.model.parameters_changed.connect(self._on_parameters_updated)
        self.model.scoped_params_changed.connect(self._on_scoped_params_changed)

        # Unsaved-changes tracking: only signals that change saved content. Not
        # well_updated (results, stale flags, errors), analysis_complete,
        # scope_changed or active_well_changed.
        self.model.dirty_changed.connect(lambda _dirty: self._refresh_window_title())
        for signal in (
            self.model.data_loaded,
            self.model.merge_complete,
            self.model.core_data_loaded,
            self.model.formation_tops_loaded,
            self.model.project.wells_changed,
            self.model.project.tops_changed,
            getattr(self.model.project, "pc_changed", None),
        ):
            if signal is not None:
                signal.connect(self._on_content_changed)
        for signal in (self.model.parameters_changed, self.model.scoped_params_changed):
            signal.connect(self._on_parameter_edited)
        self.model.formation_tops_loaded.connect(self._on_tops_or_core_changed)
        self.model.formation_tops_loaded.connect(self._on_tops_of_results_changed)
        self.model.core_data_loaded.connect(self._on_tops_or_core_changed)
        self.model.core_data_loaded.connect(self.log_tab.core_changed)
        # The export service already words the message ("Exported to ...").
        self.export_tab.export_succeeded.connect(
            lambda message: self.show_banner("success", message)
        )
        self.summary_tab.well_activated.connect(self._on_well_selected)
        # Rock typing switch / applied definitions: only the Summary's Rock types group follows.
        self.model.parameters_changed.connect(self.summary_tab.refresh_rock_types)
        self.rock_tab.run_all_requested.connect(self._on_run_all)
        # "Needs X first" links: every tool names the place, the main window opens it.
        for tool in (self.cond_tab, self.rock_tab, self.shf_tab, self.summary_tab,
                     self.uncertainty_tab):
            tool.navigate_requested.connect(self._on_goto_target)
        self.cond_tab.recipe_changed.connect(self._on_conditioning_changed)
        # Saturation height: Apply fit, Accept and the settings re-check the wells' stale flags.
        self.shf_tab.run_all_requested.connect(self._on_run_all)
        self.shf_tab.stale_requested.connect(lambda keys: self._recompute_stale(keys or None))
        # LRLC Workbench: settings writes re-check staleness; it never runs the analysis itself.
        self.lrlc_tab.run_all_requested.connect(self._on_run_all)
        self.lrlc_tab.stale_requested.connect(lambda keys: self._recompute_stale(keys or None))
        self.lrlc_tab.guard_toggled.connect(lambda _on: self._sync_lrlc_guard_action())
        self.lrlc_tab.navigate_requested.connect(self._on_goto_target)
        # Machine Learning: settings writes re-check staleness; training never overlaps a run.
        self.ml_tab.stale_requested.connect(lambda keys: self._recompute_stale(keys or None))
        self.ml_tab.navigate_requested.connect(self._on_goto_target)
        self.ml_tab.busy_changed.connect(self._on_ml_busy_changed)
        self.ml_tab.service.progress.connect(self._on_ml_progress)

        # Batch analysis signals
        self.batch_runner.started.connect(self._on_batch_started)
        self.batch_runner.progress.connect(self._on_batch_progress)
        self.batch_runner.well_progress.connect(self._on_well_progress)
        self.batch_runner.well_completed.connect(self._on_well_completed)
        self.batch_runner.well_failed.connect(self._on_well_failed)
        self.batch_runner.finished.connect(self._on_batch_finished)

        # Monte Carlo lifecycle (the tab and menu action come later)
        self.uncertainty_runner.progress.connect(self._on_uncertainty_progress)
        self.uncertainty_runner.completed.connect(self._on_uncertainty_completed)
        self.uncertainty_runner.failed.connect(self._on_uncertainty_failed)
        self.uncertainty_runner.finished.connect(self._on_uncertainty_finished)
        # The Uncertainty tab draws lazily (when visible); stale checks are cheap hash compares.
        tab = self.uncertainty_tab
        self.uncertainty_result_changed.connect(tab.update_display)
        self.uncertainty_runner.started.connect(lambda *_: tab.set_running(True))
        self.uncertainty_runner.finished.connect(lambda *_: tab.set_running(False))
        self.uncertainty_runner.progress.connect(tab.set_progress)
        tab.run_requested.connect(lambda: self.run_uncertainty())
        tab.cancel_requested.connect(lambda: self.cancel_uncertainty())
        for signal in (self.model.parameters_changed, self.model.scoped_params_changed,
                       self.params_window.uncertainty_config_changed):
            signal.connect(lambda *_: tab.refresh_stale())
        # Adding or removing a well can drop the result (Project clears it); update_display
        # notices that and is otherwise a no-op.
        self.model.project.wells_changed.connect(lambda *_: tab.update_display())
        self.diag_tab.goto_requested.connect(self._on_goto_target)

        # Merge service signals
        self.merge_service.started.connect(self._on_merge_started)
        self.merge_service.progress.connect(self._on_merge_progress)
        self.merge_service.completed.connect(self._on_merge_completed)
        self.merge_service.error.connect(self._on_merge_error)

        # Export signals
        self.export_tab.export_csv.connect(self._on_export_csv)
        self.export_tab.export_excel.connect(self._on_export_excel)
        self.export_tab.run_wells_requested.connect(self._on_export_run_wells)
        self.batch_runner.finished.connect(self._return_to_export_tab)
        self.export_service.export_complete.connect(self.export_tab.show_export_success)
        self.export_service.export_error.connect(self._on_export_error)

        # Wells
        project = self.model.project
        project.active_well_changed.connect(self._on_active_well_changed)
        project.wells_changed.connect(self._on_wells_changed)
        if hasattr(self.data_browser, "well_selected"):
            self.data_browser.well_selected.connect(self._on_well_selected)
        if hasattr(self.data_browser, "remove_well_requested"):
            self.data_browser.remove_well_requested.connect(self._on_remove_well_requested)

        # Model signals
        self.model.data_loaded.connect(self._on_data_loaded)
        self.model.analysis_complete.connect(self._on_results_updated)
        # The Rock Typing tab also follows the core and the wells; a new active well reaches it
        # through _on_active_well_changed (well part only).
        # Bursts (core for N wells, several wells_changed) coalesce into one refresh.
        for signal in (self.model.core_data_loaded, self.model.project.wells_changed):
            signal.connect(self._mark_rock_tab_dirty)
        # What the Conditioning tool shows: the core, the zones, the bit size and the last run.
        for signal in (self.model.core_data_loaded, self.model.formation_tops_loaded,
                       self.model.analysis_complete, self.params_window.bit_size_changed,
                       self.params_window.curve_mapping_widget.mapping_changed):
            signal.connect(lambda *_: self.workspace.mark_dirty("cond"))
        # Pc data, the wells and the results reach the Saturation-Height tab when it is visible.
        # The tops too: its Contacts step has a row for each zone.
        for signal in (getattr(self.model.project, "pc_changed", None),
                       self.model.project.wells_changed, self.model.project.tops_changed,
                       self.model.formation_tops_loaded):
            if signal is not None:
                signal.connect(self._mark_shf_tab_dirty)
        # LRLC results, parameters, scoped values and the wells reach the Workbench when visible.
        for signal in (self.model.analysis_complete, self.model.parameters_changed,
                       self.model.scoped_params_changed, self.model.project.active_well_changed,
                       self.model.project.wells_changed):
            signal.connect(self._mark_lrlc_tab_dirty)
        for signal in (self.model.analysis_complete, self.model.project.active_well_changed,
                       self.model.project.wells_changed, self.model.scoped_params_changed):
            signal.connect(self._mark_ml_tab_dirty)

    def _on_about_triggered(self):
        """Show the About dialog."""
        dialog = AboutDialog(self)
        dialog.exec()

    def _set_theme(self, name: str):
        """Switch theme through the theme manager (if any)."""
        if self.theme_manager:
            self.theme_manager.set_theme(name)

    # ------------------------------------------------------------ drag and drop
    _TABLE_SUFFIXES = (".csv", ".tsv", ".txt", ".xlsx")

    @classmethod
    def _dropped_files(cls, mime) -> tuple:
        """``(kind, paths)`` of the local files of a drag: ``las`` (any number; other files in
        the drag are left out), else one ``session`` or one ``table``; ``("", [])`` for the
        rest."""
        if mime is None or not mime.hasUrls():
            return "", []
        paths = [url.toLocalFile() for url in mime.urls() if url.isLocalFile()]
        las = [p for p in paths if p.lower().endswith(".las")]
        if las:
            return "las", las
        if len(paths) == 1 and paths[0].lower().endswith(".json"):
            return "session", paths
        if len(paths) == 1 and paths[0].lower().endswith(cls._TABLE_SUFFIXES):
            return "table", paths
        return "", []

    def _can_open_dropped(self) -> bool:
        action = self.actions_.get("open_las")
        if action is None or not action.isEnabled():    # disabled while loading or restoring
            return False
        # The menu stays available during a run, so a drop checks the runners itself.
        return not (self.batch_runner.is_running() or self.uncertainty_runner.is_running()
                    or self.ml_tab.service.is_busy())

    def dragEnterEvent(self, event):                     # noqa: N802 (Qt name)
        if self._dropped_files(event.mimeData())[0] and self._can_open_dropped():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):                      # noqa: N802 (Qt name)
        self.dragEnterEvent(event)

    def dropEvent(self, event):                          # noqa: N802 (Qt name)
        """Open what was dropped as its entry in the File menu does: LAS files, a session, or
        a table, whose kind is asked for in a menu. While something runs nothing is accepted."""
        kind, files = self._dropped_files(event.mimeData())
        if not kind or not self._can_open_dropped():
            event.ignore()
            return
        event.acceptProposedAction()
        if kind == "las":
            self._on_las_files_selected(files)
            return
        # A question or a menu waits for the user; the drag must have ended by then, or the
        # program the file comes from waits too.
        pos = self.mapToGlobal(event.position().toPoint())
        self._after_drop(lambda: self._open_dropped(kind, files[0], pos))

    def _after_drop(self, call):
        timer = QTimer(self)                # a child timer goes with the window
        timer.setSingleShot(True)
        timer.timeout.connect(call)
        timer.timeout.connect(timer.deleteLater)
        timer.start(0)

    def _open_dropped(self, kind: str, path: str, pos):
        if not self._can_open_dropped():
            return
        if kind == "session":
            self._load_session_file(path)
            return
        self._drop_menu = self._table_menu(path)
        self._drop_menu.popup(pos)

    def _table_menu(self, path: str) -> QMenu:
        """What a dropped table can be opened as. The file is not read to guess its kind."""
        menu = QMenu(self)
        title = menu.addAction(f"Open {os.path.basename(path)} as".replace("&", "&&"))
        title.setEnabled(False)
        menu.addSeparator()
        for key, text, opener in (
                ("open_tops", "Formation Tops", self._on_tops_file_selected),
                ("open_core", "Core Data", self._on_core_file_selected),
                ("open_pc", "Pc Data", self._on_pc_file_selected),
                ("open_survey", "Deviation Survey", self._on_survey_file_selected)):
            entry = menu.addAction(self.actions_[key].icon(), text)
            entry.triggered.connect(lambda _=False, f=opener: self._open_table(f, path))
        return menu

    def _open_table(self, opener, path: str):
        if self._can_open_dropped() and self._require_active_well("tables"):
            opener(path)

    def _open_las_dialog(self):
        """Open LAS file dialog."""
        from PyQt6.QtWidgets import QFileDialog

        files, _ = QFileDialog.getOpenFileNames(
            self, "Open LAS File(s)", "", "LAS Files (*.las *.LAS);;All Files (*)"
        )
        if files:
            self._on_las_files_selected(files)

    def _open_tops_dialog(self):
        """Open formation tops file dialog."""
        from PyQt6.QtWidgets import QFileDialog

        if not self._require_active_well("formation tops"):
            return

        file, _ = QFileDialog.getOpenFileName(
            self, "Open Formation Tops", "", "Tables (*.txt *.csv *.tsv *.xlsx);;All Files (*)"
        )
        if file:
            self._on_tops_file_selected(file)

    def _open_core_dialog(self):
        """Open core data file dialog."""
        from PyQt6.QtWidgets import QFileDialog

        if not self._require_active_well("core data"):
            return

        file, _ = QFileDialog.getOpenFileName(
            self, "Open Core Data", "", "Tables (*.txt *.csv *.tsv *.xlsx);;All Files (*)"
        )
        if file:
            self._on_core_file_selected(file)

    def _open_pc_dialog(self):
        """Open capillary pressure data file dialog."""
        from PyQt6.QtWidgets import QFileDialog

        if not self._require_active_well("Pc data"):
            return

        file, _ = QFileDialog.getOpenFileName(
            self, "Open Pc Data", "", "Tables (*.txt *.csv *.tsv *.xlsx);;All Files (*)"
        )
        if file:
            self._on_pc_file_selected(file)

    def closeEvent(self, event):
        if not self._confirm_discard("close"):
            event.ignore()
            return
        busy = self._busy or (
            "analysis" if self.batch_runner.is_running()
            else "uncertainty" if self.uncertainty_runner.is_running()
            else "ml" if self.ml_tab.service.is_busy() else None
        )
        if busy:
            if not self._confirm_quit(busy):
                event.ignore()
                return
        # Not only when busy: a cancelled run or a fit can still hold a thread.
        self._stop_workers()
        settings = QSettings(QSettings.defaultFormat(), QSettings.Scope.UserScope, "Petrophyter Team", "Petrophyter")
        settings.setValue("ui/geometry", self.saveGeometry())
        settings.setValue("ui/windowState", self.saveState())
        settings.setValue("ui/splitterSizes", self.main_splitter.saveState())
        settings.setValue(
            "ui/dataBrowserVisible", self.actions_["toggle_browser"].isChecked()
        )
        settings.remove("ui/activeTab")  # an index saved by v2.0.0 and older
        settings.setValue("ui/workspaceLayout", json.dumps(self.workspace.layout_state()))
        settings.setValue("ui/paramsFloating", self.params_window.isFloating())
        settings.setValue("ui/paramsDockWidth", self.params_window.docked_width())
        if self.params_window.floating_geometry() is not None:
            settings.setValue("ui/paramsWindowGeometry", self.params_window.floating_geometry())
        self.params_window.close()
        super().closeEvent(event)

    def _stop_workers(self):
        """Cancel every background task, then wait for the threads that are still running.

        Late results are dropped and queued runnables are discarded. A pool destroyed under a
        live worker can crash or hang the process on exit. All pools share one limit of
        QUIT_WAIT_MS, so closing never waits forever.
        """
        # The analysis is cancelled by batch_runner.shutdown() below, the first to be waited for.
        self.uncertainty_runner.cancel()
        self.ml_tab.cancel_task()
        self._cancel_restore()
        self.rock_tab.abandon_fit()
        self.shf_tab.abandon_fit()
        cancel_lrlc = getattr(self.lrlc_tab, "cancel_workers", None)
        if cancel_lrlc is not None:
            cancel_lrlc()
        # The Rock Typing, Saturation-Height and deconvolution workers use the global pool.
        pools = [self.merge_service.thread_pool, getattr(self, "_load_pool", None),
                 self._restore_pool, QThreadPool.globalInstance()]
        pools = [pool for pool in pools if pool is not None]
        for pool in pools[:-1]:
            pool.clear()
        timer = QElapsedTimer()
        timer.start()

        def left() -> int:
            return max(0, QUIT_WAIT_MS - int(timer.elapsed()))

        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            ended = [self.batch_runner.shutdown(left()), self.ml_tab.service.wait(left()),
                     self.uncertainty_runner._pool.waitForDone(left())]
            ended += [pool.waitForDone(left()) for pool in pools]
        finally:
            QApplication.restoreOverrideCursor()
        if not all(ended):
            logger.warning("A background task was still running after %s ms at close",
                           QUIT_WAIT_MS)

    def _restore_ui_state(self):
        settings = QSettings(QSettings.defaultFormat(), QSettings.Scope.UserScope, "Petrophyter Team", "Petrophyter")
        geometry = settings.value("ui/geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)
        else:
            self.showMaximized()
        state = settings.value("ui/windowState")
        if state is not None:
            self.restoreState(state)
        splitter = settings.value("ui/splitterSizes")
        if splitter is not None:
            self.main_splitter.restoreState(splitter)
        visible = settings.value("ui/dataBrowserVisible", True, type=bool)
        self.data_browser.setVisible(visible)
        self.actions_["toggle_browser"].setChecked(visible)
        # The Parameters window comes back docked or floating, as it was, but closed.
        self.params_window.restore_place(
            settings.value("ui/paramsFloating", False, type=bool),
            settings.value("ui/paramsWindowGeometry"),
            settings.value("ui/paramsDockWidth", 0, type=int))
        self.params_window.hide()
        # The windows come back as they were left; the first time, Data QC is the open tool.
        try:
            layout = json.loads(settings.value("ui/workspaceLayout", "", type=str) or "null")
        except ValueError:
            layout = None
        if not self.workspace.apply_layout(layout):
            self.workspace.open("qc")
        self._refresh_start_page()
        self.log_tab.report_saved_problems()

    def _refresh_start_page(self):
        """The start page is the empty state: shown while no well is loaded. The first well
        opens Data QC."""
        empty = len(self.model.project) == 0
        was_shown = self.workspace.start_page_shown()
        if empty:
            self.start_page.refresh()
            self.workspace.show_start_page(True)
        elif was_shown:
            self.workspace.open("qc")

    def _open_recent(self, path: str, kind: str):
        if not os.path.isfile(path):
            remove_recent(path)
            self.start_page.refresh()
            self.show_banner("warning", f"File not found: {path}")
            return
        if kind == "session":
            self._load_session_file(path)
        else:
            self._on_las_files_selected([path])

    def _clear_recent(self):
        clear_recent()
        self.start_page.refresh()

    def _note_recent(self, path: str, kind: str):
        add_recent(path, kind)
        self.start_page.refresh()

    def _set_rendering(self, choice: str):
        """View > Rendering. The status bar says what is in use, which can differ from what
        was asked (GPU chosen on a PC without OpenGL)."""
        rendering().set_choice(choice)
        # With PETROPHYTER_RENDERING set the choice does not change: the tick goes back to it
        # and the status bar says why.
        key = {AUTO: "render_auto", GPU: "render_gpu", SOFTWARE: "render_software"}
        self.actions_[key[rendering().choice()]].setChecked(True)
        self.statusBar.showMessage(
            rendering().fixed_note() or f"Rendering: {rendering().describe()}")

    def _on_rendering_fell_back(self, reason: str):
        self.show_banner(
            "warning",
            f"The log view had an OpenGL error ({reason}) and now draws in software. "
            "Choose View → Rendering → Automatic to try the GPU again.")

    def _close_current_tool(self):
        current = self.workspace.current()
        if current is not None:
            self.workspace.close_tool(current)

    def _refresh_window_actions(self):
        """The Window menu follows the workspace: its view, and what can be done in it."""
        ws = self.workspace
        windows = not ws.is_classic() and not ws.start_page_shown()
        self.actions_["window_tabbed"].setChecked(ws.view() == VIEW_TABBED)
        self.actions_["window_subwindows"].setChecked(ws.view() == VIEW_WINDOWS)
        for key in ("window_tabbed", "window_subwindows"):
            self.actions_[key].setEnabled(windows)
        for preset in PRESETS:
            self.actions_[f"layout_{preset.id}"].setEnabled(windows)
        self.layouts_button.setEnabled(windows)
        for key in ("window_tile", "window_cascade"):
            self.actions_[key].setEnabled(ws.can_arrange())
        self.actions_["window_close"].setEnabled(windows and ws.current() is not None)
        self.actions_["window_close_all"].setEnabled(windows and bool(ws.open_ids()))

    def _apply_preset(self, preset_id: str):
        """Window > Layouts. Two tools side by side come before the Data Browser: where they
        fit only without it, it is hidden, and the status bar says how to get it back."""
        ws = self.workspace
        need = ws.preset_width(preset_id)
        browser = (self.data_browser.width() + self.main_splitter.handleWidth()
                   if not self.data_browser.isHidden() else 0)
        have = ws.arrange_width()
        hidden = bool(browser) and have < need <= have + browser
        if hidden:
            self.actions_["toggle_browser"].setChecked(False)
            self._toggle_browser(False)
            self.main_splitter.refresh()         # the workspace takes the room now
        if ws.apply_preset(preset_id):
            title = PRESET_BY_ID[preset_id].title
            self.statusBar.showMessage(
                f"Layout: {title}." + (" The Data Browser is hidden to make room; Ctrl+B shows it."
                                       if hidden else ""))

    def _fill_window_list(self):
        """The open tools at the end of the Window menu; the open one is ticked."""
        from PyQt6.QtGui import QAction
        from themes.icon_loader import get_icon

        menu = self._menus["window"]
        for action in self._window_list_actions:
            menu.removeAction(action)
            action.deleteLater()
        self._window_list_actions = []
        ws = self.workspace
        for tool in TOOLS:
            # Behind the start page there is nothing to go to.
            if ws.start_page_shown() or not ws.is_open(tool.id):
                continue
            action = QAction(get_icon(tool.icon), tool.title, menu)
            action.setCheckable(True)
            action.setChecked(ws.current() == tool.id)
            action.triggered.connect(lambda _=False, t=tool.id: ws.open(t))
            menu.addAction(action)
            self._window_list_actions.append(action)
        self._window_list_sep.setVisible(bool(self._window_list_actions))

    def _toggle_browser(self, checked: bool):
        """Show or hide the left panel (retargeted to the Data Browser in Task 12C)."""
        self.data_browser.setVisible(checked)
        self._place_banner()

    def _open_user_guide(self):
        from PyQt6.QtCore import QUrl
        from PyQt6.QtGui import QDesktopServices

        path = self._user_guide_path()
        if not os.path.isfile(path):
            self.show_banner("warning", f"User guide not found: {path}")
        elif not QDesktopServices.openUrl(QUrl.fromLocalFile(path)):
            self.show_banner("warning", f"The user guide did not open. Open this file: {path}")

    @staticmethod
    def _user_guide_path() -> str:
        """docs/user-guide.md in the source tree, or among the files of a packaged build."""
        if getattr(sys, "frozen", False):
            root = sys._MEIPASS        # where the .spec puts its datas
        else:
            root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        return os.path.join(root, "docs", "user-guide.md")

    def _refresh_window_title(self):
        name = None
        active = self.model.active_well
        if active is not None:
            name = active.display_name or os.path.basename(str(active.las_filename))
        elif self.model.las_filename:
            name = os.path.basename(str(self.model.las_filename))
        if name and len(self.model.project) > 1:
            name = f"{name} · {len(self.model.project)} wells"
        session = os.path.basename(str(self.model.session_path)) if self.model.session_path else None
        parts = [p for p in (session, name) if p]
        title = " — ".join(parts + ["Petrophyter"])
        self.setWindowTitle(f"*{title}" if self.model.dirty else title)

    def _build_actions(self):
        from PyQt6.QtGui import QAction, QActionGroup, QKeySequence
        from themes.icon_loader import get_icon

        def act(key, text, icon=None, shortcut=None, slot=None, checkable=False):
            action = QAction(text, self)
            if icon:
                action.setIcon(get_icon(icon))
                self._action_icons[key] = icon
            if shortcut:
                action.setShortcut(QKeySequence(shortcut))
            if slot:
                action.triggered.connect(slot)
            action.setCheckable(checkable)
            self.actions_[key] = action
            return action

        self.actions_ = {}
        self._action_icons = {}
        act("new_project", "New Project", "file-plus", "Ctrl+N", self._on_new_project)
        act("open_las", "Open LAS File(s)…", "folder-open", "Ctrl+O", self._open_las_dialog)
        act("open_tops", "Open Formation Tops…", "layers", None, self._open_tops_dialog)
        act("open_core", "Open Core Data…", "database", None, self._open_core_dialog)
        act("open_pc", "Open Pc Data…", "database", None, self._open_pc_dialog)
        act("open_survey", "Open Deviation Survey…", "spline", None, self._open_survey_dialog)
        act("survey_settings", "Deviation Survey of Active Well…", "spline", None,
            self._on_survey_settings)
        act("save_merged", "Save Merged LAS…", "download", None, self._on_download_merged)
        act("exit", "Exit", "log-out", None, self.close)
        act("save_session", "Save Session…", "save", "Ctrl+S", self._on_save_session)
        act("save_session_as", "Save Session As…", "save", "Ctrl+Shift+S", self._on_save_session_as)
        act("load_session", "Load Session…", "folder-input", "Ctrl+Shift+O", self._on_load_session)
        act("run_analysis", "Run Analysis", "play", "F5", self._on_run_analysis)
        act("run_all", "Run All Wells", "layers", "Ctrl+Shift+R", self._on_run_all)
        act("run_uncertainty", "Run Uncertainty…", "sigma", None, self.run_uncertainty)
        act("stop_uncertainty", "Stop Monte Carlo", "circle-stop", None, self.cancel_uncertainty)
        # Esc is bound to the action, which is enabled only while a run is active.
        act("stop_analysis", "Stop analysis", "circle-stop", "Esc", self._on_stop_analysis)
        act("toggle_browser", "Data Browser", "panel-left", "Ctrl+B",
            self._toggle_browser, checkable=True)
        act("theme_light", "Light", "sun", None, lambda: self._set_theme("light"), checkable=True)
        # View > Rendering: how the Interactive log view draws
        render_group = QActionGroup(self)
        render_group.setExclusive(True)
        for key, text, icon, choice, tip in (
                ("render_auto", "Automatic", "wand-sparkles", AUTO,
                 "Use the GPU when one is found, software drawing otherwise"),
                ("render_gpu", "GPU", "zap", GPU, "Draw the Interactive log view with OpenGL"),
                ("render_software", "Software", "cpu", SOFTWARE,
                 "Draw the Interactive log view on the processor")):
            act(key, text, icon, None, lambda _=False, c=choice: self._set_rendering(c),
                checkable=True)
            self.actions_[key].setStatusTip(tip)
            self.actions_[key].setChecked(rendering().choice() == choice)
            render_group.addAction(self.actions_[key])
        act("theme_dark", "Dark", "moon", None, lambda: self._set_theme("dark"), checkable=True)
        act("user_guide", "User Guide", "book-open", None, self._open_user_guide)
        act("about", "About Petrophyter", "info", None, self._on_about_triggered)
        act("references", "Scientific References…", "book-open", None, self._on_references)
        act("lrlc_workbench", "LRLC Screening…", "activity", "Ctrl+L",
            lambda: self.show_lrlc("screening"))
        act("rt_cutoff_overlay", "Rt Cutoff Overlay…", "scissors", None,
            lambda: self.show_lrlc("screening", "rt_cutoff"))
        act("variable_mn", "Variable m/n…", "calculator", None,
            lambda: self.show_lrlc("remediation", "variable_mn"))
        act("rt_invasion", "Radial Invasion Correction…", "move", None,
            lambda: self.show_lrlc("remediation", "invasion"))
        act("rt_decon", "Rt Deconvolution\u2026", "spline", None,
            lambda: self.show_lrlc("remediation", "decon"))
        act("rt_laminated", "Laminated Sand Rt (Hagiwara)…", "layers", None,
            lambda: self.show_lrlc("remediation", "laminated"))
        act("rt_pyrite", "Pyrite Correction…", "hexagon", None,
            lambda: self.show_lrlc("remediation", "pyrite"))
        act("lrlc_guard", "Shoulder-bed Guard (laminated zones)", None, None,
            self._on_lrlc_guard_toggled, checkable=True)
        self.actions_["lrlc_guard"].setChecked(True)
        # One entry per tool (Interpretation menu; Export in File), from the registry
        for tool in TOOLS:
            act(f"tool_{tool.id}", tool.title, tool.icon, tool.shortcut,
                lambda _=False, t=tool.id: self.workspace.open(t))
        # Window menu: how the tools are laid out in the workspace
        act("window_tabbed", "Tabbed View", "panel-top", None,
            lambda: self.workspace.set_view(VIEW_TABBED), checkable=True)
        act("window_subwindows", "Sub-window View", "app-window", None,
            lambda: self.workspace.set_view(VIEW_WINDOWS), checkable=True)
        view_group = QActionGroup(self)
        view_group.setExclusive(True)
        for key in ("window_tabbed", "window_subwindows"):
            view_group.addAction(self.actions_[key])
        act("window_tile", "Tile", "layout-grid", None, lambda: self.workspace.tile())
        act("window_cascade", "Cascade", "copy", None, lambda: self.workspace.cascade())
        for preset in PRESETS:
            act(f"layout_{preset.id}", preset.title, preset.icon, None,
                lambda _=False, i=preset.id: self._apply_preset(i))
            self.actions_[f"layout_{preset.id}"].setStatusTip(preset.tip)
            self.actions_[f"layout_{preset.id}"].setToolTip(preset.tip)
        act("window_close", "Close", "x", "Ctrl+W", self._close_current_tool)
        act("window_close_all", "Close All", "circle-x", None,
            lambda: self.workspace.close_all())
        for key, title, _menu, icon in PAGES:
            act(f"page_{key}", f"{title}…", icon, None,
                lambda _=False, k=key: self.params_window.open_page(k))
        # The window always opens on its first page; a menu item of one page opens that page.
        act("params_window", "Parameters Window", "sliders-horizontal", "Ctrl+P",
            self._show_params_window)
        act("params_docked", "Dock Parameters Window", "panel-right", None,
            self._dock_params_window, checkable=True)
        self.actions_["params_docked"].setChecked(True)
        self.actions_["params_docked"].setStatusTip(
            "Beside the workspace, or as a window of its own")
        for key in ("run_analysis", "run_all", "toggle_browser", "params_window", "lrlc_workbench"):
            self.actions_[key].setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        self.actions_["page_core"].setEnabled(False)
        self.actions_["open_survey"].setEnabled(False)
        self.actions_["survey_settings"].setEnabled(False)
        group = QActionGroup(self)
        group.addAction(self.actions_["theme_light"])
        group.addAction(self.actions_["theme_dark"])
        self.actions_["run_analysis"].setEnabled(False)
        self.actions_["run_all"].setEnabled(False)
        self.actions_["stop_analysis"].setEnabled(False)
        self.actions_["run_uncertainty"].setEnabled(False)
        self.actions_["stop_uncertainty"].setEnabled(False)
        self.actions_["save_merged"].setEnabled(False)
        self.actions_["toggle_browser"].setChecked(True)

    def _build_menus(self):
        from themes.icon_loader import get_icon

        bar = self.menuBar()
        self._menus = {}
        # Left to right in the order of the work: load, set up, run, interpret.
        file_menu = bar.addMenu("&File")
        self._menus["file"] = file_menu
        for key in ("new_project", None, "open_las", "open_tops", "open_core", "open_pc",
                    "open_survey", "survey_settings", None,
                    "save_session", "save_session_as", "load_session", None,
                    "tool_export", "save_merged", None, "exit"):
            file_menu.addSeparator() if key is None else file_menu.addAction(self.actions_[key])

        # Parameters: the Parameters window and each of its pages, by the page's group
        parameters = bar.addMenu("&Parameters")
        self._menus["parameters"] = parameters
        parameters.addAction(self.actions_["params_window"])
        group = None
        for key, _title, page_group, _icon in PAGES:
            if page_group != group:
                parameters.addSeparator()
                group = page_group
            parameters.addAction(self.actions_[f"page_{key}"])

        run_menu = bar.addMenu("&Run")
        self._menus["run"] = run_menu
        for key in ("run_analysis", "run_all", "stop_analysis", None,
                    "run_uncertainty", "stop_uncertainty"):
            run_menu.addSeparator() if key is None else run_menu.addAction(self.actions_[key])

        # Interpretation: the tools of the workspace, by group. Export is a tool too, but it
        # is the last step of the work and sits in File.
        interpretation = bar.addMenu("&Interpretation")
        self._menus["interpretation"] = interpretation
        for index, group in enumerate(TOOL_GROUPS):
            if index:
                interpretation.addSeparator()
            for tool in TOOLS:
                if tool.group != group:
                    continue
                interpretation.addAction(self.actions_[f"tool_{tool.id}"])
                if tool.id == "lrlc":
                    self._add_lrlc_panels_menu(interpretation)

        view = bar.addMenu("&View")
        view.addAction(self.actions_["toggle_browser"])
        view.addAction(self.actions_["params_docked"])
        self._menus["view"] = view
        self._menus["view_theme_sep"] = view.addSeparator()
        window_menu = bar.addMenu("&Window")
        self._menus["window"] = window_menu
        for key in ("window_tabbed", "window_subwindows", None, "window_tile",
                    "window_cascade", None, "window_close", "window_close_all"):
            (window_menu.addSeparator() if key is None
             else window_menu.addAction(self.actions_[key]))
        layouts = QMenu("Layouts", window_menu)
        window_menu.insertMenu(self.actions_["window_tile"], layouts)
        self._menus["layouts"] = layouts
        self._action_icons["layouts_menu"] = "layout-grid"
        self.actions_["layouts_menu"] = layouts.menuAction()
        layouts.menuAction().setIcon(get_icon("layout-grid"))
        for preset in PRESETS:
            layouts.addAction(self.actions_[f"layout_{preset.id}"])
        layouts.setToolTipsVisible(True)
        self._window_list_sep = window_menu.addSeparator()
        self._window_list_actions = []
        window_menu.aboutToShow.connect(self._fill_window_list)
        render_menu = view.addMenu("Rendering")
        self._action_icons["render_menu"] = "monitor"
        self.actions_["render_menu"] = render_menu.menuAction()
        render_menu.menuAction().setIcon(get_icon("monitor"))
        for key in ("render_auto", "render_gpu", "render_software"):
            render_menu.addAction(self.actions_[key])
        self._menus["rendering"] = render_menu
        rendering().fell_back.connect(self._on_rendering_fell_back)
        theme_menu = view.addMenu("Theme")
        self._action_icons["theme_menu"] = "palette"
        self.actions_["theme_menu"] = theme_menu.menuAction()
        theme_menu.menuAction().setIcon(get_icon("palette"))
        theme_menu.addAction(self.actions_["theme_light"])
        theme_menu.addAction(self.actions_["theme_dark"])
        help_menu = bar.addMenu("&Help")
        help_menu.addAction(self.actions_["user_guide"])
        help_menu.addAction(self.actions_["references"])
        help_menu.addAction(self.actions_["about"])

    def _add_lrlc_panels_menu(self, menu):
        """The panels and sections of the LRLC Workbench, right under its entry."""
        from themes.icon_loader import get_icon

        panels = menu.addMenu("LRLC Panels")
        self._menus["lrlc_panels"] = panels
        self._action_icons["lrlc_panels_menu"] = "activity"
        self.actions_["lrlc_panels_menu"] = panels.menuAction()
        panels.menuAction().setIcon(get_icon("activity"))
        for key in ("lrlc_workbench", "rt_cutoff_overlay", "variable_mn", None, "rt_laminated",
                    "rt_pyrite", "rt_invasion", "rt_decon", None, "lrlc_guard"):
            panels.addSeparator() if key is None else panels.addAction(self.actions_[key])

    def _build_toolbar(self):
        from PyQt6.QtCore import QSize
        from PyQt6.QtWidgets import QToolBar

        toolbar = QToolBar("Main")
        toolbar.setObjectName("MainToolbar")
        toolbar.setMovable(False)
        toolbar.setFloatable(False)
        toolbar.setIconSize(QSize(18, 18))
        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        # The button opens LAS files; its arrow lists every kind of file, as in the File menu.
        self.open_button = QToolButton()
        self.open_button.setDefaultAction(self.actions_["open_las"])
        self.open_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.open_button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        open_menu = QMenu(self.open_button)
        for key in ("open_las", "open_tops", "open_core", "open_pc", "open_survey"):
            open_menu.addAction(self.actions_[key])
        self.open_button.setMenu(open_menu)
        toolbar.addWidget(self.open_button)
        toolbar.addAction(self.actions_["save_session"])
        params_button = QToolButton()
        params_button.setDefaultAction(self.actions_["params_window"])
        params_button.setText("Parameters")
        params_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        params_button.setProperty("variant", "ghost")
        toolbar.addWidget(params_button)
        self.params_button = params_button
        toolbar.addSeparator()
        self.run_button = _PrimaryToolButton("play")
        self.run_button.setDefaultAction(self.actions_["run_analysis"])
        self.run_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        toolbar.addWidget(self.run_button)
        self.run_all_button = QToolButton()
        self.run_all_button.setDefaultAction(self.actions_["run_all"])
        self.run_all_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.run_all_button.setProperty("variant", "ghost")
        self._run_all_action = toolbar.addWidget(self.run_all_button)
        self._run_all_action.setVisible(False)
        self.stop_button = QToolButton()
        self.stop_button.setDefaultAction(self.actions_["stop_analysis"])
        self.stop_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.stop_button.setProperty("variant", "ghost")
        toolbar.addWidget(self.stop_button)
        # Why Run (or Run All Wells) cannot be used now; hidden while both can.
        from themes.helpers import set_status

        self.run_reason = ElidingLabel()       # a long reason gives way to the buttons
        self.run_reason.setObjectName("RunReason")
        set_status(self.run_reason, "muted")
        self._run_reason_action = toolbar.addWidget(self.run_reason)
        self._run_reason_action.setVisible(False)
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        toolbar.addWidget(spacer)
        self.well_selector = None
        self._well_selector_action = None
        if WellSelector is not None:
            self.well_selector = WellSelector()
            self.well_selector.set_project(self.model.project)
            self.well_selector.well_selected.connect(self._on_well_selected)
            self._well_selector_action = toolbar.addWidget(self.well_selector)
            self._well_selector_action.setVisible(False)
        # How the tools are laid out: tabs or windows, and the layouts of common work.
        self.view_buttons = []
        for key in ("window_tabbed", "window_subwindows"):
            button = QToolButton()
            button.setDefaultAction(self.actions_[key])
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
            button.setAccessibleName(self.actions_[key].text())
            button.setObjectName("ViewButton")
            toolbar.addWidget(button)
            self.view_buttons.append(button)
        self.layouts_button = QToolButton()
        self.layouts_button.setObjectName("LayoutsButton")
        self.layouts_button.setText("Layouts")
        self.layouts_button.setToolTip("Layouts: arrange the tools for a kind of work")
        self.layouts_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.layouts_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.layouts_button.setMenu(self._menus["layouts"])
        self._refresh_layouts_icon()
        toolbar.addWidget(self.layouts_button)
        # Last, so it is the first to go where the toolbar is too narrow for everything.
        self.well_indicator = _WellIndicator()
        toolbar.addWidget(self.well_indicator)
        self.addToolBar(toolbar)
        self.main_toolbar = toolbar

    def resizeEvent(self, event):                        # noqa: N802 (Qt name)
        super().resizeEvent(event)
        if hasattr(self, "main_toolbar"):
            self._fit_toolbar()

    def _fit_toolbar(self):
        """Names only where the toolbar has room for them, so that the view buttons and Layouts
        stay on it: Layouts has its name in a wide window; Save and Stop are icons in a narrow
        one that also holds the well selector and Run All Wells."""
        named = Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        icon = Qt.ToolButtonStyle.ToolButtonIconOnly
        wide = self.width() >= WIDE_TOOLBAR
        crowded = not wide and len(self.model.project) > 1
        self.layouts_button.setToolButtonStyle(named if wide else icon)
        save = self.main_toolbar.widgetForAction(self.actions_["save_session"])
        for button in (save, self.stop_button):
            button.setToolButtonStyle(icon if crowded else named)

    def _refresh_layouts_icon(self):
        from themes.icon_loader import get_icon

        self.layouts_button.setIcon(get_icon("layout-grid"))

    def _params_note(self, message: str, kind: str = "warning"):
        """A note about an action of the Parameters window: shown in that window while it is
        open, where the user looks, else on the main banner."""
        if not self.params_window.isHidden():
            self.params_window.show_note(kind, message)
        else:
            self.show_banner(kind, message)

    def show_banner(self, kind: str, message: str, action_text: str = None, on_action=None,
                    leaves: bool = False):
        self.banner.show_message(kind, message, action_text, on_action, leaves=leaves)

    def _show_run_success(self, message: str, on_screen: bool):
        """The note after a run without warnings. On Data QC, which shows no results, it has a
        shortcut to the log of the active well; it never moves the user by itself."""
        if on_screen and self.workspace.current() == "qc":
            self.show_banner("success", message, "Open Log Display",
                             lambda: self.workspace.open("log"), leaves=True)
        else:
            self.show_banner("success", message)

    def _show_params_window(self):
        """Open the Parameters window on its first page. One that is already open only comes
        to the front: the page being worked on stays."""
        window = self.params_window
        if window.isHidden():
            window.open_page("scope")
        else:
            window.bring_to_front()

    def _dock_params_window(self, docked: bool):
        """View > Dock Parameters Window. It opens when it was closed, so the choice is seen."""
        window = self.params_window
        window.setFloating(not docked)
        if window.isHidden():
            window.open_page("scope")
        else:
            window.bring_to_front()

    def _place_banner(self):
        """Put the note card at the bottom of the Data Browser, as wide as that panel. With
        the panel hidden it keeps the same corner of the window."""
        banner = self.banner
        if banner.isHidden():
            return
        host, gap = self.centralWidget(), SP["sm"]
        panel = self.data_browser
        width = panel.width() if not panel.isHidden() else METRICS["panel_default_width"]
        banner.fit_width(max(METRICS["panel_min_width"], width) - 2 * gap)
        banner.move(gap, max(gap, host.height() - banner.height() - gap))
        banner.raise_()

    def eventFilter(self, obj, event):
        if obj is self.centralWidget() and event.type() == QEvent.Type.Resize:
            self._place_banner()
        return super().eventFilter(obj, event)

    def update_qc_chip(self, score):
        from themes.helpers import set_status

        if score is None:
            self.qc_chip.setVisible(False)
            return
        self.qc_chip.setText(f"QC {score}/100")
        set_status(
            self.qc_chip,
            "success" if score >= 90 else "warning" if score >= 70 else "error",
        )
        self.qc_chip.setVisible(True)

    def _refresh_qc_chip(self):
        score = getattr(self.model.qc_report, "overall_quality_score", None)
        self.update_qc_chip(None if score is None else round(score))

    def _set_progress(self, value: int, message: str = None):
        self.status_progress.setVisible(0 < value < 100)
        self.status_progress.setValue(value)
        if message:
            self.statusBar.showMessage(message)

    def _recompute_stale(self, keys=None):
        """Stale = the well's current parameters differ from those of its last run (§5.5)."""
        project = self.model.project
        wells = project.wells if keys is None else [
            ds for ds in (project.get(k) for k in keys) if ds is not None
        ]
        changed = []
        for ds in wells:
            stale = bool(ds.calculated and self.model.well_params_hash(ds) != ds.run_params_hash)
            if stale != ds.stale:
                ds.stale = stale
                changed.append(ds.key)
        self._sync_stale_label()
        for key in changed:
            project.well_updated.emit(key)
        self.uncertainty_tab.refresh_stale()

    def _on_content_changed(self, *_):
        """Wells, tops, core or merge data changed (not while a session is being installed)."""
        if not self._session_swap:
            self.model.mark_dirty()

    def _on_parameter_edited(self, *_):
        """A parameter changed; programmatic widget refreshes and session installs do not count."""
        if not self._restoring and not self._session_swap:
            self.model.mark_dirty()

    def _on_parameters_updated(self, *_):
        """A project-level or active-well parameter changed (programmatic restores are ignored)."""
        if not self._restoring:
            self._recompute_stale()

    def _on_scoped_params_changed(self, key: str):
        if not self._restoring:
            self._recompute_stale([key] if key else None)

    def _on_params_reverted(self, key: str):
        """Revert to last run restored parameters: reload the well's controls (U12)."""
        if key == self.model.project.active_key:
            self._refresh_active_well_ui()
        # Project values are shared, so any well's stale state may have changed.
        self._recompute_stale()

    def _on_tops_or_core_changed(self, *_):
        active = self.model.project.active_key
        if active is not None and not self._restoring:
            self._recompute_stale([active])

    def _on_tops_of_results_changed(self):
        """New tops of a well that was run: its log and the Zone lists are drawn again. A log
        of the loaded curves has them before a run too."""
        if self.model.calculated:
            self.workspace.mark_dirty("log", "petro", "export")
        elif self.log_tab.can_draw():
            self.workspace.mark_dirty("log")

    def _on_bit_size_changed(self):
        """The bit size is saved with the well and drawn on the log. A run depends on it only
        when the well has a caliper rule for bad hole."""
        self.model.mark_dirty()
        self._redraw_log_curves()
        self._on_tops_or_core_changed()

    def _on_conditioning_changed(self, part: str):
        """The Conditioning tool changed the recipe of the active well. What reads that part
        follows, and the run is out of date when it depends on it."""
        active = self.model.project.active_key
        if active is None:
            return
        self.model.mark_dirty()
        if part == "despike":
            # A curve was added, changed or removed: the curve lists and every tool follow.
            self._refresh_active_well_ui()
        elif part == "core_shift":
            # As when core data are loaded: the log, the Data Browser, Rock Typing (which finds
            # out whether its definitions need a new fit) and Diagnostics follow.
            self.model.core_data_loaded.emit()
            self.workspace.mark_dirty("diag", "ml", "export")
        self._recompute_stale([active])
        self.params_window.refresh_change_summary()

    def _on_mapping_changed_before_run(self, *_):
        """A log of the loaded curves follows the mapping; results keep the curves of their run
        until the next one."""
        if not self.model.calculated:
            self._redraw_log_curves()

    def _redraw_log_curves(self):
        if not self.workspace.is_dirty("log"):        # else it catches up when it is shown
            self.log_tab.curves_changed()

    def _sync_stale_label(self):
        """Show the stale label for the active well's flag."""
        from themes.helpers import set_status

        active = self.model.active_well
        stale = bool(active is not None and active.calculated and active.stale)
        if stale:
            set_status(self.stale_label, "warning")
            pw = getattr(self, "params_window", None)
            lines = pw.change_lines() if pw is not None else []
            self.stale_label.setToolTip(
                ("Changes since the last run:\n" + "\n".join(lines) + "\n" if lines else "")
                + "Click to run the analysis")
        self.stale_label.setVisible(stale)
        self._sync_issues_chip()
        self.data_browser.set_results_stale(stale)

    def _sync_issues_chip(self):
        """The number of warnings and errors of the active well's last run."""
        from themes.helpers import set_status

        active = self.model.active_well
        counts = issue_counts(collect_issues(active)) if active is not None else {}
        parts = [f"{n} {kind}" + ("" if n == 1 else "s")
                 for kind in ("error", "warning") if (n := counts.get(kind, 0))]
        self.issues_chip.setText(", ".join(parts))
        set_status(self.issues_chip, "error" if counts.get("error") else "warning")
        self.issues_chip.setVisible(bool(parts))

    def _on_issues_chip(self):
        if self.model.active_well is not None:
            self._review_issues(self.model.project.active_key)

    def _run_from_shortcut(self):
        """Run Analysis asked for outside the menu: the status bar and the Parameters window."""
        action = self.actions_["run_analysis"]
        if action.isEnabled():              # trigger() ignores isEnabled()
            action.trigger()

    # ---- well identity / depth sanity helpers ---------------------------

    @staticmethod
    def _fmt_depth(value: float) -> str:
        from PyQt6.QtCore import QLocale

        return QLocale().toString(float(value), "f", 1)

    def _log_depth_range(self):
        data = self.model.las_data
        if data is None or len(data) == 0:
            return None
        col = "DEPTH" if "DEPTH" in data.columns else data.columns[0]
        series = data[col].dropna()
        if series.empty:
            return None
        return float(series.min()), float(series.max())

    def _depth_overlap_warnings(self) -> list:
        """Warn when tops or core lie entirely outside the log depth range."""
        rng = self._log_depth_range()
        if rng is None:
            return []
        lo, hi = rng
        spans = []
        tops = self.model.formation_tops
        if tops is not None and getattr(tops, "formations", None):
            spans.append((
                "Formation tops",
                min(f.top_depth for f in tops.formations),
                max(f.bottom_depth for f in tops.formations),
            ))
        core = self.model.core_data
        cdata = getattr(core, "data", None)
        ccol = getattr(core, "depth_col", None)
        if cdata is not None and ccol in getattr(cdata, "columns", []):
            depths = cdata[ccol].dropna()
            if not depths.empty:
                spans.append(("Core depths", float(depths.min()), float(depths.max())))
        out = []
        for label, a, b in spans:
            if b < lo or a > hi:
                out.append(
                    f"{label} ({self._fmt_depth(a)}–{self._fmt_depth(b)} ft) "
                    f"do not overlap the log depth range "
                    f"({self._fmt_depth(lo)}–{self._fmt_depth(hi)} ft). "
                    "Check the depth unit."
                )
        return out

    @staticmethod
    def _parser_diagnostics(parser) -> list:
        """Notes a tops / core parser collected: rows left out, TVD and porosity warnings."""
        lines = list(getattr(parser, "notes", None) or [])
        excluded = list(getattr(parser, "excluded_rows", None) or [])
        if excluded:
            first = ", ".join(str(line) for line, _ in excluded[:3] if line is not None)
            lines.append(
                f"{len(excluded)} row(s) excluded (line {first}"
                f"{'...' if len(excluded) > 3 else ''}): {excluded[0][1]}"
            )
        for name in ("tvd_warning", "porosity_warning"):
            text = getattr(parser, name, None)
            if text:
                lines.append(text)
        return lines

    def _ml_restore_offer(self):
        """``(note, action text, action)`` when a restored session holds ML models to retrain."""
        specs = self.model.project.ml.get("specs") or {}
        if not specs or self.model.project.ml_models:
            return ()
        if not ml_available():
            return ("This session uses ML models that cannot be retrained here (scikit-learn is "
                    "not installed).",)
        text = retrain_text(len(specs))
        return (f"This session holds {len(specs)} ML model{'s' if len(specs) != 1 else ''} that "
                "need retraining. Nothing trains automatically.", text, self._retrain_ml_from_banner)

    def _show_load_notes(self, parser=None, extra=(), ml_note=None, action_text=None, on_action=None):
        """One banner for load-time notes so none hides another."""
        lines = list(extra)
        if parser is not None:
            if getattr(parser, "depth_unit_warning", None):
                lines.append(parser.depth_unit_warning)
            lines.extend(getattr(parser, "unit_warnings", None) or [])
            lines.extend(self._parser_diagnostics(parser))
        lines.extend(self._depth_overlap_warnings())
        if ml_note:
            lines.append(ml_note)
        if lines:
            only_info = all(l.startswith("Reloaded ") for l in lines)
            kind, text = "info" if only_info else "warning", "\n".join(lines)
            if action_text:
                self.show_banner(kind, text, action_text, on_action)
            else:
                self.show_banner(kind, text)

    def _sync_model_from_ui(self):
        self.params_window.update_model_from_ui()

    def _refresh_core_actions(self):
        self.actions_["page_core"].setEnabled(self.params_window.core_unit_combo.isEnabled())

    # Actions that could replace the data under a running worker, per busy kind.
    _LOAD_ACTIONS = (
        "open_las", "open_tops", "open_core", "open_pc", "open_survey", "survey_settings",
        "run_analysis", "run_all",
    )
    _BUSY_ACTIONS = {
        "load": ("new_project", "load_session") + _LOAD_ACTIONS,
        # New Project and Load Session stay available: they cancel the restore.
        # Save Session would save a half-restored project.
        "restore": _LOAD_ACTIONS + ("save_session", "save_session_as"),
    }
    _BUSY_TIPS = {
        "load": "Unavailable while files are loading",
        "restore": "Unavailable while a session is loading",
    }
    _QUIT_QUESTIONS = {
        "analysis": "Analysis is still running. Quit anyway?",
        "uncertainty": "Monte Carlo is still running. Quit anyway?",
        "ml": "A machine-learning task is still running. Quit anyway?",
        "load": "Files are still loading. Quit anyway?",
        "restore": "A session is still loading. Quit anyway?",
    }

    def _set_busy(self, kind):
        """The only place that disables actions for a running load or restore.

        ``kind`` is "load", "restore" or None (idle: normal gating applies).
        """
        if self._busy:
            for key, tip in self._busy_status_tips.items():
                self.actions_[key].setStatusTip(tip)
            self._busy_status_tips = {}
        self._busy = kind or None
        if kind:
            keys = self._BUSY_ACTIONS[kind]
            self._busy_status_tips = {key: self.actions_[key].statusTip() for key in keys}
            for key in keys:
                self.actions_[key].setEnabled(False)
                self.actions_[key].setStatusTip(self._BUSY_TIPS[kind])
        self._refresh_action_states()

    def _refresh_action_states(self):
        """Normal gating of the data and run actions; busy actions stay disabled."""
        busy = set(self._BUSY_ACTIONS.get(self._busy, ()))
        for key in ("new_project", "open_las", "open_tops", "open_core", "open_pc",
                    "load_session", "save_session", "save_session_as"):
            if key not in busy:
                self.actions_[key].setEnabled(True)
        self._refresh_import_actions()
        self._refresh_run_action()

    def _confirm_quit(self, kind: str) -> bool:
        reply = QMessageBox.question(
            self,
            "Quit Petrophyter",
            self._QUIT_QUESTIONS[kind],
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return reply == QMessageBox.StandardButton.Yes

    def _refresh_action_icons(self):
        """Re-render action icons in the current theme's color."""
        from themes.icon_loader import get_icon

        for key, name in self._action_icons.items():
            self.actions_[key].setIcon(get_icon(name))

    def _handle_theme_change(self, theme: str):
        """Refresh widgets when theme changes."""
        self._refresh_action_icons()
        self._refresh_layouts_icon()
        self.workspace.refresh_theme()
        self.start_page.refresh_theme()
        self.data_browser.refresh_theme()
        self.params_window.refresh_theme()
        self.banner.refresh_theme()
        for tab in [
            getattr(self, "qc_tab", None),
            getattr(self, "cond_tab", None),
            getattr(self, "petro_tab", None),
            getattr(self, "log_tab", None),
            getattr(self, "diag_tab", None),
            getattr(self, "rock_tab", None),
            getattr(self, "shf_tab", None),
            getattr(self, "lrlc_tab", None),
            getattr(self, "ml_tab", None),
            getattr(self, "summary_tab", None),
            getattr(self, "uncertainty_tab", None),
            getattr(self, "export_tab", None),
        ]:
            if tab and hasattr(tab, "refresh_theme"):
                tab.refresh_theme()

    # =========================================================================
    # LAS FILE HANDLING
    # =========================================================================

    def _on_las_files_selected(self, file_paths: list):
        """Open one or more LAS files (several files go through the Load Summary)."""
        paths = [p for p in file_paths if p]
        if not paths:
            return
        if self._bulk_loading:
            self.statusBar.showMessage("Another load is still running")
            return
        self._las_asked = {os.path.normcase(os.path.abspath(p)) for p in paths}
        if len(paths) == 1:
            self._load_single_las(paths[0])
        else:
            self._start_multi_load(paths)

    @_restoring_guard
    def _load_single_las(self, file_path: str):
        """Load a single LAS file as one well."""
        try:
            self.statusBar.showMessage(f"Loading {os.path.basename(file_path)}...")
            item = parse_file(file_path)
            if not item.ok:
                QMessageBox.critical(
                    self,
                    "Error",
                    _failure_message("Failed to load LAS file", item.error),
                )
                self.statusBar.showMessage("Failed to load LAS file")
                return
            self._begin_load([[item]])
        except Exception as e:
            self._abort_load()
            logger.exception("Unexpected failure loading LAS file %s", file_path)
            QMessageBox.critical(
                self, "Error", _failure_message("Failed to load LAS file", e)
            )
            self.statusBar.showMessage("Error loading file")

    def _start_multi_load(self, paths: list):
        """Parse several files off the GUI thread, then show the Load Summary."""
        from PyQt6.QtCore import QThreadPool

        self._bulk_loading = True
        self._set_busy("load")
        self.statusBar.showMessage(f"Reading {len(paths)} LAS files...")
        self._set_progress(1, None)
        worker = LoadWorker(paths)
        worker.signals.progress.connect(self._on_load_progress)
        worker.signals.completed.connect(self._on_files_parsed)
        worker.signals.error.connect(self._on_load_error)
        self._load_worker = worker  # keep the signal object alive
        if not hasattr(self, "_load_pool"):
            self._load_pool = QThreadPool()
        self._load_pool.start(worker)

    def _on_load_progress(self, message: str, percent: int):
        self._set_progress(max(percent, 1), message)

    def _on_load_error(self, error: str):
        self._abort_load()
        QMessageBox.critical(self, "Error", error)
        self.statusBar.showMessage("Failed to read LAS files")

    def _on_files_parsed(self, parsed: list):
        """Show the Load Summary for parsed files, then load the chosen groups."""
        self._load_worker = None
        self._set_progress(0, "")
        if not any(item.ok for item in parsed):
            details = "\n".join(f"{p.name}: {p.error}" for p in parsed if p.error)
            self._abort_load()
            QMessageBox.warning(
                self, "Warning", "None of the selected files could be read." + (
                    f"\n{details}" if details else ""
                ),
            )
            self.statusBar.showMessage("Failed to load LAS files")
            return
        dialog = LoadSummaryDialog(
            parsed, self.model.merge_step, self.model.merge_gap_limit, self
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            self._abort_load()
            self.statusBar.showMessage("Load cancelled")
            return
        step, gap = dialog.merge_settings()
        notes = [f"{p.name}: {p.error}" for p in parsed if not p.ok]
        self._begin_load(dialog.groups(), step, gap, multi_file=True, notes=notes)

    def _abort_load(self):
        self._bulk_loading = False
        self._load_queue = []
        self._load_current = None
        self._load_worker = None
        self._set_busy(None)
        self._set_progress(0, "")

    def _begin_load(self, groups, step=None, gap=None, multi_file=False, notes=()):
        """Build one well per group (merging multi-file groups), then activate the last."""
        self._bulk_loading = True
        self._set_busy("load")
        self._load_queue = [list(group) for group in groups if group]
        self._load_notes = list(notes)
        self._load_added = []
        self._load_multi_file = multi_file
        self._load_current = None
        if step is not None:
            self._load_step, self._load_gap = float(step), float(gap)
            self.model.merge_step, self.model.merge_gap_limit = self._load_step, self._load_gap
        self._advance_load()

    def _advance_load(self):
        """Build singles immediately; start the next merge and wait for it."""
        while self._load_queue:
            group = self._load_queue.pop(0)
            if len(group) == 1:
                self._add_built_well(group, None)
                continue
            self._load_current = group
            self.merge_service.merge_files(
                [item.parser for item in group],
                [item.name for item in group],
                self._load_step,
                self._load_gap,
            )
            return
        self._finish_load()

    def _add_built_well(self, files, merge_result, extra_notes=()):
        names = ", ".join(item.name for item in files)
        try:
            ds = build_well(files, merge_result)
        except Exception as exc:
            logger.exception("Failed to build a well from %s", names)
            self._load_notes.append(
                _failure_message(f"Could not load {names}", exc).replace("\n", " ")
            )
            return
        previous = self.model.project.get(ds.key)
        if previous is not None:
            # Same well key: a reload. The well's own tops/core/scope carry over.
            for field in ("formation_tops", "analysis_mode",
                          "selected_formations", "overrides", "zone_overrides", "survey",
                          "bit_size"):
                setattr(ds, field, getattr(previous, field))
            ds.display_name = previous.display_name or ds.display_name
            self._load_notes.append(f"Reloaded {ds.display_name}")
            self._load_notes.extend(carry_over(ds, previous))
        prefix = f"{ds.display_name}: " if self._load_multi_file else ""
        for item in files:
            parser = item.parser
            if getattr(parser, "depth_unit_warning", None):
                self._load_notes.append(prefix + parser.depth_unit_warning)
            self._load_notes.extend(
                prefix + line for line in (getattr(parser, "unit_warnings", None) or [])
            )
        self._load_notes.extend(prefix + line for line in extra_notes)
        key = self.model.add_well(ds, activate=False)
        self._load_added.append(key)

    def _finish_load(self):
        self._bulk_loading = False
        self._load_current = None
        self._set_busy(None)
        self._refresh_uncertainty_actions()
        self._set_progress(0, "")
        added = self._load_added
        notes = list(dict.fromkeys(self._load_notes))
        if added:
            # Always refresh, even when the last well was already active (reload).
            self.model.project.set_active(added[-1], force=True)
            active = self.model.active_well
            if len(added) == 1 and not self._load_multi_file and active is not None:
                self.statusBar.showMessage(
                    f"Loaded: {active.display_name} ({len(active.las_data)} rows)"
                )
            else:
                self.statusBar.showMessage(f"Loaded {len(added)} well(s)")
        elif notes:
            self.statusBar.showMessage("No wells were loaded")
        self._show_load_notes(None, notes)

    # ---- merge of one group ----
    def _on_merge_started(self):
        """Handle merge started."""
        self._set_progress(1, "Merging...")
        self.statusBar.showMessage("Merging LAS files...")

    def _on_merge_progress(self, message: str, percent: int):
        """Handle merge progress."""
        self._set_progress(percent, message)

    def _on_merge_completed(self, merged_df, merge_report):
        """One group finished merging: build its well, then continue the queue."""
        group = self._load_current
        if group is None:
            return
        self._load_current = None
        self._set_progress(100, "Complete")
        extra = list(getattr(merge_report, "warnings", None) or [])
        self._add_built_well(
            group, {"merged_df": merged_df, "merge_report": merge_report}, extra
        )
        self._advance_load()

    def _on_merge_error(self, error: str):
        """A group could not be merged: report it and carry on with the rest."""
        group = self._load_current or []
        self._load_current = None
        self._set_progress(0, "")
        names = ", ".join(item.name for item in group)
        self._load_notes.append(f"Could not merge {names}: {error}")
        self.statusBar.showMessage("Merge failed")
        self._advance_load()

    def _on_download_merged(self):
        """Handle merged LAS download for the active well."""
        from PyQt6.QtWidgets import QFileDialog

        active = self.model.active_well
        if active is None or not active.merged:
            self.show_banner("warning", "The active well is not a merged well.")
            return
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Merged LAS",
            "merged_output.las",
            "LAS Files (*.las);;All Files (*)",
        )

        if file_path:
            with _wait_cursor():
                # The spliced measured curves; a despiked one belongs to the results export,
                # which says how it was made.
                self.export_service.export_las(
                    active.las_data.drop(columns=list(active.conditioned_columns)),
                    active.las_parser.well_info, file_path
                )

    # =========================================================================
    # ACTIVE WELL
    # =========================================================================

    def _on_wells_changed(self):
        self._refresh_window_title()
        self._refresh_import_actions()
        self._refresh_run_action()
        self._note_loaded_las()
        # A session swap empties and refills the project; the start page is set once, after it.
        if hasattr(self, "start_page") and not self._session_swap:
            self._refresh_start_page()
        run_all = getattr(self, "_run_all_action", None)
        if run_all is not None:
            run_all.setVisible(len(self.model.project) > 1)
        action = getattr(self, "_well_selector_action", None)
        if action is not None:
            action.setVisible(len(self.model.project) > 1)
        if hasattr(self, "main_toolbar"):
            self._fit_toolbar()

    def _note_loaded_las(self):
        """A LAS file the user asked for and that became a well goes to the recent files."""
        asked = getattr(self, "_las_asked", None)
        if not asked:
            return
        for ds in self.model.project:
            for source in ds.sources:
                path = source.get("path")
                key = os.path.normcase(os.path.abspath(path)) if path else None
                if key in asked:
                    asked.discard(key)
                    self._note_recent(path, "las")

    def _on_well_selected(self, key: str):
        if key and key in self.model.project:
            self.model.set_active_well(key)

    def _on_remove_well_requested(self, key: str):
        ds = self.model.project.get(key)
        if ds is None:
            return
        blocked = self._remove_blocked_reason()
        if blocked:
            self.show_banner("warning", blocked)
            return
        reply = QMessageBox.question(
            self,
            "Remove Well",
            f"Remove {ds.display_name} from the project?\n\n"
            "Its tops, core data and results will be discarded.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.model.project.remove_well(key)

    def _remove_blocked_reason(self) -> str:
        """Why a well cannot leave the project now; "" when it can. A load, a restore or a
        running task still works on the wells."""
        if self._busy:
            return self._BUSY_TIPS[self._busy]
        for running, task in ((self.batch_runner.is_running(), "the analysis"),
                              (self.uncertainty_runner.is_running(), "Monte Carlo"),
                              (self.ml_tab.service.is_busy(), "the machine-learning task")):
            if running:
                return f"Wait for {task} to finish before removing a well."
        return ""

    def _on_active_well_changed(self, key: str):
        if self._bulk_loading:
            return  # _finish_load refreshes once at the end
        # The Data Browser listens to the same signal (connected earlier) and
        # has already rebuilt itself for this change.
        self._refresh_active_well_ui(browser_fresh=True, rock_well_only=True)

    def _refresh_uncertainty_page(self):
        """The project's Monte Carlo setup was replaced (session load, New Project)."""
        self.params_window.refresh_uncertainty()
        self._refresh_uncertainty_actions()

    def _refresh_uncertainty_actions(self, *_args):
        """Run Uncertainty needs an enabled distribution, no MC run and no batch; Stop needs a run."""
        mc_running = self.uncertainty_runner.is_running()
        link = ("", "")
        if not self.model.project.uncertainty.enabled_names():
            tip = "Enable a distribution on Parameters → Uncertainty"
            link = ("Open Uncertainty", "params.uncertainty")
        elif mc_running:
            tip = "Monte Carlo is running"
        elif self.batch_runner.is_running():
            tip = "Wait for the analysis to finish"
        elif self.ml_tab.service.is_busy():
            tip = "Wait for the machine-learning task to finish"
        elif not any(UncertaintyRunner._has_rt_data(self.model, ds) for ds in self.model.project.wells):
            tip = "Load a well with data and a resistivity (RT) curve"
            link = (("Open Curve Mapping", "params.curves") if len(self.model.project)
                    else ("Open LAS File(s)…", "action.open_las"))
        else:
            tip = ""
        run = self.actions_["run_uncertainty"]
        run.setEnabled(not tip)
        run.setToolTip(tip or "Run the Monte Carlo uncertainty analysis")
        self.uncertainty_tab.set_run_gate(tip, *link)
        self.actions_["stop_uncertainty"].setEnabled(mc_running)

    def _refresh_run_action(self):
        """Run is disabled only while the ACTIVE well is running; other wells may run."""
        self.actions_["stop_analysis"].setEnabled(self.batch_runner.is_running())
        self._refresh_uncertainty_actions()
        self.rock_tab.set_batch_running(self.batch_runner.is_running())
        self.shf_tab.set_batch_running(self.batch_runner.is_running())
        self.lrlc_tab.set_batch_running(self.batch_runner.is_running())
        self.ml_tab.set_batch_running(self.batch_runner.is_running()
                                      or self.uncertainty_runner.is_running())
        if self._busy:
            self._show_run_reason(self._BUSY_TIPS[self._busy])
            return  # _set_busy(None) refreshes
        project = self.model.project
        runner = self.batch_runner
        ml_busy = self.ml_tab.service.is_busy()
        self.actions_["run_analysis"].setEnabled(
            self.model.active_well is not None and not runner.is_pending(project.active_key)
            and not ml_busy
        )
        self.actions_["run_all"].setEnabled(
            not runner.is_running() and not ml_busy
            and any(ds.las_data is not None for ds in project.wells)
        )
        self._show_run_reason(self._run_reason_text())

    def _run_reason_text(self) -> str:
        """Why Run Analysis is disabled, or else why Run All Wells is; "" when both work."""
        project, runner = self.model.project, self.batch_runner
        if self.model.active_well is None:
            return "Open a LAS file to run the analysis"
        if self.ml_tab.service.is_busy():
            return "Wait for the machine-learning task to finish"
        if runner.is_pending(project.active_key):
            return "This well is being analysed"
        if len(project) > 1 and runner.is_running():
            return "Run All Wells is available when the running analysis has finished"
        return ""

    def _show_run_reason(self, text: str):
        """The reason sits beside the Run buttons, where it is seen without hovering."""
        if not hasattr(self, "run_reason"):
            return
        self.run_reason.setText(text)
        self.params_window.set_run_state(self.actions_["run_analysis"].isEnabled(), text)
        self._run_reason_action.setVisible(bool(text))

    @_restoring_guard
    def _refresh_active_well_ui(self, browser_fresh: bool = False, rock_well_only: bool = False):
        """Point every control and tab at the active well.

        ``rock_well_only``: only the active well changed, so the Rock Typing tab refreshes its
        well part (pay table, log overlay) instead of everything.
        """
        ds = self.model.active_well
        if ds is None:
            self._refreshed_for = None
            self._reset_ui()
            return
        self._refreshed_for = (ds.key, ds.data_version)
        pw = self.params_window
        data = ds.las_data
        curves = self.model.get_available_curves()
        detected = {k: v for k, v in ds.curve_mapping.items() if v and v != "None"}
        pw.update_available_curves(curves, detected)
        for ctype, combo in pw.curve_mapping_widget.curve_combos.items():
            wanted = ds.curve_mapping.get(ctype, "None") or "None"
            if wanted != "None" and combo.findText(wanted) < 0:
                combo.addItem(wanted)
            combo.blockSignals(True)
            combo.setCurrentText(wanted)
            combo.blockSignals(False)

        mode_widget = pw.analysis_mode_widget
        formations = (
            ds.formation_tops.get_formation_list() if ds.formation_tops is not None else []
        )
        mode_widget.formation_list.blockSignals(True)
        pw.update_formations_list(formations)
        for index in range(mode_widget.formation_list.count()):
            item = mode_widget.formation_list.item(index)
            item.setSelected(item.text() in ds.selected_formations)
        mode_widget.formation_list.blockSignals(False)
        per_formation = ds.analysis_mode == "Per-Formation"
        (mode_widget.per_formation_radio if per_formation
         else mode_widget.whole_well_radio).setChecked(True)
        mode_widget.formation_label.setVisible(per_formation)
        mode_widget.formation_list.setVisible(per_formation)

        pw.set_core_available(ds.core_data is not None)
        self._refresh_core_actions()
        self._refresh_import_actions()

        if data is not None:
            self.well_indicator.set_well(ds.display_name, len(data), len(data.columns))
        else:
            self.well_indicator.set_empty()
        self.actions_["save_merged"].setEnabled(bool(ds.merged))
        self._refresh_run_action()
        self._refresh_qc_chip()
        self._sync_stale_label()
        self._refresh_window_title()
        self._update_all_tabs(rebuild_browser=not browser_fresh, rock_well_only=rock_well_only)

    def _reset_ui(self):
        """Fresh-state UI: no well is active."""
        self._sync_lrlc_guard_action()
        self.banner.clear()
        self.banner.clear_history()     # notes of the wells that are gone
        self.update_qc_chip(None)
        self.stale_label.setVisible(False)
        self.issues_chip.setVisible(False)
        self.data_browser.set_results_stale(False)
        self.data_browser.rebuild()
        self.params_window.reset_ui()
        self._refresh_core_actions()
        self.actions_["save_merged"].setEnabled(False)
        self.well_indicator.set_empty()
        self._refresh_run_action()
        self._refresh_window_title()
        self.qc_tab.reset_ui()
        self.cond_tab.reset_ui()
        self.petro_tab.reset_ui()
        self.log_tab.reset_ui()
        self.diag_tab.reset_ui()
        self.rock_tab.reset_ui()
        self.shf_tab.reset_ui()
        self.lrlc_tab.reset_ui()
        self.ml_tab.reset_ui()
        self.summary_tab.reset_ui()
        self.export_tab.reset_ui()

    # =========================================================================
    # FORMATION TOPS & CORE DATA
    # =========================================================================

    def _require_active_well(self, what: str) -> bool:
        if self.model.active_well is not None:
            return True
        self.show_banner(
            "warning", f"Load a LAS file first. The {what} are attached to the active well.",
            "Open LAS File(s)…", self._open_las_dialog)
        return False

    def _on_tops_file_selected(self, file_path: str):
        """Handle formation tops file selection.

        Tops belong to the active well, unless the file has a well column: then
        the multi-well dialog decides which loaded well gets which rows.
        """
        if not self._require_active_well("formation tops"):
            return
        try:
            tops = FormationTops()
            with open(file_path, "rb") as f:
                with _wait_cursor():
                    read = tops.read_tops_from_buffer(f)
            if read:
                if tops.well_column:
                    self._import_multi_well("tops", file_path)
                    return
                # convert_to_feet() only converts when the unit was detected
                # as meters; feet/undetected files are left unchanged.
                tops.convert_to_feet()
                bounds = self._log_depth_range()
                if bounds is not None:
                    extend_last_bottom(tops, bounds[1])
                active = self.model.active_well
                active.tops_path = file_path
                active.tops_import = None
                active.tops_sha256 = fingerprint_file(file_path)[0]
                self.model.formation_tops = tops

                self.params_window.update_formations_list(tops.get_formation_list())

                self.statusBar.showMessage(
                    f"Loaded {len(tops.formations)} formations"
                )

                self._show_load_notes(tops)

                # Update QC tab
                self.qc_tab.update_display()
            else:
                detail = getattr(tops, "last_error", None)
                logger.error(
                    "Failed to parse formation tops file %s: %s",
                    file_path,
                    detail,
                )
                QMessageBox.warning(
                    self,
                    "Warning",
                    _failure_message("Failed to parse formation tops file", detail),
                )

        except Exception as e:
            logger.exception("Unexpected failure loading formation tops %s", file_path)
            QMessageBox.critical(
                self, "Error", _failure_message("Failed to load formation tops", e)
            )

    def _on_core_file_selected(self, file_path: str):
        """Handle core data file selection.

        Core belongs to the active well, unless the file has a well column: then
        the multi-well dialog decides which loaded well gets which samples.
        """
        if not self._require_active_well("core data"):
            return
        try:
            self._sync_model_from_ui()

            handler = CoreDataHandler()
            depth_unit = self.model.core_depth_unit
            with open(file_path, "rb") as f:
                with _wait_cursor():
                    read = handler.read_core_from_buffer(f, depth_unit=depth_unit)
            if read:
                if handler.well_col:
                    self._import_multi_well("core", file_path)
                    return
                active = self.model.active_well
                active.core_path = file_path
                active.core_depth_unit = depth_unit
                active.core_import = None
                active.core_sha256 = fingerprint_file(file_path)[0]
                extra = self._shift_gone_note(active)
                self.model.core_data = handler
                self.params_window.set_core_available(True)
                self._refresh_core_actions()

                summary = handler.get_summary()

                self.statusBar.showMessage(
                    f"Loaded {summary['n_samples']} core samples"
                )

                self._show_load_notes(handler, extra)
            else:
                QMessageBox.warning(
                    self, "Warning", "Failed to parse core data file"
                )

        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to load core data:\n{str(e)}")

    @staticmethod
    def _shift_gone_note(ds) -> list:
        """Said when a new core replaces one that had a depth shift: it does not carry over."""
        from modules.conditioning import shift_text

        shift = ds.conditioning.get("core_shift")
        return [f"The depth shift of the previous core was removed: {shift_text(shift)}."] if shift else []

    def _on_pc_file_selected(self, file_path: str):
        """Handle a capillary pressure file.

        Pc data belong to the active well, unless the file has a well column: then the
        multi-well dialog decides which loaded well gets which samples. A pressure unit or
        fluid system the file does not state is asked for.
        """
        if not self._require_active_well("Pc data"):
            return
        try:
            self._sync_model_from_ui()
            unit = self.model.core_depth_unit
            handler = PcDataHandler()
            with open(file_path, "rb") as f:
                with _wait_cursor():
                    ok = handler.read_pc_from_buffer(f)
            if ok and handler.well_col:
                self._import_multi_well("pc", file_path)
                return
            if ok and handler.depth_col and not handler.depth_unit_detected \
                    and unit in ("M", "FT"):
                handler = PcDataHandler()
                with open(file_path, "rb") as f:
                    with _wait_cursor():
                        ok = handler.read_pc_from_buffer(f, depth_unit=unit)
            if not ok:
                QMessageBox.warning(
                    self, "Warning",
                    _failure_message("Failed to parse capillary pressure data file",
                                     handler.last_error))
                return
            pc_unit, system = handler.pc_unit, None
            if pc_unit is None:
                pc_unit = self._ask_choice(
                    "Pc unit", "Pressure unit of the Pc column:", PC_UNIT_LABELS)
                if pc_unit is None:
                    return
            if handler.system_needed:
                system = self._ask_choice(
                    "Fluid system", "Fluid system of the measurement:", SYSTEM_LABELS)
                if system is None:
                    return
            if pc_unit != handler.pc_unit or system:
                handler = PcDataHandler()
                with open(file_path, "rb") as f:
                    handler.read_pc_from_buffer(
                        f, depth_unit=unit if unit in ("M", "FT") else "Auto",
                        pc_unit=pc_unit, system=system)
            active = self.model.active_well
            handler.complete_from_core(active.core_original)
            if not handler.curves():
                QMessageBox.warning(
                    self, "Warning",
                    "No Pc sample has porosity and permeability, in the file or in the "
                    "core data of this well.")
                return
            active.pc_data = handler
            active.pc_path = file_path
            active.pc_import = {
                "path": file_path, "pc_unit": handler.pc_unit, "system": system,
                "depth_unit": handler.depth_unit if handler.depth_col else None,
                "columns": dict(handler.columns_detected),
                "sheet": getattr(handler.table_read, "sheet", None),
                "porosity_scale": handler.porosity_scale,
            }
            active.pc_sha256 = fingerprint_file(file_path)[0]
            self._emit_pc_changed([active.key])
            self.statusBar.showMessage(
                f"Loaded {len(handler.curves())} Pc curves ({handler.n_points()} points)")
            self._show_load_notes(handler)
        except Exception as e:
            logger.exception("Failed to load Pc data %s", file_path)
            QMessageBox.critical(self, "Error", f"Failed to load Pc data:\n{str(e)}")

    def _ask_choice(self, title: str, label: str, options: dict):
        """Ask for one of ``options`` ({value: text}); None when cancelled."""
        from PyQt6.QtWidgets import QInputDialog

        texts = list(options.values())
        text, ok = QInputDialog.getItem(self, title, label, texts, 0, False)
        if not ok:
            return None
        return next(k for k, v in options.items() if v == text)

    def _emit_pc_changed(self, keys: list):
        """Tell the project the Pc data of ``keys`` changed (once per import)."""
        signal = getattr(self.model.project, "pc_changed", None)
        if signal is not None:
            signal.emit(list(keys))
        else:
            self.model.mark_dirty()

    # ---- multi-well import (one file, many wells) ----

    # ---- deviation survey ----

    def _open_survey_dialog(self):
        """Pick a table of survey stations for one or several loaded wells."""
        from PyQt6.QtWidgets import QFileDialog

        if not self._require_active_well("deviation surveys"):
            return
        file, _ = QFileDialog.getOpenFileName(
            self, "Open Deviation Survey", "", "Tables (*.txt *.csv *.tsv *.xlsx);;All Files (*)")
        if file:
            self._on_survey_file_selected(file)

    def _survey_rows(self, file_path: str, unit: str = "Auto"):
        """``(rows, notes)`` of the survey dialog for a file, matched to the loaded wells."""
        parsed = read_survey(file_path, unit)
        project = self.model.project
        wells = [(ds.key, ds.well_info) for ds in project.wells]
        targets = {}
        named = {p.name: p for p in parsed.parts if p.name}
        if named:
            matches, _ = assign_to_wells(named, wells, parsed.well_kind)
            targets = {part.name: key for key, part in matches.items()}
        rows = [{"name": p.name, "stations": p.stations,
                 "target": targets.get(p.name) if p.name else project.active_key}
                for p in parsed.parts]
        return rows, parsed.notes()

    def _on_survey_file_selected(self, file_path: str):
        try:
            with _wait_cursor():
                rows, notes = self._survey_rows(file_path)
        except (OSError, ValueError) as exc:
            logger.error("Failed to read the survey %s: %s", file_path, exc)
            self.show_banner(
                "warning", _failure_message("Failed to read the deviation survey", exc))
            return
        dialog = SurveyDialog(self.model.project.wells, rows, notes,
                              reread=lambda unit: self._survey_rows(file_path, unit), parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._apply_surveys(dialog.records(file_path, fingerprint_file(file_path)[0]))

    def _on_survey_settings(self):
        """The survey of the active well: its stations, tie-in, switch, and Remove Survey."""
        ds = self.model.project.active
        if ds is None or not ds.survey:
            return
        old = ds.survey
        dialog = SurveyDialog(
            [ds], [{"name": old.get("source") or "Survey", "stations": old["stations"],
                    "target": ds.key, "tie_in": old.get("tie_in")}],
            use=bool(old.get("use")), edit=True,
            title=f"Deviation Survey of {ds.display_name or ds.key}", parent=self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self._apply_surveys({ds.key: {}} if dialog.removed
                            else dialog.records(old.get("source"), old.get("sha256")))

    def _apply_surveys(self, records: dict):
        """Store ``{well key: survey record}`` ({} removes it) and refresh what reads the TVD."""
        project = self.model.project
        changed = [k for k, record in records.items()
                   if project.get(k) is not None and project.get(k).survey != record]
        for key in changed:
            project.get(key).survey = records[key]
        if not changed:
            return
        self.model.mark_dirty()
        self._recompute_stale(changed)
        for key in changed:
            project.well_updated.emit(key)
        if project.active_key in changed:
            self._refresh_active_well_ui()
            self.params_window._update_temperature_readout()
        self._refresh_import_actions()
        removed = sum(not records[k] for k in changed)
        self.statusBar.showMessage(
            "Deviation survey removed" if removed
            else f"Deviation survey stored for {len(changed)} well(s)")

    def _refresh_import_actions(self, *_):
        if self._busy:
            return  # _set_busy(None) refreshes
        self.actions_["open_survey"].setEnabled(len(self.model.project) > 0)
        active = self.model.project.active
        self.actions_["survey_settings"].setEnabled(bool(active is not None and active.survey))

    def _import_multi_well(self, kind: str, file_path: str):
        """Show the import dialog for a tops / core file with a well column; apply on OK."""
        what = {"tops": "Formation tops", "pc": "Pc data"}.get(kind, "Core data")
        if len(self.model.project) == 0:
            self.show_banner("warning", f"Load a LAS file first. {what} are assigned to loaded wells.")
            return
        try:
            if kind == "core":
                self._sync_model_from_ui()
            options = ImportOptions(kind=kind)
            parsed = parse_import_file(file_path, options)
            if (kind == "core" and not parsed.depth_unit_detected
                    and self.model.core_depth_unit in ("M", "FT")):
                options.depth_unit = self.model.core_depth_unit   # the Core Matching setting
            dialog = MultiWellImportDialog(
                kind, file_path, well_refs(self.model.project, kind),
                parsed=parsed, options=options, parent=self,
            )
        except ValueError as exc:
            name = os.path.basename(file_path)
            if str(exc) == "no well column":
                self.show_banner(
                    "warning",
                    f"{name} has no well column. Use "
                    f"{'Open Pc Data' if kind == 'pc' else 'Open ' + what}… "
                    "to attach it to the active well.",
                )
            else:
                logger.error("Failed to read %s: %s", file_path, exc)
                QMessageBox.warning(
                    self, "Warning", _failure_message(f"Failed to parse {what.lower()} file", exc)
                )
            return
        except Exception as exc:
            logger.exception("Unexpected failure reading %s", file_path)
            QMessageBox.critical(
                self, "Error", _failure_message(f"Failed to load {what.lower()}", exc)
            )
            return
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._apply_import_plan(dialog.plan)

    @_restoring_guard
    def _apply_import_plan(self, plan) -> None:
        """Write a confirmed import plan to the project (GUI thread, all or nothing).

        Every part is built first (``build_parts``, in feet); if that fails one banner
        reports it and nothing changes. Then, for each Assign / Replace row, the well's
        tops or core, file path and import record are set; the active well goes through
        the model setters so ``formation_tops_loaded`` / ``core_data_loaded`` fire.

        ``ds.core_depth_unit`` is the plan's effective unit ("M" or "FT"), not "FT": the
        stored core is already in feet, but a session written by 2.0-style code (or the
        fallback when the import record no longer matches) re-reads the file with this
        value, and "FT" on a metres file would skip the conversion.
        """
        project = self.model.project
        try:
            parts = build_parts(plan, plan.wells)
        except ValueError as exc:
            self.show_banner("warning", f"Nothing was changed: {exc}")
            return
        kind = plan.kind
        active_key = project.active_key
        changed, details = [], []
        for row in plan.rows:
            key = row.target_key
            if row.action not in ("assign", "replace") or key not in parts:
                continue
            ds = project.get(key)
            part, record = parts[key], import_record(plan, row)
            if kind == "tops":
                ds.tops_path, ds.tops_import = plan.path, record
                ds.tops_sha256 = fingerprint_file(plan.path)[0]
                if key == active_key:
                    self.model.formation_tops = part
                else:
                    ds.formation_tops = part
                details.extend(self._tops_scope_notes(ds, part, row))
            elif kind == "pc":
                # Pc data never touch model.core_data and do not affect a run.
                ds.pc_data, ds.pc_path, ds.pc_import = part, plan.path, record
                ds.pc_sha256 = fingerprint_file(plan.path)[0]
            else:
                ds.core_path, ds.core_import = plan.path, record
                ds.core_sha256 = fingerprint_file(plan.path)[0]
                ds.core_depth_unit = plan.effective_unit
                details.extend(f"{ds.display_name}: {n}" for n in self._shift_gone_note(ds))
                if key == active_key:
                    self.model.core_data = part
                else:
                    ds.core_data = part
            changed.append(key)
            if row.coverage_note:
                details.append(row.coverage_note)
            details.extend(f"{ds.display_name}: {n}" for n in row.notes)
        if kind == "pc":
            if changed:
                self._emit_pc_changed(changed)
        else:
            for key in changed:
                project.well_updated.emit(key)
            if changed:
                # Core for a non-active well emits only well_updated.
                self.model.mark_dirty()
            if kind == "tops":
                project.tops_changed.emit(list(changed))
            elif changed:
                # These tools use the core of every well, not only of the active one.
                self._mark_rock_tab_dirty()
                self._mark_ml_tab_dirty()
            self._recompute_stale(changed)
            if active_key in changed:
                self._refresh_active_well_ui()
            else:
                self._refresh_core_actions()

        kept = sum(1 for r in plan.rows if r.action == "keep" and r.target_key)
        skipped = len(plan.rows) - len(changed) - kept
        noun = {"tops": "Formation tops", "pc": "Pc data"}.get(kind, "Core data")
        head = f"{noun} assigned to " \
               f"{len(changed)} well{'' if len(changed) == 1 else 's'}"
        extra = ([f"{kept} kept existing"] if kept else []) + \
                ([f"{skipped} skipped"] if skipped else [])
        head += f" ({', '.join(extra)})." if extra else "."
        if plan.no_well_rows:
            n = len(plan.no_well_rows)
            head += f" {n} row{'' if n == 1 else 's'} without a well " \
                    f"{'was' if n == 1 else 'were'} excluded."
        details.extend(n for n in plan.notes if "without a well" not in n)
        self.statusBar.showMessage(head)
        self.show_banner("warning" if details else "success", "\n".join([head] + details))

    @staticmethod
    def _tops_scope_notes(ds, part, row) -> list:
        """Drop analysis-scope formations the new tops lack; note orphaned zone parameters."""
        from modules.param_scopes import normalize_zone

        notes = []
        known = {normalize_zone(name) for name in part.get_formation_list()}
        gone = [z for z in ds.selected_formations if normalize_zone(z) not in known]
        if gone:
            ds.selected_formations = [z for z in ds.selected_formations if z not in gone]
            notes.append(f"{ds.display_name}: {', '.join(gone)} removed from the analysis scope.")
        for text in row.zone_impact:
            if text.startswith("zone parameters for"):
                notes.append(f"{ds.display_name}: "
                             + text.replace("will no longer apply", "match no zone now (kept)") + ".")
        return notes

    # =========================================================================
    # ANALYSIS
    # =========================================================================

    def _on_run_analysis(self):
        """Run the active well (always, even when its results are up to date)."""
        if self.model.las_data is None:
            self.show_banner("warning", "No data loaded. Load a LAS file first.",
                             "Open LAS File(s)…", self._open_las_dialog)
            return
        self._start_runs([self.model.project.active_key], force=True)

    def _on_run_all(self):
        """Run every well with data; wells whose parameters are unchanged are skipped."""
        keys = [ds.key for ds in self.model.project.wells if ds.las_data is not None]
        if not keys:
            self.show_banner("warning", "No data loaded. Load a LAS file first.",
                             "Open LAS File(s)…", self._open_las_dialog)
            return
        self._start_runs(keys, force=False)

    def _start_runs(self, keys, force: bool):
        if self._busy:
            return
        self.lrlc_tab.remediation_form.flush()     # a change still waiting counts for this run
        if self.ml_tab.service.is_busy():
            self.show_banner("warning", "Wait for the machine-learning task to finish before "
                                        "running the analysis.")
            return
        # Update the model from the UI and disable Run before the background
        # workers can report back.
        self._sync_model_from_ui()
        if self.model.project.active_key in keys:
            self.actions_["run_analysis"].setEnabled(False)
        self.batch_runner.run(
            self.model, keys, force=force, extend=self.batch_runner.is_running()
        )
        self._refresh_run_action()

    # Set by Stop analysis so its cancelled report gets the "stopped" banner; a
    # cancel from New Project, Load Session, Close or a new run stays quiet.
    _stop_requested = False

    def _on_stop_analysis(self):
        """Stop the running analysis; wells that finished keep their results."""
        if not self.batch_runner.is_running():
            return
        self._stop_requested = True
        self.batch_runner.cancel()
        self._stop_requested = False

    # ---- Monte Carlo lifecycle ----
    # Emitted when the project's uncertainty_result is replaced or cleared (the future tab listens).
    uncertainty_result_changed = pyqtSignal()

    def run_uncertainty(self):
        """Start a Monte Carlo run; a refusal is shown as a warning banner."""
        if self.batch_runner.is_running():
            self.show_banner("warning", "Wait for the analysis to finish before running Monte Carlo.")
            return
        if self.ml_tab.service.is_busy():
            self.show_banner("warning", "Wait for the machine-learning task to finish before "
                                        "running Monte Carlo.")
            return
        self.lrlc_tab.remediation_form.flush()     # a change still waiting counts for this run
        self._sync_model_from_ui()
        error = self.uncertainty_runner.start(self.model)
        if error:
            self.show_banner("warning", error)
            return
        self.banner.clear()
        self._set_progress(1, "Monte Carlo starting...")

    def cancel_uncertainty(self):
        self.uncertainty_runner.cancel()

    def _discard_uncertainty(self):
        """New Project / session swap: stop a run and drop its result."""
        self.uncertainty_runner.cancel()
        self.model.project.uncertainty_result = None
        self._set_progress(0, "")
        self.uncertainty_result_changed.emit()

    def _on_uncertainty_started(self, wells: int, _n: int = 0):
        self._uncertainty_wells = int(wells)

    def _on_uncertainty_progress(self, done: int, total: int):
        pct = int(100 * done / total) if total else 0
        wells = getattr(self, "_uncertainty_wells", 0)
        label = f"Monte Carlo {done}/{total}"
        if wells:
            label += f" · {wells} well{'s' if wells != 1 else ''}"
        self._set_progress(max(1, min(99, pct)), label)

    def _on_uncertainty_completed(self, result):
        self.model.project.uncertainty_result = result
        self.uncertainty_result_changed.emit()

    def _on_uncertainty_failed(self, message: str):
        # The banner has no "error" kind (errors are modal in this app).
        QMessageBox.critical(self, "Monte Carlo failed", message)

    def _on_uncertainty_finished(self):
        self._set_progress(0, "")

    # Status-bar updates from running wells are limited to this many per second.
    _PROGRESS_MAX_HZ = 10

    def _on_batch_started(self, total: int):
        self._batch_total = total
        self._batch_done = 0
        self._batch_pct = {}
        self._batch_last = None
        self._progress_timer.invalidate()
        self.banner.clear()
        self._set_progress(1, "Analyzing..." if total == 1 else f"Running 0/{total} wells…")
        self._refresh_run_action()

    def _on_batch_progress(self, done: int, total: int):
        self._batch_total = total
        self._batch_done = done
        # Finished wells count as done; only wells still running add their stage.
        runner = self.batch_runner
        self._batch_pct = {k: v for k, v in self._batch_pct.items() if runner.is_pending(k)}
        self._show_batch_progress(force=True)
        self._refresh_run_action()

    def _on_well_progress(self, key: str, message: str, percent: int):
        """One stage report from a running well (key, stage text, 0-100)."""
        self._batch_pct[key] = max(0, min(100, int(percent)))
        self._batch_last = (key, message)
        self._show_batch_progress(force=percent >= 100)

    def _show_batch_progress(self, force: bool = False):
        timer = self._progress_timer
        if not force and timer.isValid() and timer.elapsed() < 1000 // self._PROGRESS_MAX_HZ:
            return
        timer.restart()
        total = max(self._batch_total, 1)
        done = self._batch_done
        last = self._batch_last
        project = self.model.project
        if total == 1:
            percent = next(iter(self._batch_pct.values()), 0)
            message = last[1] if last else "Analyzing..."
        else:
            percent = (100 * done + sum(self._batch_pct.values())) / total
            if last:
                ds = project.get(last[0])
                name = ds.display_name if ds is not None and ds.display_name else last[0]
                message = (
                    f"Analysing {min(done + 1, total)} of {total} wells · "
                    f"{name}: {last[1]}"
                )
            else:
                message = f"Running {done}/{total} wells…"
        # 100 only once the whole batch has finished (_on_batch_finished clears it).
        self._set_progress(max(1, min(99, int(percent))), message)

    def _on_well_completed(self, key: str, results, summary, params_hash: str):
        """Store results in the well named by ``key`` (dropped if it is gone)."""
        project = self.model.project
        ds = project.get(key)
        if ds is None:
            return
        ds.error = None
        ds.run_params_hash = params_hash
        ds.run_time = datetime.now(timezone.utc).isoformat(timespec="seconds")
        ds.stale = self.model.well_params_hash(ds) != params_hash
        if key == project.active_key:
            # Results and summary are stored together so observers see a
            # matching pair and only one completion refresh.
            self.model.set_analysis_results(results, summary)
            self._sync_stale_label()
        else:
            ds.results, ds.summary, ds.calculated = results, summary, True
        project.well_updated.emit(key)

    def _on_well_failed(self, key: str, message: str):
        ds = self.model.project.get(key)
        if ds is None:
            return
        ds.error = _sanitize_error_detail(message) or "Analysis failed"
        if key == self.model.project.active_key:
            self._sync_issues_chip()
        self.model.project.well_updated.emit(key)

    def _on_batch_finished(self, report: dict):
        """Report the whole run once: status bar, a banner or one error dialog."""
        self._set_progress(0, "")
        self._refresh_run_action()
        project = self.model.project
        ok, failed = list(report.get("ok", [])), dict(report.get("failed", {}))
        skipped = list(report.get("skipped", []))
        if report.get("cancelled"):
            if not self._stop_requested:
                self.statusBar.showMessage("Analysis cancelled")
                return
            finished = len(ok) + len(failed)
            not_run = max(0, self._batch_total - finished)
            noun = "well" if finished == 1 else "wells"
            self.statusBar.showMessage("Analysis stopped")
            self.show_banner(
                "info",
                f"Analysis stopped — {finished} {noun} finished, {not_run} not run",
            )
            return

        def name(key):
            ds = project.get(key)
            return ds.display_name if ds is not None and ds.display_name else key

        # Warnings and errors only (infos stay in Diagnostics); ok wells are listed first.
        warned = {}
        for key in ok:
            ds = project.get(key)
            counts = issue_counts(collect_issues(ds)) if ds is not None else {}
            n = counts.get("warning", 0) + counts.get("error", 0)
            if n:
                warned[key] = n

        if failed:
            if len(failed) == 1 and not ok:
                (message,) = failed.values()
                QMessageBox.critical(self, "Analysis Error", message)
                self.statusBar.showMessage("Analysis failed")
                return
            parts = ", ".join(
                f"{name(k)} ({_sanitize_error_detail(m) or 'Analysis failed'})"
                for k, m in failed.items()
            )
            noun = "well" if len(failed) == 1 else "wells"
            review = next(iter(warned), None) or next(iter(failed))
            self.show_banner(
                "warning", f"{len(failed)} {noun} failed: {parts}",
                "Review", lambda k=review: self._review_issues(k),
            )
            self.statusBar.showMessage(
                f"{len(ok)} analysed, {len(failed)} failed" if ok else "Analysis failed"
            )
            return
        if not ok:
            if skipped:
                self.statusBar.showMessage("All wells are up to date")
            return
        if len(ok) == 1:
            ds = project.get(ok[0])
            summary = (ds.summary if ds is not None else None) or {}
            message = (
                f"Net Pay {summary.get('net_pay', 0):.1f} ft · "
                f"Gross Sand {summary.get('gross_sand', 0):.1f} ft · "
                f"N/G {summary.get('ng_pay', 0) * 100:.1f}%"
            )
            n = warned.get(ok[0], 0)
            with_warnings = f" with {n} warning" + ("" if n == 1 else "s") if n else ""
            if ok[0] == project.active_key:
                head = f"Analysis complete{with_warnings}"
                self.statusBar.showMessage(head)
            else:
                head = f"Analysis complete for {name(ok[0])}{with_warnings}"
                self.statusBar.showMessage(head)
            if n:
                self.show_banner("warning", f"{head} — {message}",
                                 "Review", lambda k=ok[0]: self._review_issues(k))
            else:
                self._show_run_success(f"{head} — {message}", ok[0] == project.active_key)
            return
        text = f"Analysis complete for {len(ok)} wells"
        if skipped:
            text += f" ({len(skipped)} unchanged)"
        self.statusBar.showMessage(text)
        if warned:
            text += f" · {len(warned)} with warnings"
            self.show_banner("warning", text, "Review",
                             lambda k=next(iter(warned)): self._review_issues(k))
        else:
            self._show_run_success(text, project.active_key in ok)

    def _review_issues(self, key: str):
        """Banner "Review": the Diagnostics tab on ``key``, at its Run issues."""
        if key not in self.model.project:
            return
        self.model.set_active_well(key)
        self.workspace.open("diag")
        self.diag_tab.show_run_issues()

    def _on_goto_target(self, target: str):
        """Run issues "Go to": open the Parameters page that holds the setting.

        ``target`` is ``section[.group[.field]]``; the section picks the page and a
        third part, when the window can focus fields, the field.
        """
        parts = (target or "").split(".")
        if parts[0] == "tool" and len(parts) > 1:
            # "tool.<id>": a tool of the workspace (Rock Typing, Saturation-Height, ...)
            if parts[1] in self.workspace.tool_ids():
                self.workspace.open(parts[1])
                if parts[1] == "cond" and len(parts) > 2:
                    self.cond_tab.show_page(parts[2])       # "tool.cond.<page>"
            return
        if parts[0] == "action" and len(parts) > 1:
            # "action.<key>": a menu action, e.g. loading core data; only when it is enabled
            action = self.actions_.get(parts[1])
            if action is not None and action.isEnabled():
                action.trigger()
            return
        if parts[0] == "ml":
            self.show_ml(parts[1] if len(parts) > 1 else None)
            return
        if parts[0] == "lrlc":
            # "lrlc.<panel>[.<section>]": the LRLC Workbench panel and section
            panel = parts[1] if len(parts) > 1 else "screening"
            self.show_lrlc(panel, parts[2] if len(parts) > 2 else None)
            return
        if parts[0] == "params" and len(parts) > 1:
            section = parts[1]
            field = parts[2] if len(parts) > 2 else None
        else:
            section, field = parts[0], None
        page = {"rw": "sat", "sat": "sat", "porosity": "porosity", "swirr": "perm", "perm": "perm",
                "tops": "scope"}.get(section)
        if page is None and section in self.params_window.page_keys():
            page = section          # any page of the Parameters window by its own key
        if page:
            self.params_window.open_page(page)
            focus = getattr(self.params_window, "focus_field", None)
            if field and focus is not None:
                focus(field)

    def _on_lrlc_guard_toggled(self, checked=False):
        """Store the shoulder-bed guard state and re-check which wells are out of date."""
        from services.lrlc_service import LrlcService

        if LrlcService.set_guard_enabled(self.model, bool(checked)):
            self._recompute_stale()
            self.lrlc_tab.update_display()

    def _sync_lrlc_guard_action(self):
        """Show the project's stored guard state on the menu action (no write)."""
        guard = self.model.project.lrlc.get("guard")
        on = guard.get("enabled", True) if isinstance(guard, dict) else True
        action = self.actions_["lrlc_guard"]
        action.blockSignals(True)
        action.setChecked(bool(on))
        action.blockSignals(False)

    def show_lrlc(self, panel="screening", section=None, zone=None):
        """Select the LRLC Workbench tab on a panel (and section / zone)."""
        self.workspace.open("lrlc")
        self.lrlc_tab.show_panel(panel, section)
        if zone:
            self.lrlc_tab.select_zone(zone)

    def show_ml(self, task=None, well_key=None):
        """Select the Machine Learning tab (on a task, and with one well ticked)."""
        self.workspace.open("ml")
        if task or well_key:
            self.ml_tab.go_to_step(0)        # a task or a well is chosen on the first step
        if task in ("impute", "perm", "rocktype", "property"):
            self.ml_tab.set_task(task)
        if well_key:
            self.ml_tab.select_wells([well_key])

    def _retrain_ml_from_banner(self):
        self.show_ml()
        self.ml_tab.go_to_step(2)            # the models and Retrain all
        self.ml_tab.retrain_all()

    def _on_ml_busy_changed(self, busy: bool):
        """A machine-learning task started or ended: gate the run actions, clear the progress."""
        if not busy:
            self._set_progress(0, "")
        self._refresh_run_action()

    def _on_ml_progress(self, message: str, percent: int):
        self._set_progress(max(1, min(99, int(percent))), message)

    def _on_references(self):
        from .widgets.references_dialog import ReferencesDialog

        ReferencesDialog(self).exec()

    def _on_browser_action(self, key: str):
        """Data Browser request: an action key, ``edit_zone:<ZONE>`` or ``lrlc_zone:<ZONE>``."""
        if key.startswith("edit_zone:"):
            self._edit_zone(key.split(":", 1)[1])
        elif key.startswith("lrlc_zone:"):
            self.show_lrlc("diagnosis", zone=key.split(":", 1)[1])
        elif key.startswith("show_zone:"):
            self.workspace.open("log")
            self.workspace.refresh_visible()     # a log that waits for its redraw is drawn first
            self.log_tab.show_zone(key.split(":", 1)[1])
        elif key == "shf_data":
            self.workspace.open("shf")
            self.shf_tab.go_to_step(0)
        elif key == "diag_core":
            self.workspace.open("diag")
            self.diag_tab.open_page("core")
        elif key.startswith("ml_well:"):
            self.show_ml(well_key=key.split(":", 1)[1])
        elif key in self.actions_ and self.actions_[key].isEnabled():
            # QAction.trigger() ignores isEnabled(), so honour the busy state here.
            self.actions_[key].trigger()

    def _edit_zone(self, zone: str):
        """Open the Parameters window on the active well's ``zone`` (Zones page)."""
        if self.model.active_well is None:
            return
        self.model.set_edit_scope("well", zone)
        self.params_window.open_page("zones")

    def _on_data_loaded(self):
        """Refresh every tab after data replacement invalidates derived state.

        Skipped during a bulk load (``_finish_load`` refreshes once) and when
        the active well was already refreshed for this very data.
        """
        if self._bulk_loading:
            return
        ds = self.model.active_well
        if ds is not None:
            if self._refreshed_for == (ds.key, ds.data_version):
                return
            self._refreshed_for = (ds.key, ds.data_version)
        self._update_all_tabs()

    def _on_results_updated(self):
        """Handle results updated signal."""
        self._update_all_tabs()

    def _update_all_tabs(self, rebuild_browser: bool = True, rock_well_only: bool = False):
        """Update the tabs with current results (hidden plot tabs lazily)."""
        if rebuild_browser:
            self.data_browser.rebuild()
        rock_clean = (rock_well_only and self.workspace.is_visible("rock")
                      and not self.workspace.is_dirty("rock"))
        self.workspace.mark_lazy_dirty(skip=("rock",) if rock_clean else ())
        if rock_clean:
            self.rock_tab.update_active_well()
        self.workspace.refresh_visible()
        self.summary_tab.update_display()
        self.export_tab.update_display()

    def _mark_rock_tab_dirty(self, *_):
        """Core or wells changed: the Rock Typing tab catches up once, when visible."""
        self.workspace.mark_dirty("rock")

    def _mark_shf_tab_dirty(self, *_):
        """Pc data or wells changed: the Saturation-Height tab catches up once, when visible."""
        self.workspace.mark_dirty("shf")

    def _mark_lrlc_tab_dirty(self, *_):
        """Results or settings changed: the LRLC Workbench catches up once, when visible."""
        self.workspace.mark_dirty("lrlc")

    def _mark_ml_tab_dirty(self, *_):
        """Wells or results changed: the Machine Learning tab catches up once, when visible."""
        self.workspace.mark_dirty("ml")

    # =========================================================================
    # PARAMETER CALCULATIONS
    # =========================================================================

    def _on_calculate_rw_rsh(self):
        """Calculate Rw and Rsh from data."""
        if self.model.las_data is None:
            self._params_note("No data loaded. Load a LAS file first.")
            return

        self._sync_model_from_ui()
        # At the well · zone scope only that zone's samples are used.
        zone = self.model.edit_zone if self.model.edit_scope == "well" else None
        result = self.analysis_service.calculate_rw_rsh(self.model, zone=zone)

        if result:
            self.params_window.show_calculated_rw_rsh(
                result["rw"], result["rsh"], result.get("warnings") or [],
                water_samples=result.get("rw_water_samples"),
                shale_samples=result.get("rsh_shale_samples"),
                quality=result.get("rw_quality"),
            )
        else:
            self._params_note("Rw and Rsh could not be calculated from the data.")

    def _on_calculate_shale(self):
        """Calculate shale parameters from data."""
        if self.model.las_data is None:
            self._params_note("No data loaded. Load a LAS file first.")
            return

        self._sync_model_from_ui()
        # At the well · zone scope only that zone's samples are used.
        zone = self.model.edit_zone if self.model.edit_scope == "well" else None
        result = self.analysis_service.calculate_shale_parameters(self.model, zone=zone)

        if result:
            self.model.calculated_shale = result
            self.params_window.show_calculated_shale(result)
        else:
            self._params_note("The shale parameters could not be calculated from the data.")

    def _on_apply_shale(self):
        """Apply calculated shale parameters."""
        if self.model.calculated_shale:
            self.params_window.shale_params_widget.set_params(
                self.model.calculated_shale["rho_shale"],
                self.model.calculated_shale["dt_shale"],
                self.model.calculated_shale["nphi_shale"],
            )
            self.model.shale_method_used = "statistical"
            # Keep calculated_shale for Diagnostics Tab reference
            # (previously was set to None, causing Statistical Values to not display)

    def _on_calculate_perm(self):
        """Wyllie-Rose coefficients for the edited scope: core fit, else porosity bands.

        At the well · zone scope only that zone's core samples and results are
        used, and a zone with too few core pairs gives no result (never a
        silently widened fit). Buckles k comes from the edited scope.
        """
        from modules.conditioning import excluded_rows
        from modules.param_scopes import normalize_zone
        from modules.perm_calibration import (
            MIN_CORE_PAIRS, apply_warning, calibrate_from_core, estimate_from_porosity,
            fit_core, pair_core_samples, zone_mask,
        )

        if not self.model.calculated or self.model.results is None:
            self._params_note("Run the analysis first.")
            return
        results = self.model.results
        if "PHIE" not in results.columns:
            self._params_note("PHIE is not calculated. Run the analysis first.")
            return

        ds = self.model.active_well
        zone = self.model.edit_zone if self.model.edit_scope == "well" else None
        well_name = (ds.display_name or ds.key) if ds is not None else "the well"
        flat, _info = self.model.scope_view()
        k_buckles = float(flat.get("k_buckles", self.model.k_buckles))
        perm_q = float(flat.get("perm_Q", self.model.perm_Q))
        swirr_method = flat.get("swirr_method", self.model.swirr_method)
        widget = self.params_window.perm_params_widget
        stale = " Results are out of date; run the analysis first." if ds is not None and ds.stale else ""
        tops = ds.formation_tops if ds is not None else None

        core = self.model.core_data
        core_failure = ""
        if core is not None:
            try:
                perm_depths, perm = core.get_core_permeability()
                por_depths, por = core.get_core_porosity()
                keep = zone_mask(perm_depths, tops, zone)
                perm_depths, perm = perm_depths[keep], perm[keep]
                keep = zone_mask(por_depths, tops, zone)
                por_depths, por = por_depths[keep], por[keep]
                matched_por, matched_perm = pair_core_samples(
                    perm_depths, perm, por_depths, por
                )
                fit = calibrate_from_core(matched_por, matched_perm, k_buckles, q=perm_q)
                if fit is not None:
                    where = f" in {zone}" if zone else ""
                    widget.show_calculated_result(
                        fit["C"], fit["P"], fit["Q"],
                        source=f"core calibration{where}, {fit['pairs']} pairs")
                    notes = [apply_warning(fit, swirr_method, k_buckles)]
                    if fit.get("clipped_swirr"):
                        notes.append(
                            f"{fit['clipped_swirr']} of {fit['pairs']} plugs have a Buckles "
                            "Swirr at its limit (0.05 or 0.5) and say nothing about the "
                            "porosity exponent.")
                    notes = " ".join(n for n in notes if n)
                    if notes:
                        widget.show_message(notes, "warning", keep_result=True)
                    self.statusBar.showMessage(
                        f"Core-calibrated{where} ({fit['pairs']} pairs): "
                        f"C={fit['C']:.0f}, P={fit['P']:.2f}, Q={fit['Q']:.2f}"
                    )
                    return
                if zone:
                    widget.show_message(
                        f"{len(matched_por)} core pairs in {zone} (need {MIN_CORE_PAIRS}). "
                        f"Switch the scope to Well: {well_name} to calibrate on the whole well."
                    )
                    return
                _, reason = fit_core(matched_por, matched_perm, k_buckles, q=perm_q)
                core_failure = f"Core calibration failed ({reason}); coefficients estimated from porosity instead"
            except Exception:
                logger.exception(
                    "Core permeability fit failed; using statistical estimation"
                )

        bad = excluded_rows(results, self.model.summary)
        measured = results["PHIE"]
        phie = measured if bad is None else measured.mask(bad)
        if zone:
            labels = results["ZONE"] if "ZONE" in results.columns else None
            phie = phie[labels == normalize_zone(zone)] if labels is not None else phie.iloc[0:0]
        estimate = estimate_from_porosity(phie)
        n_left_out = 0 if bad is None else int(
            (measured.loc[phie.index].notna() & phie.isna()).sum())
        if estimate is None:
            if n_left_out:
                widget.show_message(
                    f"{n_left_out} samples excluded as bad hole, leaving {int(phie.notna().sum())} "
                    "with PHIE: too few to estimate. Widen the bad-hole limits or turn the "
                    "exclusion off.", "warning")
            elif zone:
                widget.show_message(f"Too few PHIE samples in {zone} to estimate.")
            else:
                self._params_note("Too few PHIE samples for the regression.")
            return
        C, P, Q = estimate["C"], estimate["P"], estimate["Q"]
        where = f" in {zone}" if zone else ""
        left_out = f", {n_left_out} bad-hole samples left out" if n_left_out else ""
        widget.show_calculated_result(
            C, P, Q,
            source=f"estimated from porosity{where}, mean {estimate['phi_mean']:.3f}{left_out}")
        if core_failure:
            widget.show_message(core_failure + ".", "warning", keep_result=True)
        head = f"{core_failure}{where}" if core_failure else f"Estimated from porosity{where}"
        self.statusBar.showMessage(
            f"{head} "
            f"(mean={estimate['phi_mean']:.3f}): "
            f"C={C:.0f}, P={P:.2f}, Q={Q:.2f}.{stale}"
        )

    # =========================================================================
    # EXPORT
    # =========================================================================

    def _on_export_run_wells(self, keys: list):
        """Export tab asked to run its out-of-date wells; come back to it when done."""
        if self._busy or not keys:
            return
        self._start_runs(list(keys), force=True)
        # Only a batch that started returns to the Export tab when it finishes.
        self._export_return = self.batch_runner.is_running()

    def _return_to_export_tab(self, report: dict):
        """After a batch started from the Export tab, show that tab again (no export)."""
        if not getattr(self, "_export_return", False):
            return
        self._export_return = False
        if not report.get("cancelled"):
            self.workspace.open("export")

    def _on_export_error(self, message: str):
        """The service reports a failure while the write still holds the wait cursor; the
        cursor is lifted for the dialog and put back for its owner to restore."""
        waiting = QApplication.overrideCursor() is not None
        if waiting:
            QApplication.restoreOverrideCursor()
        try:
            self.export_tab.show_export_error(message)
        finally:
            if waiting:
                QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)

    def _on_export_csv(self, file_path: str):
        """Handle CSV export."""
        if self.model.calculated and self.model.results is not None:
            with _wait_cursor():
                self.export_service.export_csv(self.model.results, file_path)

    def _on_export_excel(self, file_path: str):
        """Handle Excel export."""
        if (
            self.model.calculated
            and self.model.results is not None
            and self.model.summary is not None
        ):
            with _wait_cursor():
                self.export_service.export_excel(
                    self.model.results, self.model.summary, file_path
                )

    # =========================================================================
    # SESSION SAVE/LOAD (v1.2)
    # =========================================================================

    def _on_save_session(self):
        """Save to the current session file; the first save asks for a file (Save As)."""
        self._save_session(as_new=False)

    def _on_save_session_as(self):
        """Save under a new file name."""
        self._save_session(as_new=True)

    def _save_session(self, as_new: bool) -> bool:
        """Write the session; False when the file dialog was cancelled or the write failed."""
        from PyQt6.QtWidgets import QFileDialog

        # Update model from UI first
        self._sync_model_from_ui()

        file_path = None if as_new else self.model.session_path
        if not file_path:
            file_path, _ = QFileDialog.getSaveFileName(
                self,
                "Save Session",
                self.model.session_path or "petrophyter_session.json",
                "Session Files (*.json);;All Files (*)",
            )
        if not file_path:
            return False
        self.lrlc_tab.remediation_form.flush()     # a change still waiting belongs in the file
        with _wait_cursor():
            saved = self.session_service.save_session(
                self.model, file_path, workspace_layout=self.workspace.layout_state(),
                log_template=self.log_tab.template_state())
        if not saved:
            QMessageBox.critical(self, "Error", "Failed to save session")
            return False
        self._note_recent(file_path, "session")
        self.model.session_path = file_path
        self.model.mark_clean()
        self._refresh_window_title()
        self.statusBar.showMessage(f"Session saved to {file_path}")
        return True

    def _confirm_discard(self, action: str) -> bool:
        """Offer to save unsaved changes before ``action`` ("close", "load" or "new").

        True when the action may go on (saved or discarded); False on Cancel, or when
        the Save was cancelled in its file dialog or failed.
        """
        self.lrlc_tab.remediation_form.flush()     # a change still waiting is unsaved too
        if not self.model.dirty:
            return True
        verb = {"close": "closing", "load": "loading a session",
                "new": "starting a new project"}.get(action, action)
        text = f"You have unsaved changes. Save them before {verb}?"
        if action == "new":
            text += "\n\nAll current data will be cleared."
        box = QMessageBox.StandardButton
        reply = QMessageBox.question(
            self, "Unsaved changes", text,
            box.Save | box.Discard | box.Cancel, box.Save,
        )
        if reply == box.Save:
            return self._save_session(as_new=False)
        return reply == box.Discard

    def _prompt_relocate(self, path: str):
        """Ask where a source file of the session has moved to (H3); None means Skip.

        A decision, so a modal file dialog. Runs on the GUI thread before the restore
        worker starts. Tests patch this method.
        """
        from PyQt6.QtWidgets import QFileDialog

        name = os.path.basename(str(path))
        chosen, _ = QFileDialog.getOpenFileName(
            self, f"Locate {name}", os.path.dirname(str(path)),
            f"{name} (*{os.path.splitext(name)[1]});;All Files (*)"
        )
        return chosen or None

    def _on_load_session(self):
        """Handle load session button click."""
        from PyQt6.QtWidgets import QFileDialog

        file_path, _ = QFileDialog.getOpenFileName(
            self, "Load Session", "", "Session Files (*.json);;All Files (*)"
        )

        if file_path:
            self._load_session_file(file_path)

    def _load_session_file(self, file_path: str):
        with _wait_cursor():
            session_data = self.session_service.load_session(file_path)
        if not session_data:
            QMessageBox.critical(self, "Error",
                                 self.session_service.last_error or "Failed to load session")
            return
        problems = validate_session(session_data)
        if problems:
            QMessageBox.critical(self, "Error", f"Failed to load session: {problems[0]}")
            return
        # Asked only once the file is known to be loadable; nothing is replaced before this.
        if not self._confirm_discard("load"):
            return
        if is_project_session(session_data):
            # A v2.0 session is a whole project: it replaces the loaded wells, but only
            # once every well is built. Here nothing of the open project is touched; the
            # swap (batch cancel, reset, parameters, wells) is in _on_restore_completed.
            relocate_missing_sources(session_data, self._prompt_relocate)
            self._cancel_restore()
            self._start_restore(session_data, file_path)
            return
        else:
            # Restoring writes the saved values where they belong; it must never
            # create entries at whatever scope the user happened to be editing.
            self._session_swap = True
            try:
                self.model.set_edit_scope("project")
                self.session_service.apply_session_to_model(self.model, session_data)
                notes = session_level_notes(session_data)
                notes += self.session_service.restore_wells(self.model, session_data)
                self._update_ui_from_model()
                self._refresh_uncertainty_page()
            finally:
                self._session_swap = False
            # A 1.x file holds parameters only: the open wells stay, so the project
            # does not match the file, and Save must not overwrite it in 2.x format.
            self.model.mark_dirty()
        # Results in memory (v1.x) were computed with the old parameters;
        # restored wells (v2.0) have none and need a run.
        self._recompute_stale()
        self._show_load_notes(None, notes)
        self.statusBar.showMessage(f"Session loaded from {file_path}")

    # ---- session restore on a worker thread ----

    def _start_restore(self, session_data: dict, file_path: str):
        from PyQt6.QtCore import QThreadPool

        self._restore_generation += 1
        worker = RestoreWorker(session_data, self._restore_generation)
        self._restore_worker = worker
        self._restore_active_key = session_data.get("active_key")
        self._restore_path = file_path
        self._restore_session = session_data
        self._set_busy("restore")
        self._set_progress(1, "Restoring session...")
        worker.signals.progress.connect(
            lambda message, percent, w=worker: self._on_restore_progress(w, message, percent))
        worker.signals.completed.connect(
            lambda datasets, notes, w=worker: self._on_restore_completed(w, datasets, notes))
        worker.signals.error.connect(
            lambda message, w=worker: self._on_restore_error(w, message))
        worker.signals.finished.connect(
            lambda w=worker: self._on_restore_finished(w))
        self._restore_retired.append(worker)    # keeps the signal object alive until finished
        if self._restore_pool is None:
            self._restore_pool = QThreadPool()
        self._restore_pool.start(worker)

    def _is_current_restore(self, worker) -> bool:
        return worker is self._restore_worker and worker.generation == self._restore_generation

    def _on_restore_progress(self, worker, message: str, percent: int):
        if self._is_current_restore(worker):
            self._set_progress(min(max(percent, 1), 99), message)

    def _on_restore_finished(self, worker):
        if worker in self._restore_retired:
            self._restore_retired.remove(worker)

    def _end_restore(self):
        self._restore_worker = None
        self._set_busy(None)
        self._set_progress(0, "")

    def _cancel_restore(self):
        """Drop the running restore (if any); its wells never reach the model."""
        worker = self._restore_worker
        if worker is None:
            return
        worker.cancel()
        self._restore_generation += 1
        self._end_restore()

    def _on_restore_error(self, worker, message: str):
        if not self._is_current_restore(worker):
            return
        self._end_restore()
        # The open project is untouched: nothing was reset before the wells were built.
        self.show_banner("warning", f"Session not loaded: {message}; your open project is unchanged")
        self.statusBar.showMessage("Failed to load session")

    def _on_restore_completed(self, worker, datasets, notes):
        if not self._is_current_restore(worker):
            return
        session_data = getattr(self, "_restore_session", None) or {}
        if not datasets and session_data.get("wells"):
            # Every source was missing or unreadable: a failed restore, not an empty project.
            self._end_restore()
            lines = ["Session not loaded: no well could be restored; your open project is unchanged"]
            self.show_banner("warning", "\n".join(lines + list(notes)))
            self.statusBar.showMessage("Failed to load session")
            return
        self._restore_worker = None
        self._set_busy(None)
        self._set_progress(0, "")
        # The swap: every well is built, so the old project can go.
        self.batch_runner.cancel()
        self._discard_uncertainty()
        self.ml_tab.cancel_task()
        self._session_swap = True
        try:
            self.model.reset()
            self.banner.clear_history()      # notes of the replaced project
            self.model.set_edit_scope("project")
            self.session_service.apply_session_to_model(self.model, session_data)
            notes = session_level_notes(session_data) + list(notes)
            if getattr(self.session_service, "last_notice", ""):
                notes.append(self.session_service.last_notice)
            self._bulk_loading = True
            try:
                notes = self.session_service.install_wells(
                    self.model, datasets, self._restore_active_key, notes)
            finally:
                self._bulk_loading = False
            self._update_ui_from_model()
            self._refresh_active_well_ui()
            self._refresh_uncertainty_page()
        finally:
            self._session_swap = False
        self._mark_session_loaded(self._restore_path)
        self._note_recent(self._restore_path, "session")
        self._refresh_start_page()
        # A project reopens with its windows (a session of v2.0.0 has none: nothing changes).
        self.workspace.apply_layout(session_data.get("workspace_layout"))
        self.log_tab.apply_template_state(session_data.get("log_template"))
        # Restored wells have no results and need a run.
        self._recompute_stale()
        self.ml_tab.reset_ui()
        self.rock_tab.restart_steps()
        self.shf_tab.restart_steps()
        self._show_load_notes(None, notes, *self._ml_restore_offer())
        self.statusBar.showMessage(f"Session loaded from {self._restore_path}")

    def _mark_session_loaded(self, file_path: str):
        """The project now matches ``file_path``: Save writes there, nothing is unsaved."""
        self.model.session_path = file_path
        self.model.mark_clean()
        self._refresh_window_title()

    def _on_new_project(self):
        """Handle new project button click - clear all data and reset to fresh state."""
        self.lrlc_tab.remediation_form.flush()     # before the dirty check
        if self.model.dirty:
            # The save prompt also carries the "all data will be cleared" sentence.
            if not self._confirm_discard("new"):
                return
        elif self.model.las_data is not None or self.model.results is not None:
            # Confirm with user if data is loaded
            reply = QMessageBox.question(
                self,
                "New Project",
                "Are you sure you want to start a new project?\n\nAll current data will be cleared.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

        # Removing every well also resets the UI through active_well_changed.
        self._cancel_restore()
        self.batch_runner.cancel()
        self._discard_uncertainty()
        self.ml_tab.cancel_task()
        self.model.reset()
        self.log_tab.clear_session_template()
        self.banner.clear()
        self.banner.clear_history()     # notes of the closed project
        self._sync_lrlc_guard_action()
        self._refresh_uncertainty_page()
        self.model.session_path = None
        self.model.mark_clean()
        self._refresh_window_title()

        # Reset status bar
        self.statusBar.showMessage("Ready. Load a LAS file to begin.")

    @_restoring_guard
    def _update_ui_from_model(self):
        """Restore persisted controls independently after loading a session."""
        self._sync_lrlc_guard_action()

        def restore_analysis_mode():
            per_formation = self.model.analysis_mode == "Per-Formation"
            mode_widget = self.params_window.analysis_mode_widget
            # Check the wanted button: unchecking one of an exclusive pair does nothing.
            (mode_widget.per_formation_radio if per_formation
             else mode_widget.whole_well_radio).setChecked(True)
            formation_list = self.params_window.analysis_mode_widget.formation_list
            existing = {
                formation_list.item(index).text()
                for index in range(formation_list.count())
            }
            for formation in self.model.selected_formations:
                if formation not in existing:
                    formation_list.addItem(formation)
            for index in range(formation_list.count()):
                item = formation_list.item(index)
                item.setSelected(item.text() in self.model.selected_formations)

        def restore_curve_mapping():
            for curve_type, curve_name in self.model.curve_mapping.items():
                combo = self.params_window.curve_mapping_widget.curve_combos.get(curve_type)
                if combo is None:
                    continue
                if curve_name != "None" and combo.findText(curve_name) < 0:
                    combo.addItem(curve_name)
                combo.setCurrentText(curve_name)

        restored_widgets = [
            self.params_window.analysis_mode_widget,
            self.params_window.curve_mapping_widget,
            self.params_window.vsh_params_widget,
            self.params_window.porosity_method_widget,
            self.params_window.matrix_params_widget,
            self.params_window.fluid_params_widget,
            self.params_window.shale_params_widget,
            self.params_window.archie_params_widget,
            self.params_window.sw_models_widget,
            self.params_window.res_params_widget,
            self.params_window.perm_params_widget,
            self.params_window.temperature_widget,
            self.params_window.swir_params_widget,
            self.params_window.cutoff_params_widget,
            self.params_window.gas_correction_widget,
        ]
        for widget in restored_widgets:
            widget.blockSignals(True)

        actions = [
            ("analysis mode", restore_analysis_mode),
            ("curve mapping", restore_curve_mapping),
            (
                "VShale",
                lambda: self.params_window.vsh_params_widget.set_params(
                    self.model.vsh_baseline_method,
                    self.model.gr_min_manual,
                    self.model.gr_max_manual,
                    self.model.vsh_methods,
                    getattr(self.model, "vsh_primary_method", None),
                ),
            ),
            (
                "porosity method",
                lambda: self.params_window.porosity_method_widget.set_params(
                    {"primary_phie_method": self.model.primary_phie_method,
                     "dn_combination": self.model.dn_combination}
                ),
            ),
            (
                "matrix",
                lambda: self.params_window.matrix_params_widget.set_params(
                    self.model.rho_matrix, self.model.dt_matrix
                ),
            ),
            (
                "fluid",
                lambda: self.params_window.fluid_params_widget.set_params(
                    self.model.rho_fluid, self.model.dt_fluid
                ),
            ),
            (
                "shale",
                lambda: self.params_window.shale_params_widget.set_params(
                    self.model.rho_shale,
                    self.model.dt_shale,
                    self.model.nphi_shale,
                    approach=self.model.shale_approach,
                    selection_mode=self.model.shale_selection_mode,
                    vsh_threshold=self.model.shale_vsh_threshold,
                    vsh_quantile=self.model.shale_vsh_quantile,
                    min_points=self.model.shale_min_points,
                    sweep_tmin=self.model.shale_sweep_tmin,
                    sweep_tmax=self.model.shale_sweep_tmax,
                    sweep_step=self.model.shale_sweep_step,
                    gate_logs=self.model.shale_gate_logs,
                    iqr_filter=self.model.shale_iqr_filter,
                ),
            ),
            (
                "Archie",
                lambda: self.params_window.archie_params_widget.set_params(
                    self.model.a,
                    self.model.m,
                    self.model.n,
                    self.model.lithology_preset,
                ),
            ),
            (
                "water saturation",
                lambda: self.params_window.sw_models_widget.set_params(
                    {
                        "sw_methods": self.model.sw_methods,
                        "sw_primary_method": self.model.sw_primary_method,
                        "ws_qv": self.model.ws_qv,
                        "ws_b": self.model.ws_b,
                        "dw_swb": self.model.dw_swb,
                        "dw_rwb": self.model.dw_rwb,
                    }
                ),
            ),
            (
                "resistivity",
                lambda: self.params_window.res_params_widget.set_params(
                    self.model.rw, self.model.rsh,
                    getattr(self.model, "rw_mode", "manual"),
                    getattr(self.model, "rsh_mode", "auto"),
                ),
            ),
            (
                "permeability",
                lambda: (
                    self.params_window.perm_params_widget.set_params(
                        self.model.perm_C, self.model.perm_P, self.model.perm_Q
                    ),
                    self.params_window.perm_params_widget.set_perm_choices(
                        self.model.perm_primary, self.model.rt_log_perm
                    ),
                ),
            ),
            (
                "temperature",
                lambda: (
                    self.params_window.temperature_widget.set_params(
                        self.model.temp_correction,
                        self.model.surface_temp,
                        self.model.temp_gradient,
                        self.model.rw_ref_temp,
                        datum=self.model.temp_datum_depth,
                        rsh_ref_temp=self.model.rsh_ref_temp,
                        ws_b_auto=self.model.ws_b_auto,
                    ),
                    self.params_window.temperature_widget.set_rsh_manual(
                        self.model.rsh_mode != "auto"
                    ),
                ),
            ),
            (
                "Swirr",
                lambda: self.params_window.swir_params_widget.set_params(
                    self.model.swirr_method,
                    self.model.buckles_preset,
                    self.model.k_buckles,
                ),
            ),
            (
                "cutoffs",
                lambda: self.params_window.cutoff_params_widget.set_params(
                    self.model.vsh_cutoff,
                    self.model.phi_cutoff,
                    self.model.sw_cutoff,
                ),
            ),
            (
                "core settings",
                lambda: (
                    self.params_window.core_unit_combo.setCurrentText(
                        self.model.core_depth_unit
                    ),
                    self.params_window.core_dist_spin.setValue(self.model.core_max_dist),
                ),
            ),
            (
                "gas correction",
                lambda: self.params_window.gas_correction_widget.set_params(
                    self.model.gas_correction_enabled,
                    self.model.gas_nphi_factor,
                    self.model.gas_rhob_factor,
                    self.model.gas_crossover_min,
                    self.model.gas_vsh_max,
                ),
            ),
        ]

        try:
            for group_name, restore in actions:
                try:
                    restore()
                except Exception:
                    logger.exception(
                        "Failed to restore %s session controls", group_name
                    )
        finally:
            for widget in restored_widgets:
                widget.blockSignals(False)

        # Reconcile the model once after every supported control has restored.
        self._sync_model_from_ui()
