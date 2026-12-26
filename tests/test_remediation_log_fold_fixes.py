"""Fixes: Remediation writes (well switch, refused and reverted values), Interactive log Reset
View, and the minimum height of a foldable section."""

import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pandas as pd
import pytest
from PyQt6.QtCore import QCoreApplication
from PyQt6.QtWidgets import QLabel, QVBoxLayout

from models.project import WellDataset
from modules.lrlc.config import resolve_lrlc
from tests import test_lrlc_workbench_l2 as l2
from ui.widgets.section import SectionBox

# the fixtures of the workbench tests
no_modal_dialogs, run_result, window = l2.no_modal_dialogs, l2.run_result, l2.window


def _form(window, qtbot, run_result):
    ds = l2.make_well(window, run_result)
    tab = l2.enable(window, qtbot)
    return ds, tab.remediation_form


def _other_well(window, run_result):
    data, mapping = run_result[0], run_result[1]
    ds = WellDataset(key="WELL:B", display_name="B")
    ds.las_data = data.copy()
    ds.curve_mapping = {**ds.curve_mapping, **mapping}
    window.model.project.add_well(ds, activate=True)
    return ds


def _project_default(window):
    return window.model.project.lrlc["params"]["default"]


def _scope(form, name):
    form.scope_combo.setCurrentIndex(form.scope_combo.findData(name))


# ---- 1.1a: a waiting change and a new context ------------------------------------------------
def test_a_waiting_change_is_written_to_the_well_it_was_made_in(window, qtbot, run_result):
    a, form = _form(window, qtbot, run_result)
    b = _other_well(window, run_result)
    form.controls["pyr_f"].setValue(0.6)
    assert form._write_timer.isActive()
    stale = []
    form.stale_requested.connect(stale.append)
    form.set_context(window.model, b, None, [])
    assert a.lrlc["default"]["pyr_f"] == 0.6
    assert not b.lrlc
    assert stale == [["WELL:A"]]
    assert not form._has_pending() and not form._write_timer.isActive()


def test_preparing_another_zone_writes_the_waiting_change_first(window, qtbot, run_result):
    ds, form = _form(window, qtbot, run_result)
    form.set_context(window.model, ds, "UPPER", ["UPPER", "LOWER"])
    form.controls["pyr_f"].setValue(0.6)
    assert form._write_timer.isActive()
    form.prepare(None, values={"pyr_rpy": 0.2})
    assert ds.lrlc["zones"]["UPPER"]["pyr_f"] == 0.6
    assert "default" not in ds.lrlc or "pyr_f" not in ds.lrlc["default"]


# ---- 1.1b: refused and reverted values ------------------------------------------------------
def test_a_refused_value_does_not_block_the_other_changes(window, qtbot, run_result):
    ds, form = _form(window, qtbot, run_result)
    form.controls["phi_sh"].setValue(0.29)                  # within 0.02 of phi_max 0.30
    form.flush()
    assert not ds.lrlc and "Nothing was written" in form.result_label.text()
    form.controls["pyr_f"].setValue(0.6)
    form.flush()
    assert ds.lrlc["default"] == {"pyr_f": 0.6}
    assert form._dirty == {"phi_sh"}                        # still shown, with the rule
    assert form.controls["phi_sh"].value() == pytest.approx(0.29)
    text = form.result_label.text()
    assert "Written" in text and "not written" in text and "shale porosity" in text
    form.controls["phi_sh"].setValue(0.10)                  # corrected
    form.flush()
    assert ds.lrlc["default"]["phi_sh"] == 0.10 and not form._dirty


def test_the_two_porosities_are_refused_together(window, qtbot, run_result):
    ds, form = _form(window, qtbot, run_result)
    form.controls["phi_max"].setValue(0.20)
    form.controls["phi_sh"].setValue(0.19)
    form.controls["s_warn"].setValue(form.controls["s_warn"].value() + 0.1)
    form.controls["pyr_f"].setValue(0.6)
    form.flush()
    assert "phi_max" not in ds.lrlc["default"] and "phi_sh" not in ds.lrlc["default"]
    assert ds.lrlc["default"]["pyr_f"] == 0.6 and "s_warn" in ds.lrlc["default"]
    assert form._dirty == {"phi_max", "phi_sh"}


def test_a_refused_step_switch_and_value_stay_pending_apart(window, qtbot, run_result):
    ds, form = _form(window, qtbot, run_result)
    form.controls["phi_sh"].setValue(0.29)
    form.step_checks["pyrite"].setChecked(True)
    form.flush()
    assert ds.lrlc["default"]["rt_steps"] == ["pyrite"]
    assert not form._step_toggles and form._dirty == {"phi_sh"}


def test_a_value_put_back_leaves_nothing_pending(window, qtbot, run_result):
    ds, form = _form(window, qtbot, run_result)
    _scope(form, "project")
    before = dict(_project_default(window))
    stale = []
    form.stale_requested.connect(stale.append)
    form.controls["phi_max"].setValue(0.33)
    form.controls["phi_max"].setValue(0.30)                 # the stored value again
    assert form._write_timer.isActive()
    form.flush()
    assert _project_default(window) == before and not ds.lrlc and stale == []
    assert not form._has_pending()
    assert form.result_label.text() == ""
    assert form.pending_label.text().startswith("Changes are written")
    assert not any("changed" in row.state_label.text() for row in form._list_rows.values())
    assert resolve_lrlc(window.model.project.lrlc["params"], ds.lrlc, None)["phi_max"] == 0.30


