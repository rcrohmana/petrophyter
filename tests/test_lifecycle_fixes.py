"""Main-window lifecycle: pending edits, background threads at close and New Project, session
parameters, drops during a run, and the User Guide."""
import json
import posixpath
import re
import sys
import threading
import time
from pathlib import Path

import pytest
from PyQt6.QtCore import QMimeData, QPointF, QRunnable, Qt, QThreadPool, QUrl
from PyQt6.QtGui import QDesktopServices, QDropEvent
from PyQt6.QtWidgets import QMessageBox

from tests.test_lrlc_decon_tab import enable, make_well
from ui.main_window import MainWindow

ROOT = Path(__file__).resolve().parents[1]
CONFIRM_DISCARD = MainWindow._confirm_discard      # conftest stubs it for every test


@pytest.fixture(autouse=True)
def no_modal_dialogs(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError(f"unexpected dialog: {args[1:3]}")

    for name in ("warning", "critical", "information", "question"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(refuse))


@pytest.fixture()
def window(qtbot):
    w = MainWindow()

    def settle(w):
        w._set_busy(None)
        w.model.mark_clean()      # no "unsaved changes" box at teardown

    qtbot.addWidget(w, before_close_func=settle)
    return w


@pytest.fixture()
def form(window, qtbot):
    make_well(window)
    tab = enable(window, qtbot)
    tab.show_panel("remediation", "decon")
    window.model.mark_clean()
    return tab.remediation_form


def _edit(window, form):
    """A form edit that is still waiting for its write timer."""
    form.controls["dec_fwhm_ft"].setValue(3.5)
    assert form._write_timer.isActive() and not window.model.dirty


def _answer(monkeypatch, button):
    asked = []
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda *a, **k: asked.append(a[1]) or button))
    return asked


# ---- 1.1c pending LRLC edits ----------------------------------------------------------------
@pytest.mark.parametrize("action", ["close", "new", "load"])
def test_a_waiting_edit_counts_as_unsaved(window, form, monkeypatch, tmp_path, action):
    monkeypatch.setattr(MainWindow, "_confirm_discard", CONFIRM_DISCARD)
    asked = _answer(monkeypatch, QMessageBox.StandardButton.Cancel)
    _edit(window, form)
    if action == "close":
        assert not window.close()
    elif action == "new":
        window._on_new_project()
    else:
        path = tmp_path / "s.json"
        path.write_text(json.dumps({"_session_version": "1.0"}), encoding="utf-8")
        window._load_session_file(str(path))
    assert asked == ["Unsaved changes"]
    assert window.model.dirty and len(window.model.project) == 1


def test_a_waiting_edit_counts_for_monte_carlo(window, form, monkeypatch):
    seen = []
    monkeypatch.setattr(window.uncertainty_runner, "start",
                        lambda model: seen.append(form._write_timer.isActive()) or "no")
    _edit(window, form)
    window.run_uncertainty()
    assert seen == [False] and window.model.dirty


# ---- 1.2 threads at close, stale results ----------------------------------------------------
class _Slow(QRunnable):
    def __init__(self):
        super().__init__()
        self.started, self.done = threading.Event(), False

    def run(self):
        self.started.set()
        time.sleep(0.4)
        self.done = True


@pytest.mark.parametrize("which", ["global", "merge", "load", "restore", "ml", "uncertainty"])
def test_close_waits_for_a_running_thread(window, which):
    if which in ("load", "restore"):
        pool = QThreadPool()
        setattr(window, f"_{which}_pool", pool)
    else:
        pool = {"global": QThreadPool.globalInstance,
                "merge": lambda: window.merge_service.thread_pool,
                "ml": lambda: window.ml_tab.service._pool,
                "uncertainty": lambda: window.uncertainty_runner._pool}[which]()
    worker = _Slow()
    worker.setAutoDelete(False)
    pool.start(worker)
    assert worker.started.wait(5)
    assert window.close()
    assert worker.done


class _HeldPool:
    """Stands in for the global pool: the worker is taken but never run."""

    def __init__(self):
        self.workers = []

    def globalInstance(self):
        return self

    def start(self, worker):
        self.workers.append(worker)


@pytest.mark.parametrize("name", ["rock_tab", "shf_tab"])
def test_a_fit_result_after_new_project_is_dropped(window, monkeypatch, name):
    tab = getattr(window, name)
    held = _HeldPool()
    monkeypatch.setattr(sys.modules[type(tab).__module__], "QThreadPool", held)
    received, finished = [], []
    monkeypatch.setattr(tab, "_on_completed", received.append)
    monkeypatch.setattr(tab, "_on_error", received.append)
    tab.fit_finished.connect(lambda: finished.append(1))
    tab._on_fit(*(() if name == "rock_tab" else ("core",)))
    worker = held.workers[0]
    window._reset_ui()                       # what New Project and a session swap do
    assert tab._worker is None and not tab.cancel_button.isEnabled()
    assert worker._cancelled
    worker.signals.completed.emit({"old": "project"})
    worker.signals.error.emit("old project")
    assert received == [] and finished == []
    # A new fit still reports.
    tab._on_fit(*(() if name == "rock_tab" else ("core",)))
    held.workers[1].signals.completed.emit({"new": "project"})
    assert received == [{"new": "project"}]
    tab._worker = None


# Already so before these fixes (the form drops its proposal when the well changes): a guard.
def test_a_deconvolution_result_after_new_project_is_dropped(window, form, qtbot, monkeypatch):
    held = _HeldPool()
    monkeypatch.setattr(sys.modules["ui.widgets.lrlc_decon_page"], "QThreadPool", held)
    form._on_dec_propose()
    token = held.workers[0].token
    window.model.mark_clean()
    _answer(monkeypatch, QMessageBox.StandardButton.Yes)
    window._on_new_project()
    form._on_dec_done(token, {"block": None, "plot": None, "issues": []})
    assert form._dec_proposal is None and not form._dec_running


