"""What a run reports about the ML columns it consumed: ``summary["ml"]`` and the run issues.

Pure: no Qt, no scikit-learn. Called once per run, only when the run has an ``ml`` block.
"""

from __future__ import annotations

from typing import Dict, Optional

import numpy as np
import pandas as pd

from modules.ml.inputs import active_inputs, filled_types, flag_name

# Consumers that leave imputed samples out (well-level estimators) and that are not evaluated
# there (direct detections); the keys are the ones the pipeline records.
ESTIMATOR_LABELS = {
    "shale_point": "the shale-point estimate", "auto_rw": "the automatic Rw",
    "auto_rsh": "the automatic Rsh", "gr_baseline": "the GR baseline",
    "swirr": "the Swirr estimate", "ts_endpoints": "the Thomas-Stieber end points",
    "core_calibration": "the core calibration",
}
DETECTION_LABELS = {
    "gas_flag": "the gas flag", "pyrite": "the pyrite volume", "elastic": "the elastic flag",
    "screening": "the low-resistivity screening",
    "rt_tool_steps": "the Rt deconvolution and invasion steps",
}

OUT_OF_DOMAIN_WARN = 0.25
LOW_CONFIDENCE_WARN = 0.25


def _short(model_id) -> str:
    return str(model_id or "")[:6]


def _pct(n, total) -> str:
    return f"{100.0 * n / total:.1f}%" if total else "0%"


