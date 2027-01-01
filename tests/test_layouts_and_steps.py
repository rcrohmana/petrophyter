"""v2.3.3: the docked Parameters window, the layout presets, Rock Typing and ML in steps."""
import pytest
from PyQt6.QtCore import QRect, Qt
from PyQt6.QtWidgets import QToolButton

from tests.test_dense_forms import _load_well, real_fonts  # noqa: F401 (a fixture)
from tests.test_rock_typing_ui import _handler, _model
from themes.renderer import render_qss
from themes.tokens import METRICS
from ui.main_window import MainWindow
from ui.tabs.rock_typing_tab import STEP_CORE, STEP_FIT, STEP_PAY, STEP_REVIEW, RockTypingTab
from ui.workspace import PRESETS, TOOL_BY_ID, VIEW_TABBED, VIEW_WINDOWS


def _window(qtbot, width=1366, height=740, well=True):
    w = MainWindow()
    qtbot.addWidget(w, before_close_func=lambda w: w._set_busy(None))
    w.setStyleSheet(render_qss("light", ""))
    if well:
        _load_well(w)
    w.showNormal()
    qtbot.waitExposed(w)
    w.resize(width, height)
    qtbot.wait(50)
    return w


# ---- #9 the Parameters window, docked or floating --------------------------------------------
def test_docked_it_leaves_the_workspace_its_room_at_the_smallest_window(qtbot):
    w = _window(qtbot, METRICS["window_min_width"], METRICS["window_min_height"])
    w.workspace.open("lrlc")                                  # the widest tool
    w.actions_["params_window"].trigger()
    qtbot.wait(100)
    pw, tool = w.params_window, w.lrlc_tab
    assert w.width() == METRICS["window_min_width"]           # opening it does not grow the window
    assert pw.width() >= METRICS["params_dock_min_width"]
    assert tool.width() >= tool.minimumSizeHint().width()
    right = w.workspace.mapTo(w, w.workspace.rect().topRight()).x()
    assert right < pw.mapTo(w, pw.rect().topLeft()).x()       # beside each other, not over
    assert pw.mapTo(w, pw.rect().topRight()).x() <= w.width()


def test_a_narrow_window_has_a_box_in_place_of_the_page_list(qtbot):
    w = _window(qtbot)
    pw = w.params_window
    pw.open_page("sat")
    qtbot.wait(50)
    assert pw.is_compact() and pw.page_list.isHidden() and pw.page_combo.isVisible()
    assert pw.page_combo.currentData() == "sat"
    for key in pw.page_keys():                               # every page is in the box
        index = pw.page_combo.findData(key)
        assert index >= 0
        pw.page_combo.setCurrentIndex(index)
        pw.page_combo.activated.emit(index)
        assert pw.current_page() == key
    w.actions_["params_docked"].trigger()                    # floating
    qtbot.wait(50)
    assert pw.isFloating() and not pw.is_compact()
    assert pw.page_list.isVisible() and not pw.page_combo.isVisible()
    assert pw.width() == METRICS["params_window_width"]


@pytest.mark.parametrize("key", ["scope", "curves", "vshale", "rock", "porosity", "sat", "perm",
                                 "core", "cutoffs"])
def test_a_docked_page_needs_no_sideways_scroll(qtbot, real_fonts, key):  # noqa: F811
    w = _window(qtbot, METRICS["window_min_width"], METRICS["window_min_height"])
    w.params_window.open_page(key)
    qtbot.wait(50)
    page = w.params_window.stack.currentWidget()
    assert page.horizontalScrollBar().maximum() == 0


