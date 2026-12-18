"""Every caller that pairs the parameters with the well's own frames works with a fill in use."""
import numpy as np

from modules.param_diff import ML_NAME, describe, param_changes
from services.analysis_service import AnalysisService
from services import ml_service
from tests.test_ml_imputed_rules import filled_model


def model_with_fill(case="mixed_depth_step", offset=0.08):
    model, ds, model_id = filled_model(case, offset=offset)
    before = model.params_for_well(ds)
    ml_service.set_input(model, ds, "NPHI", model_id)
    return model, ds, model_id, before


def test_the_well_frames_never_hold_an_ml_column():
    model, ds, _, _ = model_with_fill()
    assert not [c for c in ds.las_data.columns if "_ML" in c or c.endswith("_FILLED")]
    assert ds.curve_mapping["NPHI"] == "NPHI"
    assert model.params_for_well(ds)["curve_mapping"]["NPHI"] == "NPHI"


def test_rw_button_reads_measured_samples_and_says_so():
    model, ds, model_id, _ = model_with_fill()
    service = AnalysisService()
    with_fill = service.calculate_rw_rsh(model)
    ml_service.set_input(model, ds, "NPHI", None)
    without = service.calculate_rw_rsh(model)
    assert with_fill is not None and with_fill["rw"] == without["rw"]
    assert any("imputed input were left out" in w for w in with_fill["warnings"])
    assert not any("imputed" in w for w in without["warnings"])


def test_shale_point_button_reads_the_measured_curves():
    model, ds, model_id, _ = model_with_fill()
    service = AnalysisService()
    with_fill = service.calculate_shale_parameters(model)
    ml_service.set_input(model, ds, "NPHI", None)
    assert with_fill == service.calculate_shale_parameters(model)


def test_change_list_names_the_ml_inputs():
    model, ds, model_id, before = model_with_fill()
    changes = param_changes(before, model.params_for_well(ds))
    assert [c["name"] for c in changes] == [ML_NAME]
    assert changes[0]["revertible"] is False
    assert describe(changes[0]) == f"ML inputs: none → NPHI filled by model {model_id[:6]}"


def test_saturation_height_log_fit_leaves_imputed_samples_out():
    from services.shf_service import collect_log_samples
    from tests.ml_synth import run_model_well

    def samples(use_fill):
        model, ds, model_id = filled_model("shf_log_derived", offset=0.0)
        if use_fill:
            ml_service.set_input(model, ds, "NPHI", model_id)
        (ds.results, ds.summary), _ = run_model_well(model, ds)
        groups, report = collect_log_samples(model)
        return sum(len(g["sw"]) for g in groups.values()), report, ds

    n_measured, report_measured, _ = samples(False)
    n_filled, report, ds = samples(True)
    assert "ml_left_out" not in report_measured
    left_out = sum(report.get("ml_left_out", {}).values())
    flagged = (ds.results["ML_INPUT_FLAG"] > 0)
    assert flagged.any() and left_out > 0
    assert n_filled > 0 and n_measured > 0


def test_curve_mapping_page_shows_the_fill_read_only():
    from services.curve_details import curve_detail_rows, detail_cells, detail_tooltip
    model, ds, model_id, _ = model_with_fill()
    row = next(r for r in curve_detail_rows(ds) if r["type"] == "NPHI")
    assert row["curve"] == "NPHI"                                 # the measured curve
    assert detail_cells(row)[-1].endswith(f"gaps filled by model {model_id[:6]}")
    assert "Machine Learning tab" in detail_tooltip(row)
    other = next(r for r in curve_detail_rows(ds) if r["type"] == "RHOB")
    assert "ml_fill" not in other and "filled" not in detail_cells(other)[-1]
