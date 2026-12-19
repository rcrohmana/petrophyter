"""The hand-over to a run: nothing without ML, a filled curve with it, the hash, availability."""
import numpy as np
import pandas as pd
import pytest

from modules.ml.inputs import imputed_mask, run_inputs
from modules.ml.workflow import MLRequest, apply_model, train
from modules.pipeline import run_pipeline
from services import ml_service
from services.analysis_service import snapshot_well
from tests.ml_synth import make_log, model_with_well, wells3


@pytest.fixture(scope="module")
def nphi_model():
    return train(MLRequest(task="impute", target="NPHI"), wells3(core=False)).model


def gapped_well(seed=77):
    frame, _ = make_log(seed)
    frame.loc[300:499, "NPHI"] = np.nan
    return model_with_well(frame)


def apply_fill(model, ds, trained, options=None, use=True):
    ml_service.register_model(model, trained)
    result = apply_model(trained, ml_service.well_input(model, ds), options)
    ml_service.store_output(model, ds, result)
    if use:
        ml_service.set_input(model, ds, "NPHI", trained.spec.model_id)
    return result


def run(model, ds):
    snap = snapshot_well(model, ds)
    return run_pipeline(snap.data, snap.curve_mapping, snap.params, ml=snap.ml), snap


def test_no_ml_no_key_and_identical_snapshot(nphi_model):
    model, ds = gapped_well()
    before_hash = model.well_params_hash(ds)
    before = snapshot_well(model, ds)
    assert "ml" not in before.params and before.ml is None
    # A registered and applied model that no setting consumes changes nothing.
    apply_fill(model, ds, nphi_model, use=False)
    after = snapshot_well(model, ds)
    assert "ml" not in after.params and after.ml is None
    assert model.well_params_hash(ds) == before_hash
    assert list(after.data.columns) == list(before.data.columns)
    pd.testing.assert_frame_equal(after.data, before.data)
    assert after.curve_mapping == before.curve_mapping


def test_fill_in_use_composite_curve_flags_and_summary(nphi_model):
    model, ds = gapped_well()
    measured = ds.las_data["NPHI"].copy()
    apply_fill(model, ds, nphi_model)
    assert ds.curve_mapping["NPHI"] == "NPHI"                       # never changed
    assert model.params_for_well(ds)["curve_mapping"]["NPHI"] == "NPHI"
    pd.testing.assert_series_equal(ds.las_data["NPHI"], measured)   # measured data untouched
    (results, summary), snap = run(model, ds)
    assert snap.curve_mapping["NPHI"] == "NPHI_FILLED"
    gap = measured.isna().to_numpy()
    filled = results["NPHI_FILLED"].to_numpy()
    assert np.isfinite(filled).all()
    assert np.array_equal(filled[~gap], measured.to_numpy()[~gap])
    assert np.array_equal(results["ML_INPUT_FLAG"].to_numpy() > 0, gap)
    assert {"NPHI_ML", "NPHI_ML_FLAG"} <= set(results.columns)
    info = summary["ml"]["inputs"]["NPHI"]
    assert info["n_imputed"] == 200 and info["n_total"] == len(results) and info["available"]
    codes = {i["code"] for i in summary["issues"]}
    assert "ML_INPUT_USED" in codes
    assert np.isfinite(results["PHIE"].to_numpy()[gap]).any()       # computed on the filled curve


def test_hash_follows_model_apply_record_and_availability(nphi_model):
    model, ds = gapped_well()
    h0 = model.well_params_hash(ds)
    apply_fill(model, ds, nphi_model)
    h1 = model.well_params_hash(ds)
    assert h1 != h0
    block = model.params_for_well(ds)["ml"]["inputs"]["NPHI"]
    assert block["available"] and block["model_id"] == nphi_model.spec.model_id
    # Another apply option changes the apply record.
    apply_fill(model, ds, nphi_model, {"allow_missing": True})
    h2 = model.well_params_hash(ds)
    assert h2 != h1
    # A remapped feature curve makes the output unavailable.
    ds.las_data["GR2"] = ds.las_data["GR"]
    ds.ml_applied["NPHI"]["data_version"] = ds.data_version
    ds.curve_mapping["GR"] = "GR2"
    block = model.params_for_well(ds)["ml"]["inputs"]["NPHI"]
    assert not block["available"]
    assert model.well_params_hash(ds) not in (h1, h2)
    assert "NPHI" in ml_service.stale_outputs(model, ds)


def test_unavailable_output_uses_measured_curve_and_warns(nphi_model):
    model, ds = gapped_well()
    apply_fill(model, ds, nphi_model)
    ds.ml_outputs, ds.ml_applied = None, {}           # as after a session restore
    (results, summary), snap = run(model, ds)
    assert snap.curve_mapping["NPHI"] == "NPHI" and "NPHI_FILLED" not in results.columns
    assert "ML_INPUT_FLAG" not in results.columns
    assert any(i["code"] == "ML_INPUT_UNAVAILABLE" and i["severity"] == "warning"
               for i in summary["issues"])
    assert summary["ml"]["inputs"]["NPHI"]["available"] is False
    # Applying again makes the well out of date (the hash changes with availability).
    h = model.well_params_hash(ds)
    ml_service.store_output(model, ds, apply_model(nphi_model, ml_service.well_input(model, ds)))
    assert model.well_params_hash(ds) != h