# ---- 1.3 session parameters -----------------------------------------------------------------
SESSION_PARAMS = {
    "temp_correction": True, "surface_temp": 66.0, "temp_gradient": 2.2, "rw_ref_temp": 110.0,
    "temp_datum_depth": 150.0, "rsh_ref_temp": 130.0, "ws_b_auto": True,
    "perm_primary": "Wyllie-Rose", "rt_log_perm": "Wyllie-Rose",
}


@pytest.mark.parametrize("version", ["1.2", "2.0"])
def test_loaded_parameters_survive_the_ui_update(window, qtbot, tmp_path, version):
    if version == "1.2":
        data = {"_session_version": version, **SESSION_PARAMS}
    else:
        data = {"_session_version": version, "global_params": SESSION_PARAMS, "wells": []}
    path = tmp_path / "s.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    window._load_session_file(str(path))
    qtbot.waitUntil(lambda: window._restore_worker is None, timeout=15000)
    assert {k: getattr(window.model, k) for k in SESSION_PARAMS} == SESSION_PARAMS
    window._sync_model_from_ui()                 # what the next Run or Save does
    assert {k: getattr(window.model, k) for k in SESSION_PARAMS} == SESSION_PARAMS


def test_a_whole_well_session_replaces_per_formation(window, tmp_path):
    widget = window.params_window.analysis_mode_widget
    widget.per_formation_radio.setChecked(True)
    path = tmp_path / "s.json"
    path.write_text(json.dumps({"_session_version": "1.2", "analysis_mode": "Whole Well"}),
                    encoding="utf-8")
    window._load_session_file(str(path))
    assert widget.whole_well_radio.isChecked()
    assert window.model.analysis_mode == "Whole Well"


# ---- 1.7 drops during a run -----------------------------------------------------------------
@pytest.mark.parametrize("runner", ["batch", "uncertainty", "ml"])
def test_no_drop_while_something_runs(window, monkeypatch, tmp_path, runner):
    opened = []
    monkeypatch.setattr(window, "_on_las_files_selected", opened.append)
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(tmp_path / "a.las"))])

    def drop():
        event = QDropEvent(QPointF(50, 50), Qt.DropAction.CopyAction, mime,
                           Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        window.dropEvent(event)
        return event.isAccepted()

    target, attr, value = {
        "batch": (window.batch_runner, "_running", True),
        "uncertainty": (window.uncertainty_runner, "_running", True),
        "ml": (window.ml_tab.service, "_worker", _NoTask()),
    }[runner]
    with monkeypatch.context() as m:         # undone before the window is closed
        m.setattr(target, attr, value)
        assert not drop() and opened == []
    assert drop() and len(opened) == 1


class _NoTask:
    def cancel(self):
        pass


# ---- 1.9 the User Guide ---------------------------------------------------------------------
def test_the_guide_path_follows_a_packaged_build(monkeypatch, tmp_path):
    assert Path(MainWindow._user_guide_path()) == ROOT / "docs" / "user-guide.md"
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert Path(MainWindow._user_guide_path()) == tmp_path / "docs" / "user-guide.md"


def test_a_missing_guide_is_said_not_opened(window, monkeypatch, tmp_path):
    opened, notes = [], []
    monkeypatch.setattr(QDesktopServices, "openUrl",
                        staticmethod(lambda url: opened.append(url) or True))
    monkeypatch.setattr(window, "show_banner", lambda kind, text, *a: notes.append(text))
    monkeypatch.setattr(window, "_user_guide_path", lambda: str(tmp_path / "gone.md"))
    window._open_user_guide()
    assert opened == [] and "User guide not found" in notes[0]


def _installed(spec: str) -> dict:
    """``{source path: path in the packaged build}`` of the guide files the spec bundles."""
    installed = {}
    for source, folder in re.findall(r"\('((?:docs/|README)[^']*)',\s*'([^']*)'\)", spec):
        if (ROOT / source).is_dir():     # PyInstaller puts a folder's contents in ``folder``
            for path in (ROOT / source).rglob("*"):
                if path.is_file():
                    inside = path.relative_to(ROOT / source).as_posix()
                    installed[path.relative_to(ROOT).as_posix()] = posixpath.normpath(
                        f"{folder}/{inside}")
        else:
            installed[source] = posixpath.normpath(f"{folder}/{Path(source).name}")
    return installed


def test_the_build_bundles_the_guide_and_what_it_links_to(monkeypatch, tmp_path):
    installed = _installed((ROOT / "petrophyter_pyqt_2.spec").read_text(encoding="utf-8"))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    guide = Path(MainWindow._user_guide_path()).relative_to(tmp_path).as_posix()
    assert installed["docs/user-guide.md"] == guide
    text = (ROOT / "docs" / "user-guide.md").read_text(encoding="utf-8")
    for link in re.findall(r"\]\(([^)#]+)", text):
        if link.startswith("http"):
            continue
        source = (ROOT / "docs" / link).resolve().relative_to(ROOT).as_posix()
        assert (ROOT / source).is_file()
        # In the build the link is followed from the folder of the installed guide.
        target = posixpath.normpath(f"{posixpath.dirname(guide)}/{link}")
        assert installed.get(source) == target, source
    assert not any(p.startswith(("docs/specs", "docs/data/", "docs/releases"))
                   for p in installed)
