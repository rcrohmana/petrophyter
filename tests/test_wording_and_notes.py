# tests/test_wording_and_notes.py
"""W7: one verb for writing a result, one phrase for out of date, notes instead of boxes."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pathlib
import re

import pytest
from PyQt6.QtWidgets import QMessageBox, QPushButton

from ui.main_window import MainWindow
from ui.widgets.notification_banner import HISTORY_LIMIT, NotificationBanner

ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCES = [p for folder in ("ui", "services") for p in (ROOT / folder).rglob("*.py")]


@pytest.fixture()
def window(qtbot):
    w = MainWindow()
    qtbot.addWidget(w, before_close_func=lambda w: w._set_busy(None))
    return w


# ---- one verb ----
OTHER_VERBS = re.compile(r'QPushButton\("(Use |Accept|Write to |Prepare |Commit|Store )')


def test_no_button_writes_with_another_verb_than_apply():
    found = [f"{p.relative_to(ROOT)}: {m.group(0)}" for p in SOURCES
             for m in OTHER_VERBS.finditer(p.read_text(encoding="utf-8"))]
    assert found == []


def test_the_write_buttons_of_the_tools_say_apply(window):
    texts = {b.text() for tool in (window.shf_tab, window.rock_tab, window.lrlc_tab, window.ml_tab)
             for b in tool.findChildren(QPushButton)}
    for expected in ("Apply fit", "Apply contacts", "Apply to project", "Apply proposal",
                     "Apply core CEC", "Apply end-points", "Apply m", "Apply to well",
                     "Apply to wells..."):
        assert expected in texts, expected
    assert "Discard changes" not in texts and "Apply" not in texts    # Remediation writes at once


# ---- one phrase ----
OTHER_PHRASES = ("Run to update", "; refit", "to refresh LRLC", "Needs retraining", "(stale:",
                 "re-run the analysis")


def test_out_of_date_is_said_one_way():
    found = [f"{p.relative_to(ROOT)}: {phrase}" for p in SOURCES for phrase in OTHER_PHRASES
             if phrase in p.read_text(encoding="utf-8")]
    assert found == []
    from modules.ml.registry import STATUS_NEEDS_RETRAINING, STATUS_STALE

    assert STATUS_STALE == "Out of date" and STATUS_NEEDS_RETRAINING == "Out of date: retrain"


# ---- notes instead of boxes ----
def test_main_window_keeps_boxes_for_failures_and_questions_only():
    text = (ROOT / "ui" / "main_window.py").read_text(encoding="utf-8")
    assert "QMessageBox.information(" not in text
    warnings = re.findall(r"QMessageBox\.warning\(\s*self,\s*\"Warning\",\s*(.{0,60})", text)
    assert all("ailed" in w or "could be read" in w or "No Pc sample" in w
               or w.startswith("_failure_message") for w in warnings), warnings
    assert len(re.findall(r"QMessageBox\.(warning|critical|question)\(", text)) <= 22


def test_run_without_data_is_a_note_with_the_way_out(window, monkeypatch):
    boxes = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: boxes.append(a))
    window._on_run_analysis()
    assert boxes == []
    assert window.banner.message_label.text() == "No data loaded. Load a LAS file first."
    assert window.banner.action_btn.text() == "Open LAS File(s)…"


def test_a_note_about_the_parameters_window_shows_in_that_window(window, monkeypatch):
    boxes = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: boxes.append(a))
    window.params_window.show()
    window._on_calculate_shale()
    assert boxes == []
    assert window.params_window.banner.isVisible()
    assert window.params_window.banner.message_label.text().startswith("No data loaded.")
    assert not window.banner.isVisible()
    window.params_window.close()
    window._on_calculate_shale()                     # window closed: the main banner
    assert window.banner.message_label.text().startswith("No data loaded.")


# ---- banner history ----
def test_banner_keeps_the_messages_it_replaced(qtbot):
    banner = NotificationBanner()
    qtbot.addWidget(banner)
    banner.show_message("success", "Analysis complete")
    assert banner.history_btn.isHidden()             # nothing earlier yet
    banner.show_message("warning", "Core data not matched")
    banner.show_message("warning", "Core data not matched")      # the same again: one entry
    assert banner.history_btn.text() == "Earlier (1)" and not banner.history_btn.isHidden()
    assert [m for _t, _k, m in banner.history()] == ["Analysis complete", "Core data not matched"]
    menu = banner._history_menu()
    actions = menu.actions()
    assert len(actions) == 1 and actions[0].text().endswith("Analysis complete")
    actions[0].trigger()                             # read an earlier message again
    assert banner.message_label.text() == "Analysis complete"
    banner.clear()                                   # closing keeps the history
    assert len(banner.history()) == 2                # reading one again adds nothing


def test_banner_history_is_limited(qtbot):
    banner = NotificationBanner()
    qtbot.addWidget(banner)
    for i in range(HISTORY_LIMIT + 5):
        banner.show_message("info", f"message {i}")
    history = banner.history()
    assert len(history) == HISTORY_LIMIT and history[-1][2] == f"message {HISTORY_LIMIT + 4}"
    assert banner.history_btn.text() == f"Earlier ({HISTORY_LIMIT - 1})"
    banner.clear_history()
    assert banner.history() == [] and banner.history_btn.isHidden()


# ---- one write model in the LRLC Workbench ----
def test_a_waiting_remediation_change_is_written_before_a_run_starts(window, monkeypatch):
    from models.project import WellDataset
    from tests.golden.cases import FULL_MAPPING, fixture_frame

    ds = WellDataset("W:A", "A")
    ds.las_data = fixture_frame("sample_log_data")
    ds.curve_mapping = dict(FULL_MAPPING)
    window.model.project.add_well(ds)
    form = window.lrlc_tab.remediation_form
    form.set_context(window.model, ds, None, [])
    form.controls["phi_max"].setValue(0.33)
    assert form._write_timer.isActive() and not (ds.lrlc or {}).get("default")
    monkeypatch.setattr(window.batch_runner, "start", lambda *a, **k: None, raising=False)
    try:
        window._start_runs([ds.key], force=True)
    except Exception:
        pass                                   # the run itself is not under test
    assert not form._write_timer.isActive()
    assert ds.lrlc["default"]["phi_max"] == 0.33
