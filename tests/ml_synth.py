"""Synthetic wells for the ML tests: logs with a known porosity-permeability relation and core plugs."""
import numpy as np
import pandas as pd

from modules.ml.dataset import WellInput
from modules.rock_typing import CoreInput


def make_log(seed, n=1200, top=5000.0, step=0.5, names=None, gr_shift=0.0):
    """A log frame with autocorrelated curves. ``names`` renames the standard mnemonics."""
    rng = np.random.default_rng(seed)
    depth = top + step * np.arange(n)
    walk = np.cumsum(rng.normal(0, 1, n))
    walk = (walk - walk.min()) / (walk.max() - walk.min() + 1e-9)
    vsh = np.clip(0.15 + 0.6 * walk + rng.normal(0, 0.03, n), 0, 1)
    phi = np.clip(0.30 - 0.22 * vsh + rng.normal(0, 0.01, n), 0.02, 0.36)
    gr = 25 + 110 * vsh + rng.normal(0, 3, n) + gr_shift
    rhob = 2.65 - phi * 1.65 + 0.05 * vsh + rng.normal(0, 0.01, n)
    nphi = phi + 0.25 * vsh + rng.normal(0, 0.01, n)
    dt = 55 + 130 * phi + 20 * vsh + rng.normal(0, 1.0, n)
    rt = 10 ** (0.2 + 1.5 * (1 - vsh) + rng.normal(0, 0.05, n))
    frame = pd.DataFrame({"DEPTH": depth, "GR": gr, "RHOB": rhob, "NPHI": nphi, "DT": dt, "RT": rt})
    truth = pd.DataFrame({"phi": phi, "vsh": vsh,
                          "k": 10 ** (-1.5 + 14 * phi - 2.0 * vsh)})
    if names:
        frame = frame.rename(columns=names)
    return frame, truth


def mapping(names=None):
    names = names or {}
    return {t: names.get(t, t) for t in ("GR", "RHOB", "NPHI", "DT", "RT")} | {"TVD": "None"}


def make_core(key, frame, truth, seed, n_plugs=60, tvd=False, noise=0.15):
    rng = np.random.default_rng(seed + 1000)
    idx = np.sort(rng.choice(len(frame) - 2, size=n_plugs, replace=False)) + 1
    depth = frame["DEPTH"].to_numpy()[idx]
    k = truth["k"].to_numpy()[idx] * 10 ** rng.normal(0, noise, n_plugs)
    phi = truth["phi"].to_numpy()[idx]
    return CoreInput(well_key=key, well=key, depth_ft=depth.copy(), phi=phi.copy(), k=k.copy(),
                     zone=np.full(n_plugs, "UNZONED", dtype=object), depth_is_tvd=tvd)


def make_well(key, seed, n=1200, core=True, names=None, n_plugs=60, tvd=False, gr_shift=0.0,
              units=None, extra=None):
    frame, truth = make_log(seed, n=n, names=names, gr_shift=gr_shift)
    for col, values in (extra or {}).items():
        frame[col] = values(len(frame)) if callable(values) else values
    ci = make_core(key, frame, truth, seed, n_plugs, tvd) if core else None
    return WellInput(key=key, display_name=key, data=frame, curve_mapping=mapping(names),
                     aux_curves={}, core=ci, core_labels=None, results=None, zones=None,
                     units=units or {}, data_version=seed)


def with_labels(well, n_rt=3):
    """Rock-type labels 1..n from the terciles of the plugs' FZI-like quality (k / phi)."""
    ci = well.core
    q = np.log10(ci.k / ci.phi)
    return q, ci


def label_wells(wells, n_rt=3):
    """Give every well ``core_labels`` from pooled quantile boundaries of log10(k/phi)."""
    import dataclasses
    pooled = np.concatenate([np.log10(w.core.k / w.core.phi) for w in wells])
    bounds = np.quantile(pooled, np.linspace(0, 1, n_rt + 1)[1:-1])
    out = []
    for w in wells:
        q = np.log10(w.core.k / w.core.phi)
        rt = np.searchsorted(bounds, q) + 1
        out.append(dataclasses.replace(w, core_labels={"depth": [float(d) for d in w.core.depth_ft],
                                                        "rt": [int(v) for v in rt]}))
    return out


