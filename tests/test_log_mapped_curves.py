"""Log tracks draw the mapped input curves, whatever the LAS file calls them."""

import numpy as np
import pandas as pd

from ui.widgets import track_specs as ts


def _frame(**cols):
    n = 5
    data = {"DEPTH": np.arange(n, dtype=float), "VSH": np.linspace(0, 1, n)}
    data.update({k: np.full(n, v, dtype=float) for k, v in cols.items()})
    return pd.DataFrame(data)


def test_renamed_curves_get_their_standard_names():
    frame = _frame(GR_EDTC=80.0, ILD=12.0)
    out = ts.with_standard_names(frame, {"GR": "GR_EDTC", "RT": "ILD", "NPHI": "None"})
    assert list(out["GR"]) == [80.0] * 5 and list(out["RT"]) == [12.0] * 5
    assert "GR" not in frame.columns                       # the results are not changed
    assert ts.pick_curve("gr_vsh", out.columns) == "GR"
    assert ts.present_curves("resistivity", out.columns) == ["RT"]


def test_standard_names_return_the_same_frame():
    frame = _frame(GR=60.0, RT=5.0)
    assert ts.with_standard_names(frame, {"GR": "GR", "RT": "RT"}) is frame
    assert ts.with_standard_names(frame, None) is frame
    assert ts.with_standard_names(frame, {"GR": "MISSING"}) is frame


def test_the_mapped_curve_wins_over_an_unmapped_curve_of_the_standard_name():
    frame = _frame(GR=10.0, GR_EDTC=80.0)
    out = ts.with_standard_names(frame, {"GR": "GR_EDTC"})
    assert list(out["GR"]) == [80.0] * 5 and list(frame["GR"]) == [10.0] * 5


def test_both_log_views_draw_gamma_ray_and_resistivity_of_a_renamed_well(qtbot):
    from ui.widgets.interactive_log import InteractiveLogPlot
    from ui.widgets.plot_widget import CompositeLogPlot

    frame = _frame(GR_EDTC=80.0, ILD=12.0, PHIE=0.2, SW=0.5)
    shown = ts.with_standard_names(frame, {"GR": "GR_EDTC", "RT": "ILD"})
    widget = InteractiveLogPlot()
    qtbot.addWidget(widget)
    config = widget._default_curve_config(list(shown.columns))
    assert "GR" in [entry[0] for entry in config[0]]
    assert "RT" in [entry[0] for entry in config[3]]
    classic = CompositeLogPlot()
    qtbot.addWidget(classic)
    classic.plot_petrophysics_summary(shown)
    labels = [line.get_label() for ax in classic.figure.axes for line in ax.get_lines()]
    assert any(str(label).startswith("GR") for label in labels)
