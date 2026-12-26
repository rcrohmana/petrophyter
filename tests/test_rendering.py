"""W5: GPU or software drawing of the Interactive log view, and fewer points for long curves."""

import numpy as np
import pandas as pd
import pytest

from ui import rendering as rd
from ui.rendering import AUTO, GPU, SOFTWARE, Probe, Rendering, classify
from ui.widgets.lod import buckets_for, covered_window, envelope, rises


# ---- the probe ------------------------------------------------------------------------------
@pytest.mark.parametrize("renderer, version, kind", [
    ("NVIDIA GeForce RTX 5060 Ti/PCIe/SSE2", "4.6.0 NVIDIA 621.24", "gpu"),
    ("Intel(R) UHD Graphics 620", "4.5.0 - Build 27.20", "gpu"),
    ("AMD Radeon(TM) 880M Graphics", "4.6.0 Compatibility Profile Context", "gpu"),
    ("llvmpipe (LLVM 15.0.7, 256 bits)", "4.5 (Compatibility Profile) Mesa 23.0", "software"),
    ("GDI Generic", "1.1.0", "software"),
    ("Microsoft Basic Render Driver", "4.1", "software"),
    ("Google SwiftShader", "4.0", "software"),
    ("Some Old Card", "1.4.0", "software"),
    ("Mystery", "", "software"),
    ("Mystery", "OpenGL ES 3.0", "software"),
])
def test_classify_tells_a_gpu_from_an_opengl_on_the_processor(renderer, version, kind):
    assert classify(renderer, version).kind == kind


def test_probe_never_raises_and_finds_no_opengl_off_screen(qtbot, monkeypatch):
    from PyQt6.QtGui import QGuiApplication

    probe = rd.run_probe()                       # whatever this PC has: it must only answer
    assert probe.kind in ("gpu", "software", "none") and probe.describe()
    monkeypatch.setattr(QGuiApplication, "platformName", lambda *_a: "offscreen")
    probe = rd.run_probe()
    assert probe.kind == "none" and "offscreen" in probe.describe()

    def boom(*_a, **_k):
        raise RuntimeError("driver")

    monkeypatch.setattr(QGuiApplication, "platformName", boom)
    assert rd.run_probe() == Probe("none", detail="RuntimeError")


def _mode(kind, monkeypatch, env=None):
    monkeypatch.delenv(rd.ENV, raising=False)
    if env:
        monkeypatch.setenv(rd.ENV, env)
    mode = Rendering()
    mode._probe = Probe(kind, "Card", "4.6") if kind != "none" else Probe("none", detail="test")
    return mode


@pytest.mark.parametrize("kind, choice, gpu", [
    ("gpu", AUTO, True), ("gpu", GPU, True), ("gpu", SOFTWARE, False),
    ("software", AUTO, False), ("software", GPU, True), ("software", SOFTWARE, False),
    ("none", AUTO, False), ("none", GPU, False), ("none", SOFTWARE, False),
])
def test_mode_follows_the_choice_and_the_probe(qtbot, monkeypatch, kind, choice, gpu):
    mode = _mode(kind, monkeypatch)
    mode.set_choice(choice)
    assert mode.choice() == choice and mode.use_gpu() is gpu
    assert mode.describe().startswith("GPU (" if gpu else "Software (")


def test_choice_is_saved_and_the_environment_overrules_it(qtbot, monkeypatch):
    mode = _mode("gpu", monkeypatch)
    assert mode.choice() == AUTO                 # the default
    changes = []
    mode.changed.connect(changes.append)
    mode.set_choice(SOFTWARE)
    assert Rendering().choice() == SOFTWARE and changes == [False]
    mode.set_choice(SOFTWARE)
    assert changes == [False]                    # nothing changed: no signal
    with pytest.raises(ValueError):
        mode.set_choice("fast")
    monkeypatch.setenv(rd.ENV, "gpu")
    assert mode.choice() == GPU and mode.use_gpu()
    monkeypatch.setenv(rd.ENV, "nonsense")
    assert mode.choice() == SOFTWARE             # an unknown value is ignored


