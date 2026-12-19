"""Grouped validation, metrics and baselines. Never a random split by row.

Depth-adjacent samples are near-duplicates, so a random K-fold reports inflated scores. Folds
are whole wells; a single well falls back to contiguous depth blocks with a purge gap.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from modules.ml.models import Cancelled, fit, is_classifier, make_estimator

SCHEMES = ("lowo", "group_kfold", "block")
# "blind": the wells the user set aside are scored once; they never train the model.
BLIND = "blind"
SCHEME_LABELS = {"lowo": "LOWO", "group_kfold": "grouped K-fold", "block": "block-CV",
                 BLIND: "blind test"}
SINGLE_WELL_BANNER = ("Single well: validated by depth blocks inside the same well. Results do not "
                      "show how the model behaves on a new well; do not extrapolate.")
TWO_FOLD_WARNING = "only 2 folds, metrics are indicative"
DEFAULT_GAP_FT = 10.0
DEFAULT_BLOCKS = 5
GROUP_KFOLD_MIN_WELLS = 8
LOW_RECALL = 0.30


@dataclass
class Fold:
    label: str
    train: np.ndarray
    test: np.ndarray


def default_scheme(n_wells: int) -> str:
    return "block" if n_wells <= 1 else "lowo"


def make_folds(groups, depth, scheme: Optional[str] = None, k: int = DEFAULT_BLOCKS,
               gap_ft: float = DEFAULT_GAP_FT) -> Tuple[str, List[Fold]]:
    """``(scheme used, folds)``. One well always uses depth blocks, whatever was asked."""
    groups = np.asarray(groups, dtype=object)
    depth = np.asarray(depth, dtype=float)
    wells = list(pd.unique(groups))
    idx = np.arange(len(groups))
    if len(wells) <= 1:
        scheme = "block"
    elif scheme not in ("lowo", "group_kfold") or (scheme == "group_kfold"
                                                    and len(wells) < GROUP_KFOLD_MIN_WELLS):
        scheme = "lowo"
    folds: List[Fold] = []
    if scheme == "lowo":
        for w in wells:
            test = groups == w
            folds.append(Fold(str(w), idx[~test], idx[test]))
    elif scheme == "group_kfold":
        # Deterministic: wells sorted by size then name, dealt round-robin into k folds.
        sizes = pd.Series(groups).value_counts()
        order = sorted(wells, key=lambda w: (-int(sizes[w]), str(w)))
        k = max(2, min(int(k), len(wells)))
        for j in range(k):
            members = order[j::k]
            test = np.isin(groups, members)
            folds.append(Fold(f"fold {j + 1}", idx[~test], idx[test]))
    else:
        order = np.argsort(depth, kind="stable")
        k = max(2, min(int(k), len(order)))
        for j, block in enumerate(np.array_split(order, k)):
            if len(block) == 0:
                continue
            lo, hi = depth[block].min(), depth[block].max()
            outside = np.ones(len(depth), dtype=bool)
            outside[block] = False
            purge = (depth >= lo - gap_ft) & (depth <= hi + gap_ft)
            folds.append(Fold(f"block {j + 1} ({lo:.0f}-{hi:.0f} ft)", idx[outside & ~purge], block))
    return scheme, folds


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------
def _spearman(a, b) -> float:
    if len(a) < 3:
        return float("nan")
    ra, rb = pd.Series(a).rank().to_numpy(), pd.Series(b).rank().to_numpy()
    if np.std(ra) == 0 or np.std(rb) == 0:
        return float("nan")
    return float(np.corrcoef(ra, rb)[0, 1])


def regression_metrics(obs, pred, log10_target: bool = False) -> Dict[str, float]:
    """R2, RMSE, MAE, bias (pred - obs), Spearman rho, n; factor-of-2/3/10 for a log10 target."""
    obs, pred = np.asarray(obs, dtype=float), np.asarray(pred, dtype=float)
    ok = np.isfinite(obs) & np.isfinite(pred)
    obs, pred = obs[ok], pred[ok]
    n = int(len(obs))
    out = {"n": n, "r2": float("nan"), "rmse": float("nan"), "mae": float("nan"),
           "bias": float("nan"), "spearman": float("nan")}
    if n == 0:
        return out
    err = pred - obs
    ss_tot = float(np.sum((obs - obs.mean()) ** 2))
    out.update(rmse=float(np.sqrt(np.mean(err ** 2))), mae=float(np.mean(np.abs(err))),
               bias=float(np.mean(err)), spearman=_spearman(obs, pred))
    if n >= 2 and ss_tot > 0:
        out["r2"] = float(1.0 - np.sum(err ** 2) / ss_tot)
    if log10_target:
        a = np.abs(err)
        out.update(within_2=float(np.mean(a <= np.log10(2.0))),
                   within_3=float(np.mean(a <= np.log10(3.0))), within_10=float(np.mean(a <= 1.0)))
    return out


def classification_metrics(obs, pred, proba=None, classes=None) -> Dict[str, object]:
    """Confusion matrix, balanced accuracy, macro-F1, per-class recall, accuracy, log-loss."""
    obs, pred = np.asarray(obs, dtype=int), np.asarray(pred, dtype=int)
    labels = sorted(set(int(c) for c in (classes if classes is not None else [])) | set(obs.tolist()))
    index = {c: i for i, c in enumerate(labels)}
    cm = np.zeros((len(labels), len(labels)), dtype=int)
    for o, p in zip(obs, pred):
        if p in index:
            cm[index[o], index[p]] += 1
    support = np.array([int((obs == c).sum()) for c in labels])
    predicted = cm.sum(axis=0)
    tp = np.diag(cm).astype(float)
    with np.errstate(invalid="ignore", divide="ignore"):
        recall = np.where(support > 0, tp / support, np.nan)
        precision = np.where(predicted > 0, tp / predicted, 0.0)
        f1 = np.where(precision + np.nan_to_num(recall) > 0,
                      2 * precision * np.nan_to_num(recall) / (precision + np.nan_to_num(recall)), 0.0)
    present = support > 0
    out = {"n": int(len(obs)), "labels": labels, "confusion": cm.tolist(),
           "recall": {str(c): (None if np.isnan(r) else float(r)) for c, r in zip(labels, recall)},
           "accuracy": float(np.mean(obs == pred)) if len(obs) else float("nan"),
           "balanced_accuracy": float(np.nanmean(recall[present])) if present.any() else float("nan"),
           "macro_f1": float(np.mean(f1[present])) if present.any() else float("nan"),
           "log_loss": float("nan")}
    if proba is not None and classes is not None and len(obs):
        cls = [int(c) for c in classes]
        p = np.clip(np.asarray(proba, dtype=float), 1e-15, 1.0)
        col = np.array([cls.index(o) if o in cls else -1 for o in obs])
        known = col >= 0
        ll = np.full(len(obs), -np.log(1e-15))
        ll[known] = -np.log(p[np.flatnonzero(known), col[known]])
        out["log_loss"] = float(np.mean(ll))
    return out


def _headline(by_well: Dict[str, dict], key: str) -> Dict[str, float]:
    values = [m[key] for m in by_well.values() if m.get(key) is not None and np.isfinite(m[key])]
    if not values:
        return {"median": float("nan"), "min": float("nan"), "max": float("nan")}
    return {"median": float(np.median(values)), "min": float(np.min(values)),
            "max": float(np.max(values))}


@dataclass
class CVResult:
    scheme: str
    folds: List[str]
    metrics_by_fold: Dict[str, dict]
    metrics_pooled: dict
    headline: Dict[str, dict]
    baselines: Dict[str, dict]
    predictions: pd.DataFrame          # fold, well, depth, obs, pred (held-out rows only)
    warnings: List[str]

    def to_card(self) -> dict:
        return {"scheme": self.scheme, "folds": list(self.folds),
                "metrics_by_well": self.metrics_by_fold, "metrics_pooled": self.metrics_pooled,
                "headline": self.headline, "baselines": self.baselines}


def _baseline_predictions(ts, fold: Fold, task: str) -> Dict[str, np.ndarray]:
    """Baseline predictions for the held-out rows of one fold, by name."""
    y = ts.y.to_numpy()
    out: Dict[str, np.ndarray] = {}
    if is_classifier(task):
        counts = pd.Series(y[fold.train]).value_counts()
        majority = int(counts.index[0]) if len(counts) else 0
        out["majority class"] = np.full(len(fold.test), majority, dtype=int)
        if "RT_LOG" in ts.meta.columns:
            log = ts.meta["RT_LOG"].to_numpy(dtype=int)[fold.test]
            if (log > 0).any():
                out["log cutoffs"] = log
        return out
    out["mean"] = np.full(len(fold.test), float(np.mean(y[fold.train])) if len(fold.train) else np.nan)
    if task in ("impute", "property"):
        from sklearn.linear_model import Ridge
        from sklearn.pipeline import make_pipeline
        from sklearn.preprocessing import StandardScaler
        X = ts.X.to_numpy(dtype=float)
        if len(fold.train) >= 2:
            est = make_pipeline(StandardScaler(), Ridge(alpha=1.0)).fit(X[fold.train], y[fold.train])
            out["linear (Ridge)"] = est.predict(X[fold.test])
    else:
        for name, col in (("Timur", "PERM_TIMUR"), ("Wyllie-Rose", "PERM_WR")):
            if col in ts.meta.columns:
                k = ts.meta[col].to_numpy(dtype=float)[fold.test]
                if np.isfinite(k).any():
                    with np.errstate(invalid="ignore", divide="ignore"):
                        out[name] = np.where(k > 0, np.log10(np.where(k > 0, k, 1.0)), np.nan)
    return out


def cross_validate(ts, family: str, params: Optional[dict] = None, random_state: int = 42,
                   scheme: Optional[str] = None, k: int = DEFAULT_BLOCKS,
                   gap_ft: float = DEFAULT_GAP_FT, cancel: Optional[Callable[[], bool]] = None,
                   progress: Optional[Callable[[str, int], None]] = None,
                   folds: Optional[List[Fold]] = None) -> CVResult:
    """Fit on each training fold, predict its held-out fold, and score per fold and pooled.

    Baselines are scored on the same held-out samples. ``cancel`` is checked between folds.
    With ``folds`` given (a blind test: one fold per test well, each trained on the training
    wells) they are used as they are and the scheme is ``blind``.
    """
    task = ts.task
    clf = is_classifier(task)
    X = ts.X.to_numpy(dtype=float)
    y = ts.y.to_numpy()
    groups = ts.groups.to_numpy(dtype=object)
    depth = ts.depth.to_numpy(dtype=float)
    if folds is not None:
        scheme = BLIND
    else:
        scheme, folds = make_folds(groups, depth, scheme, k, gap_ft)
    warnings: List[str] = []
    if scheme == "block":
        warnings.append(SINGLE_WELL_BANNER)
    elif scheme == "lowo" and len(folds) == 2:
        warnings.append(TWO_FOLD_WARNING)
    classes = sorted(int(c) for c in pd.unique(y)) if clf else None
    by_fold: Dict[str, dict] = {}
    base_rows: Dict[str, List[Tuple[np.ndarray, np.ndarray, str]]] = {}
    rows = []
    proba_all, obs_all, pred_all = [], [], []
    for i, fold in enumerate(folds):
        if cancel is not None and cancel():
            raise Cancelled()
        if progress is not None:
            progress(f"Validating: {fold.label}", int(10 + 70 * i / max(1, len(folds))))
        if len(fold.train) == 0 or len(fold.test) == 0:
            continue
        if clf and len(np.unique(y[fold.train])) < 2:
            warnings.append(f"{fold.label}: the training fold holds one rock type; fold skipped")
            continue
        est = fit(make_estimator(family, task, params, random_state), X[fold.train], y[fold.train],
                  cancel)
        obs = y[fold.test]
        if clf:
            p = est.predict_proba(X[fold.test])
            cls = np.asarray(est.classes_).astype(int)
            full = np.zeros((len(obs), len(classes)))
            for j, c in enumerate(cls):
                full[:, classes.index(int(c))] = p[:, j]
            pred = cls[np.argmax(p, axis=1)]
            by_fold[fold.label] = classification_metrics(obs, pred, full, classes)
            proba_all.append(full)
        else:
            pred = est.predict(X[fold.test])
            by_fold[fold.label] = regression_metrics(obs, pred, log10_target=(task == "perm"))
        obs_all.append(obs)
        pred_all.append(pred)
        rows.append(pd.DataFrame({"fold": fold.label, "well": groups[fold.test],
                                  "depth": depth[fold.test], "obs": obs, "pred": pred}))
        for name, bpred in _baseline_predictions(ts, fold, task).items():
            base_rows.setdefault(name, []).append((obs, bpred, fold.label))
    if not by_fold:
        raise ValueError("no fold could be validated")
    obs_cat, pred_cat = np.concatenate(obs_all), np.concatenate(pred_all)
    key = "macro_f1" if clf else "rmse"
    if clf:
        pooled = classification_metrics(obs_cat, pred_cat, np.vstack(proba_all), classes)
        for c, r in pooled["recall"].items():
            if r is not None and r < LOW_RECALL:
                warnings.append(f"held-out recall of RT{c} is {r:.2f} (below {LOW_RECALL:.2f})")
    else:
        pooled = regression_metrics(obs_cat, pred_cat, log10_target=(task == "perm"))
    headline = {key: _headline(by_fold, key)}
    if not clf:
        headline["r2"] = _headline(by_fold, "r2")
    baselines: Dict[str, dict] = {}
    for name, parts in base_rows.items():
        per = {}
        for obs, bpred, label in parts:
            per[label] = (classification_metrics(obs, bpred, None, classes) if clf
                          else regression_metrics(obs, bpred, log10_target=(task == "perm")))
        o = np.concatenate([p[0] for p in parts])
        b = np.concatenate([p[1] for p in parts])
        baselines[name] = {
            "by_well": per, "headline": _headline(per, key),
            "pooled": (classification_metrics(o, b, None, classes) if clf
                       else regression_metrics(o, b, log10_target=(task == "perm")))}
        ours, theirs = headline[key]["median"], baselines[name]["headline"]["median"]
        same_model = family == "ridge" and name == "linear (Ridge)"   # a model ties itself
        if (np.isfinite(ours) and np.isfinite(theirs) and not same_model
                and name != "mean" and name != "majority class"):
            worse = ours <= theirs if clf else ours >= theirs
            if worse:
                warnings.append(f"does not beat {name}")
    return CVResult(scheme=scheme, folds=[f.label for f in folds if f.label in by_fold],
                    metrics_by_fold=by_fold, metrics_pooled=pooled, headline=headline,
                    baselines=baselines, predictions=pd.concat(rows, ignore_index=True),
                    warnings=warnings)


def masked_gap_test(ts, family: str, params: Optional[dict] = None, random_state: int = 42,
                    n_windows: int = 3, window_ft: float = 50.0,
                    cancel: Optional[Callable[[], bool]] = None) -> Dict[str, dict]:
    """Imputation only: per well, hide windows of the known target and predict them.

    The model is trained on everything else (the other wells and the rest of this well).
    Returns the regression metrics per well; a well too short for a window is left out.
    """
    X = ts.X.to_numpy(dtype=float)
    y = ts.y.to_numpy(dtype=float)
    groups = ts.groups.to_numpy(dtype=object)
    depth = ts.depth.to_numpy(dtype=float)
    rng = np.random.default_rng(random_state)
    out: Dict[str, dict] = {}
    for w in pd.unique(groups):
        if cancel is not None and cancel():
            raise Cancelled()
        in_well = groups == w
        d = depth[in_well]
        if len(d) == 0 or d.max() - d.min() < 2 * window_ft:
            continue
        hidden = np.zeros(len(y), dtype=bool)
        for start in rng.uniform(d.min(), d.max() - window_ft, size=n_windows):
            hidden |= in_well & (depth >= start) & (depth <= start + window_ft)
        if hidden.sum() < 5 or (~hidden).sum() < 10:
            continue
        est = fit(make_estimator(family, "impute", params, random_state), X[~hidden], y[~hidden], cancel)
        out[str(w)] = regression_metrics(y[hidden], est.predict(X[hidden]))
    return out


def permutation_importance(estimator, X: pd.DataFrame, y, task: str, random_state: int = 42,
                           n_repeats: int = 5) -> Dict[str, float]:
    """Mean drop in score when one feature is shuffled (computed on request)."""
    from sklearn.inspection import permutation_importance as _pi

    scoring = "balanced_accuracy" if is_classifier(task) else "neg_root_mean_squared_error"
    r = _pi(estimator, X.to_numpy(dtype=float), np.asarray(y), n_repeats=n_repeats,
            random_state=random_state, n_jobs=1, scoring=scoring)
    return {name: float(v) for name, v in zip(X.columns, r.importances_mean)}


IMPORTANCE_MAX_ROWS = 2000      # held-out rows scored per fold; more are thinned evenly
IMPORTANCE_REPEATS = 3


def heldout_importance(ts, family: str, params: Optional[dict] = None, random_state: int = 42,
                       scheme: Optional[str] = None, k: int = DEFAULT_BLOCKS,
                       gap_ft: float = DEFAULT_GAP_FT,
                       cancel: Optional[Callable[[], bool]] = None,
                       folds: Optional[List[Fold]] = None) -> Dict[str, float]:
    """Permutation importance on the held-out folds, averaged over folds by sample count.

    Each fold is fitted on its training part and one feature at a time is shuffled in its
    held-out part: the value is the mean drop in score (RMSE for a regression, balanced
    accuracy for a classifier). Computed on request; it refits every fold.
    """
    task = ts.task
    X = ts.X.to_numpy(dtype=float)
    y = ts.y.to_numpy()
    if folds is None:
        _, folds = make_folds(ts.groups.to_numpy(dtype=object), ts.depth.to_numpy(dtype=float),
                              scheme, k, gap_ft)
    total = np.zeros(X.shape[1])
    weight = 0
    for fold in folds:
        if cancel is not None and cancel():
            raise Cancelled()
        if len(fold.train) == 0 or len(fold.test) == 0:
            continue
        if is_classifier(task) and len(np.unique(y[fold.train])) < 2:
            continue
        est = fit(make_estimator(family, task, params, random_state), X[fold.train],
                  y[fold.train], cancel)
        test = np.asarray(fold.test)
        if len(test) > IMPORTANCE_MAX_ROWS:
            test = test[np.linspace(0, len(test) - 1, IMPORTANCE_MAX_ROWS).astype(int)]
        part = permutation_importance(est, ts.X.iloc[test], y[test], task, random_state,
                                      IMPORTANCE_REPEATS)
        total += len(test) * np.array([part[name] for name in ts.X.columns])
        weight += len(test)
    if weight == 0:
        raise ValueError("no fold could be scored")
    return {name: float(v) for name, v in zip(ts.X.columns, total / weight)}