def test_place_width_and_state_are_remembered(qtbot):
    w1 = _window(qtbot)
    pw = w1.params_window
    pw.open_page("sat")
    w1.actions_["params_docked"].trigger()
    pw.setGeometry(QRect(40, 60, 700, 600))
    qtbot.wait(20)
    w1.close()
    w2 = _window(qtbot)
    pw = w2.params_window
    assert pw.isFloating() and pw.isHidden() and not w2.actions_["params_docked"].isChecked()
    pw.open_page("sat")
    assert (pw.width(), pw.height()) == (700, 600)
    w2.actions_["params_docked"].trigger()                   # docked: not as wide as it floated
    qtbot.wait(50)
    assert not pw.isFloating() and pw.width() == METRICS["params_dock_width"]
    pw._docked_width = 450                                   # as a drag of its edge leaves it
    w2.close()
    w3 = _window(qtbot)
    pw = w3.params_window
    assert not pw.isFloating()
    pw.open_page("sat")
    qtbot.wait(50)
    assert pw.width() == 450
    w3.actions_["params_docked"].trigger()
    qtbot.wait(50)
    assert (pw.width(), pw.height()) == (700, 600)           # and its floating place is kept too
    w3.close()


@pytest.mark.parametrize("floating", [False, True])
def test_scopes_notes_and_edits_work_docked_and_floating(qtbot, floating):
    w = _window(qtbot)
    pw = w.params_window
    pw.open_page("sat")
    if floating:
        w.actions_["params_docked"].trigger()
    pw.scope_bar.well_btn.click()
    assert w.model.edit_scope == "well"
    assert any(control.isVisibleTo(pw) for control in pw._controls.values())
    pw.scope_bar.project_btn.click()
    pw.cutoff_params_widget.set_params(0.33, 0.1, 0.5)
    pw._on_params_changed()
    assert w.model.vsh_cutoff == pytest.approx(0.33)
    w._params_note("a note of this window")
    assert pw.banner.isVisible() and not w.banner.isVisible()


def test_escape_closes_it_only_while_it_floats(qtbot):
    w = _window(qtbot)
    pw = w.params_window
    pw.open_page("sat")
    qtbot.keyClick(pw, Qt.Key.Key_Escape)
    assert not pw.isHidden()
    w.actions_["params_docked"].trigger()
    qtbot.keyClick(pw, Qt.Key.Key_Escape)
    assert pw.isHidden()


# ---- #10 layouts -----------------------------------------------------------------------------
def test_the_toolbar_has_the_view_and_the_layouts(qtbot):
    w = _window(qtbot)
    tabbed, windows = w.view_buttons
    assert tabbed.defaultAction() is w.actions_["window_tabbed"] and tabbed.isChecked()
    windows.click()
    assert w.workspace.view() == VIEW_WINDOWS and windows.isChecked() and not tabbed.isChecked()
    tabbed.click()
    assert w.workspace.view() == VIEW_TABBED
    assert w.layouts_button.popupMode() == QToolButton.ToolButtonPopupMode.InstantPopup
    assert [a.text() for a in w.layouts_button.menu().actions()] == [p.title for p in PRESETS]


def test_layouts_wait_for_a_well(qtbot):
    w = _window(qtbot, well=False)
    assert not w.layouts_button.isEnabled()
    assert not any(w.actions_[f"layout_{p.id}"].isEnabled() for p in PRESETS)


@pytest.mark.parametrize("size, browser", [((1366, 740), False), ((1920, 1000), True)])
@pytest.mark.parametrize("preset", ["evaluation", "calibration", "study"])
def test_a_preset_stands_side_by_side(qtbot, size, browser, preset):
    w = _window(qtbot, *size)
    ws = w.workspace
    w.actions_[f"layout_{preset}"].trigger()
    qtbot.wait(100)
    assert ws.view() == VIEW_WINDOWS and ws.current() == "log"
    log = ws._windows["log"].geometry()
    others = [x.geometry() for t, x in ws._windows.items() if t != "log"]
    assert others and all(g.left() > log.right() for g in others)
    assert log.width() >= TOOL_BY_ID["log"].min_size[0]
    if preset != "study":
        assert all(log.width() > g.width() for g in others)
    assert ws._mdi.horizontalScrollBar().maximum() == ws._mdi.verticalScrollBar().maximum() == 0
    assert (not w.data_browser.isHidden()) == browser
    assert w.actions_["toggle_browser"].isChecked() == browser
    assert ("Ctrl+B" in w.statusBar.currentMessage()) == (not browser)
    assert ("petro" in ws.open_ids()) == (preset == "evaluation" and size[1] == 1000)


