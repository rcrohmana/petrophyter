"""PERM_ML as the primary permeability and in the saturation-height inversion."""
import copy

import numpy as np
import pytest

from models.app_model import AppModel
from tests.golden.cases import CASES, apply_to_model, build_case
from tests.ml_synth import inject_output, run_model_well


def case_model(name="defaults_whole_well"):
    data, mapping, params, tops = build_case(name)
    model = AppModel()
    model.las_data = data
    model.curve_mapping = mapping
    model.formation_tops = tops
    apply_to_model(model, name, params)
    return model, model._well


def perm_columns(ds, flag2=0):
    n = len(ds.las_data)
    k = np.geomspace(0.5, 800.0, n)
    flag = np.ones(n, dtype=int)
    flag[:flag2] = 2
    return {"PERM_ML": k, "PERM_ML_FLAG": flag}


def codes(summary):
    return {i["code"]: i for i in summary["issues"]}


def test_ml_is_the_primary_permeability_when_applied():
    model, ds = case_model()
    base_hash = model.well_params_hash(ds)
    inject_output(model, ds, "perm", perm_columns(ds, flag2=10))
    assert model.well_params_hash(ds) == base_hash            # applied, not selected: no change
    model.perm_primary = "ML"
    (results, summary), snap = run_model_well(model, ds)
    assert snap.params["ml"]["perm"]["available"]
    assert np.allclose(results["PERM_ML"], perm_columns(ds)["PERM_ML"])
    c = codes(summary)
    assert "PERM_PRIMARY_FALLBACK" not in c and "ML_PERM_USED" in c
    assert c["ML_PERM_OUT_OF_DOMAIN"]["severity"] == "info"
    assert summary["ml"]["perm"]["n_out_of_domain"] == 10
    # Flow units follow the primary permeability.
    model.perm_primary = "Timur"
    (timur, _), _ = run_model_well(model, ds)
    assert "PERM_ML" not in timur.columns
    assert not timur["FLOW_UNIT"].equals(results["FLOW_UNIT"])


def test_fallback_to_timur_without_an_output():
    model, ds = case_model()
    model.perm_primary = "ML"
    (results, summary), snap = run_model_well(model, ds)
    assert snap.params["ml"]["perm"]["available"] is False
    c = codes(summary)
    assert "Primary permeability 'ML' not used" in c["PERM_PRIMARY_FALLBACK"]["text"]
    model.perm_primary = "Timur"
    (timur, _), _ = run_model_well(model, ds)
    assert results["FLOW_UNIT"].equals(timur["FLOW_UNIT"])


@pytest.mark.parametrize("uses_rt", [False, True])
def test_saturation_height_takes_perm_ml_and_warns_only_with_rt(uses_rt):
    model, ds = case_model("shf_core_pc")
    (base, base_summary), _ = run_model_well(model, ds)
    assert "SHF_PERM_FROM_RT" in codes(base_summary)          # Timur comes from the resistivity Sw
    inject_output(model, ds, "perm", perm_columns(ds), uses_rt=uses_rt)
    model.perm_primary = "ML"
    (results, summary), _ = run_model_well(model, ds)
    assert summary["shf"]["perm_source"] == "PERM_ML"
    assert not np.allclose(results["SW_SHF"].fillna(0), base["SW_SHF"].fillna(0))
    c = codes(summary)
    if uses_rt:
        assert "whose model uses the resistivity curve" in c["SHF_PERM_FROM_RT"]["text"]
    else:
        assert "SHF_PERM_FROM_RT" not in c


def test_explicit_shf_source_hands_the_column_over():
    model, ds = case_model("shf_core_pc")
    inject_output(model, ds, "perm", perm_columns(ds))
    model.project.shf["perm_source"] = "PERM_ML"
    (results, summary), snap = run_model_well(model, ds)
    assert snap.params["ml"]["perm"]["available"] and "PERM_ML" in results.columns
    assert summary["shf"]["perm_source"] == "PERM_ML"
    assert "ML_PERM_USED" not in codes(summary)               # it is not the primary permeability


def test_monte_carlo_base_case_equals_the_run():
    from modules import uncertainty as U
    from tests.test_uncertainty import assert_parity
    model, ds = case_model("shf_core_pc")
    inject_output(model, ds, "perm", perm_columns(ds))
    model.perm_primary = "ML"
    _, snap = run_model_well(model, ds)
    fw = U.freeze_well("w", "w", snap.data, snap.curve_mapping, snap.params, snap.formation_tops,
                       ml=snap.ml)
    assert_parity(fw)
    assert U.ml_not_varied([fw]) == ("ML permeability",)
    assert "ML permeability" in U.not_varied_text(ml=U.ml_not_varied([fw]))


def test_the_ml_choice_is_enabled_only_with_an_applied_model(qtbot):
    from services.ml_service import perm_output_available
    from ui.widgets.parameter_groups import PermParamsGroup
    widget = PermParamsGroup()
    qtbot.addWidget(widget)
    item = widget.primary_combo.model().item(widget.primary_combo.findData("ML"))
    assert item is not None and not item.isEnabled()
    model, ds = case_model()
    assert not perm_output_available(model, ds)
    inject_output(model, ds, "perm", perm_columns(ds))
    assert perm_output_available(model, ds)
    widget.set_ml_perm_available(True)
    assert item.isEnabled()
    ds.data_version += 1                                         # the well's data changed
    assert not perm_output_available(model, ds)
