"""Bulk volumes of a rock on effective porosity, for the CPI picture (pure: numpy).

The fluids fill the effective porosity, the solids the rest::

    bound water  = PHIE * min(SWIRR, SW)        (0 where SWIRR is missing)
    free water   = PHIE * max(SW - SWIRR, 0)
    hydrocarbon  = PHIE * (1 - SW)
    shale / clay = VSH
    matrix       = 1 - PHIE - VSH

so bound + free water is always PHIE * SW, also where SW is below SWIRR, and the five volumes
always add up to 1. Where VSH and PHIE together exceed 1, the matrix is 0 and VSH is cut to
what the porosity leaves. That cut is for the picture only: no result is changed, and
``cut`` counts the samples.
"""

from dataclasses import dataclass
from typing import Tuple

import numpy as np

# The volumes from left to right, and the left edge of each: 0 to 1 across the track. The
# right edge of the free and bound water is the effective porosity.
ORDER = ("hydrocarbon", "free_water", "bound_water", "matrix", "clay")
CUT_TOLERANCE = 1e-6


@dataclass(frozen=True)
class BulkVolumes:
    """One array per volume (v/v), NaN where PHIE, SW or VSH is missing."""

    hydrocarbon: np.ndarray
    free_water: np.ndarray
    bound_water: np.ndarray
    matrix: np.ndarray
    clay: np.ndarray
    cut: int                 # samples where VSH + PHIE exceeded 1

    def edges(self) -> Tuple[np.ndarray, ...]:
        """The six edges of the five bands, from 0 at the left to 1 at the right."""
        total, out = np.where(np.isfinite(self.matrix), 0.0, np.nan), []
        out.append(total)
        for name in ORDER:
            total = total + getattr(self, name)
            out.append(total)
        return tuple(out)


def bulk_volumes(vsh, phie, sw, swirr=None) -> BulkVolumes:
    """The bulk volumes of each sample. ``swirr`` None or NaN: all water counts as free."""
    vsh, phie, sw = (np.clip(np.asarray(v, dtype=float), 0.0, 1.0) for v in (vsh, phie, sw))
    sw = np.where(phie == 0.0, np.nan_to_num(sw, nan=1.0), sw)     # no pores, no fluid to split
    bound = np.zeros_like(sw) if swirr is None else np.clip(
        np.nan_to_num(np.asarray(swirr, dtype=float), nan=0.0), 0.0, 1.0)
    with np.errstate(invalid="ignore"):
        over = vsh + phie > 1.0 + CUT_TOLERANCE
        known = np.isfinite(vsh) & np.isfinite(phie) & np.isfinite(sw)
        clay = np.minimum(vsh, 1.0 - phie)
        parts = {
            "hydrocarbon": phie * (1.0 - sw),
            "free_water": phie * np.maximum(sw - bound, 0.0),
            "bound_water": phie * np.minimum(bound, sw),
            "matrix": np.maximum(1.0 - phie - clay, 0.0),
            "clay": clay,
        }
    return BulkVolumes(**{name: np.where(known, part, np.nan) for name, part in parts.items()},
                       cut=int(np.count_nonzero(over & known)))
