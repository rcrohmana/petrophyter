"""Round 4 of the review: a forced rendering choice keeps the fallback, the probe releases what
it made, legends are fitted when the log is shown again, and the Classic log follows a theme."""
import pytest
from PyQt6.QtCore import QCoreApplication

from tests.test_log_display_controls import _model
from tests.test_log_picture_fixes import _legend_labels, _settle
from tests.test_remediation_log_fold_fixes import _log_data
from ui import rendering as rd
from ui.rendering import AUTO, GPU, SOFTWARE, Probe, Rendering


# ---- rendering ------------------------------------------------------------------------------
@pytest.mark.parametrize("choice", [AUTO, GPU, SOFTWARE])
def test_a_forced_choice_does_not_try_the_failed_gpu_again(qtbot, monkeypatch, choice):
    monkeypatch.setenv(rd.ENV, "gpu")
    mode = Rendering()
    mode._probe = Probe("gpu", "Card", "4.6")
    mode.fall_back("GLError")
    changes = []
    mode.changed.connect(changes.append)
    mode.set_choice(choice)                       # the menu has no effect, as it says
    assert changes == [] and not mode.use_gpu()
    assert "after an OpenGL error: GLError" in mode.describe()
    with pytest.raises(ValueError):
        mode.set_choice("fast")


@pytest.mark.parametrize("current", [True, False, RuntimeError])
def test_the_probe_destroys_the_surface_it_made(qtbot, monkeypatch, current):
    from PyQt6 import QtGui

    calls = []

    class Context:
        def create(self):
            return True

        def format(self):
            return QtGui.QSurfaceFormat()

        def makeCurrent(self, _surface):
            if current is RuntimeError:
                raise RuntimeError("driver")
            return current

        def doneCurrent(self):
            calls.append("done")

        def isOpenGLES(self):
            return False

    class Surface:
        def setFormat(self, _format):
            pass

        def create(self):
            calls.append("create")

        def isValid(self):
            return True

        def destroy(self):
            calls.append("destroy")

    gl = pytest.importorskip("OpenGL.GL")
    monkeypatch.setattr(QtGui.QGuiApplication, "platformName", lambda *_a: "windows")
    monkeypatch.setattr(QtGui, "QOpenGLContext", Context)
    monkeypatch.setattr(QtGui, "QOffscreenSurface", Surface)
    monkeypatch.setattr(gl, "glGetString",
                        lambda name: b"Card" if name == gl.GL_RENDERER else b"4.6")
    probe = rd.run_probe()
    assert probe.kind == ("gpu" if current is True else "none")
    assert calls == ["create", "done", "destroy"]     # released after the context let go of it


# ---- legends --------------------------------------------------------------------------------
def _legends_fit(plot):
    for track in plot.plot_widgets:
        if not (track.isVisible() and track.legend.items):
            continue
        if track.legend.boundingRect().width() > track.getViewBox().width():
            # a track too narrow for any legend: its labels are down to one letter
            assert all(len(label.text) == 2 for _sample, label in track.legend.items)


def test_legends_drawn_while_the_log_is_hidden_are_fitted_when_it_is_shown(qtbot):
    pytest.importorskip("pyqtgraph")
    from ui.widgets.interactive_log import InteractiveLogPlot

    plot = InteractiveLogPlot(n_tracks=8)
    qtbot.addWidget(plot)
    plot.resize(1000, 600)
    plot.show()
    qtbot.waitExposed(plot)
    plot.plot_curves(_log_data())                 # first drawn in view: the tracks have their size
    _settle(qtbot)
    plot.hide()                                   # another tool is in front
    plot.plot_curves(_log_data())                 # new legends, with the whole names
    _settle(qtbot)
    plot.show()                                   # at the size it had
    qtbot.waitExposed(plot)
    _settle(qtbot, 250)
    assert any(label.text != label.full_text for label in _legend_labels(plot)
               if getattr(label, "full_text", None) is not None)
    _legends_fit(plot)


# ---- the Classic log and the theme ----------------------------------------------------------
def test_the_classic_zone_names_take_the_new_theme(qtbot):
    from themes import colors as theme_colors
    from ui.tabs.log_display_tab import LogDisplayTab

    before = theme_colors.get_current_theme()
    theme_colors.set_current_theme("light")
    try:
        tab = LogDisplayTab(_model())
        qtbot.addWidget(tab)
        tab.update_display()
        tab.plot_stack.setCurrentIndex(1)         # Classic
        tab._update_plot()
        tab.show_zones_check.setChecked(True)
        names = {name for name, _top, _bottom in tab._zone_spans()}

        def colours():
            axes = tab.classic_log.figure.axes[0]
            return [t.get_color() for t in axes.texts if t.get_text() in names]

        light = theme_colors.get_plot_chrome()["text"]
        assert names and set(colours()) == {light}
        theme_colors.set_current_theme("dark")
        dark = theme_colors.get_plot_chrome()["text"]
        assert dark != light
        tab.refresh_theme()
        QCoreApplication.processEvents()
        assert len(colours()) == len(names) and set(colours()) == {dark}
    finally:
        theme_colors.set_current_theme(before)