def test_a_drawing_error_falls_back_to_software_once_until_asked_again(qtbot, monkeypatch):
    mode = _mode("gpu", monkeypatch)
    changes, reasons = [], []
    mode.changed.connect(changes.append)
    mode.fell_back.connect(reasons.append)
    mode.fall_back("GLError")
    mode.fall_back("GLError")                    # every curve of the frame reports
    assert not mode.use_gpu() and changes == [False] and reasons == ["GLError"]
    assert "after an OpenGL error: GLError" in mode.describe()
    mode.set_choice(GPU)                         # asking again gives the GPU another try
    assert mode.use_gpu() and changes == [False, True]


# ---- fewer points ---------------------------------------------------------------------------
def test_envelope_keeps_the_extremes_the_gaps_and_the_ends():
    n = 20003
    depth = 1000 + 0.5 * np.arange(n)
    values = np.sin(np.arange(n) / 7.0)
    values[5000:5600] = np.nan
    values[12345] = 9.0                          # one spike must survive
    out, out_depth = envelope(values, depth, 1024)
    assert len(out) < n / 8 and len(out) == len(out_depth)
    assert np.nanmax(out) == 9.0 and np.nanmin(out) == np.nanmin(values)
    assert out_depth[0] == depth[0] and out_depth[-1] == depth[-1] and out[-1] == values[-1]
    assert np.all(np.diff(out_depth) >= 0)
    gap = np.isnan(out)
    assert gap.any() and out_depth[gap].min() >= depth[5000] and out_depth[gap].max() <= depth[5600]
    # each stretch of the curve keeps its own range
    for start in range(0, n - 2000, 2000):
        part = (out_depth >= depth[start + 50]) & (out_depth <= depth[start + 1950])
        raw = values[start + 50:start + 1950]
        if np.isfinite(raw).all():
            assert abs(np.nanmax(out[part]) - raw.max()) < 0.02


def test_envelope_leaves_short_curves_alone():
    values, depth = np.arange(100.0), np.arange(100.0)
    out, out_depth = envelope(values, depth, 64)
    assert out is not None and np.array_equal(out, values) and np.array_equal(out_depth, depth)
    assert np.array_equal(envelope(values, depth, 0)[0], values)
    assert np.array_equal(envelope(values, depth[:50], 8)[0], values)      # lengths differ


def test_buckets_follow_the_pixels_and_the_zoom_in_steps():
    assert buckets_for(600, 1.0) == 1024 and buckets_for(601, 1.0) == 1024
    assert buckets_for(600, 0.5) == 2048 and buckets_for(600, 0.1) == 8192
    assert buckets_for(0, 1.0) == 1 and buckets_for(600, 0.0) > 10 ** 6    # no division by zero


def test_covered_window_is_three_spans_and_reaches_the_ends():
    depth = np.arange(1000.0, 2000.0)
    start, stop, low, high = covered_window(depth, 1400, 1450)
    assert depth[start] <= 1350 and depth[stop - 1] >= 1500 and (low, high) == (1350, 1500)
    assert stop - start < 160
    start, stop, low, high = covered_window(depth, 1900, 900)             # any order, past the ends
    assert (start, stop) == (0, 1000) and low == -np.inf and high == np.inf
    assert rises(depth) and not rises(depth[::-1]) and not rises(np.array([1.0, np.nan, 3.0]))


def _long_log(qtbot, n=20000):
    from ui.widgets.interactive_log import InteractiveLogPlot

    depth = 1000 + 0.5 * np.arange(n)
    frame = pd.DataFrame({"DEPTH": depth, "GR": 60 + 30 * np.sin(depth / 7),
                          "RT": 10 ** (1 + np.cos(depth / 9))})
    log = InteractiveLogPlot(n_tracks=6)
    qtbot.addWidget(log)
    log.plot_curves(frame)
    log.resize(900, 700)
    log.show()
    qtbot.waitExposed(log)
    qtbot.wait(50)
    return log, depth, frame


def _drawn(log, name):
    values, depth = log.curve_items[name].getData()
    return np.asarray(values), np.asarray(depth)


