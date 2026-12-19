"""Machine Learning tab: position, placeholder, gates, training, apply, use switches, discard."""

import json
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import re
import threading
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QFileDialog, QMessageBox

import modules.ml as ml_pkg
from models.project import WellDataset
from modules.ml.models import Cancelled
from services import ml_service as svc
from tests.ml_synth import make_well
from tests.test_multiwell_loading import _write
from ui.main_window import MainWindow

WAIT = 60000
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def no_modal_dialogs(monkeypatch):
    """A modal box would block the offscreen test run; fail loudly instead."""
    def refuse(*args, **kwargs):
        raise AssertionError(f"unexpected dialog: {args[1:3]}")

    for name in ("warning", "critical", "information", "question"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(refuse))


def _make_window(qtbot):
    w = MainWindow()
    qtbot.addWidget(w, before_close_func=lambda w: (w.ml_tab.service.cancel(), w._set_busy(None)))
    return w


@pytest.fixture()
def window(qtbot):
    return _make_window(qtbot)


def _add_wells(window, n=3, rows=1200):
    for i in range(1, n + 1):
        well = make_well(f"W{i}", seed=10 + i, n=rows, core=False)
        ds = WellDataset(key=f"WELL:{i}", display_name=f"W{i}")
        ds.las_data = well.data
        ds.curve_mapping = dict(well.curve_mapping)
        window.model.project.add_well(ds, activate=(i == 1))
    window.ml_tab.update_display()
    return window.ml_tab


def _ridge(tab):
    tab.family_combo.setCurrentIndex(tab.family_combo.findData("ridge"))
    tab.refresh_gates()


def _train_and_register(qtbot, tab):
    _ridge(tab)
    assert tab.train_button.isEnabled()
    tab.start_training()
    qtbot.waitUntil(lambda: tab._pending is not None, timeout=WAIT)
    tab.register_pending()
    return tab.selected_model_id()


def _status_texts(tab):
    return [tab.model_table.item(r, 4).text() for r in range(tab.model_table.rowCount())]


# ---- wiring ---------------------------------------------------------------------------------
def test_tab_sits_between_lrlc_and_summary(window):
    texts = [window.tab_widget.tabText(i) for i in range(window.tab_widget.count())]
    i = texts.index("LRLC Workbench")
    assert texts[i:i + 3] == ["LRLC Workbench", "Machine Learning", "Summary"]
    assert window.tab_widget.widget(i + 1) is window.ml_tab
    assert window.ml_tab in window._lazy_tabs


def test_specialized_menu_entry_selects_the_tab(window):
    acts = window._menus["specialized"].actions()
    action = window.actions_["machine_learning"]
    guard = window.actions_["lrlc_guard"]
    assert acts[acts.index(guard) + 1].isSeparator() and acts[acts.index(guard) + 2] is action
    assert action.text() == "Machine Learning…" and action.isEnabled()
    assert "machine_learning" in window._action_icons and not action.icon().isNull()
    window.tab_widget.setCurrentWidget(window.qc_tab)
    action.trigger()
    assert window.tab_widget.currentWidget() is window.ml_tab


def test_goto_target_and_browser_action(window):
    tab = _add_wells(window)
    window.tab_widget.setCurrentWidget(window.qc_tab)
    window._on_goto_target("ml")
    assert window.tab_widget.currentWidget() is tab
    window.tab_widget.setCurrentWidget(window.qc_tab)
    window._on_browser_action("ml_well:WELL:2")
    assert window.tab_widget.currentWidget() is tab and tab.selected_keys() == ["WELL:2"]


# ---- no scikit-learn ------------------------------------------------------------------------
def test_placeholder_without_scikit_learn(qtbot, monkeypatch):
    monkeypatch.setattr(ml_pkg, "HAS_SKLEARN", False)
    window = _make_window(qtbot)
    tab = _add_wells(window)
    assert tab.stack.currentIndex() == 0
    assert "scikit-learn is not available in this installation" in tab.placeholder_label.text()
    action = window.actions_["machine_learning"]
    assert not action.isEnabled() and "scikit-learn is not installed" in action.toolTip()
    assert [window.tab_widget.tabText(i) for i in range(window.tab_widget.count())].count(
        "Machine Learning") == 1
    monkeypatch.setattr(ml_pkg, "HAS_SKLEARN", True)
    tab.update_display()
    assert tab.stack.currentIndex() == 1


