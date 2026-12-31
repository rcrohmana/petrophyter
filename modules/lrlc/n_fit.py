"""Fit one saturation exponent ``n`` to a water saturation that does not come from resistivity.

Pure (numpy and scipy, no Qt). ``n`` cannot be fitted from the logs alone, so the caller brings a
reference Sw (core, or saturation height from capillary pressure) and a function that evaluates the
zone's own Sw model at a trial ``n`` with everything else as the run used it. The residual is taken in
Sw, where the reference carries its error, with a soft L1 loss. Nothing is stored.
"""

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

import numpy as np

N_BOUNDS = (1.0, 4.0)
PLAUSIBLE = (1.5, 3.0)
MIN_SAMPLES = 8
MIN_SW_RANGE = 0.2
F_SCALE = 0.05          # Sw residual where the loss turns from square to linear
GRID_STEP = 0.1


@dataclass
class NFitResult:
    status: str                                 # ok / too few samples / narrow Sw range / no solution
    message: str = ""
    n: Optional[float] = None
    se: Optional[float] = None
    n_used: int = 0
    excluded: Dict[str, int] = field(default_factory=dict)
    rmse: Optional[float] = None                # of Sw at the fitted n
    bias: Optional[float] = None                # mean of model minus reference
    sw_range: Optional[Tuple[float, float]] = None
    notes: List[str] = field(default_factory=list)

    @property
    def apply_allowed(self) -> bool:
        return self.status == "ok" and self.n is not None


def _loss(residual) -> float:
    return float(np.sum(2.0 * (np.sqrt(1.0 + (residual / F_SCALE) ** 2) - 1.0)))


def fit_n(sw_at: Callable[[float], np.ndarray], sw_ref) -> NFitResult:
    """Fit ``n`` so that ``sw_at(n)`` matches ``sw_ref`` (fractions, same rows).

    Rows without a reference in (0, 1], or without a model Sw at n = 2, are left out and counted.
    Refused, with the reason, below ``MIN_SAMPLES`` rows, when the reference spans less than
    ``MIN_SW_RANGE``, and when the best ``n`` lies on a bound of ``N_BOUNDS``.
    """
    from scipy.optimize import minimize_scalar

    ref = np.asarray(sw_ref, dtype=float)
    with np.errstate(invalid="ignore"):
        good_ref = np.isfinite(ref) & (ref > 0) & (ref <= 1)
    start = np.asarray(sw_at(2.0), dtype=float)
    keep = good_ref & np.isfinite(start)
    out = NFitResult(status="too few samples", n_used=int(keep.sum()),
                     excluded={"no_reference": int((~good_ref).sum()),
                               "no_model": int((good_ref & ~np.isfinite(start)).sum())})
    if out.n_used:
        out.sw_range = (float(ref[keep].min()), float(ref[keep].max()))
    if out.n_used < MIN_SAMPLES:
        out.message = f"{out.n_used} samples have a reference Sw and a log Sw; {MIN_SAMPLES} are needed."
        return out
    if out.sw_range[1] - out.sw_range[0] < MIN_SW_RANGE:
        out.status = "narrow Sw range"
        out.message = (f"The reference Sw covers {out.sw_range[0]:.2f} to {out.sw_range[1]:.2f}; a range of "
                       f"at least {MIN_SW_RANGE:g} is needed to fix n.")
        return out
    ref = ref[keep]

    def residual(n):
        return np.asarray(sw_at(float(n)), dtype=float)[keep] - ref

    def loss(n):
        return _loss(np.nan_to_num(residual(n), nan=1.0))

    grid = np.arange(N_BOUNDS[0], N_BOUNDS[1] + GRID_STEP / 2, GRID_STEP)
    values = [loss(n) for n in grid]
    best = int(np.argmin(values))
    lo, hi = grid[max(best - 1, 0)], grid[min(best + 1, len(grid) - 1)]
    n = float(minimize_scalar(loss, bounds=(lo, hi), method="bounded", options={"xatol": 1e-5}).x)
    if n - N_BOUNDS[0] < 1e-3 or N_BOUNDS[1] - n < 1e-3 or np.ptp(values) < 1e-9:
        out.status = "no solution"
        out.message = (f"No n between {N_BOUNDS[0]:g} and {N_BOUNDS[1]:g} matches the reference Sw. "
                       "Check Rw, a, m and the depth match first.")
        return out
    e = residual(n)
    step = 1e-3
    slope = (residual(n + step) - residual(n - step)) / (2 * step)
    w = 1.0 / np.sqrt(1.0 + (e / F_SCALE) ** 2)
    info = float(np.nansum(w * slope ** 2))
    if info > 0:
        out.se = float(np.sqrt(np.nansum(w * e * e) / max(out.n_used - 1, 1) / info))
    out.status, out.n = "ok", n
    out.rmse, out.bias = float(np.sqrt(np.nanmean(e * e))), float(np.nanmean(e))
    if not PLAUSIBLE[0] <= n <= PLAUSIBLE[1]:
        out.notes.append(f"n is outside the usual {PLAUSIBLE[0]:g} to {PLAUSIBLE[1]:g}: an error in Rw, a or m "
                         "ends up in n.")
    return out
