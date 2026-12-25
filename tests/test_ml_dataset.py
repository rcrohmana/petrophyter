"""Training-set assembly: matcher, exclusions, feature rules, fingerprint, gates."""
import dataclasses

import numpy as np
import pandas as pd
import pytest

from modules.core_handler import CoreDataHandler
from modules.ml.dataset import (
    FIT_SCOPE_BLOCK, TVD_NOTE, build_imputation_set, build_perm_set, build_rocktype_set,
    check_gates, match_core_to_log)
from modules.ml.features import (
    FeatureSpec, domain_of_applicability, dominant_out_of_domain, in_domain, plan_features)
from tests.ml_synth import label_wells, make_well, wells3

SPEC = FeatureSpec()


@pytest.mark.parametrize("seed", [1, 2, 3, 4])
def test_matcher_equals_core_handler(seed):
    rng = np.random.default_rng(seed)
    depth = np.sort(rng.uniform(1000, 1100, 300))
    values = rng.normal(size=300)
    values[rng.choice(300, 40, replace=False)] = np.nan
    values[100:140] = np.nan                       # a log gap
    core = np.concatenate([rng.uniform(990, 1110, 80), depth[[5, 50, 99, 141]]])
    for dist in (0.5, 2.0):
        expected = CoreDataHandler().interpolate_log_to_core(depth, values, core, dist)
        got = match_core_to_log(depth, values, core, dist)
        assert np.array_equal(np.isnan(expected), np.isnan(got))
        assert np.allclose(expected[~np.isnan(expected)], got[~np.isnan(got)], rtol=0, atol=1e-12)


def test_matcher_core_beside_a_gap_is_nan():
    depth = np.arange(0.0, 20.0, 1.0)
    values = depth.copy()
    values[8:13] = np.nan
    got = match_core_to_log(depth, values, np.array([7.5, 9.0, 10.0, 13.5]), 2.0)
    assert np.isnan(got[1]) and np.isnan(got[2])
    assert got[3] == pytest.approx(13.5)
    assert np.isnan(got[0])                        # 7 above is near, 13 below is 5.5 ft away


def test_perm_set_excludes_and_counts():
    w = make_well("A", 1)
    k = w.core.k.copy()
    k[:3] = 0.0
    k[3] = np.nan
    phi = w.core.phi.copy()
    phi[4] = 0.9
    core = dataclasses.replace(w.core, k=k, phi=phi, load_excluded={"null_sentinel": 2})
    ts = build_perm_set([dataclasses.replace(w, core=core)], SPEC.curves, SPEC)
    assert ts.excluded["perm_not_positive"] == 3
    assert ts.excluded["no_perm"] == 1
    assert ts.excluded["phi_out_of_range"] == 1
    assert ts.excluded["load_null_sentinel"] == 2
    assert len(ts) == 60 - 5
    assert np.isfinite(ts.y).all() and (ts.y > -4).all()
    assert list(ts.X.columns) == ["GR", "RHOB", "NPHI", "DT"]


def test_tvd_core_is_listed_and_left_out():
    wells = [make_well("A", 1), make_well("B", 2, tvd=True)]
    ts = build_perm_set(wells, SPEC.curves, SPEC)
    assert ts.wells == ["A"]
    assert any(TVD_NOTE in n for n in ts.well_notes)


def test_absent_curve_is_dropped_for_the_whole_model():
    a = make_well("A", 1, extra={"CALI": lambda n: np.full(n, 8.5)})
    b = make_well("B", 2)
    spec = FeatureSpec(extra=("CALI",))
    ftypes, notes = plan_features([a, b], spec)
    assert "CALI" not in ftypes
    assert any("CALI absent in B: dropped" in n for n in notes)


def test_unit_mismatch_is_dropped_with_the_pair():
    a = make_well("A", 1, extra={"CALI": lambda n: np.full(n, 8.5)}, units={"CALI": "IN"})
    b = make_well("B", 2, extra={"CALI": lambda n: np.full(n, 216.0)}, units={"CALI": "MM"})
    ftypes, notes = plan_features([a, b], FeatureSpec(extra=("CALI",)))
    assert "CALI" not in ftypes
    assert any("different units" in n and "IN" in n and "MM" in n for n in notes)
    same = dataclasses.replace(b, units={"CALI": "in"})
    assert "CALI" in plan_features([a, same], FeatureSpec(extra=("CALI",)))[0]


def test_depth_zone_and_ml_outputs_are_never_features():
    w = make_well("A", 1)
    ftypes, notes = plan_features([w], FeatureSpec(extra=("DEPTH", "ZONE", "NPHI_ML")))
    assert ftypes == ("GR", "RHOB", "NPHI", "DT")
    assert sum("dropped" in n for n in notes) == 3


def test_rt_is_opt_in_and_marked():
    w = make_well("A", 1)
    assert not FeatureSpec().uses_rt
    spec = FeatureSpec(extra=("RT",))
    assert spec.uses_rt
    ts = build_perm_set([w], spec.curves, spec)
    assert "LOG10_RT" in ts.X.columns
    assert any("not independent of saturation" in n for n in ts.feature_notes)


