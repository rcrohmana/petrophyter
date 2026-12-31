"""Log Display: one depth track, a header above each track, core plugs on the log, and the
tracks and curves that can be hidden."""
import io

import numpy as np
import pandas as pd
import pytest
from PyQt6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, Qt
from PyQt6.QtGui import QFontMetricsF, QMouseEvent

pytest.importorskip("pyqtgraph")

from modules.core_handler import CoreDataHandler  # noqa: E402
from tests.test_log_display_controls import _model  # noqa: E402
from tests.test_remediation_log_fold_fixes import _log_data  # noqa: E402
from tests.test_shell_medium_fixes import window  # noqa: E402,F401 (fixture)
from ui.tabs.log_display_tab import LogDisplayTab  # noqa: E402
from ui.widgets.interactive_log import InteractiveLogPlot  # noqa: E402
from ui.widgets.track_header import FILL, LINE, HeaderRow, TrackHeader, fitted  # noqa: E402
from ui.widgets import track_specs as ts  # noqa: E402


def _settle(qtbot, ms=50):
    qtbot.wait(ms)
    for _ in range(3):
        QCoreApplication.processEvents()


@pytest.fixture
def log(qtbot):
    plot = InteractiveLogPlot(n_tracks=8)
    qtbot.addWidget(plot)
    plot.resize(1200, 700)
    plot.show()
    qtbot.waitExposed(plot)
    plot.plot_curves(_log_data())
    _settle(qtbot)
    return plot


def _shown(log):
    return [i for i in range(len(log.plot_widgets)) if log.track_shown(i)]


def _row(log, track, label):
    row = log.headers[track].row(label)
    assert row is not None, log.headers[track].labels()
    return row


def _core(depths, por=None, perm=None):
    data = {"DEPTH_FT": depths}
    if por is not None:
        data["POROSITY"] = por
    if perm is not None:
        data["PERMEABILITY"] = perm
    core = CoreDataHandler()
    assert core.read_core_from_buffer(io.StringIO(pd.DataFrame(data).to_csv(index=False)))
    return core


# ---- depth track ----------------------------------------------------------------------------
def test_only_the_depth_track_writes_depths_and_all_tracks_are_level(log):
    assert log.depth_track.getAxis("left").style["showValues"]
    boxes = [log.depth_track.getViewBox().sceneBoundingRect()]
    for i in _shown(log):
        assert not log.plot_widgets[i].getAxis("left").style["showValues"]
        assert log.plot_widgets[i].getAxis("left").grid          # the depth grid stays
        boxes.append(log.plot_widgets[i].getViewBox().sceneBoundingRect())
    assert len({(round(b.top(), 1), round(b.height(), 1)) for b in boxes}) == 1
    assert boxes[0].right() <= boxes[1].left()


@pytest.mark.parametrize("track", [0, 3, None])
def test_a_zoom_on_any_track_moves_all_of_them(log, qtbot, track):
    source = log.depth_track if track is None else log.plot_widgets[track]
    source.setYRange(1020, 1030, padding=0)
    _settle(qtbot)
    for plot in [log.depth_track, *(log.plot_widgets[i] for i in _shown(log))]:
        assert plot.getViewBox().viewRange()[1] == pytest.approx([1020, 1030], abs=1e-6)


# ---- headers --------------------------------------------------------------------------------
def test_headers_follow_the_width_of_their_tracks(log, qtbot):
    def aligned():
        for i in _shown(log):
            head = log.headers[i].sceneBoundingRect()
            plot = log.plot_widgets[i].sceneBoundingRect()
            assert (head.left(), head.width()) == pytest.approx((plot.left(), plot.width()), abs=1)
            assert head.bottom() <= plot.top() + 1               # nothing lies over the curves
        assert len({h.sceneBoundingRect().height() for i, h in enumerate(log.headers)
                    if log.track_shown(i)}) == 1

    aligned()
    log.resize(800, 700)
    _settle(qtbot)
    aligned()
    plain = _log_data().drop(columns=["ROCK_TYPE", "SW_SHF_RESID"])
    log.plot_curves(plain)
    _settle(qtbot)
    assert not log.headers[log.RT_TRACK].isVisible() and not log.headers[log.RESID_TRACK].isVisible()
    aligned()
    log.plot_curves(_log_data())
    _settle(qtbot)
    assert log.headers[log.RT_TRACK].isVisible()
    aligned()