def test_a_long_curve_is_drawn_with_about_two_points_per_pixel_row(qtbot):
    log, depth, frame = _long_log(qtbot)
    rows = int(log.plot_widgets[0].getViewBox().height())
    _values, drawn_depth = _drawn(log, "GR")
    assert 2 * rows <= len(drawn_depth) <= 9 * rows < 20000
    low, high = sorted(log.plot_widgets[0].getViewBox().viewRange()[1])
    assert low < depth[0] and high > depth[-1]                # auto-range still sees the whole well
    assert drawn_depth[0] == depth[0] and drawn_depth[-1] == depth[-1]


def test_zooming_in_draws_the_samples_near_the_view_at_full_detail(qtbot):
    log, depth, frame = _long_log(qtbot)
    log.set_depth_range(5000, 5050)
    qtbot.wait(50)
    values, drawn_depth = _drawn(log, "GR")
    assert drawn_depth.min() <= 4950.5 and drawn_depth.max() >= 5099.5        # one span each side
    assert drawn_depth.min() > 4900 and drawn_depth.max() < 5150
    inside = (depth >= 5000) & (depth <= 5050)
    shown = (drawn_depth >= 5000) & (drawn_depth <= 5050)
    assert np.array_equal(drawn_depth[shown], depth[inside])                  # raw samples
    # the readout under the pointer reads the full curve, whatever is drawn
    assert log._get_values_at_depth(1234.5)["GR"] == pytest.approx(frame["GR"][469])
    log.set_depth_range(5010, 5040)                                            # a small move
    qtbot.wait(50)
    assert np.array_equal(_drawn(log, "GR")[1], drawn_depth)                  # nothing redrawn
    log.set_depth_range(8000, 8050)                                            # outside what is drawn
    qtbot.wait(50)
    assert _drawn(log, "GR")[1].min() > 7900
    log.reset_view()
    qtbot.wait(50)
    low, high = sorted(log.plot_widgets[0].getViewBox().viewRange()[1])
    assert low < depth[0] and high > depth[-1]                # back to the whole well
    assert _drawn(log, "GR")[1][0] == depth[0]


def test_software_draws_plain_one_pixel_lines_and_the_gpu_the_specified_ones(qtbot, monkeypatch):
    log, _depth, _frame = _long_log(qtbot, 500)
    assert not log.uses_gpu()                                 # the suite draws in software
    item = log.curve_items["GR"]
    assert item.opts["pen"].widthF() == 1.0 and item.opts["antialias"] is False
    swaps = []
    monkeypatch.setattr(log.graphics_layout, "useOpenGL", swaps.append)
    log.set_gpu(True)
    assert swaps == [True] and log.uses_gpu()
    assert item.opts["pen"].widthF() == 1.5 and item.opts["antialias"] is True
    colour = item.opts["pen"].color().name()
    log.set_gpu(True)
    assert swaps == [True]                                    # the viewport is not made twice
    log.set_gpu(False)
    assert swaps == [True, False] and item.opts["pen"].widthF() == 1.0
    assert item.opts["pen"].color().name() == colour


def test_an_opengl_error_in_a_curve_switches_the_session_to_software(qtbot, monkeypatch):
    from unittest.mock import MagicMock

    import pyqtgraph as pg

    monkeypatch.delenv(rd.ENV, raising=False)
    mode = rd.rendering()
    monkeypatch.setattr(mode, "_probe", Probe("gpu", "Card", "4.6"))
    monkeypatch.setattr(mode, "_failed", "")
    assert mode.use_gpu() and getattr(pg.PlotCurveItem.paintGL, "_petrophyter_guard", False)
    reasons = []
    mode.fell_back.connect(reasons.append)
    try:                                       # the object lives as long as the process
        painter = MagicMock()
        curve = pg.PlotCurveItem([0.0, 1.0], [0.0, 1.0])
        # No OpenGL context here, so pyqtgraph's own drawing raises; the guard must not.
        pg.PlotCurveItem.paintGL(curve, painter, None, MagicMock())
        qtbot.waitUntil(lambda: bool(reasons), timeout=2000)
        assert not mode.use_gpu() and len(reasons) == 1
        painter.endNativePainting.assert_called()
    finally:
        mode.fell_back.disconnect(reasons.append)


