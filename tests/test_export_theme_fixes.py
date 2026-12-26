"""Export tab scope and reasons, and what a Light/Dark switch redraws."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
from matplotlib.colors import to_hex
from PyQt6.QtWidgets import QApplication

from models.app_model import AppModel
from modules.core_handler import CoreDataHandler
from tests.golden.cases import FULL_MAPPING, fixture_frame
from tests.test_multiwell_outputs import _well
from themes import ThemeManager
from themes.colors import get_color, get_current_theme, get_plot_chrome
from ui.tabs.diagnostics_tab import DiagnosticsTab
from ui.tabs.export_tab import ExportTab
from ui.tabs.qc_tab import QCTab
from ui.widgets.lrlc_methods_panel import LrlcMethodsPanel
from ui.widgets.plot_widget import TripleComboPlot
from ui.widgets.status_dot import _DOT_TOKENS


@pytest.fixture
def theme(qapp, tmp_path):
    name, sheet, palette = get_current_theme(), qapp.styleSheet(), qapp.palette()
    manager = ThemeManager(qapp, str(tmp_path))
    manager.set_theme("light")
    yield manager
    manager.set_theme(name)
    qapp.setPalette(palette)
    qapp.setStyleSheet(sheet)


def _model(*wells):
    model = AppModel()
    for index, ds in enumerate(wells):
        model.project.add_well(ds, activate=index == 0)
    return model


def _enabled(tab):
    return [button.isEnabled() for button in tab.buttons]


def _export_tab(qtbot, model):
    tab = ExportTab(model)
    qtbot.addWidget(tab)
    tab.update_display()
    return tab


# ---- 1.6a: the scope decides which wells the buttons follow ----
def test_all_wells_buttons_survive_selecting_a_well_that_has_not_run(qtbot):
    model = _model(_well("W:A", "A"), _well("W:B", "B", run=False))
    tab = _export_tab(qtbot, model)
    tab.scope_combo.setCurrentIndex(1)
    model.project.set_active("W:B")
    tab.update_display()                       # what the main window does on a well switch
    assert _enabled(tab) == [True, True, True]
    assert tab.status_line.text()
    assert tab.scope_note.text().startswith("Export contains 1 well,")
    assert not tab.scope_note.isHidden()
    assert tab.preview_table.isHidden() and tab.placeholder.isHidden()

    tab.scope_combo.setCurrentIndex(0)         # Active well: B has nothing
    assert _enabled(tab) == [False, False, False]
    assert not tab.placeholder.isHidden()


# ---- 1.6b: a disabled download says why ----
def test_export_says_why_before_the_first_run(qtbot):
    tab = _export_tab(qtbot, _model(_well("W:A", "A", run=False)))
    assert _enabled(tab) == [False, False, False]
    assert not tab.reason.isHidden()
    assert tab.reason.text() == "Run the analysis to have results to export."
    assert tab.reason.link.isHidden()


def test_export_reason_names_an_unrun_well_and_clears_when_ready(qtbot):
    model = _model(_well("W:A", "A"), _well("W:B", "B", run=False))
    tab = _export_tab(qtbot, model)
    assert tab.reason.isHidden()
    model.project.set_active("W:B")
    tab.update_display()
    assert tab.reason.text() == ("This well has not been run. Run the analysis, "
                                 "or choose All wells to export the others.")
    tab.scope_combo.setCurrentIndex(1)
    assert tab.reason.isHidden()


# ---- 1.6c: no empty preview table ----
def test_preview_table_is_hidden_until_there_are_results(qtbot):
    tab = ExportTab(AppModel())
    qtbot.addWidget(tab)
    assert tab.preview_table.isHidden()


# ---- 1.8a: a cleared plot stays cleared ----
def test_theme_switch_does_not_bring_back_a_cleared_triple_combo(qtbot, theme):
    plot = TripleComboPlot()
    qtbot.addWidget(plot)
    plot.plot_triple_combo(fixture_frame("sample_log_data"), FULL_MAPPING)
    assert plot.figure.axes
    plot.refresh_theme()
    assert plot.figure.axes                     # data on screen is still redrawn
    plot.clear()
    theme.set_theme("dark")
    plot.refresh_theme()
    assert plot.figure.axes == []


def test_qc_tab_reset_forgets_the_removed_well(qtbot, theme):
    tab = QCTab(AppModel())
    qtbot.addWidget(tab)
    tab.triple_combo_plot.plot_triple_combo(fixture_frame("sample_log_data"), FULL_MAPPING)
    tab.reset_ui()
    theme.set_theme("dark")
    tab.refresh_theme()
    assert tab.triple_combo_plot.figure.axes == []


# ---- 1.8b: methods panel after a theme switch ----
def _colours(widget):
    image = widget.grab().toImage()
    return {image.pixelColor(x, y).name()
            for y in range(image.height()) for x in range(image.width())}


def test_equations_follow_the_theme_without_being_rebuilt(qtbot, theme):
    panel = LrlcMethodsPanel()
    qtbot.addWidget(panel)
    panel.resize(1200, 900)
    panel.show()
    theme.set_theme("dark")
    QApplication.processEvents()
    assert get_color("text_primary").lower() in _colours(panel.equation_view)


def test_reference_links_take_the_new_accent_and_the_page_stays_put(qtbot, theme):
    from ui.tabs.lrlc_tab import LrlcTab

    tab = LrlcTab(AppModel())
    qtbot.addWidget(tab)
    tab.resize(1200, 500)
    tab.show()
    tab.show_panel("methods", "pickett")
    panel = tab.methods_panel
    QApplication.processEvents()
    bar = panel.scroll.verticalScrollBar()
    bar.setValue(bar.maximum())
    before = bar.value()
    theme.set_theme("dark")
    tab.refresh_theme()
    QApplication.processEvents()
    assert get_color("accent").lower() in _colours(panel.references)
    assert bar.value() == before


# ---- 1.8c: Diagnostics in the dark theme ----
def _core(ds):
    depth = ds.results["DEPTH"].to_numpy()[5:45:5]
    core = CoreDataHandler()
    core.data = ds.results.iloc[5:45:5][["DEPTH"]].reset_index(drop=True)
    core.data["POR"] = np.linspace(0.08, 0.22, len(depth))
    core.data["PERM"] = np.linspace(1.0, 200.0, len(depth))
    core.depth_col, core.porosity_col, core.perm_col = "DEPTH", "POR", "PERM"
    return core


def _diagnostics(qtbot):
    ds = _well("W:A", "A")
    ds.core_data = _core(ds)
    tab = DiagnosticsTab(_model(ds))
    qtbot.addWidget(tab)
    tab.update_display()
    return tab


def _assert_chrome(ax):
    chrome = get_plot_chrome()
    assert {to_hex(s.get_edgecolor()) for s in ax.spines.values()} == {chrome["spine"].lower()}
    assert to_hex(ax.xaxis.get_ticklabels()[0].get_color()) == chrome["text"].lower()


def _one_to_one(plot):
    (line,) = [ln for ln in plot.figure.axes[0].lines if ln.get_label() == "1:1"]
    return to_hex(line.get_color())


def test_diagnostics_plots_use_the_dark_chrome_when_first_drawn(qtbot, theme):
    theme.set_theme("dark")
    tab = _diagnostics(qtbot)
    for plot in (tab.sw_hist, tab.core_phie_depth_plot, tab.core_perm_depth_plot):
        _assert_chrome(plot.figure.axes[0])
    for plot in (tab.core_por_crossplot, tab.core_perm_crossplot):
        assert _one_to_one(plot) == get_plot_chrome()["text"].lower()


def test_diagnostics_theme_switch_recolours_one_to_one_and_page_dots(qtbot, theme):
    tab = _diagnostics(qtbot)

    def dots():
        return [tab.pages.tabIcon(i).pixmap(8, 8).toImage().pixelColor(4, 4).name()
                for i in range(tab.pages.count())]

    light = dots()
    theme.set_theme("dark")
    tab.refresh_theme()
    for plot in (tab.core_por_crossplot, tab.core_perm_crossplot):
        assert _one_to_one(plot) == get_plot_chrome()["text"].lower()
    states = tab.page_states()
    assert dots() != light
    assert dots() == [get_color(_DOT_TOKENS[state]).lower() for state in states.values()]
