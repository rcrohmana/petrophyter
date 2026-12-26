"""SHF and LRLC lifecycle: New Project, dropped workers, and test fixtures that restore the theme."""

import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import inspect
import threading

import pytest
from PyQt6.QtCore import QThreadPool
from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import QApplication

from services.lrlc_service import DeconWorker
from tests import test_export_theme_fixes, test_qss_minor_fixes, test_tools_medium_fixes
from tests.test_lrlc_decon_tab import make_well, page, propose, window  # noqa: F401
from tests.test_shf_tab import _well as _shf_well
from themes.colors import get_current_theme, set_current_theme


# ---- New Project ----
def test_new_project_forgets_the_end_point_note_and_the_back_link(window):
    tab = window.lrlc_tab
    make_well(window)
    tab.update_display()
    tab.open_method("thomas_stieber")
    tab._endpoint_note = "End-points written from the proposals for D."
    assert tab.methods_panel.back_button.isVisibleTo(tab.methods_panel)
    window.model.project.clear()
    tab.reset_ui()
    assert tab._endpoint_note == "" and tab._method_origin is None
    assert not tab.methods_panel.back_button.isVisibleTo(tab.methods_panel)
    assert "End-points written" not in tab.diagnose_reason.text()


# ---- a dropped saturation-height fit ----
def test_dropping_a_fit_gives_the_buttons_back(window, monkeypatch):
    class HeldPool:
        @staticmethod
        def globalInstance():
            return HeldPool

        @staticmethod
        def start(_worker):
            pass

    monkeypatch.setattr("ui.tabs.shf_tab.QThreadPool", HeldPool)
    _shf_well(window)
    tab = window.shf_tab
    tab.update_display()
    tab.fit_button.click()
    assert tab.cancel_button.isEnabled() and not tab.fit_button.isEnabled()
    tab.abandon_fit()
    assert not tab.cancel_button.isEnabled() and tab.fit_button.isEnabled()


# ---- the deconvolution worker ----
def test_cancel_workers_is_safe_when_nothing_runs(page):
    _window, tab, form, _ds = page
    hint = form.dec_status_label.text()
    tab.cancel_workers()
    tab.cancel_workers()
    assert form.dec_status_label.text() == hint


def test_a_proposal_still_solving_when_cancelled_never_reaches_the_page(page, qtbot, monkeypatch):
    _window, tab, form, _ds = page
    started, release = threading.Event(), threading.Event()

    def held(worker):
        started.set()
        release.wait(30)
        return {"token": worker.token, "block": None, "plot": None, "issues": []}

    monkeypatch.setattr(DeconWorker, "compute", held)
    seen = []
    form.decon_proposed.connect(lambda: seen.append(True))
    form.dec_propose_button.click()
    assert started.wait(30)
    worker = form._dec_worker
    delivered = []
    worker.signals.completed.connect(lambda *_: delivered.append(True))
    tab.cancel_workers()
    assert form.dec_status_label.text() == "Proposal cancelled."
    assert form.dec_propose_button.isEnabled()
    release.set()
    assert QThreadPool.globalInstance().waitForDone(30000)
    QApplication.processEvents()
    assert form._dec_proposal is None and not seen and not delivered


def test_a_finished_proposal_still_queued_when_cancelled_is_dropped(page):
    _window, tab, form, _ds = page
    seen = []
    form.decon_proposed.connect(lambda: seen.append(True))
    form.dec_propose_button.click()
    assert QThreadPool.globalInstance().waitForDone(60000)     # emitted, not yet delivered
    tab.cancel_workers()
    QApplication.processEvents()
    assert form._dec_proposal is None and not seen


def test_a_worker_cancelled_before_it_starts_does_not_solve(page, monkeypatch):
    window, _tab, _form, ds = page
    solved = []
    monkeypatch.setattr(DeconWorker, "compute", lambda _self: solved.append(True) or {})
    worker = DeconWorker.from_model(window.model, ds, None, {}, None, 1)
    worker.cancel()
    worker.run()
    assert not solved


def test_a_proposal_can_be_made_again_after_a_cancel(page, qtbot):
    _window, tab, form, _ds = page
    tab.select_zone("UPPER")
    form.dec_propose_button.click()
    tab.cancel_workers()
    propose(qtbot, form)
    assert form._dec_proposal["plot"] is not None


# ---- theme fixtures leave the application as they found it ----
@pytest.mark.parametrize("module", [test_export_theme_fixes, test_qss_minor_fixes,
                                    test_tools_medium_fixes])
def test_the_theme_fixture_restores_the_application(qapp, tmp_path, module):
    kept = get_current_theme(), qapp.styleSheet(), qapp.palette()
    try:
        set_current_theme("dark")
        qapp.setStyleSheet("QLabel#marker { color: red; }")
        palette = qapp.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor("#123456"))
        qapp.setPalette(palette)
        fixture = inspect.unwrap(module.theme)(qapp, tmp_path)
        next(fixture)
        next(fixture, None)
        assert get_current_theme() == "dark"
        assert qapp.styleSheet() == "QLabel#marker { color: red; }"
        assert qapp.palette().color(QPalette.ColorRole.Window).name() == "#123456"
    finally:
        set_current_theme(kept[0])
        qapp.setPalette(kept[2])
        qapp.setStyleSheet(kept[1])
