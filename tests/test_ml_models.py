"""Model families, reproducibility, flags, the forest size cap, training and applying."""
import dataclasses
import pickle

import numpy as np
import pandas as pd
import pytest

from modules.ml import FLAG_NONE, FLAG_OK, FLAG_REDUCED
from modules.ml.features import FeatureSpec, domain_of_applicability
from modules.ml.models import Cancelled, families_for, fit, make_estimator, predict
from modules.ml.workflow import MLRequest, TrainingBlocked, apply_model, train
from tests.ml_synth import label_wells, make_well, wells3


def _xy(n=400, seed=0):
    rng = np.random.default_rng(seed)
    X = rng.normal(size=(n, 3))
    return X, X[:, 0] * 2 - X[:, 1] + rng.normal(0, 0.1, n)


@pytest.mark.parametrize("family", ["hgb", "rf", "ridge", "knn"])
def test_regressors_fit_predict_and_reproduce(family):
    X, y = _xy()
    a = fit(make_estimator(family, "perm", None, 7), X, y).predict(X)
    b = fit(make_estimator(family, "perm", None, 7), X, y).predict(X)
    assert np.array_equal(a, b)
    assert np.corrcoef(a, y)[0, 1] > 0.9


@pytest.mark.parametrize("family", families_for("rocktype"))
def test_classifiers_proba_rows_sum_to_one(family):
    X, y = _xy()
    labels = np.digitize(y, np.quantile(y, [0.33, 0.66])) + 1
    est = fit(make_estimator(family, "rocktype", None, 7), X, labels)
    p = est.predict_proba(X)
    assert np.allclose(p.sum(axis=1), 1.0)
    assert "ridge" not in families_for("rocktype")
    with pytest.raises(ValueError):
        make_estimator("ridge", "rocktype")


def test_default_forest_stays_small():
    X, y = _xy(3000)
    est = fit(make_estimator("rf", "perm"), X, y)
    assert len(pickle.dumps(est)) < 10 * 1024 * 1024
    assert est.n_jobs == 1


def test_forest_cancel_between_chunks():
    X, y = _xy(500)
    calls = {"n": 0}

    def cancel():
        calls["n"] += 1
        return calls["n"] > 2
    with pytest.raises(Cancelled):
        fit(make_estimator("rf", "perm"), X, y, cancel)


def test_nan_policy_and_domain_flags():
    X, y = _xy()
    dom = domain_of_applicability(pd.DataFrame(X, columns=list("abc")))
    est = fit(make_estimator("hgb", "perm"), X, y)
    probe = np.array([[0.0, 0.0, 0.0], [50.0, 0.0, 0.0], [np.nan, 0.0, 0.0], [np.nan] * 3])
    r = predict(est, probe, dom, "hgb", "perm")
    assert r["flag"].tolist() == [FLAG_OK, FLAG_REDUCED, FLAG_NONE, FLAG_NONE]
    assert np.isnan(r["value"][2]) and r["n_incomplete"] == 2
    r2 = predict(est, probe, dom, "hgb", "perm", allow_missing=True)
    assert r2["flag"].tolist() == [FLAG_OK, FLAG_REDUCED, FLAG_REDUCED, FLAG_NONE]
    ridge = fit(make_estimator("ridge", "perm"), X, y)
    assert predict(ridge, probe, dom, "ridge", "perm", allow_missing=True)["flag"][2] == FLAG_NONE


def test_train_perm_end_to_end_and_model_id_is_stable():
    wells = wells3()
    req = MLRequest(task="perm")
    a, b = train(req, wells), train(req, list(reversed(wells)))
    assert a.model.spec.model_id == b.model.spec.model_id and len(a.model.spec.model_id) == 12
    spec = a.model.spec
    assert spec.features == ["GR", "RHOB", "NPHI", "DT"] and not spec.uses_rt and not spec.display_only
    assert spec.card["scheme"] == "lowo" and spec.card["n_train"] == 180
    assert spec.card["metrics_pooled"] == b.model.spec.card["metrics_pooled"]
    assert spec.to_dict() == type(spec).from_dict(spec.to_dict()).to_dict()
    assert train(MLRequest(task="perm", random_state=1), wells).model.spec.model_id != spec.model_id


def test_train_blocked_by_gate():
    with pytest.raises(TrainingBlocked) as e:
        train(MLRequest(task="perm"), [make_well("A", 1, n_plugs=12)])
    assert any("at least 30" in r for r in e.value.reasons)


def test_apply_imputation_fill_and_everywhere():
    wells = wells3(core=False)
    model = train(MLRequest(task="impute", target="NPHI"), wells).model
    target = make_well("T", 99, core=False)
    data = target.data.copy()
    truth = data["NPHI"].to_numpy().copy()
    data.loc[200:399, "NPHI"] = np.nan
    target = dataclasses.replace(target, data=data)
    r = apply_model(model, target)
    out = r.frame
    gap = np.zeros(len(data), bool); gap[200:400] = True
    assert np.isnan(out["NPHI_ML"][~gap]).all() and (out["NPHI_ML_FLAG"][~gap] == 0).all()
    assert np.isfinite(out["NPHI_ML"][gap]).all() and (out["NPHI_ML_FLAG"][gap] > 0).all()
    assert np.sqrt(np.mean((out["NPHI_ML"][gap] - truth[gap]) ** 2)) < 0.04
    assert r.stats["n_predicted"] == 200 and not r.record["display_only"]
    assert np.array_equal(target.data["NPHI"].isna(), gap)            # measured data untouched
    qc = apply_model(model, target, {"mode": "everywhere"})
    assert np.isfinite(qc.frame["NPHI_ML"]).all()
    assert (qc.frame["NPHI_ML_FLAG"][~gap] == 0).all() and qc.record["display_only"]
    assert qc.record["apply"] != r.record["apply"]
    assert apply_model(model, target).record["apply"] == r.record["apply"]


def test_apply_perm_clips_and_classifier_outputs():
    wells = wells3()
    perm = train(MLRequest(task="perm"), wells).model
    r = apply_model(perm, wells[0])
    k = r.frame["PERM_ML"].to_numpy()
    assert np.nanmin(k) >= 0.001 and np.nanmax(k) <= 50000 and np.isfinite(k).all()
    labelled = label_wells(wells)
    clf = train(MLRequest(task="rocktype", rock_types={"fit_scope": "project", "sets": {}}), labelled).model
    c = apply_model(clf, labelled[0])
    assert set(pd.unique(c.frame["ROCK_TYPE_ML"])) <= {1, 2, 3}
    p = c.frame["ROCK_TYPE_ML_P"].to_numpy()
    assert ((p >= 0) & (p <= 1)).all()
    low = p < 0.60
    assert (c.frame["ROCK_TYPE_ML_FLAG"].to_numpy()[low] == FLAG_REDUCED).all()
    strict = apply_model(clf, labelled[0], {"proba_threshold": 0.99})
    assert (strict.frame["ROCK_TYPE_ML_FLAG"] == 2).sum() >= (c.frame["ROCK_TYPE_ML_FLAG"] == 2).sum()
    assert clf.spec.inputs_hash and clf.spec.card["classes"] == [1, 2, 3]


def test_apply_well_without_a_feature_predicts_nothing():
    model = train(MLRequest(task="perm"), wells3()).model
    w = make_well("X", 50)
    w = dataclasses.replace(w, curve_mapping={**w.curve_mapping, "DT": "None"})
    r = apply_model(model, w)
    assert r.stats["n_predicted"] == 0 and r.stats["n_incomplete"] == len(w.data)
