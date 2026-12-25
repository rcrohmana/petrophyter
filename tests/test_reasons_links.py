# tests/test_reasons_links.py
"""W6: a disabled action says why where it is seen, and a missing prerequisite has a link."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from services.issues import Issue, link_target
from ui.main_window import MainWindow
from ui.widgets.reason_line import ReasonLine


@pytest.fixture()
def window(qtbot):
    w = MainWindow()
    qtbot.addWidget(w, before_close_func=lambda w: w._set_busy(None))
    return w


def _well(window, with_results=False):
    from models.project import WellDataset
    from tests.golden.cases import FULL_MAPPING, fixture_frame

    ds = WellDataset("W:A", "A")
    ds.las_data = fixture_frame("sample_log_data")
    ds.curve_mapping = dict(FULL_MAPPING)
    window.model.project.add_well(ds)
    return ds


# ---- the widget ----
def test_reason_line_is_hidden_until_it_has_a_reason(qtbot):
    line = ReasonLine()
    qtbot.addWidget(line)
    assert line.isHidden() and line.text() == "" and line.target() == ""
    line.set_reason("Needs core data.", "Open Core Data…", "action.open_core")
    assert not line.isHidden() and not line.link.isHidden()
    assert (line.text(), line.link_text(), line.target()) == (
        "Needs core data.", "Open Core Data…", "action.open_core")
    seen = []
    line.link_activated.connect(seen.append)
    line.link.click()
    assert seen == ["action.open_core"]
    line.set_reason("Wait for the run.")                 # a reason without a place to go
    assert not line.isHidden() and line.link.isHidden() and line.target() == ""
    line.set_reason("")
    assert line.isHidden()


# ---- toolbar: Run and Run All Wells ----
def test_run_says_why_it_is_disabled_beside_the_button(window):
    assert not window.run_button.isEnabled()
    assert window.run_reason.text() == "Open a LAS file to run the analysis"
    assert window._run_reason_action.isVisible()
    _well(window)
    assert window.run_button.isEnabled()
    assert window.run_reason.text() == "" and not window._run_reason_action.isVisible()


def test_run_reason_names_a_running_load(window):
    window._set_busy("load")
    assert window.run_reason.text() == "Unavailable while files are loading"
    window._set_busy(None)
    assert window.run_reason.text() == "Open a LAS file to run the analysis"


def test_run_reason_names_the_machine_learning_task(window, monkeypatch):
    _well(window)
    monkeypatch.setattr(window.ml_tab.service, "is_busy", lambda: True)
    window._refresh_run_action()
    assert not window.run_button.isEnabled()
    assert window.run_reason.text() == "Wait for the machine-learning task to finish"


# ---- Uncertainty ----
def test_run_monte_carlo_shows_its_reason_and_the_way_to_the_distributions(window):
    tab = window.uncertainty_tab
    window._refresh_uncertainty_actions()
    assert not tab.run_button.isEnabled()
    assert tab.run_reason.text() == "Enable a distribution on Parameters → Uncertainty"
    assert tab.run_reason.link_text() == "Open Uncertainty"
    tab.run_reason.link.click()
    assert window.params_window.current_page() == "uncertainty"
    assert window.params_window.isVisible()
    window.params_window.close()


def test_run_monte_carlo_reason_goes_while_it_runs(window):
    tab = window.uncertainty_tab
    tab.set_run_gate("Monte Carlo is running")
    tab.set_running(True)
    assert tab.run_reason.isHidden()              # the progress text says it
    tab.set_running(False)
    tab.set_run_gate("")
    assert tab.run_reason.isHidden() and tab.run_button.isEnabled()


# ---- Saturation-Height ----
def _quiet_action(window, key):
    """Block the action so a link does not open a file dialog; return a restore function."""
    action = window.actions_[key]
    action.blockSignals(True)
    return lambda: action.blockSignals(False)


def test_saturation_height_fit_buttons_say_what_they_need(window):
    tab = window.shf_tab
    tab._render_buttons()
    assert not tab.fit_button.isEnabled() and not tab.fit_logs_button.isEnabled()
    assert not tab.apply_button.isEnabled()
    assert tab.fit_reason.text() == "Fit needs capillary pressure (Pc) data."
    assert tab.fit_reason.link_text() == "Open Pc Data…"
    assert tab.fit_reason.target() == "action.open_pc"
    assert "run with saturation-height Sw on" in tab.fit_logs_reason.text()
    assert tab.apply_reason.text() == "Apply fit is available after a fit."
    seen = []
    tab.navigate_requested.connect(seen.append)
    restore = _quiet_action(window, "open_pc")
    try:
        tab.fit_reason.link.click()
    finally:
        restore()
    assert seen == ["action.open_pc"]


def test_action_target_triggers_the_menu_action(window):
    seen = []
    window.actions_["toggle_browser"].triggered.connect(lambda *_: seen.append(1))
    window._on_goto_target("action.toggle_browser")
    assert seen == [1]


# ---- Rock Typing ----
def test_rock_typing_without_core_links_to_loading_core(window):
    tab = window.rock_tab
    tab._render()
    assert tab.placeholder.text().startswith("No core data loaded.")
    assert not tab.load_core_link.isHidden()
    assert not tab.apply_button.isEnabled()
    seen = []
    tab.navigate_requested.connect(seen.append)
    restore = _quiet_action(window, "open_core")
    try:
        tab.load_core_link.click()
    finally:
        restore()
    assert seen == ["action.open_core"]


# ---- LRLC ----
def test_lrlc_cutoffs_note_links_to_the_cutoffs_page(window):
    tab = window.lrlc_tab
    assert tab.cutoffs_link.text() == "Open Cutoffs"
    tab.cutoffs_link.click()
    assert window.params_window.current_page() == "cutoffs"
    window.params_window.close()


def test_lrlc_elastic_unmapped_curves_link_to_curve_mapping(window):
    section = window.lrlc_tab.elastic_section
    assert section.mapping_link.text() == "Open Curve Mapping"
    section.mapping_link.click()
    assert window.params_window.current_page() == "curves"
    window.params_window.close()


# ---- Summary and Diagnostics ----
def test_summary_rock_typing_warning_links_to_the_tool(window):
    tab = window.summary_tab
    assert tab.rock_link.text() == "Open Rock Typing"
    window.workspace.open("qc")
    tab.rock_link.click()
    assert window.workspace.current() == "rock"


@pytest.mark.parametrize("code, stored, expected", [
    ("SHF_NO_CONTACT", "diagnostics", "tool.shf"),
    ("ROCK_TYPES_NO_DEFINITIONS", None, "tool.rock"),
    ("PERM_PRIMARY_FALLBACK", None, "params.perm"),
    ("LRLC_TS_NO_ENDPOINTS", None, "lrlc.remediation.laminated"),
    ("LRLC_PYR_NO_INPUT", None, "lrlc.remediation.pyrite"),
    ("LRLC_MN_CLIPPED", "lrlc.remediation.variable_mn", "lrlc.remediation.variable_mn"),
    ("SW_AT_BOUND", "diagnostics", "diagnostics"),
    ("SW_DEFAULTED_NO_METHOD", "params.sat", "params.sat"),
    (None, None, None),
    (None, "params.rw", "params.rw"),
])
def test_run_issue_links_lead_to_the_tool_they_are_about(code, stored, expected):
    assert link_target(Issue("warning", "text", "W:A", target=stored, code=code)) == expected


# ---- navigation targets ----
def test_goto_target_opens_tools_and_parameter_pages(window):
    window._on_goto_target("tool.shf")
    assert window.workspace.current() == "shf"
    window._on_goto_target("tool.nothing")            # unknown: ignored
    assert window.workspace.current() == "shf"
    for page in ("cutoffs", "curves", "uncertainty", "core"):
        window._on_goto_target(f"params.{page}")
        assert window.params_window.current_page() == page
    window._on_goto_target("params.sat")              # the older short names still work
    assert window.params_window.current_page() == "sat"
    window._on_goto_target("action.no_such_action")   # unknown: ignored
    window.params_window.close()


def test_goto_target_does_not_trigger_a_disabled_action(window):
    seen = []
    action = window.actions_["stop_analysis"]
    action.triggered.connect(lambda *_: seen.append(1))
    assert not action.isEnabled()
    window._on_goto_target("action.stop_analysis")
    assert seen == []


# ---- Machine Learning ----
def test_machine_learning_buttons_have_a_visible_reason(window):
    from ui.tabs import ml_tab as module

    if not module._available():
        pytest.skip("scikit-learn is not installed")
    tab = window.ml_tab
    tab._sync_buttons()
    assert not tab.register_button.isEnabled() and not tab.apply_button.isEnabled()
    assert tab.action_reason.text().startswith("Train a model, or select one")
    tab.set_batch_running(True)
    assert not tab.train_button.isEnabled()
    assert "has finished" in tab.action_reason.text()
    tab.set_batch_running(False)
    assert tab.action_reason.text().startswith("Train a model, or select one")


# ---- the smaller buttons ----
@pytest.mark.parametrize("name", ["rock_tab", "shf_tab", "lrlc_tab"])
def test_run_all_wells_in_a_tool_says_that_the_analysis_is_running(window, name):
    tab = getattr(window, name)
    tab.set_batch_running(True)
    assert not tab.run_all_button.isEnabled()
    assert tab.run_all_button.text() == "Analysis is running…"
    tab.set_batch_running(False)
    assert tab.run_all_button.isEnabled() and tab.run_all_button.text() == "Run All Wells"


def test_contacts_without_a_well_say_what_is_missing(window):
    tab = window.shf_tab
    tab._render_datum_state()
    assert not tab.estimate_button.isEnabled() and not tab.accept_button.isEnabled()
    assert tab.contact_status.text() == "Open a LAS file to set the contacts of a well."
    _well(window)
    tab._render_datum_state()
    assert tab.contact_status.text() != "Open a LAS file to set the contacts of a well."
