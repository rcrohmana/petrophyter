"""Recognise a deep resistivity curve that is already vertically enhanced (pure, no Qt).

Array induction curves are delivered matched to a vertical resolution of 1, 2 or 4 ft, which is an
enhancement by the service company. Deconvolving one enhances it twice. The mnemonics are the
resistivity curves of the companies' lists in the Energistics PWLS curve catalogue
(https://curves.energistics.org, read 2026-12-31):

- SLB (AIT, HITA, ThruBit): ``A[-|H|S][O|T|F]``, ``HI[O|T|F]``, ``TBI[O|T|F]`` with 10, 20, 30, 60, 90
  or RT; O, T and F are one, two and four foot.
- Baker Hughes (HDIL): ``M[1|2|4]R[1|2|3|6|9|X]``, "vertical n-foot resolution matched resistivity".
- Halliburton (HRAI, ACRt): ``R[O|T|F]`` and ``H[O|T|F]`` with 10 to 90, or 12 for 120 in; O, T and F are
  1, 2 and 4 ft.
- Halliburton HDRS and HMRS: the high-resolution induction (HRI) curves. The catalogue lists them as
  deep and medium resistivity and gives no resolution.

The match is a hint: it makes the run warn and never changes a result.
"""

import re
from dataclasses import dataclass
from typing import Iterable, Optional

_FEET = {"O": 1.0, "T": 2.0, "F": 4.0}
_SLB = re.compile(r"(?:A[HS]?|HI|TBI)([OTF])(?:10|20|30|60|90|RT)")
_BAKER = re.compile(r"M([124])R[12369X]")
_HAL = re.compile(r"(?:R([OTF])|H([OTF]))(?:10|20|30|60|90|12)")
_HRI = re.compile(r"H[DM]RS")
_DUPLICATE = re.compile(r"(?::\d+|_\d{1,2})$")          # AT90:1 / AT90_2, a repeated mnemonic
_WORDS = re.compile(r"\barray[\s_-]+induction\b|\binduction[\s_-]+array\b", re.IGNORECASE)
_TOOLS = re.compile(r"(?<![A-Z0-9])(?:[QSZ]?AIT(?:-?[A-Z]{1,2})?|HDIL|HRAIX?|ACRT|HIT-?A)(?![A-Z0-9])")
_WORD_FEET = {"one": 1.0, "two": 2.0, "four": 4.0, "1": 1.0, "2": 2.0, "4": 4.0}
_FEET_TEXT = re.compile(r"\b(one|two|four|1|2|4)[\s-]*(?:foot|feet|ft)\b", re.IGNORECASE)
# Names that say nothing about the tool: only for these is the file header read as well.
GENERIC_NAMES = ("RT", "RD", "RDEEP", "RESD", "RES_DEEP", "RESDEEP", "DEEPRES", "DRES", "RES")


@dataclass(frozen=True)
class EnhancedCurve:
    curve: str
    why: str                                # how it was recognised, for the message
    resolution_ft: Optional[float] = None   # None: not stated

    def as_dict(self) -> dict:
        return {"curve": self.curve, "why": self.why, "resolution_ft": self.resolution_ft}


def _by_name(name: str):
    m = _SLB.fullmatch(name) or _HAL.fullmatch(name)
    if m:
        return True, _FEET[next(g for g in m.groups() if g)]
    m = _BAKER.fullmatch(name)
    if m:
        return True, float(m.group(1))
    return bool(_HRI.fullmatch(name)), None


def _by_text(text: str) -> bool:
    return bool(_WORDS.search(text) or _TOOLS.search(text.upper()))


def detect_enhanced(curve, description="", header: Iterable[str] = ()) -> Optional[EnhancedCurve]:
    """The curve as an :class:`EnhancedCurve`, or None when nothing says it is one.

    Reads the mnemonic, then the curve description of the file, then (only for a generic name such
    as RT or RESD) the ``header`` texts, which name the tools of the logging run.
    """
    if not curve:
        return None
    curve = str(curve)
    name = _DUPLICATE.sub("", curve.strip().upper())
    hit, feet = _by_name(name)
    if hit:
        return EnhancedCurve(curve, "by its name", feet)
    text = str(description or "")
    if _by_text(text):
        m = _FEET_TEXT.search(text)
        return EnhancedCurve(curve, "by its description in the file",
                             _WORD_FEET[m.group(1).lower()] if m else None)
    if name in GENERIC_NAMES and any(_by_text(str(t or "")) for t in header):
        return EnhancedCurve(curve, "by the tool named in the file header", None)
    return None


def enhanced_text(found: dict) -> str:
    """The sentence of the run warning and of the page note for ``EnhancedCurve.as_dict()``."""
    feet = found.get("resolution_ft")
    what = (f"an array induction curve matched to {feet:g} ft" if feet
            else "an array or high-resolution induction curve")
    preset = (f"the {feet:g} ft array preset" if feet
              else "the array preset that matches the curve's stated resolution")
    return (f"{found.get('curve')} looks like {what} ({found.get('why')}), so it is probably already "
            f"vertically enhanced and Deconvolution would enhance it twice. Use {preset}, or leave "
            "the step off.")
