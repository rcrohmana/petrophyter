"""Deep curves that are already vertically enhanced: detection, the mark, the guard, the run warning."""

import copy
import os
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from modules.lrlc.array_curves import detect_enhanced, enhanced_text
from modules.lrlc.chain import STEPS
from modules.lrlc.guard import evaluate_guard
from modules.param_scopes import params_hash
from modules.pipeline import run_pipeline
from services.lrlc_service import LrlcService
from services.session_service import session_version_for
from tests.golden.cases import build_case
from tests.test_lrlc_l3_session import _restore, _save
from tests.test_session_v2 import three_wells  # noqa: F401

FEET = {"O": 1.0, "T": 2.0, "F": 4.0}
DIAMETERS = ("10", "20", "30", "60", "90")
KNOWN = ([(f"{p}{r}{d}", FEET[r]) for p in ("A", "AH", "AS", "HI", "TBI") for r in "OTF"
          for d in DIAMETERS + ("RT",)]
         + [(f"R{r}{d}", FEET[r]) for r in "OTF" for d in DIAMETERS + ("12",)]
         + [(f"H{r}12", FEET[r]) for r in "OT"]
         + [(f"M{f}R{d}", float(f)) for f in "124" for d in "12369X"]
         + [("HDRS", None), ("HMRS", None)])


@pytest.mark.parametrize("name, feet", KNOWN)
def test_every_listed_mnemonic(name, feet):
    found = detect_enhanced(name)
    assert found is not None and found.curve == name and found.resolution_ft == feet
    assert detect_enhanced(name.lower()) is not None


@pytest.mark.parametrize("name", [
    "RT", "ILD", "RILD", "ILM", "LLD", "LLS", "RLA5", "RLA3", "RD", "RS", "RXO", "MSFL", "RT_HRLT", "RESD",
    "P40H", "A40H", "ATR", "AT", "AT95", "M2R5", "M3R9", "M0R9", "RT1", "RO", "HRLD", "DT", "RHOB", "", None])
def test_other_curves_are_not_matched(name):
    assert detect_enhanced(name, "Deep resistivity", ["Dual induction", "GR", "HRLT"]) is None


def test_repeated_mnemonics_description_and_header():
    assert detect_enhanced("AT90:2").resolution_ft == 2.0 and detect_enhanced("AT90_1") is not None
    by_text = detect_enhanced("DEEP", "Array Induction Two Foot Resistivity A90")
    assert by_text.resolution_ft == 2.0 and "description" in by_text.why
    assert detect_enhanced("DEEP", "HDIL deep resistivity").resolution_ft is None
    assert "header" in detect_enhanced("RT", "", ["AIT-H"]).why
    assert detect_enhanced("LLD", "", ["AIT-H"]) is None         # the name says another tool
    assert detect_enhanced("RT", "wait time", ["HIT", "PLATFORM"]) is None


def test_the_text_names_the_curve_and_the_remedy():
    text = enhanced_text(detect_enhanced("AF90").as_dict())
    assert "AF90" in text and "the 4 ft array preset" in text and "leave the step off" in text
    assert "stated resolution" in enhanced_text(detect_enhanced("HDRS").as_dict())


# ---- guard: the four states ----------------------------------------------------------------
@pytest.mark.parametrize("marked, enabled, kept, code", [
    (False, True, True, None), (False, False, True, None),
    (True, True, False, "LRLC_GUARD_BLOCKED"), (True, False, True, "LRLC_GUARD_WARNED")])
def test_guard_states(marked, enabled, kept, code):
    spec = STEPS["decon"]
    res = evaluate_guard("A", [spec], None, zone_states={"A": {"classified": True, "laminated": False}},
                         guard_settings={"enabled": enabled}, rt_ve_marked=marked)
    assert (spec in res.specs_kept) is kept
    codes = [i[0] for i in res.issues if i[0] in ("LRLC_GUARD_BLOCKED", "LRLC_GUARD_WARNED")]
    assert codes == ([code] if code else [])
    if code:
        assert "RT is marked vertically enhanced" in res.issues[0][1]