def test_only_a_synthetic_feature_makes_a_display_model():
    from modules.ml.registry import is_display_only
    w = make_well("A", 1)
    res = pd.DataFrame({"DEPTH": w.data["DEPTH"], "PHIE": 0.2, "VSH": 0.3})
    w = dataclasses.replace(w, results=res)
    spec = FeatureSpec(derived=("PHIE",))
    ftypes, notes = plan_features([w], spec)
    assert "PHIE" in ftypes and any("out of date when the well's parameters change" in n
                                    for n in notes)
    # A derived feature, a GR target and an RT target may feed a run (with a stated risk).
    assert not is_display_only("perm", "PERM", ftypes, spec)
    assert not is_display_only("perm", "PERM", ("GR", "RHOB"), FeatureSpec())
    assert not is_display_only("impute", "RT", ("GR",), FeatureSpec())
    assert not is_display_only("impute", "GR", ("RHOB",), FeatureSpec())
    assert not is_display_only("impute", "NPHI", ("GR",), FeatureSpec())
    # The output of another model as a feature stays display only.
    assert is_display_only("impute", "NPHI", ("GR", "RHOB_FILLED"), FeatureSpec())
    assert is_display_only("impute", "PEF", ("GR",), FeatureSpec())


def test_curves_resolve_by_type_through_differing_mnemonics():
    a = make_well("A", 1)
    b = make_well("B", 2, names={"GR": "GRC", "RHOB": "ZDEN"})
    ts = build_imputation_set([a, b], "NPHI", SPEC.curves, SPEC)
    assert set(ts.wells) == {"A", "B"}
    assert list(ts.X.columns) == ["GR", "RHOB", "DT"]          # the target is dropped


def test_imputation_rows_need_target_and_features():
    w = make_well("A", 1)
    data = w.data.copy()
    data.loc[100:199, "NPHI"] = np.nan
    data.loc[300:309, "GR"] = np.nan
    ts = build_imputation_set([dataclasses.replace(w, data=data)], "NPHI", SPEC.curves, SPEC)
    assert len(ts) == 1200 - 100 - 10
    assert ts.excluded == {"target_missing": 100, "incomplete_features": 10}
    no_target = make_well("B", 2, names={"NPHI": "XX"})
    no_target = dataclasses.replace(no_target, curve_mapping={**no_target.curve_mapping, "NPHI": "None"})
    ts2 = build_imputation_set([w, no_target], "NPHI", SPEC.curves, SPEC)
    assert ts2.wells == ["A"] and any("no NPHI curve" in n for n in ts2.well_notes)


def test_fingerprint_is_stable_and_order_independent():
    wells = wells3()
    a = build_perm_set(wells, SPEC.curves, SPEC)
    b = build_perm_set(list(reversed(wells)), SPEC.curves, SPEC)
    assert a.fingerprint and a.fingerprint == b.fingerprint
    changed = dataclasses.replace(wells[0], core=dataclasses.replace(wells[0].core, k=wells[0].core.k * 1.01))
    assert build_perm_set([changed] + wells[1:], SPEC.curves, SPEC).fingerprint != a.fingerprint


def test_gates():
    wells = wells3()
    ts = build_perm_set(wells, SPEC.curves, SPEC)
    blockers, warns = check_gates(ts)
    assert not blockers and not warns
    small = build_perm_set([make_well("S", 5, n_plugs=20)], SPEC.curves, SPEC)
    assert any("at least 30" in b for b in check_gates(small)[0])
    imp = build_imputation_set([make_well("S", 5, n=300)], "NPHI", SPEC.curves, SPEC)
    assert any("at least 500" in b for b in check_gates(imp)[0])
    imp2 = build_imputation_set([make_well("S", 5, n=900)], "NPHI", SPEC.curves, SPEC)
    b2, w2 = check_gates(imp2)
    assert not b2 and len(w2) == 2


def test_rock_type_gates_and_fit_scope():
    wells = label_wells(wells3())
    ts = build_rocktype_set(wells, SPEC.curves, SPEC)
    assert sorted(pd.unique(ts.y)) == [1, 2, 3]
    assert check_gates(ts, {"fit_scope": "project"})[0] == []
    assert FIT_SCOPE_BLOCK in check_gates(ts, {"fit_scope": "well"})[0]
    assert FIT_SCOPE_BLOCK in check_gates(ts, {"fit_scope": "zone"})[0]
    assert any("rock typing is off" in b for b in check_gates(ts, None)[0])
    one = [dataclasses.replace(w, core_labels={"depth": w.core_labels["depth"],
                                                "rt": [1] * len(w.core_labels["rt"])}) for w in wells]
    assert any("one rock type only" in b for b in check_gates(build_rocktype_set(one, SPEC.curves, SPEC),
                                                               {"fit_scope": "project"})[0])


def test_domain_box():
    X = pd.DataFrame({"GR": np.linspace(20, 120, 1000), "RHOB": np.linspace(2.0, 2.6, 1000)})
    dom = domain_of_applicability(X)
    probe = np.array([[70, 2.3], [200, 2.3], [70, 1.5], [np.nan, 2.3]])
    assert in_domain(probe, dom).tolist() == [True, False, False, True]
    assert dominant_out_of_domain(np.array([[200, 2.3], [210, 2.3], [70, 1.5]]), dom).startswith("GR above")


def test_smoothing_is_optional_and_changes_features():
    w = make_well("A", 1)
    plain = build_perm_set([w], SPEC.curves, SPEC)
    smooth = build_perm_set([w], SPEC.curves, FeatureSpec(smooth_ft=4.0))
    assert len(plain) == len(smooth)
    assert not np.allclose(plain.X["GR"], smooth.X["GR"])
