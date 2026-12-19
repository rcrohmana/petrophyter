"""Blind test: the user's test wells score the model; they never train it."""
import dataclasses

import numpy as np
import pytest

from modules.ml.features import FeatureSpec
from modules.ml.validation import BLIND, heldout_importance
from modules.ml.workflow import (
    NO_TEST_WELL, MLRequest, TrainingBlocked, blind_validation_set, build_set, train)
from tests.ml_synth import make_well, wells3


def _request(**kw):
    base = dict(task="impute", target="NPHI", family="ridge", scheme=BLIND, blind_wells=("W3",))
    base.update(kw)
    return MLRequest(**base)


@pytest.fixture(scope="module")
def wells():
    return wells3(core=False)


def test_test_wells_never_train_the_model(wells):
    result = train(_request(), wells)
    spec = result.model.spec
    assert spec.training_wells == ["W1", "W2"] and set(result.dataset.wells) == {"W1", "W2"}
    assert spec.validation["scheme"] == BLIND and spec.validation["blind_wells"] == ["W3"]
    # The same model as one trained on W1 and W2 alone: the test well changes only the score.
    alone = train(MLRequest(task="impute", target="NPHI", family="ridge"), wells[:2])
    assert spec.model_id == alone.model.spec.model_id
    X = result.dataset.X.to_numpy(dtype=float)[:50]
    assert np.allclose(result.model.estimator.predict(X), alone.model.estimator.predict(X))


def test_score_baselines_and_plots_come_from_the_test_wells_only(wells):
    result = train(_request(blind_wells=("W2", "W3")), wells)
    card = result.model.spec.card
    assert card["scheme"] == BLIND and card["folds"] == ["W2", "W3"]
    assert set(card["metrics_by_well"]) == {"W2", "W3"}
    assert card["metrics_by_well"]["W3"]["n"] == 1200 and card["metrics_pooled"]["n"] == 2400
    assert set(card["baselines"]["mean"]["by_well"]) == {"W2", "W3"}
    assert set(result.cv.predictions["well"]) == {"W2", "W3"}
    assert card["n_train"] == 1200 and set(card["rows_by_well"]) == {"W1"}
    assert len(result.validation_set) == 3600 and len(result.folds) == 2


def test_other_schemes_ignore_test_wells(wells):
    lowo = train(_request(scheme=None), wells).model.spec
    assert lowo.validation["scheme"] == "lowo" and "blind_wells" not in lowo.validation
    assert lowo.training_wells == ["W1", "W2", "W3"]
    assert len(build_set(_request(scheme="lowo"), wells)) == 3600


def test_blocked_without_a_test_well_that_can_be_scored(wells):
    with pytest.raises(TrainingBlocked) as none:
        train(_request(blind_wells=()), wells)
    assert none.value.reasons == [NO_TEST_WELL]
    bare = dataclasses.replace(wells[2], curve_mapping={**wells[2].curve_mapping, "DT": "None"})
    with pytest.raises(TrainingBlocked) as lacks:
        train(_request(), [wells[0], wells[1], bare])
    assert "lacks DT" in lacks.value.reasons[0]


def test_an_unscorable_test_well_is_named_and_the_others_still_score(wells):
    bare = dataclasses.replace(wells[2], curve_mapping={**wells[2].curve_mapping, "DT": "None"})
    extra = make_well("W4", seed=31, core=False)
    result = train(_request(blind_wells=("W3", "W4", "W9")), [wells[0], wells[1], bare, extra])
    card = result.model.spec.card
    assert list(card["metrics_by_well"]) == ["W4"]
    assert any("W3 cannot be scored: it lacks DT" in n for n in card["blind_notes"])
    assert any("W9 is not in the project" in n for n in card["blind_notes"])


def test_weak_model_warning_is_judged_on_the_test_well(wells):
    """A model that only knows the mean cannot beat the mean on the test well: said so."""
    spec = FeatureSpec(curves=("GR",))
    noise = dataclasses.replace(wells[2], data=wells[2].data.assign(
        NPHI=np.random.default_rng(3).uniform(0.05, 0.45, len(wells[2].data))))
    card = train(_request(feature_spec=spec, family="knn"), [wells[0], wells[1], noise]).model.spec.card
    assert any(w.startswith("does not beat") for w in card["warnings"])


def test_feature_importance_uses_the_test_wells(wells):
    result = train(_request(), wells)
    s = result.model.spec
    values = heldout_importance(result.validation_set, s.family, s.params, s.random_state,
                                folds=result.folds)
    assert set(values) == set(s.features) and max(values.values()) > 0


def test_retrain_request_restores_the_test_wells(wells):
    from services import ml_service
    from tests.ml_synth import model_with_wells
    model = model_with_wells(3)
    inputs = ml_service.well_inputs(model)
    keys = [w.key for w in inputs]
    trained = train(_request(blind_wells=(keys[2],)), inputs).model
    ml_service.register_model(model, trained)
    spec = ml_service.spec_of(model, trained.spec.model_id)
    again = ml_service.request_from_spec(model, spec)
    assert again.scheme == BLIND and again.blind_wells == (keys[2],)
    assert ml_service.all_wells(spec) == keys and ml_service.missing_wells(model, spec) == []
    redo = train(again, ml_service.well_inputs(model, ml_service.all_wells(spec))).model.spec
    assert redo.model_id == spec.model_id and redo.card["metrics_pooled"] == spec.card["metrics_pooled"]
