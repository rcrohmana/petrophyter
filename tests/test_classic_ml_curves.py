"""The Classic log view draws modelled curves dashed and labelled (ML), as the Interactive view does."""
import numpy as np
import pandas as pd

from ui.widgets.plot_widget import CompositeLogPlot

N = 40


def _results(**extra):
    depth = np.linspace(5000.0, 5019.5, N)
    data = {
        "DEPTH": depth, "GR": np.full(N, 60.0), "VSH": np.full(N, 0.3),
        "PHIE": np.full(N, 0.18), "PHIT": np.full(N, 0.22), "SW": np.full(N, 0.5),
    }
    data.update(extra)
    return pd.DataFrame(data)


def _lines(plot):
    """label -> line, over every axis of the figure."""
    return {line.get_label(): line for ax in plot.figure.axes for line in ax.get_lines()}


def _legend_texts(plot):
    return [t.get_text() for ax in plot.figure.axes if ax.get_legend()
            for t in ax.get_legend().get_texts()]


def test_modelled_curves_are_dashed_and_labelled(qtbot):
    plot = CompositeLogPlot()
    qtbot.addWidget(plot)
    flag = np.zeros(N)
    flag[10:15] = 2
    plot.plot_petrophysics_summary(_results(
        NPHI_ML=np.full(N, 0.25), NPHI_ML_FLAG=flag, RHOB_ML=np.full(N, 2.4),
        VSH_ML=np.full(N, 0.35), PHIE_ML=np.full(N, 0.17), PHIT_ML=np.full(N, 0.21),
        SW_ML=np.full(N, 0.55)))
    lines = _lines(plot)
    expected = ("NPHI (ML)", "RHOB (ML)", "Vsh (ML) (v/v)", "PHIE (ML)", "PHIT (ML)", "Sw (ML)")
    for label in expected:
        assert label in lines, label
        assert lines[label].get_linestyle() == "--", label
    legend = _legend_texts(plot)
    assert all(label in legend for label in expected)
    # RHOB keeps its own scale; the porosity axis keeps its range
    assert lines["RHOB (ML)"].axes.get_xlim() == (1.95, 2.95)
    assert lines["NPHI (ML)"].axes.get_xlim() == (0.5, 0.0)
    # samples outside the training range are hatched
    assert any(p.get_hatch() for p in lines["NPHI (ML)"].axes.patches)


def test_a_run_without_models_is_drawn_as_before(qtbot):
    plot = CompositeLogPlot()
    qtbot.addWidget(plot)
    plot.plot_petrophysics_summary(_results(NPHI_ML=np.full(N, np.nan)))
    assert not any("(ML)" in label for label in _lines(plot))
    assert len(plot.figure.axes) == 7          # six tracks and the Vsh axis


def test_a_modelled_vsh_alone_still_gets_the_vsh_axis(qtbot):
    plot = CompositeLogPlot()
    qtbot.addWidget(plot)
    frame = _results(VSH_ML=np.full(N, 0.35)).drop(columns=["VSH"])
    plot.plot_petrophysics_summary(frame)
    assert _lines(plot)["Vsh (ML) (v/v)"].axes.get_xlim() == (0.0, 1.0)


def test_log_display_gives_classic_the_predicted_properties(qtbot):
    from models.app_model import AppModel
    from models.project import WellDataset
    from modules.pipeline import run_pipeline
    from tests.golden.cases import FULL_MAPPING, fixture_frame
    from ui.tabs.log_display_tab import LogDisplayTab

    data = fixture_frame("sample_log_data")
    ds = WellDataset("W:A", "A")
    ds.las_data, ds.curve_mapping = data, dict(FULL_MAPPING)
    ds.results, ds.summary = run_pipeline(data, FULL_MAPPING, {})
    ds.calculated = True
    ds.ml_outputs = pd.DataFrame({"DEPTH": ds.results["DEPTH"].to_numpy(),
                                  "PHIE_ML": np.full(len(ds.results), 0.15)})
    ds.ml_applied = {"PHIE": {"task": "property"}}
    model = AppModel()
    model.project.add_well(ds)

    tab = LogDisplayTab(model)
    qtbot.addWidget(tab)
    tab.update_display()
    tab.plot_stack.setCurrentIndex(1)
    tab._update_plot()
    assert "PHIE (ML)" in _lines(tab.classic_log)
    assert "PHIE_ML" not in ds.results.columns          # display only
