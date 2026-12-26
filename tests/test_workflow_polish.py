"""Notes as a card over the Data Browser, the Cutoffs page with its preview, gas correction on
the Porosity page, and the Saturation-Height tab as four steps in the order of the work."""

import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import copy
import io

import numpy as np
import pytest
from PyQt6.QtWidgets import QMessageBox

from models.app_model import AppModel
from models.project import WellDataset
from modules.pc_handler import PcDataHandler
from modules.pipeline import cutoff_preview, run_pipeline
from modules.shf import ShfFit
from tests.golden.cases import FULL_MAPPING, fixture_frame, make_tops
from themes.tokens import METRICS, SPACING as SP
from ui.main_window import MainWindow
from ui.parameters_window import PAGES, ParametersWindow
from ui.tabs.shf_tab import STEP_CONTACTS, STEP_DATA, STEP_FIT, STEP_RUN, STEP_TITLES
from ui.widgets.notification_banner import CARD_TEXT_MAX_HEIGHT, NotificationBanner


@pytest.fixture(autouse=True)
def no_modal_dialogs(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError(f"unexpected dialog: {args[1:3]}")

    for name in ("warning", "critical", "information", "question"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(refuse))


@pytest.fixture()
def window(qtbot):
    w = MainWindow()
    qtbot.addWidget(w, before_close_func=lambda w: w._set_busy(None))
    return w


# ---- notes: a small card at the bottom of the Data Browser ---------------------------------
def test_the_note_is_a_card_at_the_bottom_of_the_data_browser(window, qtbot):
    window.resize(1400, 850)
    window.show()
    qtbot.waitExposed(window)
    banner, panel, host = window.banner, window.data_browser, window.centralWidget()
    assert banner.card and banner.parentWidget() is host
    # not in a layout: nothing in the workspace moves when a note comes or goes
    top_before = window.workspace.mapTo(host, window.workspace.rect().topLeft()).y()
    window.show_banner("warning", "No data loaded. Load a LAS file first.")
    assert banner.isVisible()
    assert window.workspace.mapTo(host, window.workspace.rect().topLeft()).y() == top_before
    assert banner.width() == panel.width() - 2 * SP["sm"]
    assert banner.x() == SP["sm"]
    assert banner.geometry().bottom() <= host.height() - SP["sm"]
    assert banner.geometry().bottom() >= host.height() - 2 * SP["sm"] - 1
    assert banner.geometry().right() <= panel.geometry().right()


def test_the_card_follows_the_panel_and_the_window(window, qtbot):
    window.resize(1400, 850)
    window.show()
    qtbot.waitExposed(window)
    banner, host = window.banner, window.centralWidget()
    window.show_banner("warning", "A note")
    window.resize(1400, 760)
    qtbot.wait(50)
    assert banner.geometry().bottom() <= host.height() - SP["sm"]
    window.actions_["toggle_browser"].trigger()          # the panel is hidden
    assert banner.isVisible()
    assert banner.width() == METRICS["panel_default_width"] - 2 * SP["sm"]
    window.actions_["toggle_browser"].trigger()
    assert banner.width() == window.data_browser.width() - 2 * SP["sm"]


def test_a_long_note_scrolls_inside_the_card(qtbot):
    banner = NotificationBanner(card=True)
    qtbot.addWidget(banner)
    banner.show_message("warning", "A line that is not short at all. " * 40)
    banner.fit_width(280)
    assert banner.message_scroll.height() == CARD_TEXT_MAX_HEIGHT
    short = NotificationBanner(card=True)
    qtbot.addWidget(short)
    short.show_message("info", "Short")
    short.fit_width(280)
    assert short.height() < banner.height()


def test_a_success_card_leaves_by_itself_and_a_warning_waits(qtbot):
    banner = NotificationBanner(card=True)
    qtbot.addWidget(banner)
    banner.show_message("success", "Exported to results.csv")
    assert banner._leave_timer.isActive()
    banner._leave_timer.timeout.emit()
    assert banner.isHidden()
    banner.show_message("warning", "Check the depth unit")
    assert not banner._leave_timer.isActive()
    banner.show_message("success", "Done", "Review", lambda: None)   # something to press: stays
    assert not banner._leave_timer.isActive()
    assert not banner.button_row.isHidden()
    strip = NotificationBanner()                                      # the strip never leaves
    qtbot.addWidget(strip)
    strip.show_message("success", "Saved")
    assert not strip._leave_timer.isActive()


# ---- Cutoffs page ---------------------------------------------------------------------------
def _params_model(run=True):
    model = AppModel()
    ds = WellDataset(key="WELL:A", display_name="A")
    ds.las_data = fixture_frame("sample_log_data")
    ds.curve_mapping = dict(FULL_MAPPING)
    ds.formation_tops = make_tops()
    model.add_well(ds)
    model.set_active_well("WELL:A")
    if run:
        results, summary = run_pipeline(ds.las_data.copy(), ds.curve_mapping,
                                        model.params_for_well(ds))
        ds.results, ds.summary, ds.calculated = results, summary, True
    return model, ds


@pytest.fixture()
def params(qtbot):
    model, ds = _params_model()
    win = ParametersWindow(model)
    qtbot.addWidget(win)
    win.refresh_cutoff_preview()
    return win, model, ds


def test_cutoff_box_and_slider_hold_the_same_value(params, qtbot):
    win, model, _ds = params
    page = win.cutoff_params_widget
    with qtbot.waitSignal(page.params_changed):
        page.vsh_spin.setValue(0.33)                       # typed
    assert page.vsh_slider.value() == 33 and model.vsh_cutoff == pytest.approx(0.33)
    page.phi_slider.setValue(12)                           # dragged
    assert page.phi_spin.value() == pytest.approx(0.12)
    assert model.phi_cutoff == pytest.approx(0.12)
    assert page.get_params() == {"vsh_cutoff": 0.33, "phi_cutoff": 0.12, "sw_cutoff": 0.6}
    assert page.histograms["vsh"]._cutoff == pytest.approx(0.33)


def test_cutoff_preview_uses_the_rule_of_the_run(params):
    win, model, ds = params
    page = win.cutoff_params_widget
    out = page.preview()
    res = ds.results
    step = float(np.median(np.diff(res["DEPTH"].to_numpy(dtype=float))))
    want = cutoff_preview(res["VSH"], res["PHIE"], res["SW"], page.get_params(), step)
    assert out["valid"] == want["valid"] > 0
    assert out["net_pay"] == pytest.approx(want["net_pay"])
    # with the cutoffs of the run, the preview gives the net pay of the run
    assert out["net_pay"] == pytest.approx(float(res["NET_PAY_FLAG"].sum()) * step)
    assert "Net pay" in page.result_label.text() and "A, all zones" in page.result_caption.text()
    assert page.pass_labels["sw"].text().endswith("% pass")
    before = page.preview()["net_pay"]
    page.sw_spin.setValue(0.20)                            # a tighter cutoff: less pay, at once
    assert page.preview()["net_pay"] < before
    assert all(h.has_data() for h in page.histograms.values())


def test_cutoff_preview_follows_the_edited_zone(params):
    win, model, ds = params
    page = win.cutoff_params_widget
    whole = page.preview()["valid"]
    zone = model.zones_for(ds)[0]
    model.set_edit_scope("well", zone)
    assert 0 < page.preview()["valid"] < whole
    assert f"zone {zone}" in page.result_caption.text()
    page.sw_spin.setValue(0.42)                            # an edit at zone scope is an entry
    assert model.get_entry("sw_cutoff")["value"] == pytest.approx(0.42)
    assert model.sw_cutoff == pytest.approx(0.6)           # the project value is untouched


def test_cutoffs_page_without_a_run_says_what_to_do(qtbot):
    model, _ds = _params_model(run=False)
    win = ParametersWindow(model)
    qtbot.addWidget(win)
    page = win.cutoff_params_widget
    assert page.preview() is None
    assert "Run the analysis" in page.result_label.text()
    assert not any(h.has_data() for h in page.histograms.values())


# ---- gas correction is set with the porosity method -----------------------------------------
def test_gas_correction_is_on_the_porosity_page(params):
    win, _model, _ds = params
    assert "gas" not in [key for key, *_ in PAGES] and "gas" not in win.page_keys()
    page = win.stack.widget(win._rows["porosity"][1]).widget()
    assert page.isAncestorOf(win.gas_correction_widget)
    assert page.isAncestorOf(win.porosity_method_widget)
    win.show()
    win.focus_field("gas_crossover_min")                   # gas correction off: its switch
    assert win.current_page() == "porosity"
    assert win.focusWidget() is win.gas_correction_widget.enable_check


def test_a_page_opens_at_its_top(params):
    win, _model, _ds = params
    win.resize(METRICS["params_window_min_width"], METRICS["params_window_min_height"])
    win.show()
    win.open_page("sat")
    bar = win.stack.currentWidget().verticalScrollBar()
    assert bar.maximum() > 0
    bar.setValue(bar.maximum())
    win.open_page("cutoffs")
    win.open_page("sat")
    assert win.stack.currentWidget().verticalScrollBar().value() == 0


# ---- Saturation-Height: four steps ----------------------------------------------------------
def _pc_text():
    rows = ["Well,Sample,Depth (ft),Porosity,Perm (mD),Pc (psi),Sw,System"]
    for i, (phi, k) in enumerate(((0.12, 5.0), (0.16, 20.0), (0.20, 80.0), (0.24, 200.0))):
        for j in (0.6, 0.9, 1.3, 2.0, 3.0):
            sw = 0.45 * j ** -0.55
            pc = j * 72.0 / (0.2166 * np.sqrt(k / phi))
            rows.append(f"A,P{i},{5000 + i},{phi},{k},{pc:.6f},{sw:.6f},air-brine")
    return "\n".join(rows) + "\n"


def _fit_dict():
    return ShfFit(rock_type="All", model="power", params={"c": 0.45, "d": -0.55},
                  basis="core", n_samples=10, n_points=100).to_dict()


def _shf_well(window, pc=True, run=True):
    model = window.model
    ds = WellDataset(key="WELL:A", display_name="A")
    ds.las_data = fixture_frame("sample_log_data")
    ds.curve_mapping = dict(FULL_MAPPING)
    if pc:
        handler = PcDataHandler()
        assert handler.read_pc_from_buffer(io.StringIO(_pc_text()))
        ds.pc_data = handler
    model.project.add_well(ds, activate=True)
    if run:
        results, summary = run_pipeline(ds.las_data.copy(), ds.curve_mapping,
                                        model.params_for_well(ds))
        ds.results, ds.summary, ds.calculated = results, summary, True
        ds.run_params_hash = model.well_params_hash(ds)
    window.shf_tab.update_display()
    return ds


def test_the_steps_are_in_the_order_of_the_work(window):
    tab = window.shf_tab
    assert STEP_TITLES == ("Data and fluids", "Fit curves", "Contacts", "Run and check")
    assert [tab.steps.tabText(i) for i in range(tab.steps.count())] == [
        "1  Data and fluids", "2  Fit curves", "3  Contacts", "4  Run and check"]
    pages = [tab.steps.widget(i) for i in range(4)]
    assert pages[STEP_DATA].isAncestorOf(tab.confirm_button)
    assert pages[STEP_DATA].isAncestorOf(tab.data_table)
    for widget in (tab.fit_button, tab.apply_button, tab.plot_j, tab.fit_table):
        assert pages[STEP_FIT].isAncestorOf(widget)
    for widget in (tab.contact_table, tab.estimate_button, tab.accept_button, tab.plot_profile):
        assert pages[STEP_CONTACTS].isAncestorOf(widget)
    for widget in (tab.enable_check, tab.pay_check, tab.run_all_button, tab.plot_height,
                   tab.stats_table):
        assert pages[STEP_RUN].isAncestorOf(widget)


def test_the_guide_names_the_next_step_from_start_to_end(window, qtbot):
    tab = window.shf_tab
    assert tab.step_states() == ["todo"] * 4
    assert tab.guide.text() == "Step 1: import capillary pressure (Pc) data."
    assert tab.guide.target() == "action.open_pc"
    ds = _shf_well(window)
    assert tab.next_step()[0] == STEP_DATA and "fluid densities" in tab.guide.text()
    tab.confirm_button.click()
    assert tab.step_states()[STEP_DATA] == "done"
    assert tab.next_step()[0] == STEP_FIT and tab.guide.link_text() == "Go to step 2"
    tab.guide.link.click()
    assert tab.current_step() == STEP_FIT
    assert tab.guide.link_text() == ""                     # already there: no link to itself
    with qtbot.waitSignal(tab.fit_finished, timeout=60000):
        tab.fit_button.click()
    assert tab.step_states()[STEP_FIT] == "attention"      # proposed, not applied
    assert "review the proposed fit" in tab.guide.text()
    tab.apply_button.click()
    assert tab.step_states()[STEP_FIT] == "done"
    assert "step 3" in tab.status_label.text()
    assert tab.next_step()[0] == STEP_CONTACTS and "free water level of A" in tab.guide.text()
    tab.go_to_step(STEP_CONTACTS)
    tab.contact_table.item(0, 1).setText("1090")
    tab.accept_button.click()
    assert tab.step_states()[STEP_CONTACTS] == "done"
    assert "step 4" in tab.contact_status.text()
    assert tab.next_step()[0] == STEP_RUN and "turn on" in tab.guide.text()
    tab.enable_check.setChecked(True)
    assert "run the analysis" in tab.guide.text()
    results, summary = run_pipeline(ds.las_data.copy(), ds.curve_mapping,
                                    window.model.params_for_well(ds))
    ds.results, ds.summary, ds.calculated, ds.stale = results, summary, True, False
    tab.update_display()
    assert tab.step_states() == ["done"] * 4
    assert tab.next_step()[0] is None and "up to date" in tab.guide.text()


def test_the_tab_opens_on_the_step_where_the_work_continues(window, qtbot):
    tab = window.shf_tab
    _shf_well(window)
    window.model.project.shf["fluids_confirmed"] = True
    window.model.project.shf["fits"] = {"All": _fit_dict()}
    tab.update_display()
    window.show()
    window.workspace.open("shf")
    qtbot.waitUntil(lambda: tab._opened, timeout=3000)
    assert tab.current_step() == STEP_CONTACTS
    tab.go_to_step(STEP_FIT)                               # the user's choice is kept after that
    tab.update_display()
    assert tab.current_step() == STEP_FIT
    tab.reset_ui()                                         # New Project starts again
    assert tab.current_step() == tab.next_step()[0]


def test_the_fwl_can_be_estimated_before_the_first_saturation_height_run(window):
    """A run with saturation height needs a contact, so the estimate must not need such a run."""
    ds = _shf_well(window)
    window.model.project.shf["fits"] = {"All": _fit_dict()}
    tab = window.shf_tab
    tab.update_display()
    assert not (ds.summary or {}).get("shf")               # run without saturation height
    tab.contact_table.selectRow(0)
    tab.estimate_button.click()
    assert "Run this well" not in tab.contact_status.text()
    assert tab._estimate is not None and tab._estimate.grid_ft
    assert not ds.shf_contacts                             # an estimate writes nothing


def test_applying_contacts_without_a_free_water_level_says_so(window):
    ds = _shf_well(window)
    tab = window.shf_tab
    tab.accept_button.click()
    assert tab.contact_status.text().startswith("No free water level is set.")
    assert tab.contact_status.property("status") == "warning"
    assert tab.step_states()[STEP_CONTACTS] == "todo"
    assert not (ds.shf_contacts or {}).get("default")


def test_step_one_lists_the_pc_data_and_the_contacts_name_the_well(window):
    tab = window.shf_tab
    assert tab.data_table.isHidden() and tab.data_reason.target() == "action.open_pc"
    _shf_well(window)
    assert tab.data_summary.text() == "4 samples in 1 well. The fit uses all of them."
    cells = [tab.data_table.item(0, c).text() for c in range(tab.data_table.columnCount())]
    assert cells == ["A", "4", "20", "Air-brine"]
    assert tab.data_reason.text() == ""
    assert tab.contact_group.plain_title() == "Contacts" and tab.contact_group.detail() == "A"


def test_estimate_settings_are_those_a_run_would_use(window):
    """After a run without saturation height the estimate takes the columns such a run takes."""
    from services import shf_service as svc

    ds = _shf_well(window)
    shf = window.model.project.shf
    shf["fits"] = {"All": _fit_dict()}
    before = svc.estimate_for_well(window.model, ds, None, "oil", None)
    shf["enabled"] = True
    ds.shf_contacts = copy.deepcopy({"datum": "TVD", "kb_ft": None, "zones": {},
                                     "default": {"fwl": 1090.0, "fluid": "oil",
                                                 "water_density": None}})
    results, summary = run_pipeline(ds.las_data.copy(), ds.curve_mapping,
                                    window.model.params_for_well(ds))
    ds.results, ds.summary = results, summary
    assert (ds.summary or {}).get("shf")
    after = svc.estimate_for_well(window.model, ds, None, "oil", None)
    assert before.status == after.status
    if before.identifiable:
        assert before.fwl_ft == pytest.approx(after.fwl_ft)


def test_a_step_that_fits_is_shown_without_the_height_of_the_tallest_step(window, qtbot):
    tab = window.shf_tab
    _shf_well(window)
    window.resize(1400, 900)
    window.show()
    window.workspace.open("shf")
    qtbot.waitExposed(tab)
    tab.go_to_step(STEP_DATA)
    qtbot.wait(100)
    short = tab.steps.sizeHint().height()
    tab.go_to_step(STEP_FIT)                               # a plot and a table
    qtbot.wait(100)
    assert tab.steps.sizeHint().height() > short
    tab.go_to_step(STEP_DATA)
    qtbot.wait(100)
    assert tab.steps.sizeHint().height() == short
    assert tab.page_scroll.verticalScrollBar().maximum() == 0


def test_a_parameters_window_size_from_before_is_raised_once(qtbot):
    from PyQt6.QtCore import QSettings

    w1 = MainWindow()
    qtbot.addWidget(w1)
    w1.params_window.resize(640, 560)                      # the default height it used to have
    w1.close()
    settings = QSettings(QSettings.defaultFormat(), QSettings.Scope.UserScope,
                         "Petrophyter Team", "Petrophyter")
    settings.remove("ui/paramsWindowTall")                 # as an earlier version left it
    settings.sync()
    w2 = MainWindow()
    qtbot.addWidget(w2)
    assert w2.params_window.height() >= METRICS["params_window_height"]
    w2.params_window.resize(640, 500)                      # the user's own choice afterwards
    w2.close()
    w3 = MainWindow()
    qtbot.addWidget(w3)
    assert w3.params_window.height() < METRICS["params_window_height"]
    w3.close()


# ---- Diagnostics: one page per subject -------------------------------------------------------
def test_diagnostics_pages_are_in_the_order_of_the_work(window):
    from ui.tabs.diagnostics_tab import PAGES

    diag = window.diag_tab
    assert [key for key, _ in PAGES] == ["issues", "shale", "porosity", "sw", "perm", "pay", "core"]
    assert [diag.pages.tabText(i) for i in range(diag.pages.count())] == [t for _, t in PAGES]
    assert diag.pages.isHidden() and not diag.placeholder.isHidden()    # nothing has run


def test_diagnostics_tab_titles_are_short_enough_for_the_minimum_window(window):
    # Seven tabs share about 750 px beside the widest Data Browser: one or two short words
    # each, in the narrow tab of a page list. A longer title brings the scroll arrows.
    from ui.tabs.diagnostics_tab import PAGES

    assert all(len(title) <= 12 for _, title in PAGES)
    bar = window.diag_tab.pages.tabBar()
    assert bar.objectName() == "PageTabs" and bar.usesScrollButtons()


def test_the_core_page_stays_and_says_how_to_load_core(window, qtbot):
    diag = window.diag_tab
    diag._show_run_issues([], has_run=True)
    diag.open_page("core")
    assert diag.current_page() == "core"
    assert not diag.core_reason.isHidden() and diag.core_group.isHidden()
    assert diag.core_reason.link_text() == "Open Core Data…"
    diag.goto_requested.disconnect()                       # the main window would open the dialog
    with qtbot.waitSignal(diag.goto_requested) as sent:
        diag.core_reason.link.click()
    assert sent.args == ["action.open_core"]
    assert diag.page_states()["core"] == "off"


def test_a_diagnostics_tab_shows_the_verdict_of_its_page(window):
    from themes.helpers import set_status

    diag = window.diag_tab
    diag._show_run_issues([], has_run=True)
    assert diag.page_states()["issues"] == "success"
    assert diag.pages.tabText(0) == "Issues"
    diag.perm_warnings.setText("3 outliers")
    set_status(diag.perm_warnings, "warning")
    diag.pay_warnings.setText("Net Pay values within expected range")
    set_status(diag.pay_warnings, "success")
    diag._render_page_states()
    states = diag.page_states()
    assert states["perm"] == "warning" and states["pay"] == "success" and states["shale"] == "off"
    assert diag.pages.tabToolTip(diag.page_index("perm")) == "Has a warning"


def test_machine_learning_does_not_share_the_results_icon():
    from ui.workspace import TOOL_BY_ID, TOOLS

    assert TOOL_BY_ID["ml"].icon == "bot"
    icons = [tool.icon for tool in TOOLS]
    assert len(icons) == len(set(icons)) and "sigma" not in icons
