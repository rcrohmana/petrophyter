"""The classifier label inside the run: source ``ml`` between the log step and the core step."""
import numpy as np
import pandas as pd

from tests.ml_synth import inject_output, run_model_well
from tests.test_ml_perm_primary import case_model, codes
from services import ml_service


def labels_for(ds, base):
    """A fixed label per sample that differs from the log class, 0 on the last 30 rows."""
    n = len(ds.las_data)
    label = (base["ROCK_TYPE"].to_numpy() % 3) + 1
    label[-30:] = 0
    proba = np.full(n, 0.9)
    flag = np.ones(n, dtype=int)
    proba[:50], flag[:50] = 0.4, 2
    return {"ROCK_TYPE_ML": label, "ROCK_TYPE_ML_P": proba, "ROCK_TYPE_ML_FLAG": flag}


def setup():
    model, ds = case_model("rock_typing_enabled")
    (base, base_summary), _ = run_model_well(model, ds)
    model_id = inject_output(model, ds, "rocktype", labels_for(ds, base))
    return model, ds, base, base_summary, model_id


def test_cutoff_mode_is_unchanged_with_a_classifier_applied():
    model, ds, base, base_summary, _ = setup()
    (again, summary), snap = run_model_well(model, ds)
    assert "ml" not in snap.params
    pd.testing.assert_frame_equal(again, base)
    assert summary["rock_types"] == base_summary["rock_types"]
    assert "ml" not in summary["rock_types"]["counts"]
    assert all("pct_ml" not in r for r in summary["rock_types"]["by_rt"])


def test_ml_mode_relabels_eligible_samples_only():
    model, ds, base, base_summary, model_id = setup()
    h = model.well_params_hash(ds)
    ml_service.set_propagation(model, "ml", model_id)
    assert model.well_params_hash(ds) != h
    (res, summary), snap = run_model_well(model, ds)
    assert snap.params["ml"]["rock_type"]["available"]
    src, base_src = res["ROCK_TYPE_SOURCE"].to_numpy(), base["ROCK_TYPE_SOURCE"].to_numpy()
    excluded = np.char.startswith(base_src.astype(str), "x_")
    assert np.array_equal(src[excluded], base_src[excluded])              # exclusions stay
    assert (res["ROCK_TYPE"].to_numpy()[excluded] == 0).all()
    ml = src == "ml"
    given = ds.ml_outputs["ROCK_TYPE_ML"].to_numpy()
    assert ml.any() and np.array_equal(res["ROCK_TYPE"].to_numpy()[ml], given[ml])
    kept = (base_src == "log") & (given == 0)
    assert (src[kept] == "log").all()
    assert np.array_equal(res["ROCK_TYPE"].to_numpy()[kept], base["ROCK_TYPE"].to_numpy()[kept])
    # PERM_RT follows the label in effect.
    changed = ml & (res["ROCK_TYPE"].to_numpy() != base["ROCK_TYPE"].to_numpy())
    assert changed.any()
    assert not np.allclose(res["PERM_RT"].to_numpy()[changed], base["PERM_RT"].to_numpy()[changed])
    rows = summary["rock_types"]
    assert rows["counts"]["ml"] == int(ml.sum()) and all("pct_ml" in r for r in rows["by_rt"])
    info = summary["ml"]["rock_type"]
    assert info["n_ml"] == int(ml.sum()) and info["n_no_prediction"] == int((src == "log").sum())
    c = codes(summary)
    assert {"ML_ROCK_TYPE_USED", "ML_ROCK_TYPE_NO_PREDICTION", "ML_ROCK_TYPE_LOW_CONFIDENCE"} <= set(c)
    # Back to cutoff: the first labels exactly.
    ml_service.set_propagation(model, "cutoff")
    (back, _), _ = run_model_well(model, ds)
    pd.testing.assert_frame_equal(back, base)


def test_core_labels_win_over_the_classifier():
    model, ds, base, _, model_id = setup()
    ml_service.set_propagation(model, "ml", model_id)
    snap_params = model.params_for_well(ds)
    depth = ds.las_data["DEPTH"].to_numpy()
    eligible = np.flatnonzero(base["ROCK_TYPE_SOURCE"].to_numpy() == "log")[:5]
    from modules.ml.inputs import run_inputs
    from modules.pipeline import run_pipeline
    ri = run_inputs(ds.las_data.copy(), ds.ml_outputs, snap_params)
    snap_params["rock_core"] = {"depth": [float(depth[i]) for i in eligible], "rt": [3] * 5}
    res, _ = run_pipeline(ri.data, ri.curve_mapping, snap_params, formation_tops=ds.formation_tops,
                          ml=ri.ml)
    assert (res["ROCK_TYPE_SOURCE"].to_numpy()[eligible] == "core").all()
    assert (res["ROCK_TYPE"].to_numpy()[eligible] == 3).all()


def test_unavailable_classifier_falls_back_to_the_cutoffs():
    model, ds, base, _, model_id = setup()
    ml_service.set_propagation(model, "ml", model_id)
    ds.ml_outputs, ds.ml_applied = None, {}
    (res, summary), _ = run_model_well(model, ds)
    assert np.array_equal(res["ROCK_TYPE"].to_numpy(), base["ROCK_TYPE"].to_numpy())
    assert codes(summary)["ML_ROCK_TYPE_UNAVAILABLE"]["severity"] == "warning"


def test_changed_definitions_make_the_classifier_unavailable():
    import copy
    model, ds, base, _, model_id = setup()
    ml_service.set_propagation(model, "ml", model_id)
    defs = copy.deepcopy(model.project.rock_types)
    defs["sets"]["*"]["boundaries"] = [0.0, 0.5]
    model.project.rock_types = defs
    assert model.params_for_well(ds)["ml"]["rock_type"]["available"] is False
    assert "ROCK_TYPE" in ml_service.stale_outputs(model, ds)


def test_monte_carlo_base_case_equals_the_run_with_ml_rock_types():
    from modules import uncertainty as U
    from tests.test_uncertainty import assert_parity
    model, ds, _, _, model_id = setup()
    ml_service.set_propagation(model, "ml", model_id)
    _, snap = run_model_well(model, ds)
    fw = U.freeze_well("w", "w", snap.data, snap.curve_mapping, snap.params, snap.formation_tops,
                       ml=snap.ml)
    assert_parity(fw)
    assert "ML rock types" in U.ml_not_varied([fw])


def test_model_assigned_bands_are_drawn_weak_like_log_assigned_ones():
    from ui.widgets.track_specs import rock_type_bands, rock_type_readout
    bands = rock_type_bands([1.0, 2.0, 3.0], [2, 2, 2], source=["core", "ml", "log"])
    assert [b[3] for b in bands] == [False, True]
    assert rock_type_readout({"ROCK_TYPE": 2.0}, "ml").endswith("source: ml")
