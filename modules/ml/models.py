"""Model families, fitting and prediction with flags. scikit-learn is imported inside functions."""

from __future__ import annotations

from typing import Dict, Optional, Tuple

import numpy as np

from modules.ml import FLAG_NONE, FLAG_OK, FLAG_REDUCED
from modules.ml.features import Domain, in_domain

SEED = 42
FAMILIES = ("hgb", "ridge", "rf", "knn")
FAMILY_LABELS = {"hgb": "Gradient boosting (histogram)", "ridge": "Ridge (linear)",
                 "rf": "Random forest", "knn": "Nearest neighbours"}
DEFAULT_FAMILY = "hgb"
NAN_FAMILIES = ("hgb", "rf")                  # accept NaN features
DEFAULT_PARAMS: Dict[str, dict] = {
    "ridge": {"alpha": 1.0},
    "hgb": {"max_iter": 300, "learning_rate": 0.06, "max_depth": 6, "min_samples_leaf": 20,
            "l2_regularization": 1.0, "early_stopping": True, "validation_fraction": 0.15,
            "n_iter_no_change": 20},
    "rf": {"n_estimators": 150, "min_samples_leaf": 5, "max_depth": 14, "max_features": 0.6},
    "knn": {"n_neighbors": 7, "weights": "distance"},
}
PROBA_THRESHOLD = 0.60
RF_CHUNK = 25


def is_classifier(task: str) -> bool:
    return task == "rocktype"


def families_for(task: str) -> Tuple[str, ...]:
    """Ridge has no class score, so it is not offered for the classifier."""
    return ("hgb", "rf", "knn") if is_classifier(task) else FAMILIES


def resolved_params(family: str, params: Optional[dict] = None) -> dict:
    out = dict(DEFAULT_PARAMS[family])
    for key, value in (params or {}).items():
        if key in out:
            out[key] = value
    return out


def make_estimator(family: str, task: str, params: Optional[dict] = None, random_state: int = SEED):
    """A fresh, unfitted estimator. Scaled families are ``Pipeline`` objects."""
    from sklearn.ensemble import (
        HistGradientBoostingClassifier, HistGradientBoostingRegressor, RandomForestClassifier,
        RandomForestRegressor)
    from sklearn.linear_model import Ridge
    from sklearn.neighbors import KNeighborsClassifier, KNeighborsRegressor
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    if family not in FAMILIES:
        raise ValueError(f"unknown model family: {family}")
    p = resolved_params(family, params)
    clf = is_classifier(task)
    if family == "ridge":
        if clf:
            raise ValueError("Ridge is not available for the rock-type classifier")
        return make_pipeline(StandardScaler(), Ridge(alpha=float(p["alpha"])))
    if family == "hgb":
        if clf:
            return HistGradientBoostingClassifier(random_state=random_state,
                                                  class_weight="balanced", **p)
        return HistGradientBoostingRegressor(random_state=random_state, **p)
    if family == "rf":
        if clf:
            return RandomForestClassifier(n_jobs=1, random_state=random_state,
                                          class_weight="balanced", **p)
        return RandomForestRegressor(n_jobs=1, random_state=random_state, **p)
    cls = KNeighborsClassifier if clf else KNeighborsRegressor
    return make_pipeline(StandardScaler(), cls(n_neighbors=int(p["n_neighbors"]),
                                               weights=p["weights"], n_jobs=1))


class Cancelled(Exception):
    """Training was cancelled; nothing is registered."""


def fit(estimator, X, y, cancel=None):
    """Fit and return the estimator. A forest is grown in chunks so a cancel is seen between them."""
    X = np.asarray(X, dtype=float)
    y = np.asarray(y)
    if cancel is not None and hasattr(estimator, "warm_start") and hasattr(estimator, "n_estimators") \
            and type(estimator).__name__.startswith("RandomForest"):
        total = int(estimator.n_estimators)
        estimator.set_params(warm_start=True, n_estimators=min(RF_CHUNK, total))
        while True:
            if cancel():
                raise Cancelled()
            estimator.fit(X, y)
            if estimator.n_estimators >= total:
                break
            estimator.set_params(n_estimators=min(total, estimator.n_estimators + RF_CHUNK))
        estimator.set_params(warm_start=False)
        return estimator
    if cancel is not None and cancel():
        raise Cancelled()
    estimator.fit(X, y)
    return estimator


def n_iter_of(estimator) -> Optional[int]:
    value = getattr(estimator, "n_iter_", None)
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def predict(estimator, X, domain: Domain, family: str, task: str, allow_missing: bool = False,
            proba_threshold: float = PROBA_THRESHOLD) -> Dict[str, np.ndarray]:
    """Predictions with flags for every row of ``X``.

    Returns ``value`` (NaN, or 0 for a class, where not predicted), ``flag`` (0 not predicted, 1
    predicted in the training domain, 2 predicted outside it, with a missing feature, or for a
    class with a score below ``proba_threshold``), ``proba`` (classifier only) and the count
    ``n_incomplete``.
    """
    X = np.asarray(X, dtype=float)
    n = len(X)
    clf = is_classifier(task)
    value = np.zeros(n, dtype=int) if clf else np.full(n, np.nan)
    proba = np.full(n, np.nan)
    flag = np.full(n, FLAG_NONE, dtype=int)
    finite = np.isfinite(X)
    complete = finite.all(axis=1) if X.shape[1] else np.zeros(n, dtype=bool)
    partial = finite.any(axis=1) & ~complete
    rows = complete | (partial if (allow_missing and family in NAN_FAMILIES) else False)
    if rows.any():
        Xr = np.where(finite[rows], X[rows], np.nan)
        if clf:
            p = estimator.predict_proba(Xr)
            classes = np.asarray(estimator.classes_)
            value[rows] = classes[np.argmax(p, axis=1)].astype(int)
            proba[rows] = np.max(p, axis=1)
        else:
            value[rows] = estimator.predict(Xr)
        inside = in_domain(X[rows], domain)
        f = np.where(inside & complete[rows], FLAG_OK, FLAG_REDUCED)
        if clf:
            f = np.where(proba[rows] >= proba_threshold, f, FLAG_REDUCED)
        flag[rows] = f
    return {"value": value, "flag": flag, "proba": proba,
            "n_incomplete": int((~complete).sum()), "n_total": n}