# ---- the main window ------------------------------------------------------------------------
def test_view_rendering_menu_saves_the_choice_and_reports_the_mode(qtbot, monkeypatch):
    from ui.main_window import MainWindow

    monkeypatch.delenv(rd.ENV, raising=False)
    monkeypatch.setattr(rd.rendering(), "_probe", Probe("none", detail="test"))
    window = MainWindow()
    qtbot.addWidget(window)
    a = window.actions_
    menu = window._menus["rendering"]
    assert [x.text() for x in menu.actions()] == ["Automatic", "GPU", "Software"]
    assert a["render_auto"].isChecked() and menu.menuAction() in window._menus["view"].actions()
    assert all(not x.icon().isNull() for x in menu.actions()) and not menu.menuAction().icon().isNull()
    a["render_software"].trigger()
    assert rd.saved_choice() == SOFTWARE and not a["render_auto"].isChecked()
    assert window.statusBar.currentMessage().startswith("Rendering: Software (chosen in View")
    a["render_gpu"].trigger()                                 # asked for, but nothing answers
    assert rd.saved_choice() == GPU
    assert window.statusBar.currentMessage() == "Rendering: Software (no OpenGL (test))"
    a["render_software"].trigger()
    again = MainWindow()
    qtbot.addWidget(again)
    assert again.actions_["render_software"].isChecked()
    a["render_auto"].trigger()
    assert rd.saved_choice() == AUTO


def test_fallback_is_shown_once_on_the_banner_and_about_names_the_mode(qtbot, monkeypatch):
    from ui.main_window import MainWindow
    from ui.widgets.about_dialog import AboutDialog

    monkeypatch.delenv(rd.ENV, raising=False)
    monkeypatch.setattr(rd.rendering(), "_probe", Probe("none", detail="test"))
    window = MainWindow()
    qtbot.addWidget(window)
    mode = rd.rendering()
    monkeypatch.setattr(mode, "_probe", Probe("gpu", "Card", "4.6"))
    monkeypatch.setattr(mode, "_failed", "")
    window.log_tab.interactive_log._gpu = True               # as if it drew with OpenGL
    swaps = []
    monkeypatch.setattr(window.log_tab.interactive_log.graphics_layout, "useOpenGL", swaps.append)
    mode.fall_back("GLError")
    assert swaps == [False] and not window.log_tab.interactive_log.uses_gpu()
    assert window.banner.property("kind") == "warning"
    assert "OpenGL error (GLError)" in window.banner.message_label.text()
    dialog = AboutDialog(window)
    qtbot.addWidget(dialog)
    assert "Software (after an OpenGL error: GLError)" in dialog.rendering_label.text()


def test_self_test_reports_the_rendering_mode(qtbot, monkeypatch, tmp_path):
    # The self-test's window step itself (the whole run is in test_self_test.py). The theme
    # and the style are stubbed: they would stay on the test process's application.
    from unittest.mock import MagicMock

    import themes
    from PyQt6.QtWidgets import QApplication
    from services import self_test

    monkeypatch.delenv(rd.ENV, raising=False)
    monkeypatch.setattr(rd.rendering(), "_probe", Probe("none", detail="test"))
    monkeypatch.setattr(rd.rendering(), "_failed", "")
    monkeypatch.setattr(themes, "ThemeManager", MagicMock())
    monkeypatch.setattr(QApplication, "setStyle", lambda *_a: None)
    log = tmp_path / "selftest.log"
    assert self_test.run(str(log), steps=[("main window", self_test.step_window)]) == 0
    assert "; rendering: Software (no OpenGL (test)))" in log.read_text(encoding="utf-8")


def test_rendering_probe_cli_writes_one_line(tmp_path, qtbot):
    log = tmp_path / "probe.log"
    assert rd.probe_cli(["--rendering-probe", "--probe-log", str(log)]) == 0
    text = log.read_text(encoding="utf-8")
    assert text.startswith("rendering probe: ") and text.count("\n") == 1 and "[platform " in text
    assert rd.probe_cli(["--rendering-probe"]) == 0           # no log asked for
