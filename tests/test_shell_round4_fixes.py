"""The main window, the note card and the Data Browser: a fourth round of reported defects."""
import builtins

import pytest
from PyQt6 import sip
from PyQt6.QtCore import QModelIndex, Qt
from PyQt6.QtWidgets import QApplication, QMenu, QMessageBox

from tests.test_data_browser_multiwell import _well
from ui import main_window as main_window_module
from ui.data_browser import DataBrowserPanel
from ui.main_window import MainWindow
from ui.widgets.notification_banner import NotificationBanner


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
        w.model.mark_clean()

    qtbot.addWidget(w, before_close_func=settle)
    return w


def add_well(window, name="BKS-01"):
    ds = _well(f"WELL:{name}", name)
    window.model.add_well(ds)
    return ds


def _say_yes(monkeypatch):
    asked = []
    monkeypatch.setattr(QMessageBox, "question", staticmethod(
        lambda *a, **k: asked.append(a[1]) or QMessageBox.StandardButton.Yes))
    return asked


class _NoTask:
    def cancel(self):
        pass


# ---- Remove Well while something runs -------------------------------------------------------
@pytest.mark.parametrize("state, said", [
    ("load", "Unavailable while files are loading"),
    ("restore", "Unavailable while a session is loading"),
    ("batch", "Wait for the analysis to finish before removing a well."),
    ("uncertainty", "Wait for Monte Carlo to finish before removing a well."),
    ("ml", "Wait for the machine-learning task to finish before removing a well."),
])
def test_a_well_is_not_removed_while_something_runs(window, monkeypatch, state, said):
    ds = add_well(window)
    asked = _say_yes(monkeypatch)
    with monkeypatch.context() as m:         # undone before the window is closed
        if state in ("load", "restore"):
            m.setattr(window, "_busy", state)
        else:
            target, attr, value = {
                "batch": (window.batch_runner, "_running", True),
                "uncertainty": (window.uncertainty_runner, "_running", True),
                "ml": (window.ml_tab.service, "_worker", _NoTask()),
            }[state]
            m.setattr(target, attr, value)
        window._on_remove_well_requested(ds.key)
        assert window.model.project.get(ds.key) is ds and asked == []
        assert window.banner.message_label.text() == said
    window._on_remove_well_requested(ds.key)
    assert asked == ["Remove Well"] and len(window.model.project) == 0


# ---- no file stays open behind a dialog -----------------------------------------------------
def _watch_files(monkeypatch):
    handles = []

    def watched(*args, **kwargs):
        handle = builtins.open(*args, **kwargs)
        handles.append(handle)
        return handle

    monkeypatch.setattr(main_window_module, "open", watched, raising=False)
    return handles


FILES = {
    ("tops", "multi"): "Well,Formation,Top\nA,Sand,100\n",
    ("tops", "bad"): "nothing here\n",
    ("core", "multi"): "Well,Depth,Porosity\nA,100,0.2\n",
    ("core", "bad"): "nothing here\n",
}


@pytest.mark.parametrize("kind, case", list(FILES))
def test_the_file_is_closed_before_a_dialog_opens(window, monkeypatch, tmp_path, kind, case):
    add_well(window)
    path = tmp_path / f"{kind}.csv"
    path.write_text(FILES[(kind, case)], encoding="utf-8")
    handles = _watch_files(monkeypatch)
    seen = []

    def dialog(*args, **kwargs):
        seen.append([h.closed for h in handles])

    monkeypatch.setattr(window, "_import_multi_well", dialog)
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(dialog))
    getattr(window, f"_on_{kind}_file_selected")(str(path))
    assert seen == [[True]]


# ---- "&" in the note card -------------------------------------------------------------------
def test_an_ampersand_on_the_note_button_is_shown_as_typed(qtbot):
    banner = NotificationBanner(card=True)
    qtbot.addWidget(banner)
    banner.show_message("warning", "m", "Fit R&D", lambda: None)
    assert banner.action_btn.text() == "Fit R&&D"
    assert banner.action_btn.shortcut().isEmpty()
    banner.show_message("warning", "n", "Open the R&D folder of the project " * 4, lambda: None)
    banner.fit_width(200)
    assert banner.action_btn.toolTip() == "Open the R&D folder of the project " * 4


def test_an_ampersand_in_an_earlier_note_is_shown_as_typed(qtbot):
    banner = NotificationBanner(card=True)
    qtbot.addWidget(banner)
    banner.show_message("warning", "Sand & shale")
    banner.show_message("warning", "two")
    menu = banner._history_menu()
    assert isinstance(menu, QMenu)
    assert menu.actions()[0].text().endswith("Sand && shale")
    menu.actions()[0].trigger()
    assert banner.message_label.text() == "Sand & shale"


# ---- the note history leaves with the last well ---------------------------------------------
def test_removing_the_last_well_forgets_the_notes(window, monkeypatch):
    a, b = add_well(window, "A-1"), add_well(window, "B-2")
    _say_yes(monkeypatch)
    window.show_banner("warning", "a note of this project")
    window.show_banner("warning", "another")
    window._on_remove_well_requested(a.key)
    assert len(window.banner.history()) == 2          # the project goes on
    window._on_remove_well_requested(b.key)
    assert window.banner.history() == [] and window.banner.isHidden()


# ---- a double-click, then the panel is gone -------------------------------------------------
def test_a_pending_expand_dies_with_the_data_browser(qtbot, window):
    ds = add_well(window)
    panel = DataBrowserPanel(window.model)
    panel.rebuild()
    index = panel._root_item(ds.key).index()
    panel._click_activated = ds.key
    panel._on_double_clicked(QModelIndex(index))
    sip.delete(panel)
    with qtbot.capture_exceptions() as raised:
        QApplication.processEvents()
    assert raised == []


# ---- the LRLC worker at close ---------------------------------------------------------------
def test_close_cancels_the_lrlc_workers_before_waiting(window, monkeypatch):
    order = []
    monkeypatch.setattr(window.lrlc_tab, "cancel_workers",
                        lambda: order.append("cancel"), raising=False)
    real = window.batch_runner.shutdown
    monkeypatch.setattr(window.batch_runner, "shutdown",
                        lambda ms: order.append("wait") or real(ms))
    window._stop_workers()
    assert order == ["cancel", "wait"]