# ---- 1.4: Reset View ------------------------------------------------------------------------
def _log_data():
    n = 101
    ramp = np.linspace(0.0, 1.0, n)
    return pd.DataFrame({
        "DEPTH": 1000.0 + 100.0 * ramp,
        "GR": 40.0 + 40.0 * ramp, "VSH": 0.2 + 0.3 * ramp, "PHIE": 0.1 + 0.1 * ramp,
        "SW": 0.3 + 0.4 * ramp, "RT": 2.0 + 20.0 * ramp, "PERM_WR": 1.0 + 9.0 * ramp,
        "NET_PAY_FLAG": (ramp > 0.5).astype(float),
        "dHCPV_NET_PAY": 0.01 * ramp, "HCPV_CUM_NET_PAY": 3.0 * ramp,
        "ROCK_TYPE": np.where(ramp > 0.5, 2.0, 1.0),
        "SW_SHF_RESID": 0.1 * ramp - 0.05,
    })


def _ranges(plot):
    for _ in range(3):
        QCoreApplication.processEvents()
    return [track.getViewBox().viewRange() for track in plot.plot_widgets]


def _auto(plot):
    return [list(track.getViewBox().autoRangeEnabled()) for track in plot.plot_widgets]


def test_reset_view_returns_every_track_to_how_it_was_drawn(qtbot):
    pytest.importorskip("pyqtgraph")
    from ui.widgets.interactive_log import InteractiveLogPlot

    plot = InteractiveLogPlot(n_tracks=8)
    qtbot.addWidget(plot)
    plot.resize(1400, 700)
    plot.show()
    qtbot.waitExposed(plot)
    plot.plot_curves(_log_data())
    drawn, auto = _ranges(plot), _auto(plot)
    for track in plot.plot_widgets:
        track.getViewBox().setRange(xRange=(0.3, 0.6), yRange=(1020.0, 1030.0), padding=0)
    _ranges(plot)
    plot.reset_btn.click()
    for i, (now, then) in enumerate(zip(_ranges(plot), drawn)):
        assert now[0] == pytest.approx(then[0], abs=1e-6), f"track {i} x"
        assert now[1] == pytest.approx(then[1], abs=1e-6), f"track {i} y"
    assert _auto(plot) == auto
    plot.plot_widgets[0].setYRange(1040.0, 1050.0, padding=0)      # the Y link still holds
    for i, now in enumerate(_ranges(plot)):
        if plot.plot_widgets[i].isVisible():
            assert now[1] == pytest.approx([1040.0, 1050.0], abs=2.0), f"track {i} link"


def test_a_new_plot_does_not_keep_the_zoom_of_an_auto_track(qtbot):
    pytest.importorskip("pyqtgraph")
    from ui.widgets.interactive_log import InteractiveLogPlot

    plot = InteractiveLogPlot(n_tracks=8)
    qtbot.addWidget(plot)
    plot.resize(1400, 700)
    plot.show()
    qtbot.waitExposed(plot)
    plot.plot_curves(_log_data())
    drawn = _ranges(plot)[5][0]                                    # HCPV: its X follows the data
    plot.plot_widgets[5].setXRange(0.3, 0.6, padding=0)
    plot.plot_curves(_log_data())
    assert _ranges(plot)[5][0] == pytest.approx(drawn)


# ---- 1.5: foldable sections and the owner's height ------------------------------------------
def _section(qtbot, min_first=False):
    box = SectionBox("Distributions")
    QVBoxLayout(box).addWidget(QLabel("a"))
    if min_first:
        box.setMinimumHeight(500)
        box.setMaximumHeight(900)
    box.set_foldable("test.distributions")
    if not min_first:
        box.setMinimumHeight(500)
        box.setMaximumHeight(900)
    qtbot.addWidget(box)
    box.show()
    return box


@pytest.mark.parametrize("min_first", [False, True])
def test_a_folded_section_is_only_its_title_and_opens_as_tall_as_asked(qtbot, min_first):
    box = _section(qtbot, min_first)
    box.set_folded(True)
    assert box.maximumHeight() < 100 and box.minimumHeight() == box.maximumHeight()
    again = _section(qtbot, min_first)                      # the next start
    assert again.is_folded()
    assert again.minimumHeight() == again.maximumHeight() < 100 and again.height() < 100
    again.set_folded(False)
    assert (again.minimumHeight(), again.maximumHeight()) == (500, 900)
    again.set_folded(True)
    again.set_folded(False)
    assert (again.minimumHeight(), again.maximumHeight()) == (500, 900)


def test_the_property_distributions_keep_their_height(window):
    box = next(b for b in window.petro_tab.findChildren(SectionBox)
               if b.plain_title() == "Property Distributions")
    box.set_folded(True)
    box.set_folded(False)
    assert box.minimumHeight() == 500
