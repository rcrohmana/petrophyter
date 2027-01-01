"""The Conditioning tool: it writes the recipe, and what depends on it follows."""
import numpy as np
import pytest
from matplotlib.backend_bases import MouseButton, MouseEvent

from modules import conditioning as cond
from services.conditioning_service import set_bad_hole, set_core_shift
from tests.test_conditioning import rule, run, tops, well, window, with_core  # noqa: F401


@pytest.fixture
def tool(window, qtbot):                                                            # noqa: F811
    widget, ds, low = window
    widget.show()
    widget.workspace.open("cond")
    return widget, widget.cond_tab, ds, low


def status_icon_tips(tab):
    return [tab.pages.tabToolTip(i) for i in range(3)]


def test_nothing_is_set_by_opening_the_tool(tool):
    widget, tab, ds, _ = tool
    assert ds.conditioning == {} and not tab.caliper_check.isChecked()
    assert tab.caliper_spin.value() == 1.5 and tab.drho_spin.value() == 0.15
    assert not tab.exclude_check.isEnabled()
    assert all("not used" in tip for tip in status_icon_tips(tab))


def test_rule_is_written_at_once_and_counts_are_shown(tool):
    widget, tab, ds, low = tool
    run(widget.model, ds)
    widget.model.mark_clean()
    tab.caliper_check.setChecked(True)
    assert ds.conditioning["bad_hole"]["caliper_on"] and not ds.conditioning["bad_hole"]["drho_on"]
    assert tab.flag_label.text().startswith(f"{low.sum()} of 800 samples flagged (25.0 %)")
    assert ds.stale and widget.model.dirty
    tab.exclude_check.setChecked(True)
    assert ds.conditioning["bad_hole"]["exclude"] is True
    tab.caliper_spin.setValue(3.0)
    tab.caliper_check.setChecked(False)
    assert "bad_hole" not in ds.conditioning and not ds.stale
    tab.update_display()
    assert tab.caliper_spin.value() == 3.0                    # kept for when it is switched on


def test_missing_bit_size_is_said_with_a_link(tool):
    widget, tab, ds, _ = tool
    ds.bit_size = None
    tab.caliper_check.setChecked(True)
    assert "a bit size" in tab.rule_reason.text()
    assert tab.rule_reason.target() == "params.curves"
    assert "a rule is not applied" in status_icon_tips(tab)[0]
    widget.params_window.curve_mapping_widget.bit_size_spin.setValue(9.0)
    widget.workspace.refresh_visible()
    assert tab.rule_reason.text() == ""


def test_limits_by_zone(tool):
    widget, tab, ds, low = tool
    ds.formation_tops = tops()
    tab.update_display()
    tab.caliper_check.setChecked(True)
    assert [tab.zone_table.item(r, 0).text() for r in range(2)] == ["UPPER", "LOWER"]
    assert tab.zone_table.item(1, 3).text() == str(low[400:].sum())
    assert tab.zone_table.item(1, 3).toolTip() == "of 400 samples"
    tab.zone_table.item(1, 1).setText("9")
    assert ds.conditioning["bad_hole"]["zones"] == {"LOWER": {"caliper_limit": 9.0}}
    assert tab.zone_table.item(1, 3).text() == "0"
    tab.zone_table.item(1, 1).setText("wide")
    assert tab.zone_table.item(1, 1).text() == "" and ds.conditioning["bad_hole"]["zones"] == {}
    assert "0.1 to 20" in tab.zone_table.item(1, 1).toolTip()


def test_despiked_curve_appears_everywhere_and_is_used_when_mapped(tool):
    widget, tab, ds, _ = tool
    ds.las_data.loc[30, "RHOB"] = 3.9
    run(widget.model, ds)
    tab.update_display()
    tab.show_page("despike")
    assert tab.curve_combo.currentText() == "RHOB" and tab.add_btn.text() == "Add RHOB_DSP"
    assert "1 of 800 samples would be replaced" in tab.despike_label.text()
    tab.add_btn.click()
    combo = widget.params_window.curve_mapping_widget.curve_combos["RHOB"]
    assert combo.findText("RHOB_DSP") > 0 and ds.curve_mapping["RHOB"] == "RHOB"
    assert "until you map it" in tab.use_reason.text()
    assert tab.use_reason.target() == "params.curves"
    combo.setCurrentText("RHOB_DSP")
    widget.workspace.refresh_visible()
    assert ds.curve_mapping["RHOB"] == "RHOB_DSP" and ds.stale
    assert "uses RHOB_DSP as RHOB" in tab.use_reason.text()
    assert tab.made_table.item(0, 2).text() == "RHOB"
    assert tab.made_table.item(0, 1).text() == "1"
    assert "RHOB_DSP" not in [tab.curve_combo.itemText(i) for i in range(tab.curve_combo.count())]
    tab.remove_btn.click()
    assert ds.curve_mapping["RHOB"] == "RHOB" and combo.currentText() == "RHOB"
    assert combo.findText("RHOB_DSP") < 0 and ds.conditioning == {}


