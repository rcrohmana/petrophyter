"""The Top/Bottom MD boxes of Petrophysics and Export follow the active well."""
import pytest

from models.app_model import AppModel
from models.project import WellDataset
from modules.pipeline import run_pipeline
from tests.golden.cases import FULL_MAPPING, fixture_frame
from ui.tabs.export_tab import ExportTab
from ui.tabs.petrophysics_tab import PetrophysicsTab
from ui.widgets.track_specs import interval_needs_reset


def _well(key, shift):
    data = fixture_frame("sample_log_data").copy()
    data["DEPTH"] = data["DEPTH"] + shift
    ds = WellDataset(key, key)
    ds.las_data, ds.curve_mapping = data, dict(FULL_MAPPING)
    ds.results, ds.summary = run_pipeline(data, FULL_MAPPING, {})
    ds.calculated = True
    return ds


@pytest.fixture
def model():
    m = AppModel()
    m.project.add_well(_well("W:A", 0.0))
    m.project.add_well(_well("W:B", 5000.0), activate=False)
    m.project.set_active("W:A")
    return m


def _range(model):
    depth = model.results["DEPTH"]
    return float(depth.min()), float(depth.max())


def test_rule():
    assert interval_needs_reset(0, 0, 100, 200, same_well=True)          # still empty
    assert interval_needs_reset(120, 150, 100, 200, same_well=False)     # another well
    assert interval_needs_reset(10, 50, 100, 200, same_well=True)        # outside the depths
    assert interval_needs_reset(250, 300, 100, 200, same_well=True)
    assert not interval_needs_reset(120, 150, 100, 200, same_well=True)  # the user's interval


@pytest.mark.parametrize("tab_class", [PetrophysicsTab, ExportTab])
def test_interval_is_reset_on_a_well_switch_and_kept_on_a_rerun(qtbot, model, tab_class):
    tab = tab_class(model)
    qtbot.addWidget(tab)
    tab.update_display()
    lo, hi = _range(model)
    assert (tab.top_md_spin.value(), tab.bottom_md_spin.value()) == pytest.approx((lo, hi), abs=0.06)

    # The user's interval survives a refresh of the same well (a rerun).
    tab.top_md_spin.setValue(lo + 10)
    tab.bottom_md_spin.setValue(lo + 20)
    tab.update_display()
    assert tab.top_md_spin.value() == pytest.approx(lo + 10, abs=0.06)

    # Another well: its own depths, not the interval of the first.
    model.project.set_active("W:B")
    tab.update_display()
    lo_b, hi_b = _range(model)
    assert lo_b > hi
    assert (tab.top_md_spin.value(), tab.bottom_md_spin.value()) == pytest.approx(
        (lo_b, hi_b), abs=0.06)