@pytest.mark.parametrize("tool_id", ["rock", "shf", "lrlc", "ml"])
def test_the_study_layout_takes_the_specialized_tool_used_last(qtbot, tool_id):
    w = _window(qtbot)
    ws = w.workspace
    ws.open(tool_id)
    ws.open("qc")
    w.actions_["layout_study"].trigger()
    qtbot.wait(100)
    assert ws.open_ids() == [t for t in ws.tool_ids() if t in ("log", tool_id)]
    assert ws._windows[tool_id].x() > ws._windows["log"].x()       # also on a 1366 px screen


def test_a_layout_too_wide_for_the_window_is_tiled_and_keeps_the_browser(qtbot):
    w = _window(qtbot, 1100, 700)
    w.actions_["layout_calibration"].trigger()
    qtbot.wait(100)
    ws = w.workspace
    assert not w.data_browser.isHidden()
    assert ws._windows["diag"].y() >= ws._windows["log"].geometry().bottom()
    assert ws._mdi.horizontalScrollBar().maximum() == 0


def test_a_layout_keeps_what_the_closed_tools_show(qtbot):
    w = _window(qtbot)
    ws = w.workspace
    ws.set_view(VIEW_WINDOWS)
    ws.open("ml")
    ws._windows["ml"].setGeometry(QRect(0, 0, *TOOL_BY_ID["ml"].min_size))
    w.ml_tab.go_to_step(2)
    w.ml_tab.setMinimumHeight(1500)                       # more than its window: it scrolls
    qtbot.wait(50)
    ws._holders["ml"].verticalScrollBar().setValue(200)
    w.actions_["layout_qc"].trigger()
    assert ws.open_ids() == ["qc"] and not w.ml_tab.isVisible()
    ws.open("ml")
    qtbot.wait(50)
    assert w.ml_tab.current_step() == 2
    assert ws._holders["ml"].verticalScrollBar().value() == 200


def test_arranged_windows_follow_the_workspace_until_the_user_moves_one(qtbot):
    w = _window(qtbot, 1920, 1000)
    ws = w.workspace
    w.actions_["layout_calibration"].trigger()
    qtbot.wait(100)
    before = ws._places()
    w.actions_["params_window"].trigger()                 # docked: the workspace gets narrower
    qtbot.wait(250)
    right = max(g.right() for g in ws._places().values())
    assert right < ws._area().width() < max(g.right() for g in before.values())
    w.params_window.hide()
    qtbot.wait(250)
    assert ws._places() == before
    ws._windows["log"].move(30, 30)                       # the user's own place
    moved = ws._places()
    w.actions_["params_window"].trigger()
    qtbot.wait(250)
    assert ws._places() == moved


# ---- #11 Rock Typing in steps ----------------------------------------------------------------
@pytest.fixture()
def rock(qtbot):
    tab = RockTypingTab(_model())
    qtbot.addWidget(tab)
    return tab


def _fit(qtbot, tab):
    with qtbot.waitSignal(tab.fit_finished, timeout=60000):
        tab.fit_button.click()


def test_rock_typing_says_what_to_do_next(qtbot, rock):
    assert [rock.steps.tabText(i) for i in range(4)] == [
        "1  Core and setup", "2  Fit", "3  Review and apply", "4  Pay by rock type"]
    assert rock.guide.label.objectName() == "GuideLine"
    assert rock.step_states() == ["done", "todo", "todo", "todo"]
    assert rock.guide.text().startswith("Step 2: press Fit")
    assert rock.guide.link_text() == "Go to step 2"
    rock.guide.link.click()
    assert rock.current_step() == STEP_FIT and rock.guide.link_text() == ""
    _fit(qtbot, rock)
    assert rock.current_step() == STEP_FIT                # an action never turns the page
    assert rock.step_states() == ["done", "done", "attention", "todo"]
    assert rock.guide.link_text() == "Go to step 3"
    rock.go_to_step(STEP_REVIEW)
    rock.apply_button.click()
    assert rock.apply_status.isVisibleTo(rock)
    assert rock.apply_status.text().startswith("Applied to the project.")
    assert rock.step_states() == ["done", "done", "done", "todo"]
    core = rock.model.project._wells["WELL:W0"].core_data
    core.data.loc[core.data.index[0], "perm"] *= 3.0
    rock.update_display()
    assert rock.step_states()[STEP_FIT] == "attention"
    assert rock.guide.text().startswith("Step 2: press Fit again")


