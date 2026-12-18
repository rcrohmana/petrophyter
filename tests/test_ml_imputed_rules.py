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
