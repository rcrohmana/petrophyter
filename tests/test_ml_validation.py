"""Grouped validation: folds, the purge gap, metrics, baselines."""
import numpy as np
import pandas as pd
import pytest

from modules.ml.dataset import TrainingSet, build_imputation_set, build_perm_set, build_rocktype_set
from modules.ml.features import FeatureSpec
from modules.ml.validation import (
    SINGLE_WELL_BANNER, TWO_FOLD_WARNING, classification_metrics, cross_validate, make_folds,
    masked_gap_test, regression_metrics)
from tests.ml_synth import label_wells, make_well, wells3

SPEC = FeatureSpec()


def test_lowo_never_shares_a_well():
    groups = np.repeat(["A", "B", "C"], [50, 30, 20])
    scheme, folds = make_folds(groups, np.arange(100.0))
    assert scheme == "lowo" and len(folds) == 3
    for f in folds:
        assert not set(groups[f.train]) & set(groups[f.test])
        assert len(f.train) + len(f.test) == 100


def test_group_kfold_only_from_eight_wells():
    groups = np.repeat([f"W{i}" for i in range(9)], 10)
    scheme, folds = make_folds(groups, np.arange(90.0), "group_kfold", k=5)
    assert scheme == "group_kfold" and len(folds) == 5
    for f in folds:
        assert not set(groups[f.train]) & set(groups[f.test])
    assert make_folds(np.repeat(["A", "B", "C"], 10), np.arange(30.0), "group_kfold")[0] == "lowo"


def test_single_well_blocks_are_contiguous_and_purged():
    depth = 1000 + 0.5 * np.arange(1000)
    rng = np.random.default_rng(0)
    order = rng.permutation(1000)
    scheme, folds = make_folds(np.full(1000, "A"), depth[order], "lowo", k=5, gap_ft=10.0)
    assert scheme == "block" and len(folds) == 5
    d = depth[order]
    for f in folds:
        lo, hi = d[f.test].min(), d[f.test].max()
        assert len(f.test) == 200
        assert ((d >= lo) & (d <= hi)).sum() == 200            # contiguous in depth
        assert np.all((d[f.train] < lo - 10.0) | (d[f.train] > hi + 10.0))


def test_random_split_would_inflate_r2_but_lowo_does_not():
    """The target is a well-specific random walk in depth and the feature only tells where in
    which well a sample sits. A random split scores high through depth neighbours; held-out
    wells show there is nothing to learn."""
    from sklearn.model_selection import KFold
    from sklearn.neighbors import KNeighborsRegressor
    rng = np.random.default_rng(3)
    X, y, g, d = [], [], [], []
    for w in range(4):
        depth = np.arange(600.0)
        X.append(depth + 10000.0 * w)
        y.append(np.cumsum(rng.normal(0, 1, 600)))
        g += [f"W{w}"] * 600
        d.append(depth)
    X, y, d = np.concatenate(X)[:, None], np.concatenate(y), np.concatenate(d)
    scores = []
    for tr, te in KFold(5, shuffle=True, random_state=0).split(X):
        m = KNeighborsRegressor(3).fit(X[tr], y[tr])
        scores.append(regression_metrics(y[te], m.predict(X[te]))["r2"])
    ts = TrainingSet(X=pd.DataFrame({"F": X[:, 0]}), y=pd.Series(y), groups=pd.Series(g, dtype=object),
                     depth=pd.Series(d), meta=pd.DataFrame({"zone": [None] * len(y), "source": "log"}),
                     features=("F",), task="impute", target="Y")
    cv = cross_validate(ts, "knn")
    assert np.mean(scores) > 0.9
    assert cv.headline["r2"]["median"] < 0.3


def test_metrics_per_well_baselines_and_headline():
    ts = build_perm_set(wells3(), SPEC.curves, SPEC)
    cv = cross_validate(ts, "hgb")
    assert cv.scheme == "lowo" and set(cv.metrics_by_fold) == {"W1", "W2", "W3"}
    for m in cv.metrics_by_fold.values():
        assert {"r2", "rmse", "mae", "bias", "spearman", "n", "within_2", "within_3", "within_10"} <= set(m)
    h = cv.headline["rmse"]
    assert h["min"] <= h["median"] <= h["max"]
    assert "mean" in cv.baselines
    assert cv.headline["rmse"]["median"] < cv.baselines["mean"]["headline"]["median"]
    assert len(cv.predictions) == len(ts)


def test_perm_baselines_from_results_and_does_not_beat_message():
    import dataclasses
    wells = []
    for w in wells3():
        k = 10 ** (-1.5 + 14 * (2.65 - w.data["RHOB"]) / 1.65)
        res = pd.DataFrame({"DEPTH": w.data["DEPTH"], "PERM_TIMUR": k, "PERM_WR": k * 3})
        wells.append(dataclasses.replace(w, results=res))
    ts = build_perm_set(wells, SPEC.curves, SPEC)
    cv = cross_validate(ts, "ridge", params={"alpha": 1e6})        # a deliberately weak model
    assert {"Timur", "Wyllie-Rose", "mean"} <= set(cv.baselines)
    assert any(w.startswith("does not beat") for w in cv.warnings)


def test_imputation_has_ridge_baseline_and_masked_gap():
    ts = build_imputation_set(wells3(core=False), "NPHI", SPEC.curves, SPEC)
    cv = cross_validate(ts, "hgb")
    assert "linear (Ridge)" in cv.baselines and "mean" in cv.baselines
    gaps = masked_gap_test(ts, "hgb")
    assert set(gaps) == {"W1", "W2", "W3"}
    assert all(m["rmse"] < 0.05 for m in gaps.values())
    assert gaps == masked_gap_test(ts, "hgb")                      # fixed random_state


def test_single_well_banner_and_two_fold_warning():
    one = build_perm_set([make_well("A", 1, n_plugs=120)], SPEC.curves, SPEC)
    cv = cross_validate(one, "ridge")
    assert cv.scheme == "block" and SINGLE_WELL_BANNER in cv.warnings
    two = build_perm_set(wells3()[:2], SPEC.curves, SPEC)
    assert TWO_FOLD_WARNING in cross_validate(two, "ridge").warnings


def test_classifier_metrics_and_baselines():
    ts = build_rocktype_set(label_wells(wells3()), SPEC.curves, SPEC)
    cv = cross_validate(ts, "hgb")
    m = cv.metrics_pooled
    assert np.array(m["confusion"]).sum() == len(ts)
    assert 0 <= m["balanced_accuracy"] <= 1 and 0 <= m["macro_f1"] <= 1
    assert np.isfinite(m["log_loss"])
    assert "majority class" in cv.baselines
    assert cv.headline["macro_f1"]["median"] > cv.baselines["majority class"]["headline"]["median"]


def test_classification_metrics_values():
    m = classification_metrics([1, 1, 2, 2, 3, 3], [1, 2, 2, 2, 3, 1], classes=[1, 2, 3])
    assert m["confusion"] == [[1, 1, 0], [0, 2, 0], [1, 0, 1]]
    assert m["recall"] == {"1": 0.5, "2": 1.0, "3": 0.5}
    assert m["accuracy"] == pytest.approx(4 / 6)
    assert m["balanced_accuracy"] == pytest.approx(2 / 3)


def test_regression_metrics_values():
    m = regression_metrics([1.0, 2.0, 3.0], [1.0, 2.0, 4.0], log10_target=True)
    assert m["rmse"] == pytest.approx(np.sqrt(1 / 3)) and m["bias"] == pytest.approx(1 / 3)
    assert m["within_2"] == pytest.approx(2 / 3) and m["within_10"] == 1.0