def test_settings_of_a_made_curve_change_it_and_others_are_a_preview(tool):
    _, tab, ds, _ = tool
    ds.las_data.loc[30, "RHOB"] = 3.9
    version = ds.data_version
    tab.threshold_spin.setValue(6.0)
    assert ds.data_version == version and ds.conditioning == {}
    tab.add_btn.click()
    assert ds.conditioning["despike"][0]["threshold"] == 6.0
    tab.replace_combo.setCurrentIndex(1)
    tab.replace_combo.activated.emit(1)
    assert np.isnan(ds.las_data["RHOB_DSP"][30]) and "1 of 800 samples blanked" in tab.despike_label.text()
    tab.curve_combo.setCurrentText("RT")
    tab.curve_combo.activated.emit(0)
    assert tab.log_check.isChecked() and tab.threshold_spin.value() == 5.0
    assert tab.add_btn.text() == "Add RT_DSP"


def test_core_shift_waits_for_apply(tool):
    widget, tab, ds, _ = tool
    assert tab.shift_reason.target() == "action.open_core" and not tab.apply_btn.isEnabled()
    with_core(ds)
    run(widget.model, ds)
    widget.model.core_data_loaded.emit()
    widget.workspace.refresh_visible()
    tab.shift_spin.setValue(2.0)
    assert ds.conditioning == {} and tab.apply_btn.isEnabled()
    assert "not applied yet" in tab.shift_reason.text()
    assert "the shift is not applied" in status_icon_tips(tab)[2]
    assert "with this shift" in tab.match_label.text()
    tab.update_display()                                  # a refresh keeps what is being edited
    assert tab.shift_spin.value() == 2.0
    widget.workspace._dirty.discard("rock")
    widget.workspace._dirty.discard("diag")
    with_signal = []
    widget.model.core_data_loaded.connect(lambda: with_signal.append(1))
    tab.apply_btn.click()
    assert ds.core_data.get_core_depths()[0] == 5002.0 and with_signal == [1]
    assert widget.workspace.is_dirty("rock") and widget.workspace.is_dirty("diag")
    assert not ds.stale and widget.model.dirty and not tab.apply_btn.isEnabled()
    tab.clear_btn.click()
    assert ds.conditioning == {} and tab.shift_spin.value() == 0.0


def test_wrong_intervals_are_explained_and_cannot_be_applied(tool):
    _, tab, ds, _ = tool
    with_core(ds)
    tab.update_display()
    tab.add_interval_btn.click()
    assert [tab.interval_table.item(0, c).text() for c in range(3)] == ["5000", "5038", "0"]
    tab.interval_table.item(0, 1).setText("5010")
    tab.interval_table.item(0, 2).setText("6")
    assert "keep their order" in tab.shift_reason.text() and not tab.apply_btn.isEnabled()
    tab.interval_table.item(0, 2).setText("")
    assert "needs a top, a bottom and a shift" in tab.shift_reason.text()
    tab.interval_table.item(0, 2).setText("1")
    tab.add_interval_btn.click()
    assert tab.interval_table.item(1, 0).text() == "5012"
    tab.apply_btn.click()
    assert len(ds.conditioning["core_shift"]["intervals"]) == 2
    tab.interval_table.selectRow(1)
    tab.remove_interval_btn.click()
    assert tab.interval_table.rowCount() == 1 and tab.apply_btn.isEnabled()


def _mouse(plot, name, x, y):
    event = MouseEvent(name, plot.canvas, x, y, MouseButton.LEFT)
    plot.canvas.callbacks.process(name, event)


