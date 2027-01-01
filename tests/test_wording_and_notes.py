# tests/test_wording_and_notes.py
"""W7: one verb for writing a result, one phrase for out of date, notes instead of boxes."""
import ast
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pathlib
import re

import pytest
from PyQt6.QtWidgets import QMessageBox, QPushButton, QToolButton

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
# docs/design.md 5.1: writing a result is "Apply"; a button never says Use, Accept, Write,
# Prepare or Store (Commit is pinned here too).
OTHER_VERBS = re.compile(r"^&?(Use|Accept|Write|Prepare|Commit|Store)\b")
_BUTTON_CLASSES = {"QPushButton", "QToolButton", "QCommandLinkButton"}


def _name(node) -> str:
    return node.attr if isinstance(node, ast.Attribute) else getattr(node, "id", "")


def _strings(node):
    """The texts an argument can be: a literal, an f-string (fields shown as {}), either side
    of a conditional, the start of a concatenation or the pattern of ``.format``."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        yield node.value
    elif isinstance(node, ast.JoinedStr):
        yield "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in node.values)
    elif isinstance(node, ast.IfExp):
        yield from _strings(node.body)
        yield from _strings(node.orelse)
    elif isinstance(node, ast.BinOp):
        yield from _strings(node.left)
    elif isinstance(node, ast.Call) and _name(node.func) == "format":
        yield from _strings(node.func.value)


def _button_texts(source: str):
    """(line, text) of every button label written in ``source``: the constructors (text first,
    or after an icon), ``addButton`` and ``setText`` on something named as a button."""
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        called = _name(node.func)
        if called in _BUTTON_CLASSES:
            args = node.args[:2]
        elif called == "addButton":
            args = node.args[:2]
        elif called == "setText" and isinstance(node.func, ast.Attribute):
            target = ast.unparse(node.func.value).lower()
            args = node.args[:1] if "button" in target or "btn" in target else []
        else:
            continue
        for arg in args:
            for text in _strings(arg):
                yield node.lineno, text


@pytest.mark.parametrize("source", [
    'QPushButton("Use fit")', "QPushButton('Accept')", 'QPushButton(f"Store {n} fits")',
    'QPushButton(get_icon("check"), "Write to well")', 'box.addButton("Prepare", role)',
    'self.apply_btn.setText("Use it" if x else "Apply")', 'QToolButton(text="x"); run_button.setText(f"Commit {n}")',
])
def test_the_verb_scan_sees_every_way_of_writing_a_label(source):
    assert any(OTHER_VERBS.search(text) for _line, text in _button_texts(source))


def test_no_button_writes_with_another_verb_than_apply():
    found = [f"{p.relative_to(ROOT).as_posix()}:{line}: {text}"
             for p in (ROOT / "ui").rglob("*.py")
             for line, text in _button_texts(p.read_text(encoding="utf-8"))
             if OTHER_VERBS.search(text)]
    assert found == []


def test_no_built_button_writes_with_another_verb(window):
    # Labels that reach a button through a variable are only seen on the widgets themselves.
    found = [b.text() for kind in (QPushButton, QToolButton)
             for top in (window, window.params_window)
             for b in top.findChildren(kind) if OTHER_VERBS.search(b.text())]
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
# docs/design.md 5: information boxes nowhere; a warning box is for a failed read or parse only;
# critical is for failures; question is a confirmation before something is lost.
FAILED_READ = re.compile(r"[Ff]ailed to (load|parse|read)|could be read")
OTHER_WARNINGS = {
    ("ui/main_window.py", "No Pc sample"):
        "the Pc file was read but no sample in it can be used: a failed read",
}
QUESTIONS = {
    ("ui/main_window.py", "Quit Petrophyter"): "quitting loses a running task",
    ("ui/main_window.py", "Remove Well"): "discards the well's data and results",
    ("ui/main_window.py", "Unsaved changes"): "save or lose the changes",
    ("ui/main_window.py", "New Project"): "clears all data",
    ("ui/parameters_window.py", "Revert to last run"): "discards the edited parameters",
    ("ui/tabs/ml_tab.py", "Discard model"): "deletes a trained model",
    ("ui/widgets/track_editor.py", "Delete Template"): "deletes a template of the user",
}
BUILT_BOXES = {
    "ui/tabs/export_tab.py":
        "choice before exporting out-of-date results; it blocks the export (principle 5)",
}


def _boxes():
    """(file, line, kind, title, message source) of every message box made in ``ui/``; kind is
    the static method used, or "built" for a ``QMessageBox(...)`` object."""
    for path in (ROOT / "ui").rglob("*.py"):
        rel = path.relative_to(ROOT).as_posix()
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            if _name(node.func) == "QMessageBox":
                yield rel, node.lineno, "built", "", ""
                continue
            if not (isinstance(node.func, ast.Attribute)
                    and _name(node.func.value) == "QMessageBox"):
                continue
            keywords = {k.arg: k.value for k in node.keywords}
            title, message = (node.args[i] if len(node.args) > i else keywords.get(key)
                              for i, key in ((1, "title"), (2, "text")))
            yield (rel, node.lineno, node.func.attr, "".join(_strings(title)) if title else "",
                   ast.unparse(message) if message else "")


def test_boxes_are_for_failures_and_questions_only():
    wrong, used = [], set()
    for rel, line, kind, title, message in _boxes():
        where = f"{rel}:{line}: {kind} {title!r} {message[:60]}"
        if kind == "warning" and not FAILED_READ.search(message):
            key = next((k for k in OTHER_WARNINGS if k[0] == rel and k[1] in message), None)
            used.add(key) if key else wrong.append(where)
        elif kind == "question":
            used.add((rel, title)) if (rel, title) in QUESTIONS else wrong.append(where)
        elif kind == "critical" and not re.search(r"Error|failed", title):
            wrong.append(where)
        elif kind == "built":
            used.add(rel) if rel in BUILT_BOXES else wrong.append(where)
        elif kind not in ("warning", "question", "critical"):
            wrong.append(where)                                    # information, about, ...
    assert wrong == []
    assert used == set(OTHER_WARNINGS) | set(QUESTIONS) | set(BUILT_BOXES)     # none left over


def test_the_main_window_gets_no_more_boxes():
    assert sum(rel == "ui/main_window.py" for rel, *_ in _boxes()) <= 22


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
    at_run = []                                # what the runner finds when it is started
    monkeypatch.setattr(window.batch_runner, "run", lambda *a, **k: at_run.append(
        (form._write_timer.isActive(), ((ds.lrlc or {}).get("default") or {}).get("phi_max"))))
    window._start_runs([ds.key], force=True)
    assert at_run == [(False, 0.33)]           # written first, then the run; no real thread
