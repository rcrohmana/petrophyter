"""ML service: the training and prediction workers, the busy flag and the writes to the model."""

import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import threading

import numpy as np
import pytest

from modules.ml.features import FeatureSpec
from modules.ml.models import Cancelled
from modules.ml.workflow import MLRequest
from services import ml_service as svc
from services.ml_service import MLService
from tests.ml_synth import model_with_wells

WAIT = 60000
GAP = (3, 100, 299)


def _request(**kw):
    base = dict(task="impute", target="NPHI", family="ridge", feature_spec=FeatureSpec())
    base.update(kw)
    return MLRequest(**base)


@pytest.fixture()
def model():
    return model_with_wells(3, gap=GAP)


@pytest.fixture()
def service(qtbot):
    s = MLService()
    yield s
    s.cancel()
    s.wait(5000)


def _train(qtbot, service, model, request=None):
    with qtbot.waitSignal(service.trained, timeout=WAIT) as blocker:
        service.train(request or _request(), svc.well_inputs(model))
    return blocker.args[1]


def test_train_register_predict_store_output(qtbot, service, model):
    result = _train(qtbot, service, model)
    spec = result.model.spec
    # Training shows a result first: nothing is in the project yet.
    assert model.project.ml_models == {} and model.project.ml["specs"] == {}
    assert svc.register_model(model, result.model) == spec.model_id
    assert svc.status_of(model, spec.model_id) == "Trained"
    assert model.dirty and spec.training_wells == ["WELL:1", "WELL:2", "WELL:3"]

    ds = model.project.get("WELL:3")
    before = ds.las_data.copy()
    with qtbot.waitSignal(service.predicted, timeout=WAIT) as blocker:
        service.predict(result.model, svc.well_inputs(model, ["WELL:3"]), {"mode": "fill"})
    results = blocker.args[1]
    assert [r.well_key for r in results] == ["WELL:3"]
    svc.store_output(model, ds, results[0])
    out = ds.ml_outputs
    filled = np.isfinite(out["NPHI_ML"].to_numpy())
    assert filled.sum() == GAP[2] - GAP[1] + 1 and filled[GAP[1]:GAP[2] + 1].all()
    assert set(out.columns) >= {"DEPTH", "NPHI_ML", "NPHI_ML_FLAG"}
    assert ds.las_data.equals(before)                      # the measured data is not touched
    assert svc.can_feed_run(model, ds, spec.model_id, "NPHI")
    assert model.project.ml["specs"][spec.model_id]["apply"]["wells"] == ["WELL:3"]


def test_snapshot_is_detached_from_the_model(model):
    ds = model.project.get("WELL:1")
    snap = svc.well_inputs(model, ["WELL:1"])[0]
    ds.las_data.loc[:, "NPHI"] = 0.0
    assert snap.data["NPHI"].max() > 0.0
    assert snap.key == "WELL:1" and snap.params_hash == model.well_params_hash(ds)


def test_blocked_training_fails_with_the_reason(qtbot, service):
    small = model_with_wells(1, rows=120)
    with qtbot.waitSignal(service.failed, timeout=WAIT) as blocker:
        service.train(_request(), svc.well_inputs(small))
    assert "at least 500" in blocker.args[1]
    assert not service.is_busy() and small.project.ml_models == {}


def test_unexpected_error_surfaces_a_message(qtbot, service, model, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("boom")

    monkeypatch.setattr(svc, "train", boom)
    with qtbot.waitSignal(service.failed, timeout=WAIT) as blocker:
        service.train(_request(), svc.well_inputs(model))
    assert blocker.args[1] == "Training failed: boom"


def test_cancel_leaves_no_model(qtbot, service, model, monkeypatch):
    started = threading.Event()

    def slow(request, wells, cancel=None, progress=None):
        started.set()
        while not cancel():
            threading.Event().wait(0.005)
        raise Cancelled()

    monkeypatch.setattr(svc, "train", slow)
    with qtbot.waitSignal(service.cancelled, timeout=WAIT):
        service.train(_request(), svc.well_inputs(model))
        assert started.wait(5)
        service.cancel()
    assert not service.is_busy()
    assert model.project.ml_models == {} and model.project.ml["specs"] == {}


def test_busy_flag_and_one_task_at_a_time(qtbot, service, model, monkeypatch):
    release = threading.Event()
    real = svc.train

    def gated(request, wells, cancel=None, progress=None):
        release.wait(10)
        return real(request, wells, cancel, progress)

    monkeypatch.setattr(svc, "train", gated)
    flags = []
    service.busy_changed.connect(flags.append)
    assert not service.is_busy()
    with qtbot.waitSignal(service.trained, timeout=WAIT):
        service.train(_request(), svc.well_inputs(model))
        assert service.is_busy() and flags == [True]
        with pytest.raises(RuntimeError):
            service.train(_request(), svc.well_inputs(model))
        release.set()
    assert not service.is_busy() and flags == [True, False]


def test_retrain_reproduces_the_model(qtbot, service, model):
    first = _train(qtbot, service, model).model
    svc.register_model(model, first)
    spec = svc.spec_of(model, first.spec.model_id)
    assert svc.missing_wells(model, spec) == []
    again = _train(qtbot, service, model, svc.request_from_spec(model, spec)).model
    diff = svc.retrain_diff(spec, again.spec)
    assert diff["reproduced"] and again.spec.model_id == spec.model_id
    assert svc.adopt_retrained(model, spec.model_id, again) == spec.model_id


def test_discard_resets_the_settings_that_use_the_model(qtbot, service, model):
    result = _train(qtbot, service, model)
    mid = svc.register_model(model, result.model)
    ds = model.project.get("WELL:3")
    with qtbot.waitSignal(service.predicted, timeout=WAIT) as blocker:
        service.predict(result.model, svc.well_inputs(model, ["WELL:3"]), {"mode": "fill"})
    svc.store_output(model, ds, blocker.args[1][0])
    svc.set_input(model, ds, "NPHI", mid)
    assert svc.settings_referring(model, mid) == ["W3: filled NPHI used in the analysis"]
    svc.discard_model(model, mid)
    assert not ds.ml_inputs
    assert ds.ml_outputs is None or "NPHI_ML" not in ds.ml_outputs.columns
    assert not ds.ml_applied
    assert mid not in model.project.ml["specs"] and mid not in model.project.ml_models