# ---- gates ----------------------------------------------------------------------------------
def test_gates_disable_train_and_say_why(window):
    tab = window.ml_tab
    tab.refresh_gates()
    assert not tab.train_button.isEnabled()
    assert "select at least one training well" in tab.gate_label.text()
    assert tab.train_button.toolTip() == "select at least one training well"
    _add_wells(window, n=1, rows=120)
    tab.refresh_gates()
    assert not tab.train_button.isEnabled()
    assert "Cannot train" in tab.gate_label.text() and "at least 500" in tab.gate_label.text()
    assert "at least 500" in tab.train_button.toolTip()


def test_rock_type_task_needs_definitions(window):
    tab = _add_wells(window)
    tab.set_task("rocktype")
    tab.refresh_gates()
    assert not tab.train_button.isEnabled()
    assert "rock typing is off or has no definitions" in tab.gate_label.text()


def test_ready_message_and_dropped_feature(window):
    tab = _add_wells(window)
    for i in range(tab.feature_list.count()):
        if tab.feature_list.item(i).data(Qt.ItemDataRole.UserRole) == "PEF":
            tab.feature_list.item(i).setCheckState(Qt.CheckState.Checked)
    tab.refresh_gates()
    assert tab.train_button.isEnabled() and tab.gate_label.text().startswith("Ready")
    assert "PEF absent in W1: dropped" in tab.feature_note.text()
    labels = [tab.feature_list.item(i).text() for i in range(tab.feature_list.count())]
    assert "PEF (dropped)" in labels


def test_wells_and_analysis_in_progress_block_training(window):
    tab = _add_wells(window)
    _ridge(tab)
    assert tab.train_button.isEnabled()
    tab.set_batch_running(True)
    assert not tab.train_button.isEnabled()
    assert "analysis" in tab.train_button.toolTip()
    tab.set_batch_running(False)
    assert tab.train_button.isEnabled()


# ---- training, register, apply, use, discard -----------------------------------------------
def test_training_registers_a_model_in_the_list(qtbot, window):
    tab = _add_wells(window)
    _ridge(tab)
    tab.start_training()
    assert not tab.train_button.isEnabled() and tab.cancel_button.isEnabled()
    qtbot.waitUntil(lambda: tab._pending is not None, timeout=WAIT)
    # Shown first, written only by Register model.
    assert _status_texts(tab) == ["Not registered"] and window.model.project.ml["specs"] == {}
    assert tab.register_button.isEnabled() and "Held-out" in tab.card_view.metrics_table.horizontalHeaderItem(0).text()
    assert tab.card_view.metrics_table.rowCount() >= 4          # three wells, pooled, baselines
    tab.register_pending()
    mid = tab.selected_model_id()
    assert _status_texts(tab) == ["Trained"] and mid in window.model.project.ml_models
    assert not tab.register_button.isEnabled() and tab.apply_button.isEnabled()
    assert tab.train_button.isEnabled() and not tab.cancel_button.isEnabled()
    assert window.model.dirty


def test_cancel_and_failure_are_shown_inline(qtbot, window, monkeypatch):
    tab = _add_wells(window)
    _ridge(tab)
    started = threading.Event()

    def slow(request, wells, cancel=None, progress=None):
        started.set()
        while not cancel():
            threading.Event().wait(0.005)
        raise Cancelled()

    monkeypatch.setattr(svc, "train", slow)
    tab.start_training()
    assert started.wait(10)
    tab.cancel_task()
    qtbot.waitUntil(lambda: "Cancelled" in tab.message_label.text(), timeout=WAIT)
    assert tab._pending is None and window.model.project.ml_models == {}

    def boom(*a, **k):
        raise RuntimeError("boom")

    monkeypatch.setattr(svc, "train", boom)
    tab.start_training()
    qtbot.waitUntil(lambda: "boom" in tab.message_label.text(), timeout=WAIT)
    assert tab.message_label.property("status") == "error" and tab.train_button.isEnabled()