def test_refused_inputs(nphi_model):
    model, ds = gapped_well()
    qc = apply_fill(model, ds, nphi_model, {"mode": "everywhere"}, use=False)
    assert qc.record["display_only"]
    with pytest.raises(ValueError, match="QC only"):
        ml_service.set_input(model, ds, "NPHI", nphi_model.spec.model_id)
    with pytest.raises(ValueError, match="does not impute RT"):
        ml_service.set_input(model, ds, "RT", nphi_model.spec.model_id)
    with pytest.raises(ValueError, match="cannot be used"):
        ml_service.set_input(model, ds, "PEF", nphi_model.spec.model_id)
    # A predict-everywhere record forced into the inputs still never reaches a run.
    ds.ml_inputs = {"NPHI": {"model_id": nphi_model.spec.model_id}}
    assert not model.params_for_well(ds)["ml"]["inputs"]["NPHI"]["available"]


def test_las_curve_named_like_an_ml_column_is_refused(nphi_model):
    frame, _ = make_log(5)
    frame["NPHI_FILLED"] = frame["NPHI"]
    model, ds = model_with_well(frame)
    reason = ml_service.apply_refusal(ds, nphi_model.spec)
    assert reason and "NPHI_FILLED" in reason


def test_run_inputs_and_mask_are_none_without_ml():
    frame, _ = make_log(3)
    flat = {"curve_mapping": {"NPHI": "NPHI"}}
    r = run_inputs(frame, None, flat)
    assert r.data is frame and r.ml is None and r.curve_mapping == flat["curve_mapping"]
    assert imputed_mask(frame, flat) is None


def test_discard_resets_the_settings_that_refer_to_the_model(nphi_model):
    model, ds = gapped_well()
    apply_fill(model, ds, nphi_model)
    assert ml_service.settings_referring(model, nphi_model.spec.model_id)
    reset = ml_service.discard_model(model, nphi_model.spec.model_id)
    assert reset and ds.ml_inputs == {} and "NPHI_ML" not in ds.ml_outputs.columns
    assert "ml" not in model.params_for_well(ds)
    assert nphi_model.spec.model_id not in model.project.ml["specs"]


# --------------------------------------------------------------------------- #
# GR, RT and derived-feature models may feed a run, with the risk said in the run
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("target,risk", [("GR", "tool vintage"), ("RT", "not evidence of hydrocarbon")])
def test_a_filled_gr_or_rt_feeds_the_run_and_states_its_risk(target, risk):
    trained = train(MLRequest(task="impute", target=target), wells3(core=False)).model
    assert not trained.spec.display_only and any(risk in r for r in trained.spec.risks)
    frame, _ = make_log(77)
    frame.loc[300:499, target] = np.nan
    model, ds = model_with_well(frame)
    ml_service.register_model(model, trained)
    ml_service.store_output(model, ds, apply_model(trained, ml_service.well_input(model, ds), None))
    ml_service.set_input(model, ds, target, trained.spec.model_id)
    block = model.params_for_well(ds)["ml"]
    assert block["inputs"][target]["available"] and block["risk"][trained.spec.model_id]
    (results, summary), snap = run(model, ds)
    assert snap.curve_mapping[target] == f"{target}_FILLED"
    gap = frame[target].isna().to_numpy()
    assert np.array_equal(results["ML_INPUT_FLAG"].to_numpy() > 0, gap)
    assert np.isfinite(results[f"{target}_FILLED"].to_numpy()).all()
    issues = {i["code"]: i for i in summary["issues"]}
    assert issues["ML_MODEL_RISK"]["severity"] == "warning" and risk in issues["ML_MODEL_RISK"]["text"]
    # Everything downstream is computed on the filled samples and carries the flag.
    assert np.isfinite(results["SW_ARCHIE"].to_numpy()[gap]).any() if "SW_ARCHIE" in results else True


def test_a_measured_curve_model_states_no_risk(nphi_model):
    model, ds = gapped_well()
    apply_fill(model, ds, nphi_model)
    assert nphi_model.spec.risks == [] and "risk" not in model.params_for_well(ds)["ml"]
    (_, summary), _ = run(model, ds)
    assert "ML_MODEL_RISK" not in {i["code"] for i in summary["issues"]}


def test_a_derived_feature_model_feeds_the_run_until_the_parameters_change():
    import dataclasses
    from modules.ml.features import FeatureSpec

    def with_results(w):
        res = pd.DataFrame({"DEPTH": w.data["DEPTH"], "VSH": np.clip((w.data["GR"] - 25) / 110, 0, 1)})
        return dataclasses.replace(w, results=res)

    spec = FeatureSpec(curves=("GR", "RHOB", "DT"), derived=("VSH",))
    trained = train(MLRequest(task="impute", target="NPHI", feature_spec=spec),
                    [with_results(w) for w in wells3(core=False)]).model
    assert "VSH" in trained.spec.features and not trained.spec.display_only
    assert any("last run" in r for r in trained.spec.risks)
    model, ds = gapped_well()
    (first, _), _ = run(model, ds)                       # the run whose VSH the model reads
    ds.results = first
    ml_service.register_model(model, trained)
    ml_service.store_output(model, ds, apply_model(trained, ml_service.well_input(model, ds), None))
    ml_service.set_input(model, ds, "NPHI", trained.spec.model_id)
    # Switching its own output on does not make the output out of date.
    assert model.params_for_well(ds)["ml"]["inputs"]["NPHI"]["available"]
    assert "NPHI" not in ml_service.stale_outputs(model, ds)
    (results, summary), _ = run(model, ds)
    assert (results["ML_INPUT_FLAG"].to_numpy() > 0).sum() == 200
    assert "ML_MODEL_RISK" in {i["code"] for i in summary["issues"]}
    # A parameter change makes the VSH it was predicted from another run's: not used any more.
    model.rw = model.rw * 2
    assert not model.params_for_well(ds)["ml"]["inputs"]["NPHI"]["available"]
    assert "parameters changed" in ml_service.stale_outputs(model, ds)["NPHI"]
    (_, summary), _ = run(model, ds)
    assert "ML_INPUT_UNAVAILABLE" in {i["code"] for i in summary["issues"]}
