"""Session 3.0: ML specs and well inputs round-trip, weights never do (P4 spec 11.3)."""

import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from modules.ml.config import merge_ml, ml_defaults
from services.session_service import (
    SessionService, is_project_session, is_v2_session, session_version_for)
from tests.test_session_v2 import three_wells, _save, _restore  # noqa: F401

SPEC = {"model_id": "abc123def456", "task": "perm", "target": "PERM", "family": "hgb"}
FORBIDDEN = ("ml_models", "ml_outputs", "ml_applied")


def _keys(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            yield from _keys(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _keys(v)


def test_no_ml_keeps_2x_and_writes_nothing(three_wells, tmp_path):  # noqa: F811
    model, keys = three_wells
    assert SessionService.SESSION_VERSION == "2.11"
    _, saved = _save(model, tmp_path)
    assert saved["_session_version"] == session_version_for(model) == "2.1"
    assert "ml" not in saved
    assert all("ml_inputs" not in w for w in saved["wells"])


def test_spec_makes_3_0_and_round_trips(three_wells, tmp_path):  # noqa: F811
    model, keys = three_wells
    model.project.ml["specs"][SPEC["model_id"]] = dict(SPEC)
    model.project.ml["settings"]["rock_type_propagation"] = {"mode": "ml", "model_id": SPEC["model_id"]}
    path, saved = _save(model, tmp_path)
    assert saved["_session_version"] == "2.11"
    assert saved["ml"]["specs"] == [SPEC]
    assert all("ml_inputs" not in w for w in saved["wells"])
    fresh, notes, data = _restore(path)
    assert notes == []
    assert fresh.project.ml["specs"] == {SPEC["model_id"]: SPEC}
    assert fresh.project.ml["settings"]["rock_type_propagation"] == {
        "mode": "ml", "model_id": SPEC["model_id"]}
    assert fresh.project.ml_models == {}
    assert fresh.project.keys() == keys


def test_specs_sorted_for_stable_file(three_wells, tmp_path):  # noqa: F811
    model, _ = three_wells
    for mid in ("zzz000000000", "aaa000000000", "mmm000000000"):
        model.project.ml["specs"][mid] = {**SPEC, "model_id": mid}
    _, saved = _save(model, tmp_path)
    assert [s["model_id"] for s in saved["ml"]["specs"]] == [
        "aaa000000000", "mmm000000000", "zzz000000000"]


def test_well_inputs_only_makes_3_0_and_round_trips(three_wells, tmp_path):  # noqa: F811
    model, keys = three_wells
    model.project.get(keys[0]).ml_inputs = {"NPHI": {"model_id": "abc123def456"}}
    path, saved = _save(model, tmp_path)
    assert saved["_session_version"] == "2.11"
    assert saved["wells"][0]["ml_inputs"] == {"NPHI": {"model_id": "abc123def456"}}
    assert all("ml_inputs" not in w for w in saved["wells"][1:])
    fresh, _, _ = _restore(path)
    assert fresh.project.get(keys[0]).ml_inputs == {"NPHI": {"model_id": "abc123def456"}}
    assert fresh.project.get(keys[1]).ml_inputs == {}


def test_no_weights_serialised(three_wells, tmp_path):  # noqa: F811
    model, keys = three_wells
    model.project.ml["specs"][SPEC["model_id"]] = dict(SPEC)
    model.project.ml_models[SPEC["model_id"]] = object()
    ds = model.project.get(keys[0])
    ds.ml_inputs = {"NPHI": {"model_id": SPEC["model_id"]}}
    ds.ml_applied = {"NPHI": {"model_id": SPEC["model_id"]}}
    path, saved = _save(model, tmp_path)
    assert not set(_keys(saved)) & set(FORBIDDEN)
    text = open(path, encoding="utf-8").read().lower()
    assert "pickle" not in text and "base64" not in text and "object at 0x" not in text
    fresh, _, _ = _restore(path)
    assert fresh.project.ml_models == {}


def test_missing_block_loads_as_defaults(three_wells, tmp_path):  # noqa: F811
    model, _ = three_wells
    path, _ = _save(model, tmp_path)
    fresh, _, data = _restore(path)
    assert "ml" not in data
    assert fresh.project.ml == ml_defaults()


def test_merge_ml_drops_unknown_and_bad_types():
    merged = merge_ml({"junk": 1, "specs": [SPEC, {"model_id": 5}, "x", {"task": "perm"}],
                       "settings": {"rock_type_propagation": {"mode": "bogus", "model_id": 3}, "x": 1}})
    assert list(merged) == ["specs", "settings"]
    assert merged["specs"] == {SPEC["model_id"]: SPEC}
    assert merged["settings"] == ml_defaults()["settings"]
    assert merge_ml("nope") == ml_defaults() and merge_ml(None) == ml_defaults()
    assert merge_ml({"specs": 7, "settings": []}) == ml_defaults()


def test_3_0_file_restores_wells_through_project_path(three_wells, tmp_path):  # noqa: F811
    model, keys = three_wells
    model.project.ml["specs"][SPEC["model_id"]] = dict(SPEC)
    path, saved = _save(model, tmp_path)
    assert saved["_session_version"] == "2.11"
    svc = SessionService()
    data = svc.load_session(path)
    assert data is not None and svc.last_notice == ""
    assert is_project_session(data)
    assert "_las_filename" not in data
    fresh, notes, _ = _restore(path)
    assert fresh.project.keys() == keys


def test_project_session_majors():
    assert not is_project_session({"_session_version": "1.9"})
    assert not is_project_session({})
    assert is_project_session({"_session_version": "2.9"})
    assert is_project_session({"_session_version": "2.11"})


def test_newer_major_refused_and_minor_noticed(tmp_path):
    svc = SessionService()
    four = tmp_path / "four.json"
    four.write_text(json.dumps({"_session_version": "3.0", "rw": 0.1}))
    assert svc.load_session(str(four)) is None and "newer Petrophyter" in svc.last_error
    three_one = tmp_path / "t31.json"
    three_one.write_text(json.dumps({"_session_version": "2.12", "wells": []}))
    assert svc.load_session(str(three_one)) is not None and svc.last_notice
    for v in ("1.0", "2.0", "2.9", "2.11"):
        f = tmp_path / f"v{v}.json"
        f.write_text(json.dumps({"_session_version": v, "rw": 0.1}))
        assert svc.load_session(str(f)) is not None and svc.last_notice == ""


def test_v2_aliases_still_importable():
    from services.session_service import _is_v2
    assert is_v2_session is is_project_session and _is_v2 is is_project_session