# ---- through the pipeline ------------------------------------------------------------------
def decon_run(found=None, marked=False, guard=True):
    data, mapping, params, _ = build_case("lrlc_decon")
    params = copy.deepcopy(params)
    lrlc, rt = params["lrlc"], mapping.get("RT", "RT")
    lrlc["guard"] = {**lrlc.get("guard", {}), "enabled": guard}
    if found:
        lrlc["rt_enhanced"] = found
    if marked:
        lrlc["curves"]["RT_VE"] = rt
    return run_pipeline(data.copy(), mapping, params)


def codes(summary):
    return [i["code"] for i in summary["issues"]]


def test_the_run_warns_and_keeps_its_result():
    base, s0 = decon_run()
    assert "LRLC_DECON_ENHANCED_RT" not in codes(s0)
    r, s = decon_run(detect_enhanced("AT90").as_dict())
    assert codes(s).count("LRLC_DECON_ENHANCED_RT") == 1
    issue = next(i for i in s["issues"] if i["code"] == "LRLC_DECON_ENHANCED_RT")
    assert issue["severity"] == "warning" and "AT90" in issue["text"]
    assert r.equals(base)


def test_the_mark_drops_the_step_and_the_warning():
    r, s = decon_run(detect_enhanced("AT90").as_dict(), marked=True)
    assert "RT_DECON" not in r.columns or r["RT_DECON"].isna().all()
    assert "LRLC_GUARD_BLOCKED" in codes(s) and "LRLC_DECON_ENHANCED_RT" not in codes(s)
    assert "guard_dropped_enhanced" in {z["status"] for z in s["lrlc"]["decon"]["zones"]}
    r, s = decon_run(detect_enhanced("AT90").as_dict(), marked=True, guard=False)
    assert r["RT_DECON"].notna().any()
    assert "LRLC_GUARD_WARNED" in codes(s) and "LRLC_DECON_ENHANCED_RT" not in codes(s)


# ---- model and session ---------------------------------------------------------------------
def test_detection_reads_the_file_and_stays_out_of_the_hash(three_wells):  # noqa: F811
    model, keys = three_wells
    ds = model.project.get(keys[0])
    ds.curve_mapping["RT"] = "RT"
    parser = SimpleNamespace(curve_info={"RT": {"description": "Array Induction Two Foot Rt"}}, las=None)
    ds.las_parser = SimpleNamespace(curve_info={}, las=None)
    assert model.enhanced_rt(ds) is None
    before = model.well_params_hash(ds)
    ds.las_parser = parser
    assert model.enhanced_rt(ds)["resolution_ft"] == 2.0
    assert model._lrlc_params(ds)["rt_enhanced"]["curve"] == "RT"
    assert model.well_params_hash(ds) == before
    p = {"lrlc": {"rt_enhanced": 1, "a": 2}}
    assert params_hash(p) == params_hash({"lrlc": {"a": 2}}) and "rt_enhanced" in p["lrlc"]
    ds.las_parser = SimpleNamespace(curve_info={}, las=SimpleNamespace(
        params=[SimpleNamespace(value="AIT-H", descr="Tool")]))
    assert "header" in model.enhanced_rt(ds)["why"]


def test_the_mark_round_trips_as_2_12(three_wells, tmp_path):  # noqa: F811
    model, keys = three_wells
    ds = model.project.get(keys[2])
    ds.curve_mapping["RT"] = "RT"
    before, version = model.well_params_hash(ds), session_version_for(model)
    assert LrlcService.set_rt_marker(model, ds, "RT_VE", True)
    assert session_version_for(model) == "2.12" and model.well_params_hash(ds) != before
    path, saved = _save(model, tmp_path)
    assert saved["_session_version"] == "2.12"
    fresh = _restore(path)[0]
    assert fresh.project.get(keys[2]).lrlc_curves == {"RT_VE": "RT"}
    assert LrlcService.set_rt_marker(model, ds, "RT_VE", False)
    assert session_version_for(model) == version and model.well_params_hash(ds) == before