def wells3(core=True):
    return [make_well(f"W{i}", seed=10 + i, core=core) for i in (1, 2, 3)]


def model_with_well(frame, names=None):
    """An AppModel whose active well holds ``frame`` with the standard mapping."""
    from models.app_model import AppModel

    model = AppModel()
    model.las_data = frame
    model._well.curve_mapping = mapping(names)
    return model, model._well


def inject_output(model, ds, task, columns, target="", uses_rt=False, model_id=None,
                  features=("GR", "RHOB", "NPHI", "DT"), card=None):
    """Put a fixed prediction on ``ds`` as if a registered model had been applied (no sklearn).

    ``columns`` is ``{column: array}`` on the rows of ``ds.las_data``. Returns the model id.
    """
    from types import SimpleNamespace

    from modules.ml.features import FeatureSpec, resolved_mnemonics
    from modules.ml.inputs import apply_record_hash
    from modules.ml.workflow import DEFAULT_APPLY

    prefix = {"impute": target, "perm": "PERM", "rocktype": "ROCK_TYPE"}[task]
    model_id = model_id or f"{task[:4]}{prefix.lower()[:4]}0001"[:12].ljust(12, "0")
    features = [f for f in features if f != target]
    spec = {"model_id": model_id, "task": task, "target": target or prefix, "family": "hgb",
            "features": list(features), "feature_spec": FeatureSpec().to_dict(),
            "uses_rt": bool(uses_rt), "display_only": False, "training_wells": [],
            "inputs_hash": model._rock_types_content_hash() if task == "rocktype" else "",
            "card": card or {"scheme": "lowo"}}
    model.project.ml["specs"][model_id] = spec
    shim = SimpleNamespace(data=ds.las_data, curve_mapping=ds.curve_mapping, results=None,
                           aux_curves={}, ml_outputs=None)
    mnemonics = resolved_mnemonics(shim, features, FeatureSpec())
    out = ds.ml_outputs
    if out is None:
        out = pd.DataFrame({"DEPTH": ds.las_data["DEPTH"].to_numpy()})
    for name, values in columns.items():
        out[name] = np.asarray(values)
    ds.ml_outputs = out
    ds.ml_applied = {**(ds.ml_applied or {}), prefix: {
        "model_id": model_id, "apply": apply_record_hash(model_id, DEFAULT_APPLY, mnemonics),
        "options": dict(DEFAULT_APPLY), "mnemonics": mnemonics, "data_version": ds.data_version,
        "columns": list(columns), "display_only": False}}
    return model_id


def run_model_well(model, ds, capture=None):
    """Run the pipeline for ``ds`` exactly as the worker does (snapshot, then run)."""
    from modules.pipeline import run_pipeline
    from services.analysis_service import snapshot_well

    snap = snapshot_well(model, ds)
    return run_pipeline(snap.data, snap.curve_mapping, snap.params,
                        formation_tops=snap.formation_tops, capture=capture, ml=snap.ml), snap


def model_with_wells(n=3, rows=1200, gap=None):
    """An AppModel holding ``n`` synthetic wells (keys ``WELL:1``...), logs only.

    ``gap`` is ``(well_number, first_row, last_row)``: the NPHI curve of that well is blanked there.
    """
    from models.app_model import AppModel
    from models.project import WellDataset

    model = AppModel()
    for i in range(1, n + 1):
        well = make_well(f"W{i}", seed=10 + i, n=rows, core=False)
        ds = WellDataset(key=f"WELL:{i}", display_name=f"W{i}")
        ds.las_data = well.data
        ds.curve_mapping = dict(well.curve_mapping)
        if gap and gap[0] == i:
            ds.las_data.loc[gap[1]:gap[2], "NPHI"] = np.nan
        model.project.add_well(ds, activate=(i == 1))
    return model
