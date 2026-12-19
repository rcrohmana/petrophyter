"""What a sample with a modelled input may feed: estimators leave it out, detections skip it."""
import numpy as np
import pandas as pd
import pytest

from tests.ml_synth import inject_output, run_model_well
from tests.test_ml_perm_primary import case_model, codes
from services import ml_service



def filled_model(case, ctype="NPHI", offset=0.0, setup=None):
    """The case with ``ctype`` blanked on GAP and filled by a model (true value + offset)."""
    model, ds = case_model(case)
    if setup:
        setup(model, ds)
    global GAP
    n = len(ds.las_data)
    GAP = slice(n // 5, n // 2)
    column = ds.curve_mapping[ctype]
    truth = ds.las_data[column].to_numpy(dtype=float).copy()
    ds.las_data.loc[ds.las_data.index[GAP], column] = np.nan
    value, flag = np.full(n, np.nan), np.zeros(n, dtype=int)
    value[GAP], flag[GAP] = truth[GAP] + offset, 1
    model_id = inject_output(model, ds, "impute", {f"{ctype}_ML": value, f"{ctype}_ML_FLAG": flag},
                             target=ctype)
    return model, ds, model_id


def test_estimators_read_measured_samples_only():
    from modules.ml.inputs import run_inputs
    from modules.pipeline import run_pipeline
    model, ds, model_id = filled_model("mixed_depth_step", offset=0.08)
    auto = {"rw_mode": "auto", "shale_auto": ("rho_shale", "dt_shale", "nphi_shale")}

    def run():
        flat = {**model.params_for_well(ds), **auto}
        ri = run_inputs(ds.las_data.copy(), ds.ml_outputs, flat)
        flat["curve_mapping"] = ri.curve_mapping
        return run_pipeline(ri.data, ri.curve_mapping, flat, formation_tops=ds.formation_tops,
                            ml=ri.ml), ri

    (measured, m_summary), _ = run()                              # fill applied but not in use
    ml_service.set_input(model, ds, "NPHI", model_id)
    (filled, f_summary), ri = run()
    assert ri.curve_mapping["NPHI"] == "NPHI_FILLED" and ds.curve_mapping["NPHI"] == "NPHI"
    # The estimates are those of the well with the imputed samples removed.
    assert m_summary["rw_source"] == "auto"
    assert f_summary["rw"] == m_summary["rw"]
    well = "(well)"
    for key in ("rho_shale", "dt_shale", "nphi_shale"):
        assert f_summary["param_sources"][well][key] == m_summary["param_sources"][well][key]
    # ...while the porosity on the gap is computed on the filled curve and flagged.
    assert measured["PHIN"].iloc[GAP].isna().all() and filled["PHIN"].iloc[GAP].notna().all()
    assert (filled["ML_INPUT_FLAG"].iloc[GAP] == 1).all()
    assert (filled["ML_INPUT_FLAG"].drop(filled.index[GAP]) == 0).all()
    n_gap = GAP.stop - GAP.start
    assert f_summary["ml"]["inputs"]["NPHI"]["n_imputed"] == n_gap
    masked = f_summary["ml"]["masked"]
    assert masked["shale_point"] == n_gap and masked["auto_rw"] == n_gap
    assert "the automatic Rw" in codes(f_summary)["ML_ESTIMATOR_MASKED"]["text"]


def test_no_gas_flag_on_imputed_samples():
    # A fill far below the density porosity would be a crossover on every gap sample.
    model, ds, model_id = filled_model("gas_all_sw_models", offset=-0.5)
    ml_service.set_input(model, ds, "NPHI", model_id)
    (res, summary), _ = run_model_well(model, ds)
    assert (res["GAS_FLAG"].iloc[GAP] == 0).all()
    assert res["GAS_FLAG"].sum() > 0                               # measured samples still flag
    assert summary["ml"]["masked"]["gas_flag"] == GAP.stop - GAP.start
    assert "the gas flag" in codes(summary)["ML_INDICATOR_SKIPPED"]["text"]


def test_gas_flag_unchanged_outside_the_gap():
    model, ds, model_id = filled_model("gas_all_sw_models", offset=-0.5)
    (before, _), _ = run_model_well(model, ds)
    ml_service.set_input(model, ds, "NPHI", model_id)
    (after, _), _ = run_model_well(model, ds)
    keep = np.ones(len(after), dtype=bool)
    keep[GAP] = False
    assert np.array_equal(after["GAS_FLAG"].to_numpy()[keep], before["GAS_FLAG"].to_numpy()[keep])


@pytest.mark.parametrize("case, column, key", [
    ("lrlc_pyrite", "VPYR", "pyrite"),
    ("lrlc_screening", "LRLC_FLAG", "screening"),
])
def test_lrlc_detections_are_not_evaluated_on_imputed_samples(case, column, key):
    model, ds, model_id = filled_model(case, ctype="RHOB")
    ml_service.set_input(model, ds, "RHOB", model_id)
    (res, summary), _ = run_model_well(model, ds)
    assert summary["ml"]["masked"][key] == GAP.stop - GAP.start
    gap = res[column].iloc[GAP]
    if column == "VPYR":
        assert gap.isna().all() or (gap.fillna(0) == 0).all()
    assert codes(summary)["ML_INDICATOR_SKIPPED"]["severity"] == "info"


def test_monte_carlo_base_case_equals_the_run_with_a_fill():
    from modules import uncertainty as U
    from tests.test_uncertainty import assert_parity
    model, ds, model_id = filled_model("gas_all_sw_models", offset=0.02)
    ml_service.set_input(model, ds, "NPHI", model_id)
    _, snap = run_model_well(model, ds)
    fw = U.freeze_well("w", "w", snap.data, snap.curve_mapping, snap.params, snap.formation_tops,
                       ml=snap.ml)
    assert_parity(fw)
    assert any("NPHI" in item for item in U.ml_not_varied([fw]))


def test_readers_of_the_last_run_leave_imputed_rows_out():
    from modules.ml.inputs import measured_only, modelled_rows
    from services.lrlc_service import LrlcService
    model, ds, model_id = filled_model("lrlc_laminated", ctype="RHOB")
    (plain, _), _ = run_model_well(model, ds)
    assert modelled_rows(plain) is None
    assert measured_only(plain, plain["PHIT"].to_numpy()) is not None
    ml_service.set_input(model, ds, "RHOB", model_id)
    (ds.results, ds.summary), _ = run_model_well(model, ds)
    mask = modelled_rows(ds.results)
    assert mask.sum() == GAP.stop - GAP.start
    assert ds.results["PHIT"].iloc[GAP].notna().all()             # computed and flagged...
    _, _, phit, _ = LrlcService._log_arrays(ds)
    assert np.isnan(phit[GAP]).all()                              # ...but not read by a proposal
    assert np.isfinite(np.delete(phit, np.arange(GAP.start, GAP.stop))).any()


# --------------------------------------------------------------------------- #
# A modelled GR or RT does not calibrate the estimators that read it
# --------------------------------------------------------------------------- #
def _run_with_fill(target, rows, mutate=None, **params):
    from modules.ml.workflow import MLRequest, apply_model, train
    from modules.pipeline import run_pipeline
    from services import ml_service
    from services.analysis_service import snapshot_well
    from tests.ml_synth import make_log, model_with_well, wells3

    trained = train(MLRequest(task="impute", target=target), wells3(core=False)).model
    frame, _ = make_log(77)
    frame.loc[rows[0]:rows[1], target] = np.nan
    model, ds = model_with_well(frame)
    for key, value in params.items():
        setattr(model, key, value)
    ml_service.register_model(model, trained)
    result = apply_model(trained, ml_service.well_input(model, ds), None)
    if mutate is not None:
        mutate(result.frame, f"{target}_ML")
    ml_service.store_output(model, ds, result)
    ml_service.set_input(model, ds, target, trained.spec.model_id)
    snap = snapshot_well(model, ds)
    return run_pipeline(snap.data, snap.curve_mapping, snap.params, ml=snap.ml), frame


def test_gr_baseline_ignores_modelled_gr():
    """An absurd modelled GR must not move GRmin / GRmax: they come from measured samples."""
    def absurd(frame, column):
        frame[column] = np.where(np.isfinite(frame[column]), 900.0, np.nan)

    (_, summary), frame = _run_with_fill("GR", (300, 499), absurd)
    measured = frame["GR"].dropna()
    assert summary["gr_max"] < 200 and summary["gr_max"] <= measured.max()
    assert summary["ml"]["masked"]["gr_baseline"] == 200
    texts = " ".join(i["text"] for i in summary["issues"] if i["code"] == "ML_ESTIMATOR_MASKED")
    assert "the GR baseline (200)" in texts


def test_auto_rsh_ignores_samples_with_a_modelled_input():
    def absurd(frame, column):
        frame[column] = np.where(np.isfinite(frame[column]), 5000.0, np.nan)

    (_, with_fill), frame = _run_with_fill("RT", (0, 1199), absurd, rsh_mode="auto")
    # Every RT sample is modelled: no shale sample is left, so no auto Rsh from modelled values.
    assert with_fill["rsh_source"] != "auto"
    assert with_fill["ml"]["masked"]["auto_rsh"] == len(frame)


def test_invasion_step_leaves_a_modelled_rt_unchanged():
    """The invasion fit models a tool response: on a modelled RT sample it does not run."""
    from modules.pipeline import run_pipeline
    from tests.golden.cases import build_case

    data, mapping, params, _ = build_case("lrlc_invasion")
    params = dict(params)
    resolved = params["lrlc"]["resolved"]
    resolved["default"] = {**resolved["default"], "rt_steps": ["invasion"], "rt_fallback": "nan"}
    base, _ = run_pipeline(data.copy(), dict(mapping), dict(params))
    changed = np.flatnonzero(np.isfinite(base["RT_INV"]) & ~np.isclose(base["RT_INV"], data["RT"]))
    assert len(changed) > 20                                   # the step does change RT here
    rows = changed[:20]
    measured = data["RT"].to_numpy(dtype=float)
    filled = data.copy()
    hole = measured.copy()
    hole[rows] = np.nan
    filled["RT"] = hole
    flag = np.zeros(len(data), dtype=int)
    flag[rows] = 1
    filled["RT_ML"] = np.where(flag > 0, measured, np.nan)     # the "model" returns the old value
    filled["RT_ML_FLAG"] = flag
    filled["RT_FILLED"] = measured
    ml_mapping = {**mapping, "RT": "RT_FILLED"}
    ml_params = {**params, "curve_mapping": ml_mapping,
                 "ml": {"inputs": {"RT": {"model_id": "abc123", "available": True, "apply": "x"}}}}
    out, summary = run_pipeline(filled, ml_mapping, ml_params)
    assert np.allclose(out["RT_SW"].to_numpy()[rows], measured[rows])      # passed through
    assert not np.allclose(base["RT_SW"].to_numpy()[rows], measured[rows])
    assert summary["ml"]["masked"]["rt_tool_steps"] == 20
    texts = " ".join(i["text"] for i in summary["issues"] if i["code"] == "ML_INDICATOR_SKIPPED")
    assert "the Rt deconvolution and invasion steps (20)" in texts