def ml_run_summary(p, data: pd.DataFrame, results: pd.DataFrame, masked: Optional[Dict[str, int]],
                   warnings) -> dict:
    """``summary["ml"]`` for one run, adding the ``ML_*`` issues to ``warnings``."""
    block = p.get("ml") or {}
    out: dict = {}
    n_total = int(len(data))
    pay = (np.asarray(results["NET_PAY_FLAG"]).astype(bool) if "NET_PAY_FLAG" in results.columns
           else np.zeros(n_total, dtype=bool))
    weak = {str(k): list(v) for k, v in (block.get("weak") or {}).items()}

    requested = {t: e for t, e in (block.get("inputs") or {}).items() if isinstance(e, dict)}
    used = filled_types(data, p)
    inputs = {}
    for ctype, entry in requested.items():
        if ctype not in used:
            warnings.add("ML_INPUT_UNAVAILABLE",
                         f"{ctype}: the filled curve of model {_short(entry.get('model_id'))} is "
                         "not available (the model needs retraining, was not applied to this well, "
                         "or its output is stale); the measured curve was used alone.")
            inputs[ctype] = {"model_id": entry.get("model_id"), "available": False}
            continue
        flag = pd.to_numeric(data[flag_name(ctype)], errors="coerce").fillna(0).to_numpy().astype(int)
        imputed = flag > 0
        n_imp, n_pay_imp = int(imputed.sum()), int((imputed & pay).sum())
        n_out = int((flag == 2).sum())
        inputs[ctype] = {"model_id": entry.get("model_id"), "available": True,
                         "n_imputed": n_imp, "n_total": n_total,
                         "imputed_in_net_pay": n_pay_imp, "net_pay_samples": int(pay.sum()),
                         "out_of_domain": n_out}
        warnings.add(
            "ML_INPUT_USED",
            f"{ctype} is imputed on {n_imp} of {n_total} samples ({_pct(n_imp, n_total)}) and on "
            f"{n_pay_imp} of {int(pay.sum())} net-pay samples (model {_short(entry.get('model_id'))}).",
            severity="warning" if n_pay_imp else "info")
        if n_out:
            warnings.add(
                "ML_INPUT_OUT_OF_DOMAIN",
                f"{ctype}: {n_out} of {n_imp} imputed samples ({_pct(n_out, n_imp)}) are outside "
                "the training range of the model or were predicted with a missing feature.",
                severity="warning" if n_imp and n_out / n_imp >= OUT_OF_DOMAIN_WARN else "info")
    if inputs:
        out["inputs"] = inputs

    rt = block.get("rock_type")
    if isinstance(rt, dict):
        row = {"model_id": rt.get("model_id"), "available": bool(rt.get("available")),
               "n_ml": 0, "n_no_prediction": 0, "n_low_confidence": 0}
        if "ROCK_TYPE_SOURCE" in results.columns and "ROCK_TYPE_ML" in results.columns:
            source = np.asarray(results["ROCK_TYPE_SOURCE"], dtype=object)
            from_ml = source == "ml"
            flag = (pd.to_numeric(results["ROCK_TYPE_ML_FLAG"], errors="coerce").fillna(0).to_numpy()
                    if "ROCK_TYPE_ML_FLAG" in results.columns else np.zeros(len(results)))
            row.update(n_ml=int(from_ml.sum()), n_no_prediction=int((source == "log").sum()),
                       n_low_confidence=int((from_ml & (flag == 2)).sum()))
            warnings.add("ML_ROCK_TYPE_USED",
                         f"Rock types of {row['n_ml']} samples come from the classifier "
                         f"(model {_short(rt.get('model_id'))}); core labels still take precedence.")
            if row["n_no_prediction"]:
                warnings.add("ML_ROCK_TYPE_NO_PREDICTION",
                             f"{row['n_no_prediction']} eligible samples have no classifier label "
                             "(no complete feature vector) and keep the log class.")
            if row["n_low_confidence"]:
                share = row["n_low_confidence"] / row["n_ml"] if row["n_ml"] else 0.0
                warnings.add(
                    "ML_ROCK_TYPE_LOW_CONFIDENCE",
                    f"{row['n_low_confidence']} of {row['n_ml']} classifier labels in effect "
                    f"({_pct(row['n_low_confidence'], row['n_ml'])}) have a low score or lie "
                    "outside the training range.",
                    severity="warning" if share >= LOW_CONFIDENCE_WARN else "info")
        elif p.get("rock_typing_enabled") and p.get("rock_types"):
            row["available"] = False
            warnings.add("ML_ROCK_TYPE_UNAVAILABLE",
                         "ML rock-type propagation is on but this well has no current classifier "
                         "output; the log cutoffs were used. Retrain or apply the classifier.")
        out["rock_type"] = row

    perm = block.get("perm")
    if isinstance(perm, dict):
        row = {"model_id": perm.get("model_id"), "available": "PERM_ML" in results.columns,
               "n_ml": 0, "n_out_of_domain": 0}
        if "PERM_ML" in results.columns:
            k = pd.to_numeric(results["PERM_ML"], errors="coerce").to_numpy(dtype=float)
            flag = (pd.to_numeric(results["PERM_ML_FLAG"], errors="coerce").fillna(0).to_numpy()
                    if "PERM_ML_FLAG" in results.columns else np.zeros(len(results)))
            n_ml, n_out = int(np.isfinite(k).sum()), int((np.isfinite(k) & (flag == 2)).sum())
            row.update(n_ml=n_ml, n_out_of_domain=n_out)
            if p.get("perm_primary") == "ML":
                warnings.add("ML_PERM_USED",
                             f"PERM_ML is the primary permeability on {n_ml} samples "
                             f"(model {_short(perm.get('model_id'))}); {n_out} are outside the "
                             "training range.")
            if n_out:
                warnings.add(
                    "ML_PERM_OUT_OF_DOMAIN",
                    f"PERM_ML: {n_out} of {n_ml} samples ({_pct(n_out, n_ml)}) are outside the "
                    "training range of the model.",
                    severity="warning" if n_ml and n_out / n_ml >= OUT_OF_DOMAIN_WARN else "info")
        out["perm"] = row

    consumed = [e.get("model_id") for t, e in requested.items() if t in used]
    consumed += [r.get("model_id") for r in (out.get("rock_type"), out.get("perm"))
                 if r and r.get("available")]
    for model_id in dict.fromkeys(m for m in consumed if m):
        for reason in weak.get(str(model_id), []):
            warnings.add("ML_MODEL_WEAK", f"Model {_short(model_id)}: {reason}.")
        for reason in (block.get("risk") or {}).get(str(model_id), []):
            warnings.add("ML_MODEL_RISK", f"Model {_short(model_id)}: {reason}.",
                         severity="warning")
    if masked:
        out["masked"] = {k: int(v) for k, v in sorted(masked.items())}
        estimators = [f"{ESTIMATOR_LABELS.get(k, k)} ({v})" for k, v in out["masked"].items()
                      if k not in DETECTION_LABELS]
        detections = [f"{DETECTION_LABELS[k]} ({v})" for k, v in out["masked"].items()
                      if k in DETECTION_LABELS]
        if estimators:
            warnings.add("ML_ESTIMATOR_MASKED",
                         "Samples with an imputed input were left out of: "
                         + ", ".join(estimators) + ".", severity="info")
        if detections:
            warnings.add("ML_INDICATOR_SKIPPED",
                         "Not evaluated on samples with an imputed input: "
                         + ", ".join(detections) + ".", severity="info")
    return out
