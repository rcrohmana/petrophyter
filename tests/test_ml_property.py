"""Interpreted-property models: VSH, PHIE, PHIT or SW of a run, reproduced from the logs."""
import dataclasses

import numpy as np
import pandas as pd
import pytest

from modules.ml import PROPERTY_TARGETS
from modules.ml.dataset import PROPERTY_NOTE, build_property_set, check_gates
from modules.ml.features import FeatureSpec
from modules.ml.workflow import MLRequest, apply_model, output_columns, train
from services import ml_service
from tests.ml_synth import make_log, model_with_well, wells3


def _interpreted(well, flag_rows=None):
    """``well`` with a results table as a run would leave it."""
    d = well.data
    vsh = np.clip((d["GR"].to_numpy() - 25) / 110, 0, 1)
    phit = np.clip((2.65 - d["RHOB"].to_numpy()) / 1.65, 0, 0.4)
    phie = phit * (1 - vsh)
    sw = np.clip(np.sqrt(0.05 / np.maximum(d["RT"].to_numpy() * np.maximum(phie, 0.01) ** 2, 1e-9)), 0, 1)
    res = pd.DataFrame({"DEPTH": d["DEPTH"].to_numpy(), "VSH": vsh, "PHIT": phit, "PHIE": phie,
                        "SW": sw})
    if flag_rows is not None:
        flag = np.zeros(len(d), dtype=int)
        flag[flag_rows[0]:flag_rows[1]] = 1
        res["ML_INPUT_FLAG"] = flag
    return dataclasses.replace(well, results=res)


@pytest.fixture(scope="module")
def wells():
    return [_interpreted(w) for w in wells3(core=False)]


def test_targets_and_training_rows(wells):
    assert PROPERTY_TARGETS == ("VSH", "PHIE", "PHIT", "SW")
    ts = build_property_set(wells, "PHIE", ("GR", "RHOB", "NPHI", "DT"), FeatureSpec())
    assert ts.task == "property" and ts.target == "PHIE" and len(ts) == 3600
    assert set(ts.meta["source"]) == {"run"} and check_gates(ts) == ([], [])


def test_wells_without_results_and_modelled_samples_are_left_out(wells):
    bare = wells3(core=False)[0]
    flagged = _interpreted(wells3(core=False)[1], flag_rows=(100, 300))
    ts = build_property_set([bare, flagged, wells[2]], "VSH", ("GR", "RHOB"), FeatureSpec())
    assert set(ts.wells) == {"W2", "W3"} and ts.excluded["modelled_input"] == 200
    assert any("run the well first" in n for n in ts.well_notes)
    assert len(ts) == 2400 - 200


def test_derived_features_are_never_used(wells):
    spec = FeatureSpec(curves=("GR", "RHOB"), derived=("VSH", "PHIE"))
    ts = build_property_set(wells, "SW", spec.curves, spec)
    assert set(ts.features) == {"GR", "RHOB"}


@pytest.mark.parametrize("target", PROPERTY_TARGETS)
def test_train_and_apply_each_property(wells, target):
    spec = FeatureSpec(curves=("GR", "RHOB", "NPHI", "DT", "RT"))
    result = train(MLRequest(task="property", target=target, family="ridge", feature_spec=spec), wells)
    s = result.model.spec
    assert s.task == "property" and s.target == target and s.display_only and s.inputs_hash
    assert PROPERTY_NOTE in s.card["notes"] and "linear (Ridge)" in s.card["baselines"]
    assert output_columns(s) == [f"{target}_ML", f"{target}_ML_FLAG"]
    assert s.card["metrics_pooled"]["r2"] > 0.5
    frame, _ = make_log(77)
    model, ds = model_with_well(frame)
    assert ml_service.apply_refusal(ds, s) is None
    out = apply_model(result.model, ml_service.well_input(model, ds), None)
    values = out.frame[f"{target}_ML"].to_numpy()
    assert out.prefix == target and np.isfinite(values).all()
    assert values.min() >= 0.0 and values.max() <= 1.0            # a fraction
    assert out.record["display_only"] and "n_clipped" in out.stats


def test_output_is_stored_but_never_reaches_a_run(wells):
    from services.analysis_service import snapshot_well
    trained = train(MLRequest(task="property", target="PHIE", family="ridge"), wells).model
    frame, _ = make_log(77)
    model, ds = model_with_well(frame)
    before = model.well_params_hash(ds)
    ml_service.register_model(model, trained)
    ml_service.store_output(model, ds, apply_model(trained, ml_service.well_input(model, ds), None))
    assert {"PHIE_ML", "PHIE_ML_FLAG"} <= set(ds.ml_outputs.columns)
    assert "ml" not in snapshot_well(model, ds).params and model.well_params_hash(ds) == before
    with pytest.raises(ValueError):
        ml_service.set_input(model, ds, "PHIE", trained.spec.model_id)


def test_a_column_named_like_the_output_is_refused(wells):
    trained = train(MLRequest(task="property", target="SW", family="ridge"), wells).model
    frame, _ = make_log(5)
    frame["SW_ML"] = 0.5
    model, ds = model_with_well(frame)
    assert "SW_ML" in ml_service.apply_refusal(ds, trained.spec)


def test_export_names_and_units():
    from modules.ml.provenance import ml_curve_descriptions, ml_units
    from types import SimpleNamespace
    assert ml_units()["VSH_ML"] == "V/V" and ml_units()["SW_ML"] == "V/V"
    ds = SimpleNamespace(ml_applied={"SW": {"model_id": "abcdef123", "task": "property"}})
    text = ml_curve_descriptions(ds, {})
    assert "TRAINED ON RUN RESULTS" in text["SW_ML"] and "SW_FILLED" not in text


def test_predictions_are_drawn_dashed_beside_the_run_curves(qtbot):
    from types import SimpleNamespace
    from modules.ml.provenance import with_property_columns
    from ui.widgets import track_specs as ts
    from ui.widgets.interactive_log import InteractiveLogPlot

    n = 50
    results = pd.DataFrame({"DEPTH": np.arange(n, dtype=float), "GR": 60.0, "VSH": 0.3,
                            "PHIE": 0.2, "PHIT": 0.25, "SW": 0.5})
    outputs = pd.DataFrame({"DEPTH": results["DEPTH"], "NPHI_ML": 0.2, "NPHI_ML_FLAG": 1})
    applied = {"NPHI": {"task": "impute", "model_id": "a"}}
    for t in ("VSH", "PHIE", "PHIT", "SW"):
        outputs[f"{t}_ML"], outputs[f"{t}_ML_FLAG"] = 0.4, 1
        applied[t] = {"task": "property", "model_id": "b"}
    ds = SimpleNamespace(ml_outputs=outputs, ml_applied=applied)
    frame = with_property_columns(ds, results)
    added = set(frame.columns) - set(results.columns)
    assert added == {"VSH_ML", "PHIE_ML", "PHIT_ML", "SW_ML"}       # no flags, no imputed curve
    assert "VSH_ML" not in results.columns                          # the results are untouched
    assert with_property_columns(SimpleNamespace(ml_outputs=None, ml_applied={}), results) is results
    assert ts.sw_method_columns(list(frame.columns) + ["SW_ML_FLAG"]) == []
    plot = InteractiveLogPlot()
    qtbot.addWidget(plot)
    config = plot._default_curve_config(frame.columns.tolist())
    drawn = {e[0]: e[4] for track in config.values() for e in track}
    for name in added:
        assert drawn[name]["dashed"] and "(ML)" in drawn[name]["label"]
    plot.plot_curves(frame, config)