def test_apply_writes_outputs_and_use_switch(qtbot, window):
    tab = _add_wells(window)
    ds = window.model.project.get("WELL:1")
    ds.las_data = ds.las_data.copy()
    ds.las_data.loc[200:399, "NPHI"] = np.nan
    mid = _train_and_register(qtbot, tab)
    assert ds.ml_outputs is None
    tab.open_apply_dialog()
    dlg = tab.apply_dialog
    assert dlg.keys() == ["WELL:1"] and not dlg.apply_button.isEnabled()
    assert "out of date" in " ".join(l.text() for l in dlg.findChildren(type(dlg.status_label)))
    dlg.use_check.setChecked(True)
    dlg.preview()
    qtbot.waitUntil(lambda: dlg.apply_button.isEnabled(), timeout=WAIT)
    assert dlg.preview_table.item(0, 2).text() == "200"           # predicted samples: the gap
    with qtbot.waitSignal(tab.stale_requested, timeout=2000) as blocker:
        dlg.apply_button.click()
    assert blocker.args == [["WELL:1"]]
    assert np.isfinite(ds.ml_outputs["NPHI_ML"].to_numpy()).sum() == 200
    assert ds.ml_inputs == {"NPHI": {"model_id": mid}}
    assert "WELL:2" not in window.model.project.ml["specs"][mid]["apply"]["wells"]
    assert svc.can_feed_run(window.model, ds, mid, "NPHI")
    # The use panel shows the switch per well and writes it.
    panel = tab.use_panel
    assert panel.well_table.rowCount() == 3
    assert panel.well_table.cellWidget(0, 1).isChecked()
    assert not panel.well_table.cellWidget(1, 1).isEnabled()      # not applied to W2 yet
    with qtbot.waitSignal(tab.stale_requested, timeout=2000):
        panel.well_table.cellWidget(0, 1).setChecked(False)
    assert not ds.ml_inputs
    # Nothing in the UI points a curve mapping at an ML column.
    assert "NPHI_ML" not in set(ds.curve_mapping.values())


def test_discard_confirms_with_the_settings_and_resets_them(qtbot, window, monkeypatch):
    tab = _add_wells(window)
    mid = _train_and_register(qtbot, tab)
    ds = window.model.project.get("WELL:1")
    tab.open_apply_dialog()
    dlg = tab.apply_dialog
    dlg.use_check.setChecked(True)
    dlg.preview()
    qtbot.waitUntil(lambda: dlg.apply_button.isEnabled(), timeout=WAIT)
    dlg.apply_button.click()
    assert ds.ml_inputs and ds.ml_outputs is not None
    asked = []

    def yes(parent, title, text, *rest):
        asked.append(text)
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(QMessageBox, "question", staticmethod(yes))
    with qtbot.waitSignal(tab.stale_requested, timeout=2000):
        tab.discard_selected()
    assert mid in asked[0] and "W1: filled NPHI used in the analysis" in asked[0]
    assert not ds.ml_inputs and "NPHI_ML" not in ds.ml_outputs.columns and not ds.ml_applied
    assert tab.model_table.rowCount() == 0
    assert window.model.project.ml["specs"] == {} and window.model.project.ml_models == {}


def test_discard_declined_keeps_everything(qtbot, window, monkeypatch):
    tab = _add_wells(window)
    mid = _train_and_register(qtbot, tab)
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda *a, **k: QMessageBox.StandardButton.No))
    tab.discard_selected()
    assert mid in window.model.project.ml["specs"] and tab.model_table.rowCount() == 1