def test_a_header_row_gives_the_scale_and_the_pen_of_its_curve(log):
    gr = _row(log, 0, "GR (API)")
    assert (gr.left, gr.right, gr.log, gr.kind) == ("0", "150", False, LINE)
    assert gr.color.name() == log.curve_items["GR"].opts["pen"].color().name()
    rt = _row(log, 3, "RT (ohm.m)")
    assert (rt.left, rt.right, rt.log) == ("0.2", "2000", True)
    assert "RT (ohm.m): 0.2 to 2000 (log)" in log.headers[3].toolTip()
    assert [r.kind for r in log.headers[log.RT_TRACK].rows] == [FILL, FILL]
    assert log.headers[log.RT_TRACK].labels() == ["RT 1", "RT 2"]
    residual = log.headers[log.RESID_TRACK].rows[0]
    assert (residual.left, residual.right) == ("-0.5", "0.5")


def test_header_scales_follow_a_horizontal_zoom(log, qtbot):
    log.plot_widgets[0].setXRange(0.2, 0.4, padding=0)
    log.plot_widgets[3].setXRange(0.25, 0.5, padding=0)
    _settle(qtbot)
    gr, rt = _row(log, 0, "GR (API)"), _row(log, 3, "RT (ohm.m)")
    assert (gr.left, gr.right) == ("30", "60")
    assert (rt.left, rt.right) == ("2", "20")
    log.reset_view()
    _settle(qtbot)
    assert _row(log, 0, "GR (API)").right == "150"


def test_a_dashed_curve_is_dashed_in_the_header(log, qtbot):
    frame = _log_data()
    frame["SW_ARCHIE"] = frame["SW"] * 0.5
    frame["SW_INDO"] = frame["SW"]
    log.plot_curves(frame)
    assert _row(log, 2, "Sw — Archie").style == Qt.PenStyle.DashLine
    drawn = log.headers[2]._drawn()
    assert [valued for _row_, valued in drawn] == [True] + [False] * (len(drawn) - 1)


def test_long_names_are_shortened_and_many_curves_are_counted(qapp):
    metrics = QFontMetricsF(TrackHeader._font())
    whole = "PERM_TIMUR (mD)"
    width = metrics.horizontalAdvance(whole)
    assert fitted(whole, metrics, width + 1) == whole
    assert fitted(whole, metrics, width - 1) == "PERM_TIMUR"
    assert fitted("NPHI (ML) (v/v)", metrics,
                  metrics.horizontalAdvance("NPHI (ML)") + 1) == "NPHI (ML)"
    assert fitted(whole, metrics, 30).endswith("\u2026")
    header = TrackHeader("RT")
    from PyQt6.QtGui import QColor
    rows = [HeaderRow(f"C{i}", QColor(Qt.GlobalColor.black), left="0", right="1") for i in range(8)]
    header.set_rows(rows)
    full = header.needed_height()
    assert len(header._drawn()) == 8
    header.set_rows(rows * 2)
    assert len(header._drawn()) == 7 and header.needed_height() <= full + 10
    assert header.toolTip().count("C7") == 2                   # none is lost


def test_denormalize_is_the_inverse_of_normalize():
    for lo, hi, scale in ((0, 150, "linear"), (0.5, 0, "linear"), (0.2, 2000, "log")):
        for value in (0.3, 0.45):
            position = float(ts.normalize(value, lo, hi, scale))
            assert ts.denormalize(position, lo, hi, scale) == pytest.approx(value)


