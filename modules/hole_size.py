"""Bit size and caliper in inches (pure: numpy).

The bit size of a well is, in this order: its ``BS`` curve, the value the user entered for the
well, or the value in the header of the LAS file. It is used for the washout fill of the log
and for the bad-hole rule (``modules.conditioning``).
"""

import re
from typing import Optional, Tuple

import numpy as np

MIN_BIT_IN, MAX_BIT_IN = 2.0, 40.0
_PER_INCH = {"MM": 25.4, "CM": 2.54, "M": 0.0254, "FT": 1.0 / 12.0, "F": 1.0 / 12.0}
_INCHES = ("IN", "INCH", "INCHES", "INS", '"')
MILLIMETRES_ABOVE = 50.0         # without a unit: no bit is 50 in wide, and 50 mm is no bit


def _factor(unit, typical: float) -> float:
    """What a value in ``unit`` is divided by to give inches."""
    token = str(unit or "").strip().upper().rstrip(".")
    if token in _PER_INCH:
        return _PER_INCH[token]
    if token in _INCHES:
        return 1.0
    return _PER_INCH["MM"] if np.isfinite(typical) and typical > MILLIMETRES_ABOVE else 1.0


def curve_in_inches(values, unit="") -> np.ndarray:
    """A caliper or bit-size curve in inches. An unknown unit is judged by the values."""
    values = np.asarray(values, dtype=float)
    finite = values[np.isfinite(values)]
    return values / _factor(unit, float(np.median(finite)) if len(finite) else np.nan)


def parse_size(value, unit="") -> Optional[float]:
    """A header value in inches: ``8.5``, ``"8 1/2"``, ``'12-1/4"'``, ``"216 mm"``; None when it
    is no bit size."""
    if isinstance(value, (int, float)):
        number = float(value)
    else:
        found = re.match(r"\s*(\d+(?:\.\d+)?)(?:[\s-]+(\d+)\s*/\s*(\d+))?\s*([A-Za-z\"]*)",
                         str(value or ""))
        if not found:
            return None
        number = float(found.group(1))
        if found.group(2) and float(found.group(3)):
            number += float(found.group(2)) / float(found.group(3))
        unit = unit or found.group(4)
    if not np.isfinite(number):
        return None
    size = number / _factor(unit, number)
    return round(size, 4) if MIN_BIT_IN <= size <= MAX_BIT_IN else None


def header_bit_size(well_info) -> Optional[float]:
    """The bit size in the header of the LAS file, in inches."""
    info = well_info or {}
    return parse_size(info.get("bit_size"), info.get("bit_size_unit", ""))


def clean_bit_size(value) -> Optional[float]:
    """A bit size read from a session: a number in the possible range, else None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if MIN_BIT_IN <= value <= MAX_BIT_IN else None


def constant_bit_size(manual, well_info) -> Tuple[Optional[float], str]:
    """``(inches, source)`` of a well without a bit-size curve; source "manual", "header", ""."""
    manual = clean_bit_size(manual)
    if manual is not None:
        return manual, "manual"
    header = header_bit_size(well_info)
    return (header, "header") if header is not None else (None, "")