def test_busy_task_gates_the_run_actions(qtbot, window, monkeypatch):
    tab = _add_wells(window)
    _ridge(tab)
    release = threading.Event()
    real = svc.train

    def gated(request, wells, cancel=None, progress=None):
        release.wait(10)
        return real(request, wells, cancel, progress)

    monkeypatch.setattr(svc, "train", gated)
    window._refresh_run_action()
    assert window.actions_["run_all"].isEnabled()
    tab.start_training()
    assert tab.service.is_busy()
    assert not window.actions_["run_all"].isEnabled() and not window.actions_["run_analysis"].isEnabled()
    window._start_runs(["WELL:1"], force=False)
    assert "machine-learning task" in window.banner.message_label.text()
    assert window.batch_runner.is_running() is False
    release.set()
    qtbot.waitUntil(lambda: tab._pending is not None, timeout=WAIT)
    assert window.actions_["run_all"].isEnabled()


def test_new_project_drops_a_pending_result(qtbot, window):
    tab = _add_wells(window)
    _ridge(tab)
    tab.start_training()
    qtbot.waitUntil(lambda: tab._pending is not None, timeout=WAIT)
    window._on_new_project()
    assert tab._pending is None and tab.model_table.rowCount() == 0


# ---- restore --------------------------------------------------------------------------------
def test_restore_offers_retraining_and_lists_the_specs(qtbot, window, tmp_path, monkeypatch):
    window._load_single_las(_write(tmp_path, "a.las", well="BKS-01"))
    spec = {"model_id": "abc123def456", "task": "impute", "target": "NPHI", "family": "ridge",
            "training_wells": [], "card": {"scheme": "lowo"}}
    window.model.project.ml["specs"][spec["model_id"]] = spec
    path = tmp_path / "s.json"
    assert window.session_service.save_session(window.model, str(path))
    assert json.loads(path.read_text(encoding="utf-8"))["ml"]["specs"]
    window.model.reset()
    monkeypatch.setattr(QFileDialog, "getOpenFileName",
                        staticmethod(lambda *a, **k: (str(path), "")))
    window._on_load_session()
    qtbot.waitUntil(lambda: window._restore_worker is None, timeout=15000)
    banner = window.banner
    assert "need retraining" in banner.message_label.text()
    assert banner.action_btn.text() == "Retrain 1 ML model (about 15 s)"
    tab = window.ml_tab
    assert _status_texts(tab) == ["Needs retraining"]
    assert window.model.project.ml_models == {}


# ---- hygiene --------------------------------------------------------------------------------
@pytest.mark.parametrize("name", ["ui/tabs/ml_tab.py", "ui/widgets/ml_card.py",
                                  "ui/widgets/ml_apply_dialog.py", "ui/widgets/ml_use_panel.py"])
