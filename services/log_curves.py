"""The curves of a well that a log template asks for by a common name.

A template names ``CALI``, ``BS``, ``RM``, ``RS`` and ``RXO``; the LAS file may call them
``HCAL``, ``BIT``, ``RILM``, ``LLS`` and ``MSFL``. GR, RT, NPHI and RHOB follow the curve mapping
of the well (``track_specs.with_standard_names``). Caliper and bit size come in inches, and a
bit size that is one number becomes a straight line.
"""

from typing import Iterable, Optional

import numpy as np

from modules.hole_size import constant_bit_size, curve_in_inches
from modules.las_parser import find_curve

ALIASED = ("CALI", "BS", "RM", "RS", "RXO")
IN_INCHES = ("CALI", "BS")


def bit_size_curve(ds) -> Optional[str]:
    """The mnemonic of the well's bit-size curve, or None."""
    data = getattr(ds, "las_data", None)
    return None if data is None else find_curve(data.columns, "BS")


def with_template_curves(frame, ds, names: Iterable[str]):
    """``frame`` with the curves ``names`` that it has under another name. A copy when
    something was added; the results of the well are never written to."""
    parser = getattr(ds, "las_parser", None)
    info = getattr(parser, "curve_info", None) or {}
    extra = {}
    for name in names:
        if name not in ALIASED:
            continue
        curve = find_curve(frame.columns, name)
        if curve is None:
            if name == "BS":
                size, _source = constant_bit_size(
                    getattr(ds, "bit_size", None), getattr(ds, "well_info", None))
                if size is not None:
                    extra[name] = np.full(len(frame), size)
            continue
        values = frame[curve].to_numpy(dtype=float)
        if name in IN_INCHES:
            values = curve_in_inches(values, (info.get(curve) or {}).get("unit"))
        elif curve == name:
            continue
        extra[name] = values
    return frame.assign(**extra) if extra else frame
