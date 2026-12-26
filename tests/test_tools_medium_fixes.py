"""Tool tabs: issue links, reasons, theme leftovers, clipping, fold badges, step states."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
from matplotlib.colors import to_hex
from PyQt6.QtWidgets import QMessageBox, QScrollArea

from models.app_model import AppModel
from modules.issue_codes import ISSUE_CODES
from services.issues import Issue, link_target
from tests.test_multiwell_outputs import _well
from tests.test_uncertainty_ui import _fake_result, _well as _unc_well
from themes import ThemeManager
from themes.colors import get_current_theme, get_plot_chrome
from themes.icon_loader import get_icon
from ui.main_window import MainWindow
from ui.tabs.diagnostics_tab import DiagnosticsTab
from ui.tabs.export_tab import ExportTab
from ui.tabs.lrlc_tab import LrlcTab
from ui.tabs.ml_tab import MLTab
from ui.tabs.summary_tab import SummaryTab
from ui.tabs.uncertainty_tab import UncertaintyTab
from ui.widgets.fold_section import FoldSection
from ui.widgets.lrlc_ts_plot import TsCrossplot


@pytest.fixture(autouse=True)
def no_modal_dialogs(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError(f"unexpected dialog: {args[1:3]}")

    for name in ("warning", "critical", "information", "question"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(refuse))


@pytest.fixture
def theme(qapp, tmp_path):
    name, sheet, palette = get_current_theme(), qapp.styleSheet(), qapp.palette()
    manager = ThemeManager(qapp, str(tmp_path))
    manager.set_theme("light")
    yield manager
    manager.set_theme(name)
    qapp.setPalette(palette)
    qapp.setStyleSheet(sheet)


@pytest.fixture
def window(qtbot):
    w = MainWindow()
    qtbot.addWidget(w, before_close_func=lambda w: w._set_busy(None))
    return w


def _model(*wells):
    model = AppModel()
    for index, ds in enumerate(wells):
        model.project.add_well(ds, activate=index == 0)
    return model


def _add(qtbot, widget):
    qtbot.addWidget(widget)
    return widget


def _icon(button_or_icon):
    icon = button_or_icon if hasattr(button_or_icon, "pixmap") else button_or_icon.icon()
    image = icon.pixmap(16, 16).toImage()
    return [image.pixelColor(x, y).rgba() for y in range(image.height())
            for x in range(image.width())]


# ---- 2.3.1: every LRLC issue with a Remediation page leads there ----
_REMEDIES = {"LRLC_PYR_": "pyrite", "LRLC_QV_": "clay", "LRLC_INV_": "invasion"}
_REMEDY_CODES = [(code, target, f"lrlc.remediation.{page}")
                 for code, (_severity, target) in ISSUE_CODES.items()
                 for prefix, page in _REMEDIES.items() if code.startswith(prefix)]


@pytest.mark.parametrize("code, stored, expected", _REMEDY_CODES)
def test_lrlc_remedy_issues_open_their_page(code, stored, expected):
    assert link_target(Issue("warning", "text", "W:A", target=stored, code=code)) == expected


# ---- 2.3.2: RT is mapped under Parameters > Curve Mapping ----
def test_deconvolution_without_rt_points_to_curve_mapping(window):
    ds = _well("W:A", "A")
    ds.lrlc_curves = {}
    ds.curve_mapping = {k: v for k, v in ds.curve_mapping.items() if k != "RT"}
    window.model.project.add_well(ds)
    window.lrlc_tab.update_display()
    window.lrlc_tab.show_panel("remediation", "decon")
    form = window.lrlc_tab.remediation_form
    assert "Parameters > Curve Mapping" in form.dec_status_label.text()
    assert form.dec_mapping_button.isVisibleTo(form)
    seen = []
    form.navigate_requested.disconnect()
    form.navigate_requested.connect(seen.append)
    form.dec_mapping_button.click()
    assert seen == ["params.curves"]


# ---- 2.3.3: disabled Set here / Inherit say why ----
def _lrlc(qtbot, model):
    tab = _add(qtbot, LrlcTab(model))
    tab.update_display()
    return tab


def test_set_here_says_why_without_zones(qtbot):
    tab = _lrlc(qtbot, _model(_well("W:A", "A", with_tops=False)))
    assert tab.scope_reason.isHidden()                     # project default is writable
    tab.scope_buttons["well_zone"].setChecked(True)
    key = next(iter(tab.param_widgets))
    assert not tab.param_widgets[key]["set"].isEnabled()
    for line in (tab.scope_reason, tab.elastic_section.scope_reason):
        assert line.text() == "No zones yet. Load formation tops to set values for a zone."
        assert (line.link_text(), line.target()) == ("Open Formation Tops…", "action.open_tops")
    seen = []
    tab.navigate_requested.connect(seen.append)
    tab.scope_reason.link.click()
    tab.elastic_section.scope_reason.link.click()
    assert seen == ["action.open_tops"] * 2
    tab.scope_buttons["well_default"].setChecked(True)
    assert tab.scope_reason.isHidden() and tab.elastic_section.scope_reason.isHidden()


def test_set_here_says_to_open_a_las_file_without_a_well(qtbot):
    tab = _lrlc(qtbot, AppModel())
    tab.scope_buttons["project_zone"].setChecked(True)
    assert tab.scope_reason.text() == "Open a LAS file to set values for a well or a zone."
    assert tab.scope_reason.target() == "action.open_las"


def test_shf_without_a_well_links_to_open_las(window):
    model = window.model
    model.project.shf["fits"] = {"All": {}}
    model.project.shf["fluids_confirmed"] = True
    assert window.shf_tab.next_step()[2:] == ("Open LAS File(s)…", "action.open_las")


# ---- 2.4.5: theme leftovers ----
def test_fold_chevron_follows_the_theme(qtbot, theme):
    fold = _add(qtbot, FoldSection("Settings"))
    light = _icon(fold.header)
    fold.show()
    theme.set_theme("dark")
    assert _icon(fold.header) != light
    assert _icon(fold.header) == _icon(get_icon("chevron-right"))
    hidden = _add(qtbot, FoldSection("Unseen"))
    theme.set_theme("light")
    hidden.show()
    assert _icon(hidden.header) == _icon(get_icon("chevron-right"))


def test_export_definitions_icon_follows_the_theme(qtbot, theme):
    tab = _add(qtbot, ExportTab(AppModel()))
    theme.set_theme("dark")
    tab.refresh_theme()
    assert _icon(tab.definitions_btn) == _icon(get_icon("download"))


def test_summary_bar_labels_follow_the_theme(qtbot, theme):
    tab = _add(qtbot, SummaryTab(_model(_well("W:A", "A"))))
    tab.update_display()
    theme.set_theme("dark")
    tab.refresh_theme()
    ax = tab.bar_chart.figure.axes[0]
    chrome = get_plot_chrome()
    assert {to_hex(t.get_color()) for t in ax.texts} == {chrome["text"].lower()}
    assert {to_hex(p.get_edgecolor()) for p in ax.patches} == {chrome["figure"].lower()}


def test_uncertainty_twin_axis_and_empty_text_use_the_dark_chrome(qtbot, theme):
    theme.set_theme("dark")
    model = _model(_unc_well("WELL:A"), _unc_well("WELL:B"))
    tab = _add(qtbot, UncertaintyTab(model))
    result = _fake_result(model)
    model.project.uncertainty_result = result
    tab.update_display()
    tab.show()
    chrome = get_plot_chrome()
    twin = tab.plot_hist.figure.axes[1]
    assert to_hex(twin.yaxis.get_ticklabels()[0].get_color()) == chrome["text"].lower()
    assert to_hex(twin.spines["right"].get_edgecolor()) == chrome["spine"].lower()
    result.values = {key: np.array([]) for key in result.values}
    result.tornado = {}
    tab.refresh_theme()
    for plot in (tab.plot_hist, tab.plot_tornado):
        (text,) = plot.figure.axes[0].texts
        assert to_hex(text.get_color()) == chrome["text"].lower()


def test_empty_lrlc_plot_message_follows_the_theme(qtbot, theme):
    plot = _add(qtbot, TsCrossplot())
    plot.clear_data("Nothing to show")
    theme.set_theme("dark")
    plot.refresh_theme()
    (text,) = plot.plot.figure.axes[0].texts
    assert text.get_text() == "Nothing to show"
    assert to_hex(text.get_color()) == get_plot_chrome()["text"].lower()


# ---- 2.5.3: nothing cut at the smallest window ----
def test_pickett_and_buckles_scroll_like_the_other_diagnosis_pages(qtbot):
    tab = _lrlc(qtbot, _model(_well("W:A", "A")))
    for index, panel in ((2, tab.pickett_panel), (3, tab.buckles_panel)):
        page = tab.diagnosis_tabs.widget(index)
        assert isinstance(page, QScrollArea) and page.widget() is panel
    assert tab.diagnosis_tabs.minimumSizeHint().height() < 520


def test_ml_tab_fits_the_smallest_tool_width(qtbot):
    tab = _add(qtbot, MLTab(_model(_well("W:A", "A"))))
    assert tab.minimumSizeHint().width() <= 760


# ---- 2.5.4: the "(N changed)" badge is right at once ----
def test_lrlc_fold_counts_follow_a_change(qtbot):
    tab = _lrlc(qtbot, _model(_well("W:A", "A")))
    tab.use_rs_check.setChecked(not tab.use_rs_check.isChecked())
    assert tab.indicators_fold.changed_count() == 1
    tab.use_rs_check.setChecked(not tab.use_rs_check.isChecked())
    assert tab.indicators_fold.changed_count() == 0
    combo = tab.curve_combos["RXO"]
    combo.setCurrentIndex(1)                                     # Not used
    assert tab.curves_group.changed_count() == 1
    combo.setCurrentIndex(0)                                     # Auto
    assert tab.curves_group.changed_count() == 0


def test_ml_advanced_counts_changes(qtbot):
    tab = _add(qtbot, MLTab(_model(_well("W:A", "A"))))
    assert tab.advanced.changed_count() == 0
    tab.seed_spin.setValue(7)
    tab.setting_spin.setValue(tab.setting_spin.value() + 1)
    assert tab.advanced.header.text() == "Advanced (2 changed)"
    tab.family_combo.setCurrentIndex((tab.family_combo.currentIndex() + 1)
                                     % tab.family_combo.count())     # its setting: default
    assert tab.advanced.changed_count() == 1
    tab.seed_spin.setValue(42)
    assert tab.advanced.changed_count() == 0
    for index in range(tab.task_combo.count()):
        tab.task_combo.setCurrentIndex(index)
        assert tab.advanced.changed_count() == 0


# ---- 2.5.5: Diagnostics ----
def _diagnostics(qtbot, *wells):
    model = _model(*wells)
    tab = _add(qtbot, DiagnosticsTab(model))
    tab.update_display()
    return model, tab


def test_saturation_page_is_green_when_clean(qtbot):
    ds = _well("W:A", "A")
    ds.summary = {**ds.summary, "warnings": [], "issues": [], "solver_diagnostics": {},
                  "zone_diagnostics": {}, "swirr_method": None, "swirr_diagnostics": {}}
    _, tab = _diagnostics(qtbot, ds)
    assert tab.page_states()["sw"] == "success"
    tab.reset_ui()
    assert tab.page_states()["sw"] == "off"


def test_perm_crossplot_is_cleared_for_a_well_without_timur(qtbot):
    a, b = _well("W:A", "A"), _well("W:B", "B")
    b.results = b.results.drop(columns=["PERM_TIMUR"])
    assert "PERM_WR" in b.results.columns
    model, tab = _diagnostics(qtbot, a, b)
    assert tab.perm_crossplot.figure.axes
    model.project.set_active("W:B")
    tab.update_display()
    assert tab.perm_crossplot.figure.axes == []
    assert tab.perm_stats_model.rowCount() == 1