def test_a_plug_is_dragged_along_the_well(tool, qtbot):
    widget, tab, ds, _ = tool
    with_core(ds)
    tab.show_page("core_shift")
    tab.update_display()
    plot = tab.core_plot
    plot.canvas.draw()
    ax = plot.figure.axes[0]
    ax.set_ylim(5060, 4990)
    plot.canvas.draw()
    plugs, dots = plot._moving[ax]
    at = ax.transData.transform(dots.get_offsets()[3])
    to = ax.transData.transform([0.11, plugs[3] + 4.0])
    _mouse(plot, "button_press_event", *at)
    _mouse(plot, "motion_notify_event", at[0], to[1])
    assert tab.shift_spin.value() == pytest.approx(4.0, abs=0.15)
    assert plot._moving[ax][1].get_offsets()[0][1] == pytest.approx(5004.0, abs=0.15)
    _mouse(plot, "button_release_event", at[0], to[1])
    assert not plot.held() and ds.conditioning == {}          # still waits for Apply shift
    assert plot.figure.axes[0].get_ylim() == (5060, 4990)     # the view stays
    plot.toolbar.home()
    assert plot.figure.axes[0].get_ylim() == (5399.5, 5000.0)  # and Home shows the whole well
    plot.toolbar.back()
    moved = tab.shift_spin.value()
    _mouse(plot, "motion_notify_event", at[0], at[1])
    assert tab.shift_spin.value() == moved


def test_another_well_shows_its_own_recipe(tool):
    from models.project import WellDataset
    widget, tab, ds, _ = tool
    tab.caliper_spin.setValue(4.0)
    tab.caliper_check.setChecked(True)
    other = WellDataset(key="WELL:X", display_name="X")
    other.las_data = ds.las_data.drop(columns=["CALI", "DRHO"])
    other.curve_mapping = dict(ds.curve_mapping)
    widget.model.project.add_well(other, activate=True)
    widget.workspace.refresh_visible()
    assert tab.well_label.text() == "Well: X"
    assert not tab.caliper_check.isChecked() and tab.caliper_spin.value() == 1.5
    widget.model.project.set_active(ds.key)
    widget.workspace.refresh_visible()
    assert tab.caliper_check.isChecked() and tab.caliper_spin.value() == 4.0


def test_new_project_empties_the_tool(tool):
    _, tab, ds, _ = tool
    tab.model.reset()
    tab.reset_ui()
    assert not tab.placeholder.isHidden() and tab.pages.isHidden()


def test_go_to_of_a_bad_hole_issue_opens_its_page(tool):
    widget, tab, ds, _ = tool
    set_bad_hole(ds, rule(exclude=True))
    _, summary = run(widget.model, ds)
    from services.issues import collect_issues, link_target
    found = [i for i in collect_issues(ds) if (i.code or "").startswith("BAD_HOLE")]
    assert found and {link_target(i) for i in found} == {"tool.cond.bad_hole"}
    tab.show_page("core_shift")
    widget.workspace.open("qc")
    widget._on_goto_target("tool.cond.bad_hole")
    assert widget.workspace.current() == "cond" and tab.pages.currentIndex() == 0


def test_flag_is_listed_in_the_flags_track_of_both_logs(tool, qtbot):
    from themes.colors import get_plot_color
    from ui.widgets.interactive_log import InteractiveLogPlot
    from ui.widgets.plot_widget import CompositeLogPlot
    widget, _, ds, _ = tool
    set_bad_hole(ds, rule())
    results, _ = run(widget.model, ds)
    plot, classic = InteractiveLogPlot(), CompositeLogPlot()
    qtbot.addWidget(plot)
    qtbot.addWidget(classic)
    flags = {entry[0]: entry for entry in plot._default_curve_config(list(results.columns))[4]}
    assert flags["BAD_HOLE_FLAG"][4] == {"label": "Bad hole", "shade": True}
    plot.plot_curves(results)
    assert "BAD_HOLE_FLAG" in plot.curve_items
    classic.plot_petrophysics_summary(results)
    labels = [t.get_text() for ax in classic.figure.axes if ax.get_legend()
              for t in ax.get_legend().get_texts()]
    assert "Bad hole" in labels
    assert get_plot_color("BAD_HOLE_FLAG", "light") != get_plot_color("BAD_HOLE_FLAG", "dark")
