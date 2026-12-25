"""Diagnostics shows the active well only: a section it cannot fill is emptied."""
import pandas as pd
import pytest

from models.app_model import AppModel
from models.project import WellDataset
from modules.pipeline import run_pipeline
from tests.golden.cases import FULL_MAPPING, fixture_frame
from ui.tabs.diagnostics_tab import DiagnosticsTab


def _well(key, keep=None):
    data = fixture_frame("sample_log_data")
    ds = WellDataset(key, key)
    ds.las_data, ds.curve_mapping = data, dict(FULL_MAPPING)
    results, summary = run_pipeline(data, FULL_MAPPING, {})
    if keep is not None:
        results = results[[c for c in results.columns if keep(c)]]
    ds.results, ds.summary, ds.calculated = results, summary, True
    return ds


def _bare(column):
    """A well whose results hold no porosity, Sw or permeability method."""
    return not column.startswith(("PHIE_", "SW_", "PERM_"))


@pytest.fixture
def model():
    m = AppModel()
    m.project.add_well(_well("W:FULL"))
    m.project.add_well(_well("W:BARE", keep=_bare), activate=False)
    m.project.set_active("W:FULL")
    return m


def test_sections_do_not_keep_the_previous_wells_content(qtbot, model):
    tab = DiagnosticsTab(model)
    qtbot.addWidget(tab)
    tab.update_display()
    assert tab.phie_method_combo.count() > 0
    assert tab.sw_stats_model.rowCount() > 0 and tab.perm_stats_model.rowCount() > 0
    assert tab.sw_hist.figure.axes and tab.perm_crossplot.figure.axes

    model.project.set_active("W:BARE")
    tab.update_display()
    assert tab.phie_method_combo.count() == 0
    assert tab.phie_stats_model.rowCount() == 0
    assert tab.sw_stats_model.rowCount() == 0 and tab.perm_stats_model.rowCount() == 0
    assert tab.perm_warnings.text() == ""
    for plot in (tab.phie_hist, tab.sw_hist, tab.perm_crossplot):
        assert not any(ax.has_data() for ax in plot.figure.axes)

    model.project.set_active("W:FULL")                 # and back: filled again
    tab.update_display()
    assert tab.sw_stats_model.rowCount() > 0 and tab.perm_stats_model.rowCount() > 0
