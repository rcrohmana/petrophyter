"""What the release picture of the tool windows showed: tick labels that ran into each other and
legends cut at the edge of a narrow log track, a green dot beside "0 files", and numbers written
with the locale of the PC that took the picture."""
import pathlib

import pytest
from PyQt6.QtCore import QCoreApplication, Qt

from tests.test_remediation_log_fold_fixes import _log_data
from tests.test_shell_medium_fixes import _child, add_well, window  # noqa: F401 (fixture)
from ui.widgets.status_dot import dot_pixmap

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _settle(qtbot, ms=150):
    qtbot.wait(ms)
    for _ in range(3):
        QCoreApplication.processEvents()


def _log(qtbot, width):
    pytest.importorskip("pyqtgraph")
    from ui.widgets.interactive_log import InteractiveLogPlot

    plot = InteractiveLogPlot(n_tracks=8)
    qtbot.addWidget(plot)
    plot.resize(width, 600)
    plot.show()
    qtbot.waitExposed(plot)
    plot.plot_curves(_log_data())
    _settle(qtbot)
    # The legends are fitted by a timer after the last resize; a busy computer can still be there.
    qtbot.waitUntil(lambda: not plot._legend_timer.isActive(), timeout=10000)
    return plot


# ---- tick labels ----------------------------------------------------------------------------
def test_tick_labels_of_a_narrow_track_do_not_touch(qtbot):
    pytest.importorskip("pyqtgraph")
    from PyQt6.QtGui import QFontMetricsF
    from PyQt6.QtWidgets import QApplication
    from ui.widgets.interactive_log import RealValueAxis

    axis = RealValueAxis("top")
    decades = [(i / 6, text) for i, text in
               enumerate(("0.01", "0.1", "1", "10", "100", "1000", "10000"))]
    axis.set_real_ticks(decades)
    metrics = QFontMetricsF(QApplication.font())

    def labelled(size):
        values = axis.tickValues(-0.02, 1.02, size)[0][1]
        assert values == [p for p, _ in decades]          # every tick mark and grid line stays
        texts = axis.tickStrings(values, 1.0, 1.0)
        return [(p, t) for p, t in zip(values, texts) if t]

    wide = labelled(900)
    assert [t for _, t in wide] == [t for _, t in decades]
    narrow = labelled(130)
    assert 1 < len(narrow) < len(decades)
    assert narrow[0][1] == "0.01"                         # every n-th label, from the first
    for (a, ta), (b, tb) in zip(narrow, narrow[1:]):
        gap = (b - a) * 130 / 1.04
        assert gap >= (metrics.horizontalAdvance(ta) + metrics.horizontalAdvance(tb)) / 2
    assert axis.labelled_ticks() == [p for p, _ in narrow]


def test_a_left_axis_keeps_every_label(qapp):
    pytest.importorskip("pyqtgraph")
    from ui.widgets.interactive_log import RealValueAxis

    axis = RealValueAxis("left")
    axis.set_real_ticks([(0.0, "0"), (0.5, "0.5"), (1.0, "1")])
    values = axis.tickValues(0.0, 1.0, 10)[0][1]
    assert axis.tickStrings(values, 1.0, 1.0) == ["0", "0.5", "1"]


# ---- legends --------------------------------------------------------------------------------
def _legend_labels(plot):
    return [label for track in plot.plot_widgets if track.isVisible()
            for _sample, label in track.legend.items]


def test_legends_of_narrow_tracks_stay_inside_them(qtbot):
    plot = _log(qtbot, 1000)
    labels = _legend_labels(plot)
    assert labels
    cut = [label for label in labels if label.text != label.full_text]
    assert cut, "at 1000 px for eight tracks some label has to be shortened"
    for label in cut:
        assert label.toolTip() == label.full_text         # the whole name is still there
        assert label.text.endswith("\u2026") or label.full_text.startswith(label.text + " (")
    inside = 0
    for track in plot.plot_widgets:
        if not (track.isVisible() and track.legend.items):
            continue
        if track.legend.boundingRect().width() <= track.getViewBox().width():
            inside += 1
        else:       # a track too narrow for any legend: its labels are down to one letter
            assert all(len(label.text) == 2 and label.text.endswith("\u2026")
                       for _sample, label in track.legend.items)
    assert inside >= 3


def test_legends_get_their_whole_labels_back_when_there_is_room(qtbot):
    plot = _log(qtbot, 1000)
    assert any(label.text != label.full_text for label in _legend_labels(plot))
    plot.resize(4200, 600)
    _settle(qtbot, 250)
    assert all(label.text == label.full_text for label in _legend_labels(plot))


# ---- Data Browser ---------------------------------------------------------------------------
def test_las_files_has_no_green_dot_without_a_file(window):  # noqa: F811
    ds = add_well(window, "A-1")
    browser = window.data_browser

    def dot():
        group = _child(browser, ds.key, "lasgrp")
        info = browser.tree_model.itemFromIndex(group.index().sibling(group.row(), 1))
        return info.text(), info.data(Qt.ItemDataRole.DecorationRole).toImage()

    ds.sources = []
    browser.rebuild()
    text, image = dot()
    assert text == "0 files" and image == dot_pixmap("off").toImage()
    ds.sources = [{"file": "a.las"}]
    browser.rebuild()
    text, image = dot()
    assert text == "1 file" and image == dot_pixmap("success").toImage()


# ---- pictures -------------------------------------------------------------------------------
def test_the_capture_script_writes_numbers_as_the_application_does():
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    capture = (ROOT / "scripts" / "capture_ui.py").read_text(encoding="utf-8")
    for line in ("QLocale(QLocale.Language.English, QLocale.Country.UnitedStates)",
                 "locale.setNumberOptions(QLocale.NumberOption.OmitGroupSeparator)",
                 "QLocale.setDefault(locale)"):
        assert line in main and line in capture
    assert capture.index("QLocale.setDefault(locale)") < capture.index("QApplication(sys.argv)")