def test_sources_are_plain(name):
    source = (ROOT / name).read_text(encoding="utf-8")
    assert not re.search("[\U0001F000-\U0001FAFF☀-➿⬀-⯿️]", source)
    assert not re.search(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b", source)
    assert not re.search(r"\b(P4|M[0-6])\b", source)
    assert not re.search(r"^\s*(import sklearn|from sklearn)", source, re.M)


def test_card_plots_held_out_predictions_and_says_when_they_are_gone(qtbot, window):
    from ui.widgets.ml_card import PLOTS_NOT_KEPT
    tab = _add_wells(window)
    _ridge(tab)
    tab.start_training()
    qtbot.waitUntil(lambda: tab._pending is not None, timeout=WAIT)
    card = tab.card_view
    axes = card.plot.figure.axes
    assert not card.plots_box.isHidden() and not card.plot.isHidden() and len(axes) == 2
    assert axes[0].get_title() == "Predicted vs observed"
    assert axes[1].get_title() == "Residual vs depth" and axes[1].yaxis_inverted()
    drawn = sum(len(c.get_offsets()) for c in axes[0].collections)
    assert drawn == len(tab._pending.cv.predictions)
    tab.register_pending()
    mid = tab.selected_model_id()
    assert len(card.plot.figure.axes) == 2                      # still held after registering
    # A restored session has the card but not the predictions: the plots give way to a note.
    spec = svc.spec_of(window.model, mid)
    card.show_spec(spec)
    assert card.plot.isHidden() and card.plots_note.text() == PLOTS_NOT_KEPT
    tab.refresh_theme()
    tab.reset_ui()
    assert tab._predictions == {}


def test_a_ridge_model_is_not_told_it_fails_to_beat_ridge(qtbot, window):
    tab = _add_wells(window)
    _ridge(tab)
    tab.start_training()
    qtbot.waitUntil(lambda: tab._pending is not None, timeout=WAIT)
    assert "does not beat linear (Ridge)" not in tab._pending.model.spec.card["warnings"]


def test_feature_importance_is_computed_on_request_from_held_out_folds(qtbot, window):
    tab = _add_wells(window)
    _ridge(tab)
    tab.start_training()
    qtbot.waitUntil(lambda: tab._pending is not None, timeout=WAIT)
    card = tab.card_view
    assert not card.importance_button.isHidden() and card.importance_button.isEnabled()
    assert card.importance_plot.isHidden()                     # not in the default run
    card.importance_button.click()
    spec = tab._pending.model.spec
    values = tab._importance[spec.model_id]
    assert set(values) == set(spec.features) and all(np.isfinite(v) for v in values.values())
    assert max(values.values()) > 0                            # some feature carries the model
    assert not card.importance_plot.isHidden() and card.importance_button.isHidden()
    assert len(card.importance_plot.figure.axes[0].patches) == len(spec.features)
    # A restored session has no training data: the button is off and the note says why.
    card.show_spec(spec)
    assert not card.importance_button.isEnabled() and "Retrain" in card.importance_note.text()


def test_risk_is_shown_beside_the_switch_and_on_the_card(qtbot, window):
    from modules.ml.registry import RISK_RT
    from ui.widgets.ml_use_panel import RISK_HEADING
    tab = _add_wells(window)
    _ridge(tab)
    tab.target_combo.setCurrentIndex(tab.target_combo.findData("RT"))
    assert "risk" in tab.target_combo.currentText()
    tab.start_training()
    qtbot.waitUntil(lambda: tab._pending is not None, timeout=WAIT)
    spec = tab._pending.model.spec
    assert not spec.display_only and spec.risks == [RISK_RT]
    assert RISK_RT in tab.card_view.warning_label.text()
    tab.register_pending()
    panel = tab.use_panel
    assert not panel.risk_label.isHidden() and panel.risk_label.text().startswith(RISK_HEADING)
    assert RISK_RT in panel.risk_label.text() and not panel.well_table.isHidden()


def test_interpreted_property_task_trains_from_the_last_run(qtbot, window):
    from PyQt6.QtCore import Qt as _Qt
    tab = _add_wells(window)
    tab.set_task("property")
    assert [tab.target_combo.itemData(i) for i in range(tab.target_combo.count())] == [
        "VSH", "PHIE", "PHIT", "SW"]
    assert not tab.target_combo.isHidden() and tab.target_label.text() == "Target property"
    tab.target_combo.setCurrentIndex(tab.target_combo.findData("PHIE"))
    assert "run the well" in tab.well_list.item(0).text()
    _ridge(tab)
    assert not tab.train_button.isEnabled()                    # no well has results yet
    for ds in window.model.project.wells:
        d = ds.las_data
        ds.results = pd.DataFrame({"DEPTH": d["DEPTH"].to_numpy(),
                                   "PHIE": np.clip((2.65 - d["RHOB"].to_numpy()) / 1.65, 0, 0.4)})
    tab.update_display()
    tab.set_task("property")
    tab.target_combo.setCurrentIndex(tab.target_combo.findData("PHIE"))
    assert "PHIE from the last run" in tab.well_list.item(0).text()
    derived = [tab.feature_list.item(i) for i in range(tab.feature_list.count())
               if tab.feature_list.item(i).text() in ("VSH", "PHIE")]
    assert derived and not any(e.flags() & _Qt.ItemFlag.ItemIsEnabled for e in derived)
    mid = _train_and_register(qtbot, tab)
    spec = svc.spec_of(window.model, mid)
    assert spec.task == "property" and spec.target == "PHIE" and spec.display_only
    assert _status_texts(tab) == ["Display only"]
    assert "Interpreted property PHIE" in tab.card_view.title_label.text()
    assert len(tab.card_view.plot.figure.axes) == 2            # regression plots
    # The labels are the training wells' results: a parameter change there makes it stale.
    window.model.rw = window.model.rw * 2
    assert svc.status_of(window.model, mid) == "Stale"
    # Back to imputation: the log curves are offered again.
    tab.set_task("impute")
    assert tab.target_combo.itemData(0) == "NPHI"


# ---- how the model is tested ----------------------------------------------------------------
def _mode_enabled(tab):
    return {tab.mode_combo.itemData(i): tab.mode_combo.model().item(i).isEnabled()
            for i in range(tab.mode_combo.count())}


def test_test_method_follows_the_ticked_wells_and_says_why_one_is_off(window):
    from ui.tabs.ml_tab import MODE_HINTS, NEEDS_TWO_WELLS, ONE_WELL_ONLY
    tab = _add_wells(window)
    # Several wells: whole wells are the test, in turn by default; a blind test is never the default.
    assert tab.mode() == "lowo" and tab.mode_hint.text() == MODE_HINTS["lowo"]
    assert _mode_enabled(tab) == {"lowo": True, "blind": True, "block": False}
    assert tab.mode_combo.itemData(2, Qt.ItemDataRole.ToolTipRole) == ONE_WELL_ONLY
    assert tab.test_list.isHidden() and tab.build_request().scheme is None
    tab.select_wells(["WELL:1"])
    assert tab.mode() == "block" and tab.build_request().scheme == "block"
    assert _mode_enabled(tab) == {"lowo": False, "blind": False, "block": True}
    assert tab.mode_combo.itemData(1, Qt.ItemDataRole.ToolTipRole) == NEEDS_TWO_WELLS
    tab.select_wells(["WELL:1", "WELL:2"])
    assert tab.mode() == "lowo"


def test_blind_test_needs_a_test_well_and_a_training_well(window):
    from modules.ml.workflow import NO_TEST_WELL, NO_TRAIN_WELL
    tab = _add_wells(window)
    _ridge(tab)
    tab.set_mode("blind")
    assert not tab.test_list.isHidden() and tab.test_list.count() == 3
    tab.refresh_gates()
    assert not tab.train_button.isEnabled() and NO_TEST_WELL in tab.gate_label.text()
    tab.set_test_wells(["WELL:1", "WELL:2", "WELL:3"])
    assert not tab.train_button.isEnabled() and NO_TRAIN_WELL in tab.gate_label.text()
    tab.set_test_wells(["WELL:3"])
    assert tab.train_button.isEnabled() and "2 training well(s)" in tab.gate_label.text()
    request = tab.build_request()
    assert request.scheme == "blind" and request.blind_wells == ("WELL:3",)
    # An unticked well is not a test well; leaving the mode drops the roles from the request.
    tab.select_wells(["WELL:1", "WELL:2"])
    assert tab.build_request().blind_wells == () and not tab.train_button.isEnabled()
    tab.set_mode("lowo")
    assert tab.build_request().scheme is None and tab.build_request().blind_wells == ()


def test_blind_test_trains_on_the_other_wells_and_the_card_names_the_test_wells(qtbot, window):
    tab = _add_wells(window)
    _ridge(tab)
    tab.set_mode("blind")
    tab.set_test_wells(["WELL:3"])
    tab.start_training()
    qtbot.waitUntil(lambda: tab._pending is not None, timeout=WAIT)
    spec = tab._pending.model.spec
    assert spec.training_wells == ["WELL:1", "WELL:2"] and spec.card["scheme"] == "blind"
    assert spec.card["folds"] == ["WELL:3"]
    info = tab.card_view.info_label.text()
    assert "chosen test wells (blind test)" in info
    assert "Test wells, never trained on (1): WELL:3" in info
    assert tab.model_table.item(0, 5).text() == "blind test"
    # Importance is scored on the same test well.
    tab.compute_importance()
    assert tab._importance[spec.model_id]
