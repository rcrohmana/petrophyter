"""Fit of n to a reference Sw: recovery with each Sw model, refusals, core Sw column, page, fixed Rw."""

import copy
import io
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pandas as pd
import pytest

from models.app_model import AppModel
from models.project import WellDataset
from modules.core_handler import CoreDataHandler
from modules.lrlc.n_fit import fit_n
from modules.pipeline import WELL_SOURCES_KEY, run_pipeline
from modules.shf import BASIS_CORE, BASIS_LOG
from services import lrlc_service as svc
from tests.golden.cases import FULL_MAPPING, fixture_frame
from tests.test_lrlc_l3_tab import enable, make_synth_well, window  # noqa: F401
from tests.test_shf_tab import _fit_dict


def archie(n_true=1.8, size=60, seed=4, noise=0.0, lo=0.15, hi=0.9):
    """(sw_at, reference) of clean samples whose true Sw spreads over lo..hi."""
    rng = np.random.default_rng(seed)
    sw = rng.uniform(lo, hi, size)
    phi = rng.uniform(0.1, 0.3, size)
    rt = 0.05 / (phi ** 2 * sw ** n_true) * np.exp(rng.normal(0, noise, size))
    ref = sw + rng.normal(0, noise, size)
    return lambda n: np.clip((0.05 / (rt * phi ** 2)) ** (1 / n), 0, 1), ref


# ---- the fit -------------------------------------------------------------------------------
@pytest.mark.parametrize("n_true", [1.4, 1.8, 2.0, 2.6])
def test_noise_free_recovery(n_true):
    r = fit_n(*archie(n_true))
    assert r.apply_allowed and r.n == pytest.approx(n_true, abs=1e-3) and r.rmse < 1e-3
    assert bool(r.notes) is not (1.5 <= n_true <= 3.0)


@pytest.mark.parametrize("seed", range(6))
def test_recovery_with_noise(seed):
    r = fit_n(*archie(1.8, size=200, seed=seed, noise=0.02))
    assert r.n == pytest.approx(1.8, abs=0.02) and 0 < r.se < 0.02


def test_outliers_are_held_back():
    sw_at, ref = archie(1.8, size=100, noise=0.01)
    ref[:5] = 0.95
    assert fit_n(sw_at, ref).n == pytest.approx(1.8, abs=0.05)


def test_refusals():
    sw_at, ref = archie(size=7)
    r = fit_n(sw_at, ref)
    assert r.status == "too few samples" and "8 are needed" in r.message and not r.apply_allowed
    r = fit_n(*archie(size=40, lo=0.4, hi=0.55))
    assert r.status == "narrow Sw range" and "0.2" in r.message
    sw_at, ref = archie(size=40)
    r = fit_n(lambda n: np.full(40, 0.5), ref)
    assert r.status == "no solution" and r.n is None
    r = fit_n(sw_at, np.clip(ref * 0.01, 0.001, None) + np.linspace(0, 0.25, 40) * 0)
    assert not r.apply_allowed
    ref[:3] = np.nan
    assert fit_n(sw_at, ref).excluded["no_reference"] == 3


# ---- the core column -----------------------------------------------------------------------
def read(text, **kw):
    h = CoreDataHandler()
    assert h.read_core_from_buffer(io.StringIO(text), separator="\t", depth_unit="FT", **kw)
    return h


def test_core_sw_column_percent_fraction_and_bad_values():
    h = read("Depth\tPorosity\tSw (%)\n1000\t0.2\t35\n1001\t0.2\t-5\n1002\t0.2\t60\n1003\t0.2\t250\n")
    assert h.columns_detected["sw"] == "Sw (%)"
    assert np.allclose(h.data["CORE_SW"], [0.35, np.nan, 0.6, np.nan], equal_nan=True)
    assert any("out of range" in n for n in h.notes)
    h = read("Well\tDepth\tPorosity\tWater Saturation\nA\t1000\t0.2\t0.4\nB\t1000\t0.2\t55\n")
    assert [list(p.data["CORE_SW"]) for p in h.split_by_well().values()] == [[0.4], [0.55]]
    h = read("Depth\tPorosity\tSwirr\n1000\t0.2\t0.4\n")
    assert "CORE_SW" not in h.data.columns and "sw" not in h.columns_detected
    h = read("Depth\tPorosity\tS\n1000\t0.2\t0.4\n", columns={"sw": "S"})
    assert list(h.data["CORE_SW"]) == [0.4]


# ---- through the service -------------------------------------------------------------------
def run(model, ds):
    ds.results, ds.summary = run_pipeline(ds.las_data.copy(), dict(ds.curve_mapping), model.params_for_well(ds))
    ds.calculated, ds.stale = True, False


def make_well(method="Archie", n_true=1.8, count=80, noise=0.0, model=None):
    """A well whose core Sw is the Sw of its own model at ``n_true``; the last run uses n = 2."""
    model = model or AppModel()
    model.sw_methods, model.sw_primary_method = [method], method
    ds = WellDataset(key="WELL:N", display_name="N")
    ds.las_data = fixture_frame("sample_log_data")
    ds.curve_mapping = dict(FULL_MAPPING)
    model.project.add_well(ds, activate=True)
    rw = 0.4 if method in ("Waxman-Smits", "Dual-Water") else 0.05      # spreads the total Sw
    model.set_entry("rw", "manual", rw, scope="well", well=ds)
    model.set_entry("n", "manual", n_true, scope="well", well=ds)
    run(model, ds)
    col = {"Waxman-Smits": "SWT_WS", "Dual-Water": "SWT_DW"}.get(method, "SW")
    sw = ds.results[col].to_numpy(dtype=float)
    rows = np.flatnonzero((sw > 0.02) & (sw < 0.98))
    rows = rows[np.linspace(0, len(rows) - 1, min(count, len(rows))).astype(int)]
    ref = sw[rows] + np.random.default_rng(1).normal(0, noise, len(rows))
    core = CoreDataHandler()
    frame = pd.DataFrame({"Depth": ds.results["DEPTH"].to_numpy()[rows] + 0.05, "Porosity": 0.2, "Sw": ref})
    assert core.read_core_from_buffer(io.StringIO(frame.to_csv(sep="\t", index=False)), separator="\t",
                                      depth_unit="FT")
    ds.core_data = core
    model.set_entry("n", "manual", 2.0, scope="well", well=ds)
    run(model, ds)
    return model, ds