# ---- core plugs -----------------------------------------------------------------------------
def test_every_plug_is_drawn_at_its_value_at_any_zoom(log, qtbot):
    depth = np.linspace(1001, 1099, 3000)                      # far more than there are pixels
    por = np.linspace(0.05, 0.3, 3000)
    log.set_core_points({
        "porosity": (depth, por, por - 0.01, "PHIE"),
        "permeability": ([1010.0, 1020.0], [1.0, 1000.0], [np.nan, 100.0], "PERM_TIMUR")})
    points = log._core_items["porosity"]
    assert points.getViewBox() is log.plot_widgets[1].getViewBox()
    x, y = points.getData()
    assert len(x) == 3000 and np.allclose(x, (0.5 - por) / 0.5) and np.array_equal(y, depth)
    before = log.depth_track.getViewBox().viewRange()[1]
    log.set_depth_range(1010, 1011)
    _settle(qtbot)
    assert len(points.getData()[0]) == 3000
    x, _y = log._core_items["permeability"].getData()
    assert x == pytest.approx([2 / 6, 5 / 6])                  # 0.01 to 10,000 mD, log
    assert "Core porosity (v/v)" in log.headers[1].labels()
    assert (_row(log, 3, "Core perm (mD)").left, _row(log, 3, "Core perm (mD)").log) == ("0.01", True)
    log.reset_view()
    _settle(qtbot)
    assert log.depth_track.getViewBox().viewRange()[1] == pytest.approx(before, abs=0.5)


def test_plugs_beyond_the_log_or_the_scale(log, qtbot):
    before = log.depth_track.getViewBox().viewRange()[1]
    log.set_core_points({"permeability": ([900.0, 1010.0], [5.0, 0.001], [np.nan] * 2, None)})
    log.reset_view()
    _settle(qtbot)
    assert log.depth_track.getViewBox().viewRange()[1] == pytest.approx(before, abs=0.5)
    item = log._core_items["permeability"]
    assert item.getData()[0][1] == 0.0                         # at the edge, hollow
    assert [p.brush().style() == Qt.BrushStyle.NoBrush for p in item.points()] == [False, True]
    assert "0.001 mD" in log.core_readout(1010.0)              # its real value


def test_the_readout_names_the_plug_near_the_pointer(log):
    log.set_core_points({
        "porosity": ([1010.0, 1050.0], [0.21, 0.1], [0.2, np.nan], "PHIE"),
        "permeability": ([1010.0], [50.0], [25.0], "PERM_TIMUR")})
    text = log.format_readout(log._get_values_at_depth(1010.1), 1010.1)
    assert "Core 1010.0 ft: porosity 0.210 v/v (core \u2212 PHIE +0.010)" in text
    assert "permeability 50.000 mD (core / PERM_TIMUR 2)" in text
    assert log.core_readout(1050.0) == "Core 1050.0 ft: porosity 0.100 v/v"
    assert log.core_readout(1030.0) == ""
    log.set_curve_shown("permeability", False)
    assert "permeability" not in log.core_readout(1010.0)


@pytest.fixture
def tab(qtbot):
    widget = LogDisplayTab(_model())
    qtbot.addWidget(widget)
    widget.resize(1100, 700)
    widget.show()
    widget.update_display()
    _settle(qtbot)
    return widget


def test_core_points_needs_core_and_the_interactive_engine(tab):
    assert not tab.core_check.isEnabled() and "No core" in tab.core_check.toolTip()
    assert tab.interactive_log._core_items == {}
    depth = tab.model.results["DEPTH"].to_numpy()
    tab.model.core_data = _core([depth[20], depth[40]], [0.2, 0.1], [10.0, 1.0])
    tab.interactive_log.set_depth_range(depth[10], depth[50])
    view = tab.interactive_log.depth_track.getViewBox().viewRange()[1]
    tab.core_changed()
    assert set(tab.interactive_log._core_items) == {"porosity", "permeability"}
    assert tab.interactive_log.depth_track.getViewBox().viewRange()[1] == view      # not moved
    _depths, values, logs, curve = tab.interactive_log._core["porosity"]
    assert curve == "PHIE" and values.tolist() == [0.2, 0.1]
    assert logs[0] == pytest.approx(tab.model.results["PHIE"].iloc[20])
    tab.core_check.setChecked(False)
    assert tab.interactive_log._core_items == {}
    tab.core_check.setChecked(True)
    tab.engine_combo.setCurrentIndex(1)
    for control in (tab.core_check, tab.tracks_btn):
        assert not control.isEnabled() and "Interactive" in control.toolTip()
    tab.engine_combo.setCurrentIndex(0)
    assert tab.core_check.isEnabled() and tab.interactive_log._core_items


