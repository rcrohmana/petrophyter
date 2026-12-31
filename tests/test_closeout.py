"""W9: the main window fits a 1366 x 768 screen, and LAS files can be dropped on it."""
import pytest
from PyQt6.QtCore import QMimeData, QPointF, Qt, QUrl
from PyQt6.QtGui import QDragEnterEvent, QDropEvent

from themes.tokens import METRICS
from ui.main_window import MainWindow


@pytest.fixture()
def window(qtbot):
    w = MainWindow()
    qtbot.addWidget(w, before_close_func=lambda w: w._set_busy(None))
    return w


def _mime(*paths):
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(p) for p in paths])
    return mime


def _drop(window, mime, kind=QDropEvent):
    event = kind(QPointF(50, 50).toPoint() if kind is QDragEnterEvent else QPointF(50, 50),
                 Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton,
                 Qt.KeyboardModifier.NoModifier)
    (window.dragEnterEvent if kind is QDragEnterEvent else window.dropEvent)(event)
    return event


def test_minimum_size_fits_a_1366_by_768_screen(window):
    assert (METRICS["window_min_width"], METRICS["window_min_height"]) == (1100, 700)
    assert window.minimumWidth() == 1100 and window.minimumHeight() == 700
    assert window.minimumWidth() <= 1366 and window.minimumHeight() <= 768 - 40   # task bar
    window.resize(1100, 700)
    window.show()
    assert window.width() == 1100 and window.height() == 700
    if not window.workspace.is_classic():                      # the support fallback aside
        assert window.minimumSizeHint().width() <= 1100        # nothing in it asks for more


def test_dropped_las_files_are_opened_like_the_menu_does(window, monkeypatch, tmp_path):
    opened = []
    monkeypatch.setattr(window, "_on_las_files_selected", opened.append)
    a, b, other = tmp_path / "a.las", tmp_path / "B.LAS", tmp_path / "notes.txt"
    assert window.acceptDrops()
    event = _drop(window, _mime(str(a), str(other), str(b)))
    assert event.isAccepted()
    assert [p.lower() for p in opened[0]] == [str(a).replace("\\", "/").lower(),
                                              str(b).replace("\\", "/").lower()]


def test_a_drop_of_other_files_is_refused(window, monkeypatch, tmp_path):
    opened = []
    monkeypatch.setattr(window, "_on_las_files_selected", opened.append)
    for mime in (_mime(str(tmp_path / "notes.docx")), QMimeData(),
                 _mime(str(tmp_path / "a.csv"), str(tmp_path / "b.csv"))):     # one table at a time
        assert not _drop(window, mime, QDragEnterEvent).isAccepted()
        assert not _drop(window, mime).isAccepted()
    assert opened == []


def test_no_drop_while_an_analysis_runs(window, monkeypatch, tmp_path):
    opened = []
    monkeypatch.setattr(window, "_on_las_files_selected", opened.append)
    mime = _mime(str(tmp_path / "a.las"))
    with monkeypatch.context() as running:          # undone before the window is closed
        running.setattr(window.batch_runner, "_running", True)
        assert window.batch_runner.is_running()
        assert not _drop(window, mime, QDragEnterEvent).isAccepted()
        assert not _drop(window, mime).isAccepted()
    assert opened == []