@pytest.mark.parametrize("method", ["Archie", "Indonesian", "Simandoux", "Waxman-Smits", "Dual-Water"])
def test_core_fit_recovers_n_with_every_model(method):
    model, ds = make_well(method)
    before = copy.deepcopy(ds.overrides)
    prop = svc.n_fit_proposal(model, ds)
    assert prop.ok, (prop.reason, prop.fit)
    assert prop.fit.n == pytest.approx(1.8, abs=0.005) and prop.n_current == 2.0
    assert prop.model_name == method and ds.overrides == before
    assert any("total Sw" in t for t in prop.notes) is (method in ("Waxman-Smits", "Dual-Water"))


def test_apply_reaches_the_run_and_the_pickett_table():
    model, ds = make_well(noise=0.01)
    prop = svc.n_fit_proposal(model, ds)
    assert prop.fit.n == pytest.approx(1.8, abs=0.02)
    assert svc.apply_n_fit(model, ds, None, prop.fit)
    run(model, ds)
    entry = ds.summary["param_sources"][WELL_SOURCES_KEY]["n"]      # what the Pickett plot reads
    assert entry["value"] == round(prop.fit.n, 3)
    assert svc.n_fit_proposal(model, ds).n_current == entry["value"]
    assert not svc.apply_n_fit(model, ds, None, None)


def test_service_refusals():
    model, ds = make_well()
    ds.stale = True
    assert "out of date" in svc.n_fit_proposal(model, ds).reason
    ds.stale = False
    assert "no saturation-height" in svc.n_fit_proposal(model, ds, source="shf").reason
    core, ds.core_data = ds.core_data, None
    assert "no water saturation" in svc.n_fit_proposal(model, ds).reason
    ds.core_data = core
    core.data = core.data.iloc[:5]
    prop = svc.n_fit_proposal(model, ds)
    assert prop.fit.status == "too few samples" and not prop.ok
    ds.results = None
    assert svc.n_fit_proposal(model, ds).status == "no_results"


def test_an_n_model_from_vsh_is_refused():
    model, ds = make_well()
    svc.LrlcService.apply_remediation(model, "well", None, {"mn_mode": "curve", "n_model": "vsh",
                                                            "n_coef": [1.8, 0.5]}, ds)
    run(model, ds)
    assert "constant n" in svc.n_fit_proposal(model, ds).reason


@pytest.mark.parametrize("basis", [BASIS_CORE, BASIS_LOG])
def test_saturation_height_reference(basis):
    model, ds = make_well()
    model.project.shf["enabled"] = True
    model.project.shf["fits"] = {"All": _fit_dict(basis)}
    bottom = float(ds.las_data["DEPTH"].max())
    ds.shf_contacts = {"datum": "TVD", "kb_ft": None,
                       "default": {"fwl": bottom + 50.0, "fluid": "oil", "water_density": None}, "zones": {}}
    run(model, ds)
    if "SW_SHF" not in ds.results or not np.isfinite(ds.results["SW_SHF"]).any():
        pytest.fail(f"no SW_SHF: {[i['text'] for i in ds.summary['issues']]}")
    prop = svc.n_fit_proposal(model, ds, source="shf")
    if basis == BASIS_LOG:
        assert "circular" in prop.reason and prop.fit is None
    else:
        assert prop.status == "fit" and prop.fit.n_used > 8
        assert any("not fully independent" in t for t in prop.notes)     # PERM_TIMUR reads the log Sw


# ---- the page ------------------------------------------------------------------------------
def test_the_page_fits_and_applies(window, qtbot):  # noqa: F811
    model, ds = make_well(model=window.model)
    form = enable(window, qtbot).remediation_form
    assert form.n_fit_button.isEnabled() and not form.n_apply_button.isEnabled()
    form.n_fit_button.click()
    assert "n 1.8" in form.n_fit_status.text() and form.n_apply_button.isEnabled()
    with qtbot.waitSignal(form.stale_requested, timeout=500):
        form.n_apply_button.click()
    assert model.params_for_well(ds)["n"] == pytest.approx(1.8, abs=0.005)
    assert not form.n_apply_button.isEnabled() and "Run the analysis" in form.n_fit_status.text()


def test_fix_rw_is_offered_for_an_automatic_rw_only(window, qtbot):  # noqa: F811
    ds = make_synth_well(window, rw_mode="auto")
    form = enable(window, qtbot).remediation_form
    assert form.mn_fix_rw_button.isHidden()
    form.mn_fit_button.click()
    assert not form.mn_fix_rw_button.isHidden() and "0.05" in form.mn_fix_rw_button.text()
    coef = list(form._mn_proposal.fit.coef)
    with qtbot.waitSignal(form.stale_requested, timeout=500):
        form.mn_fix_rw_button.click()
    p = window.model.params_for_well(ds)
    assert p["rw_mode"] == "manual" and p["rw"] == pytest.approx(0.05)
    assert form.mn_fix_rw_button.isHidden() and form._mn_proposal.fit.coef == coef