def test_plugs_in_percent_use_the_scale_of_the_core_import(tab):
    depth = tab.model.results["DEPTH"].to_numpy()
    tab.model.core_data = _core([depth[20], depth[30], depth[40]], [21.0, 18.0, 10.0])
    tab.core_changed()
    assert tab.interactive_log._core["porosity"][1] == pytest.approx([0.21, 0.18, 0.10])


def test_the_window_draws_core_loaded_after_a_run(window):  # noqa: F811
    from tests.test_shell_medium_fixes import add_well

    calls = []
    window.log_tab.interactive_log.set_core_points = calls.append
    add_well(window, "A-1")
    window.model.core_data = _core([1000.0], [0.2])
    assert len(calls) == 1


# ---- tracks and curves ----------------------------------------------------------------------
def test_a_hidden_track_gives_its_width_and_the_depths_stay(log, qtbot):
    log.set_formation_tops([{"name": "A", "top_depth": 1030.0}])
    width = log.plot_widgets[1].sceneBoundingRect().width()
    log.set_depth_range(1020, 1040, padding=0)
    log.set_track_shown(0, False)
    _settle(qtbot)
    assert not log.plot_widgets[0].isVisible() and not log.headers[0].isVisible()
    assert log.plot_widgets[1].sceneBoundingRect().width() > width + 5
    assert log.plot_widgets[1].getViewBox().viewRange()[1] == pytest.approx([1020, 1040])
    assert log.formation_lines[0] in log.plot_widgets[1].items      # the names moved along
    assert len(log.formation_lines) == 1
    log.resize(1200, 900)                                            # the hidden track is stale
    _settle(qtbot)
    assert log.plot_widgets[1].getViewBox().viewRange()[1] == pytest.approx([1020, 1040])
    log.show_all()
    _settle(qtbot)
    assert log.plot_widgets[0].isVisible() and log.hidden_count() == 0
    assert log.formation_lines[0] in log.plot_widgets[0].items
    for i in _shown(log):
        assert log.plot_widgets[i].getViewBox().viewRange()[1] == pytest.approx([1020, 1040])


def test_a_hidden_curve_leaves_the_header_and_the_scale(log, qtbot):
    height = log.headers[0].size().height()
    wide = log.plot_widgets[5].getViewBox().viewRange()[0][1]
    log.set_curve_shown("HCPV_CUM_NET_PAY", False)
    log.set_curve_shown("RT", False)
    _settle(qtbot)
    assert not log.curve_items["HCPV_CUM_NET_PAY"].isVisible()
    assert log.headers[5].labels() == ["dHCPV_NET_PAY"]
    assert log.plot_widgets[5].getViewBox().viewRange()[0][1] < wide / 10
    assert log.headers[0].size().height() <= height
    log.plot_curves(_log_data())                                     # also for the next plot
    assert not log.curve_items["RT"].isVisible() and log.hidden_count() == 2


def _point_at(log, depth):
    """Move the pointer to ``depth`` on the depth track; the readout it gives."""
    log._last_mouse_update = 0
    log._on_mouse_moved(log.depth_track.getViewBox().mapViewToScene(QPointF(0.5, depth)))
    return log.value_label.text()


def test_the_readout_leaves_out_hidden_tracks_and_never_keeps_old_values(log):
    text = _point_at(log, 1030.0)
    assert "GR:" in text and "SW:" in text and "RT: 1" in text
    log.set_track_shown(2, False)
    log.set_track_shown(log.RT_TRACK, False)
    text = _point_at(log, 1030.0)
    assert "GR:" in text and "SW:" not in text and "source" not in text
    assert "RT: 1" not in text                                       # the rock type
    log.set_core_points({"porosity": ([1010.0], [0.21], [0.2], "PHIE")})
    for name in list(log.curve_items):
        log.set_curve_shown(name, False)
    assert _point_at(log, 1010.0).startswith("Core 1010.0 ft: porosity")
    assert _point_at(log, 1030.0) == ""


