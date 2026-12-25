"""Core plugs whose log sample rests on a modelled input are marked on the core crossplots."""
import io

import numpy as np
import pandas as pd
from matplotlib.figure import Figure

from modules.core_handler import CoreDataHandler
from ui.tabs.diagnostics_tab import MODELLED_PLUG_LABEL, draw_modelled_plugs, modelled_plugs


def _core():
    rows = "\n".join(f"{d}\t{20 + i}\t{10 * (i + 1)}" for i, d in enumerate(range(5000, 5010)))
    handler = CoreDataHandler()
    assert handler.read_core_from_buffer(
        io.StringIO("Depth (ft)\tPorosity (%)\tPermeability (mD)\n" + rows), separator="\t")
    return handler


def _results(flag_from=None):
    depth = np.arange(4990.0, 5020.0, 0.5)
    df = pd.DataFrame({"DEPTH": depth, "PHIE": np.full(len(depth), 0.2),
                       "PERM_TIMUR": np.full(len(depth), 50.0)})
    if flag_from is not None:
        df["ML_INPUT_FLAG"] = (depth >= flag_from).astype(int)
    return df


def test_no_fill_marks_nothing():
    res = _results()
    out = modelled_plugs(_core(), res["DEPTH"].values, res, res["PHIE"].values, "phie")
    assert out.empty


def test_plugs_on_modelled_samples_are_returned_with_both_values():
    res = _results(flag_from=5006.0)
    core = _core()
    por = modelled_plugs(core, res["DEPTH"].values, res, res["PHIE"].values, "phie")
    perm = modelled_plugs(core, res["DEPTH"].values, res, res["PERM_TIMUR"].values, "perm")
    # Plugs at 5006..5009 sit on modelled samples; those above keep their place in the statistics.
    assert len(por) == 4 and len(perm) == 4
    assert np.allclose(por["LOG_PHIE"], 0.2) and np.allclose(perm["LOG_PERM"], 50.0)
    assert por["CORE_POROSITY"].notna().all() and perm["CORE_PERM"].notna().all()


def test_markers_are_hollow_and_named_in_the_legend():
    ax = Figure().add_subplot(111)
    draw_modelled_plugs(ax, [], [])
    assert ax.get_legend() is None and not ax.collections
    draw_modelled_plugs(ax, [0.2, 0.25], [0.21, 0.2])
    assert len(ax.collections) == 1 and len(ax.collections[0].get_facecolors()) == 0
    assert [t.get_text() for t in ax.get_legend().get_texts()] == [MODELLED_PLUG_LABEL]
