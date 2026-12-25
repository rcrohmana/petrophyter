"""Feature specification, feature frames and the domain-of-applicability box test.

Pure: numpy and pandas only. A feature is a curve *type* (``GR``, ``RHOB`` ...), resolved to a
mnemonic per well, so wells with different mnemonics pool. Depth, well and zone are never
features, and nothing is filled where a curve is absent.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from modules.las_parser import find_curve
from modules.las_utils import canonical_unit

MAPPED_TYPES = ("GR", "RHOB", "NPHI", "DT", "RT")
# Types whose unit is normalised at load (or, for GR, accepted with a per-well range table).
UNIT_FREE_TYPES = MAPPED_TYPES
EXTRA_TYPES = ("RT", "CALI", "PEF", "SP", "DRHO", "RM", "RS", "RXO", "DTS")
DERIVED_TYPES = ("VSH", "PHIE")
FORBIDDEN = ("DEPTH", "DEPT", "MD", "TVD", "ZONE", "WELL")
LOG_RT_NAME = "LOG10_RT"
RT_NOTE = ("resistivity depends on the fluid; a model that uses it is not independent of "
           "saturation")


@dataclass(frozen=True)
class FeatureSpec:
    curves: Tuple[str, ...] = ("GR", "RHOB", "NPHI", "DT")
    extra: Tuple[str, ...] = ()
    derived: Tuple[str, ...] = ()
    log_rt: bool = True
    allow_synthetic: bool = False
    smooth_ft: float = 0.0

    def requested(self, target: Optional[str] = None) -> Tuple[str, ...]:
        """Feature types in their fixed order, without the target and without repeats."""
        out: List[str] = []
        for name in tuple(self.curves) + tuple(self.extra) + tuple(self.derived):
            name = str(name).upper()
            if name != (target or "").upper() and name not in out:
                out.append(name)
        return tuple(out)

    @property
    def uses_rt(self) -> bool:
        return "RT" in self.requested()

    def to_dict(self) -> dict:
        d = asdict(self)
        for key in ("curves", "extra", "derived"):
            d[key] = list(d[key])
        return d

    @classmethod
    def from_dict(cls, d: Optional[dict]) -> "FeatureSpec":
        d = d or {}
        base = cls()

        def names(key):
            value = d.get(key, getattr(base, key))
            if not isinstance(value, (list, tuple)):
                return getattr(base, key)
            return tuple(str(v).upper() for v in value)

        try:
            smooth = max(0.0, float(d.get("smooth_ft", 0.0)))
        except (TypeError, ValueError):
            smooth = 0.0
        return cls(curves=names("curves"), extra=names("extra"), derived=names("derived"),
                   log_rt=bool(d.get("log_rt", True)),
                   allow_synthetic=bool(d.get("allow_synthetic", False)), smooth_ft=smooth)


def is_synthetic(name: str) -> bool:
    name = str(name).upper()
    return name.endswith("_ML") or name.endswith("_FILLED") or "_ML_" in name


def column_name(ftype: str, spec: FeatureSpec) -> str:
    """Name of the feature column in ``X`` (resistivity enters as its log10)."""
    return LOG_RT_NAME if ftype == "RT" and spec.log_rt else ftype


def resolve_feature(well, ftype: str, spec: FeatureSpec) -> Tuple[Optional[str], str]:
    """``(source, column)`` of one feature type in one well, or ``(None, reason)``.

    ``source`` is ``"data"``, ``"results"`` or ``"ml"``; the column is the mnemonic there.
    """
    ftype = str(ftype).upper()
    if ftype in DERIVED_TYPES:
        res = well.results
        if res is None or ftype not in res.columns:
            return None, "no results"
        return "results", ftype
    if is_synthetic(ftype):
        out = getattr(well, "ml_outputs", None)
        if out is None or ftype not in out.columns:
            return None, "not applied"
        return "ml", ftype
    columns = list(well.data.columns)
    if ftype in MAPPED_TYPES:
        name = (well.curve_mapping or {}).get(ftype)
        if name and name != "None" and name in columns:
            return "data", name
        return None, "absent"
    name = (well.aux_curves or {}).get(ftype)
    if name and name in columns:
        return "data", name
    name = find_curve(columns, ftype)
    if name is None and ftype in columns:
        name = ftype
    return ("data", name) if name else (None, "absent")


def plan_features(wells: Sequence, spec: FeatureSpec, target: Optional[str] = None
                  ) -> Tuple[Tuple[str, ...], List[str]]:
    """The feature types every training well can supply, and a note for each one dropped."""
    notes: List[str] = []
    kept: List[str] = []
    for ftype in spec.requested(target):
        if ftype in FORBIDDEN:
            notes.append(f"{ftype} is never a feature (depth, well and zone leak the position): dropped")
            continue
        if is_synthetic(ftype) and not spec.allow_synthetic:
            notes.append(f"{ftype} is a model output; it is a feature only with "
                         "'allow synthetic curves' ticked: dropped")
            continue
        missing, units = None, {}
        for well in wells:
            source, col = resolve_feature(well, ftype, spec)
            if source is None:
                missing = (well.display_name, col)
                break
            if source == "data":
                units[well.display_name] = canonical_unit((well.units or {}).get(col, ""))
        if missing:
            notes.append(f"{ftype} {missing[1]} in {missing[0]}: dropped")
            continue
        if ftype not in UNIT_FREE_TYPES and ftype not in DERIVED_TYPES and not is_synthetic(ftype):
            distinct = sorted({u for u in units.values()})
            if len(distinct) > 1:
                pair = ", ".join(f"{w}: {u or 'no unit'}" for w, u in units.items())
                notes.append(f"{ftype} has different units ({pair}): dropped")
                continue
        kept.append(ftype)
    if "RT" in kept and target is None:
        notes.append(f"RT is a feature: {RT_NOTE}")
    if any(t in DERIVED_TYPES for t in kept):
        notes.append("derived features (VSH, PHIE) are read from each well's last run: the "
                     "model's output goes out of date when the well's parameters change")
    return tuple(kept), notes


def _boxcar(depth: np.ndarray, values: np.ndarray, window_ft: float) -> np.ndarray:
    if window_ft <= 0 or len(values) < 3:
        return values
    step = np.nanmedian(np.abs(np.diff(depth)))
    if not np.isfinite(step) or step <= 0:
        return values
    n = int(round(window_ft / step))
    if n < 2:
        return values
    n += (n + 1) % 2                                    # odd window, centred
    s = pd.Series(values)
    return s.rolling(n, center=True, min_periods=max(1, n // 2)).mean().where(s.notna()).to_numpy()


def feature_frame(well, ftypes: Sequence[str], spec: FeatureSpec) -> pd.DataFrame:
    """One column per feature type on the well's log index (NaN where the curve is missing).

    A type the well cannot supply gives an all-NaN column, so prediction there is "no complete
    feature vector" instead of an error.
    """
    index = well.data.index
    depth = pd.to_numeric(well.data["DEPTH"], errors="coerce").to_numpy(dtype=float)
    out = {}
    for ftype in ftypes:
        source, col = resolve_feature(well, ftype, spec)
        if source is None:
            values = np.full(len(index), np.nan)
        else:
            frame = {"data": well.data, "results": well.results,
                     "ml": getattr(well, "ml_outputs", None)}[source]
            values = pd.to_numeric(frame[col], errors="coerce").reindex(index).to_numpy(dtype=float)
        values = np.where(np.isfinite(values), values, np.nan)
        if ftype == "RT" and spec.log_rt:
            with np.errstate(invalid="ignore", divide="ignore"):
                values = np.where(values > 0, np.log10(np.where(values > 0, values, 1.0)), np.nan)
        out[column_name(ftype, spec)] = _boxcar(depth, values, spec.smooth_ft)
    return pd.DataFrame(out, index=index)


def resolved_mnemonics(well, ftypes: Sequence[str], spec: FeatureSpec) -> Dict[str, str]:
    """``{feature type: "source:column"}`` as resolved today (part of the apply record)."""
    out = {}
    for ftype in ftypes:
        source, col = resolve_feature(well, ftype, spec)
        out[ftype] = f"{source}:{col}" if source else ""
    return out


# ---------------------------------------------------------------------------
# Domain of applicability
# ---------------------------------------------------------------------------
@dataclass
class Domain:
    names: List[str] = field(default_factory=list)
    lo: np.ndarray = field(default_factory=lambda: np.array([]))
    hi: np.ndarray = field(default_factory=lambda: np.array([]))
    margin: float = 0.05

    def to_dict(self) -> dict:
        return {"names": list(self.names), "lo": [float(v) for v in self.lo],
                "hi": [float(v) for v in self.hi], "margin": float(self.margin)}

    @classmethod
    def from_dict(cls, d: dict) -> "Domain":
        return cls(list(d.get("names") or []), np.asarray(d.get("lo") or [], dtype=float),
                   np.asarray(d.get("hi") or [], dtype=float), float(d.get("margin", 0.05)))


def domain_of_applicability(X: pd.DataFrame, margin: float = 0.05) -> Domain:
    """Per-feature 0.5th and 99.5th percentile of the training set."""
    values = X.to_numpy(dtype=float)
    lo = np.nanpercentile(values, 0.5, axis=0)
    hi = np.nanpercentile(values, 99.5, axis=0)
    return Domain(list(X.columns), lo, hi, margin)


def _outside(X: np.ndarray, domain: Domain) -> np.ndarray:
    X = np.asarray(X, dtype=float)
    pad = domain.margin * (domain.hi - domain.lo)
    with np.errstate(invalid="ignore"):
        return (X < domain.lo - pad) | (X > domain.hi + pad)


def in_domain(X: np.ndarray, domain: Domain) -> np.ndarray:
    """True per row when no feature lies outside the padded training range (NaN counts inside)."""
    return ~_outside(X, domain).any(axis=1)


def dominant_out_of_domain(X: np.ndarray, domain: Domain) -> Optional[str]:
    """Text naming the feature most often outside the range, e.g. ``GR above 180``; or None."""
    X = np.asarray(X, dtype=float)
    out = _outside(X, domain)
    counts = out.sum(axis=0)
    if not counts.any():
        return None
    j = int(np.argmax(counts))
    with np.errstate(invalid="ignore"):
        above = int((X[:, j] > domain.hi[j]).sum())
        below = int((X[:, j] < domain.lo[j]).sum())
    if above >= below:
        return f"{domain.names[j]} above {domain.hi[j]:.4g}"
    return f"{domain.names[j]} below {domain.lo[j]:.4g}"