def test_hcpv_show_off_gives_its_room_to_the_other_tracks(tab, qtbot):
    log = tab.interactive_log
    width = log.plot_widgets[0].sceneBoundingRect().width()
    tab.show_hcpv_check.setChecked(False)
    _settle(qtbot)
    assert not log.track_shown(5) and not log.headers[5].isVisible()
    assert "HCPV" not in [title for _i, title, _on, _curves in log.track_listing()]
    assert log.plot_widgets[0].sceneBoundingRect().width() > width + 5
    assert log.hidden_count() == 0
    tab.show_hcpv_check.setChecked(True)
    _settle(qtbot)
    assert log.track_shown(5) and log.headers[5].isVisible()
    assert log.plot_widgets[0].sceneBoundingRect().width() == pytest.approx(width, abs=2)


def test_everything_hidden_leaves_the_depth_track(log, qtbot):
    log.set_formation_tops([{"name": "A", "top_depth": 1030.0}])
    for i in range(8):
        log.set_track_shown(i, False)
    _settle(qtbot)
    assert log.depth_track.isVisible() and log.names_track() is log.depth_track
    log.clear()
    log.plot_curves(_log_data())
    assert _shown(log) == []


def _click(menu, action):
    pos = QPointF(menu.actionGeometry(action).center())
    menu.setActiveAction(action)
    event = QMouseEvent(QEvent.Type.MouseButtonRelease, pos, QPointF(menu.mapToGlobal(QPoint(5, 5))),
                        Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton,
                        Qt.KeyboardModifier.NoModifier)
    menu.mouseReleaseEvent(event)


def test_the_menu_switches_several_curves_in_one_visit(tab, qtbot):
    log = tab.interactive_log
    assert tab.tracks_btn.isEnabled() and tab.tracks_btn.text() == "Tracks && Curves"
    tab._fill_tracks_menu()
    submenus = [a.menu() for a in tab.tracks_menu.actions() if a.menu()]
    assert [m.title() for m in submenus][:4] == ["GR/Vsh", "Porosity", "Sw", "RT/Perm"]
    menu = submenus[0]
    menu.popup(QPoint(0, 0))
    actions = {a.text(): a for a in menu.actions() if a.text()}
    _click(menu, actions["GR (API)"])
    assert menu.isVisible() and not log.curve_items["GR"].isVisible()
    assert tab.tracks_btn.text() == "Tracks && Curves (1 hidden)"
    qtbot.keyClick(menu, Qt.Key.Key_Space)
    assert menu.isVisible() and log.curve_items["GR"].isVisible()
    _click(menu, actions["Show track"])
    assert not log.track_shown(0) and not actions["GR (API)"].isEnabled()
    menu.close()
    tab._fill_tracks_menu()
    everything = [a for a in tab.tracks_menu.actions() if a.text() == "Show All"][0]
    assert everything.isEnabled()
    everything.trigger()
    assert log.track_shown(0) and tab.tracks_btn.text() == "Tracks && Curves"


def test_zone_names_follow_the_first_track_shown(tab):
    tab.show_zones_check.setChecked(True)
    tab.interactive_log.set_track_shown(0, False)
    named = [plot for plot, item in tab._zone_items if hasattr(item, "toPlainText")]
    assert named and all(plot is tab.interactive_log.plot_widgets[1] for plot in named)


def test_a_new_log_reads_all_depths_and_fit_well(tab, qtbot):
    assert tab.zone_combo.currentIndex() == 0 and tab.scale_combo.currentIndex() == 0
    tab.interactive_log.set_depth_range(1020, 1040)
    tab.interactive_log.reset_view()
    _settle(qtbot)
    assert tab.zone_combo.currentIndex() == 0


def test_the_new_controls_need_no_wider_window(tab):
    """The row with the new controls is about as wide as the depth row above it, whatever the
    font: with the fonts of Windows both fit the smallest log window (640 px)."""
    from PyQt6.QtWidgets import QScrollArea

    tab.tracks_btn.setText("Tracks && Curves (12 hidden)")
    rows = tab.findChildren(QScrollArea)[0].widget().layout()
    rows.activate()
    depth_row, _view_row, track_row = (rows.itemAt(i).minimumSize().width() for i in range(3))
    assert track_row <= depth_row * 1.05