def test_rock_typing_without_core_links_to_the_file(qtbot):
    from models.app_model import AppModel

    tab = RockTypingTab(AppModel())
    qtbot.addWidget(tab)
    assert tab.current_step() == STEP_CORE and tab.step_states() == ["todo"] * 4
    asked = []
    tab.navigate_requested.connect(asked.append)
    tab.guide.link.click()
    assert asked == ["action.open_core"]
    tab.go_to_step(STEP_FIT)
    assert tab.fit_reason.text() and not tab.plot_tabs.isVisibleTo(tab)
    tab.go_to_step(STEP_PAY)
    assert tab.pay_empty.isVisibleTo(tab)


def test_the_plots_are_on_the_fit_and_on_its_review(qtbot, rock):
    for step in (STEP_FIT, STEP_REVIEW, STEP_FIT):
        rock.go_to_step(step)
        assert rock.steps.currentWidget().isAncestorOf(rock.plot_tabs)
        assert rock.plot_tabs.isVisibleTo(rock)
    rock.go_to_step(STEP_PAY)
    assert not rock.steps.currentWidget().isAncestorOf(rock.plot_tabs)


def test_a_tool_in_steps_opens_where_the_work_continues_once(qtbot):
    w = _window(qtbot)
    ds = w.model.project.wells[0]
    ds.core_data = _handler(20, 0)
    ds.core_data.get_summary = lambda: {}
    w.model.core_data_loaded.emit()
    w.workspace.open("rock")
    qtbot.wait(50)
    assert w.rock_tab.current_step() == STEP_FIT
    w.rock_tab.go_to_step(STEP_CORE)
    w.workspace.open("qc")
    w.workspace.open("rock")
    qtbot.wait(50)
    assert w.rock_tab.current_step() == STEP_CORE         # the user's choice is kept


def test_the_colour_of_a_rock_type_is_drawn_in_its_table(qtbot, rock):
    from ui.tabs.rock_typing_tab import DEF_COLUMNS

    _fit(qtbot, rock)
    item = rock.defs_table.item(0, len(DEF_COLUMNS) - 1)
    assert item.data(Qt.ItemDataRole.DecorationRole).isValid()


# ---- #11 Machine Learning in steps -----------------------------------------------------------
def test_ml_says_what_to_do_next(qtbot):
    from tests.test_ml_ui import _add_wells, _ridge

    w = _window(qtbot, well=False)
    tab = w.ml_tab
    assert [tab.steps.tabText(i) for i in range(4)] == [
        "1  Data and features", "2  Train and validate", "3  Register and apply",
        "4  Use in analysis"]
    assert tab.guide.link_text() == "Open LAS File(s)…"
    _add_wells(w)
    w.workspace.open("ml")
    _ridge(tab)
    tab.refresh_gates()
    assert tab.step_states() == ["done", "todo", "todo", "todo"]
    assert tab.guide.text() == "Step 2: press Train."
    tab.go_to_step(1)
    assert tab.steps.currentWidget().isAncestorOf(tab.card_view)
    with qtbot.waitSignal(tab.service.trained, timeout=60000):
        tab.train_button.click()
    qtbot.waitUntil(lambda: tab._pending is not None, timeout=5000)
    assert tab.current_step() == 1                        # an action never turns the page
    assert tab.step_states() == ["done", "done", "attention", "todo"]
    assert tab.guide.text().startswith("Step 3: review the result")
    tab.go_to_step(2)
    assert tab.steps.currentWidget().isAncestorOf(tab.card_view)
    tab.register_button.click()
    assert tab.guide.text() == "Step 3: select a model and press Apply to wells."
    assert tab.use_model_label.text().endswith("selected in step 3.")


def test_links_into_ml_open_the_step_they_are_about(qtbot):
    w = _window(qtbot)
    w.show_ml("perm")
    qtbot.wait(50)
    assert w.ml_tab.current_step() == 0 and w.ml_tab.task() == "perm"
    w._retrain_ml_from_banner()
    assert w.ml_tab.current_step() == 2
