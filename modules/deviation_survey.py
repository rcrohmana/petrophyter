"""TVD from a deviation survey by minimum curvature (pure: numpy and pandas, no Qt).

A survey is a list of stations ``[md, inclination, azimuth or None]`` (ft, degrees, degrees)
with an optional tie-in ``[md, tvd]`` in ft. :func:`survey_path` turns it into a
:class:`SurveyPath`, which gives the TVD of any measured depth on the arc between stations.

What a well stores (``WellDataset.survey``, saved in the session) is the plain record of
:func:`make_record`; :func:`clean_record` reads one back from a file.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from modules.formation_tops import _cell_text, _is_blank, _tokenize
from modules.las_utils import COMMON_NULL_VALUES
from modules.table_reader import read_table
from modules.well_matching import (
    fill_down_wells, find_well_column, group_well_names, group_key, merged_cell_pattern_applies,
)

M_TO_FT = 3.28084
# A survey that starts at or above this MD is taken from MD = TVD = 0.
SURFACE_START_FT = 100.0
# Below this dogleg (rad) an interval is straight.
STRAIGHT_RAD = 1e-6
# The curvature of an interval that turns (almost) half round is not defined.
MAX_DOGLEG_RAD = math.radians(175.0)
# Notes on the stations (they change no result).
WIDE_SPACING_FT = 500.0
HIGH_DOGLEG_DEG_PER_100FT = 10.0
RADIANS_BELOW = 3.2
RADIANS_HEADER_DEG = 5.0
EXTRAPOLATION_WARN_SHARE = 0.05
TIE_IN_TOL_FT = 1.0

INFO, WARNING = "TVD_SURVEY_INFO", "TVD_SURVEY_NOTE"     # issue codes
Issue = Tuple[str, str]

_MD_ALIASES = ("md", "measured depth", "depth", "dept")
_INC_ALIASES = ("inclination", "incl", "inc", "deviation", "devi", "dev", "hdev", "angle")
_AZI_ALIASES = ("azimuth", "azim", "azi", "hazi", "az")
_FEET, _METRES = {"ft", "feet", "foot"}, {"m", "meter", "meters", "metre", "metres", "mt"}


# --------------------------------------------------------------------------- geometry
def _doglegs(inc: np.ndarray, azi: np.ndarray) -> np.ndarray:
    """Angle (rad) between the directions of neighbouring stations.

    Where one of the two azimuths is missing the well is taken to turn in one vertical plane.
    """
    i1, i2 = inc[:-1], inc[1:]
    turn = azi[1:] - azi[:-1]
    turn = np.where(np.isfinite(turn), turn, 0.0)
    # The haversine form of cos b = cos(I2-I1) - sin I1 sin I2 (1 - cos(A2-A1)); it keeps
    # its precision for the small angles where arccos loses it.
    h = np.sin((i2 - i1) / 2) ** 2 + np.sin(i1) * np.sin(i2) * np.sin(turn / 2) ** 2
    return 2.0 * np.arcsin(np.sqrt(np.clip(h, 0.0, 1.0)))


@dataclass
class SurveyPath:
    """TVD (ft) as a function of MD (ft) along the stations of a survey."""

    md: np.ndarray
    inc: np.ndarray             # rad
    dogleg: np.ndarray          # rad, one per interval
    tvd: np.ndarray             # at the stations
    slope_above: float          # dTVD/dMD above the first station
    note: str = ""              # how the first station got its TVD, when that is an assumption

    def at(self, md):
        """TVD at measured depth(s): on the arc between stations, straight outside them."""
        x = np.asarray(md, dtype=float)
        k = np.clip(np.searchsorted(self.md, x, side="right") - 1, 0, len(self.md) - 2)
        length = self.md[k + 1] - self.md[k]
        beta = self.dogleg[k]
        c1, c2 = np.cos(self.inc[k]), np.cos(self.inc[k + 1])
        f = (x - self.md[k]) / length
        straight = beta < STRAIGHT_RAD
        b = np.where(straight, 1.0, beta)
        arc = ((np.cos((1.0 - f) * b) - np.cos(b)) * c1 + (1.0 - np.cos(f * b)) * c2) \
            / (b * np.sin(b))
        out = self.tvd[k] + length * np.where(straight, f * (c1 + c2) / 2.0, arc)
        out = np.where(x < self.md[0], self.tvd[0] + self.slope_above * (x - self.md[0]), out)
        return np.where(x > self.md[-1],
                        self.tvd[-1] + math.cos(self.inc[-1]) * (x - self.md[-1]), out)

    def outside_share(self, md) -> float:
        """Share of the finite depths above the first or below the last station."""
        x = np.asarray(md, dtype=float)
        x = x[np.isfinite(x)]
        return float(np.mean((x < self.md[0]) | (x > self.md[-1]))) if len(x) else 0.0


def survey_path(stations: Sequence, tie_in: Optional[Sequence] = None) -> SurveyPath:
    """The path through ``stations``; ValueError (a sentence) when it cannot be computed.

    Tie-in: the point given; else MD = TVD = 0 when the survey starts within
    ``SURFACE_START_FT`` of the depth reference; else the well is vertical from the surface
    to the first station, which :attr:`SurveyPath.note` says.
    """
    table = np.array([[np.nan if v is None else float(v) for v in row] for row in stations],
                     dtype=float).reshape(-1, 3)
    if len(table) < 2:
        raise ValueError("A deviation survey needs at least two stations.")
    md, inc_deg, azi_deg = table.T
    if not np.all(np.isfinite(md)) or np.any(np.diff(md) <= 0):
        raise ValueError("The measured depths of the survey must increase.")
    if not np.all((inc_deg >= 0) & (inc_deg <= 180)):
        raise ValueError("Every station needs an inclination of 0 to 180 degrees.")
    note, slope_above = "", 1.0
    if tie_in is None and 0.0 < md[0] <= SURFACE_START_FT:
        md = np.insert(md, 0, 0.0)
        inc_deg, azi_deg = np.insert(inc_deg, 0, 0.0), np.insert(azi_deg, 0, azi_deg[0])
    elif tie_in is None and md[0] > SURFACE_START_FT:
        note = (f"The survey starts at {md[0]:,.0f} ft MD and has no tie-in: the well is taken "
                "as vertical above that depth.")
    inc, azi = np.radians(inc_deg), np.radians(azi_deg)
    beta = _doglegs(inc, azi)
    if np.any(beta > MAX_DOGLEG_RAD):
        at = md[int(np.argmax(beta)) + 1]
        raise ValueError(f"The station at {at:,.0f} ft MD turns the well right round; check its "
                         "angles.")
    safe = np.where(beta < STRAIGHT_RAD, 1.0, beta)
    ratio = np.where(beta < STRAIGHT_RAD, 1.0, 2.0 / safe * np.tan(safe / 2.0))
    steps = np.diff(md) / 2.0 * (np.cos(inc[:-1]) + np.cos(inc[1:])) * ratio
    tvd = np.concatenate([[0.0], np.cumsum(steps)])
    if tie_in is None:
        tvd = tvd + md[0]
        return SurveyPath(md, inc, beta, tvd, 1.0, note)
    problem = tie_in_problem(tie_in)
    if problem:
        raise ValueError(problem)
    slope_above = math.cos(inc[0])
    path = SurveyPath(md, inc, beta, tvd, slope_above)
    path.tvd = tvd + (float(tie_in[1]) - float(path.at(float(tie_in[0]))))
    return path


def tie_in_problem(tie_in) -> str:
    """Why a tie-in (MD, TVD in ft) cannot be used, or an empty text."""
    try:
        md, tvd = (float(v) for v in tie_in)
    except (TypeError, ValueError):
        return "The tie-in needs a measured depth and a TVD."
    if not (math.isfinite(md) and math.isfinite(tvd)):
        return "The tie-in needs a measured depth and a TVD."
    if md < 0:
        return "The tie-in depth cannot be negative."
    if tvd > md + TIE_IN_TOL_FT:
        return f"The tie-in TVD ({tvd:,.1f} ft) is deeper than its measured depth ({md:,.1f} ft)."
    return ""


def station_issues(stations: Sequence, deviation: Optional[float] = None) -> List[Issue]:
    """``(issue code, text)`` for what looks unusual in the stations.

    ``deviation`` is the largest angle (degrees) the header or a log curve reports, used to
    spot a survey written in radians.
    """
    table = np.array([[np.nan if v is None else float(v) for v in row] for row in stations],
                     dtype=float).reshape(-1, 3)
    md, inc, azi = table.T
    out: List[Issue] = []
    if len(md) < 2:
        return out
    top = float(np.nanmax(inc))
    if 0 < top < RADIANS_BELOW and deviation is not None and deviation > RADIANS_HEADER_DEG:
        out.append((WARNING, f"The largest inclination of the survey is {top:.2f}, but the well "
                             f"reports a deviation of {deviation:.0f} degrees: the survey may be "
                             "in radians. It was read as degrees."))
    inclined = inc > 0
    missing = int(np.sum(inclined & ~np.isfinite(azi)))
    if missing and not np.any(np.isfinite(azi)):
        out.append((INFO, "The survey has no azimuth: the well is taken to turn in one vertical "
                          "plane. The TVD is slightly too deep if it also turns sideways."))
    elif missing:
        out.append((INFO, f"{missing} inclined station(s) have no azimuth: the well is taken to "
                          "turn in one vertical plane there."))
    gaps = np.diff(md)
    wide = int(np.argmax(gaps))
    if gaps[wide] > WIDE_SPACING_FT:
        out.append((INFO, f"Stations are up to {gaps[wide]:,.0f} ft apart (from {md[wide]:,.0f} "
                          "ft MD): doglegs in between are smoothed."))
    severity = np.degrees(_doglegs(np.radians(inc), np.radians(azi))) / gaps * 100.0
    worst = int(np.argmax(severity))
    if severity[worst] > HIGH_DOGLEG_DEG_PER_100FT:
        out.append((WARNING, f"The dogleg severity reaches {severity[worst]:.1f} degrees per 100 "
                             f"ft at {md[worst + 1]:,.0f} ft MD; check that station."))
    return out


# --------------------------------------------------------------------------- the stored record
def make_record(stations, tie_in=None, use: bool = True, source: str = "",
                sha256: Optional[str] = None) -> dict:
    """The plain (JSON) record of a well's survey; ValueError when it has no path."""
    rows = [[float(md), float(inc), None if azi is None or not math.isfinite(azi) else float(azi)]
            for md, inc, azi in stations]
    tie = None if tie_in is None else [float(tie_in[0]), float(tie_in[1])]
    survey_path(rows, tie)
    record = {"stations": rows, "tie_in": tie, "use": bool(use),
              "source": os.path.basename(str(source or ""))}
    if sha256:
        record["sha256"] = str(sha256)
    return record


def clean_record(raw) -> dict:
    """A record read from a session, or ``{}`` when it does not hold a usable survey."""
    if not isinstance(raw, dict) or not raw.get("stations"):
        return {}
    try:
        return make_record(raw["stations"], raw.get("tie_in"), raw.get("use") is True,
                           raw.get("source") or "", raw.get("sha256"))
    except (TypeError, ValueError, KeyError):
        return {}


# --------------------------------------------------------------------------- reading a file
@dataclass
class SurveyPart:
    """The stations of one well of a file."""

    name: str                                   # as written in the file; "" without a well column
    stations: List[list] = field(default_factory=list)
    duplicates: int = 0


@dataclass
class SurveyFile:
    parts: List[SurveyPart]
    well_kind: str = "name"
    depth_unit: str = "FT"                      # the unit the depths were read in
    unit_known: bool = False                    # stated by the file or chosen
    excluded: List[Tuple[int, str]] = field(default_factory=list)   # (file line, reason)

    def notes(self) -> List[str]:
        out = []
        if not self.unit_known:
            out.append("The file does not state the unit of its depths; feet were assumed.")
        if self.excluded:
            lines = ", ".join(str(n) for n, _ in self.excluded[:3])
            more = "..." if len(self.excluded) > 3 else ""
            reasons = "; ".join(dict.fromkeys(r for _, r in self.excluded))
            out.append(f"{len(self.excluded)} row(s) left out (line {lines}{more}): {reasons}.")
        doubled = sum(p.duplicates for p in self.parts)
        if doubled:
            out.append(f"{doubled} repeated station(s) dropped; the first at each depth was kept.")
        return out


def _find(df, aliases, used=()):
    tokens = {c: set(_tokenize(str(c))) for c in df.columns if c not in used}
    for alias in aliases:
        wanted = _tokenize(alias)
        for col, have in tokens.items():
            if wanted and all(t in have for t in wanted):
                return col
    return None


def _columns(df) -> Dict[str, Optional[str]]:
    well, kind = find_well_column(df, _find)
    used = [well] if well is not None else []
    out = {"well": well, "kind": kind}
    for role, aliases in (("inc", _INC_ALIASES), ("azi", _AZI_ALIASES), ("md", _MD_ALIASES)):
        out[role] = _find(df, aliases, used)
        if out[role] is not None:
            used.append(out[role])
    return out


def read_survey(source, depth_unit: str = "Auto") -> SurveyFile:
    """Read a survey table (CSV, TXT, XLSX): MD, inclination and optionally azimuth and well.

    ``depth_unit`` is ``"Auto"`` (header or unit row, else feet), ``"FT"`` or ``"M"``. Depths
    are returned in feet, sorted, one station per depth. ValueError when no well of the file
    has two usable stations.
    """
    def usable(df):
        cols = _columns(df)
        return cols["md"] is not None and cols["inc"] is not None

    table = read_table(source, usable)
    df, cols = table.frame, _columns(table.frame)
    if not usable(df):
        raise ValueError("The file needs a measured depth and an inclination column. "
                         f"Columns found: {', '.join(map(str, df.columns))}.")
    if "tvd" in _tokenize(str(cols["md"])):
        raise ValueError(f"Column {cols['md']} is a TVD; the survey needs measured depths.")
    lines = list(table.line_numbers) or list(range(2, len(df) + 2))
    tokens = set(_tokenize(str(cols["md"])))
    stated = "M" if tokens & _METRES else "FT" if tokens & _FEET else table.unit_row_unit
    stated = stated if stated in ("M", "FT") else None
    chosen = str(depth_unit or "").upper()
    unit = chosen if chosen in ("M", "FT") else stated or "FT"
    result = SurveyFile([], cols["kind"], unit, chosen in ("M", "FT") or stated is not None)

    def numbers(col):
        if col is None:
            return np.full(len(df), np.nan)
        values = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=float).copy()
        values[np.isin(values, np.asarray(COMMON_NULL_VALUES, dtype=float))] = np.nan
        return values

    md, inc, azi = (numbers(cols[r]) for r in ("md", "inc", "azi"))
    wells = [_cell_text(v) for v in df[cols["well"]]] if cols["well"] is not None else []
    if wells and not any(wells):
        wells = []
    if wells and merged_cell_pattern_applies(wells, md.tolist()):
        wells = [w or "" for w in fill_down_wells(wells)]
    groups: Dict[str, list] = {}
    for i in range(len(df)):
        reason = None
        if wells and not wells[i]:
            reason = "no well name"
        elif not np.isfinite(md[i]) or md[i] < 0:
            reason = "no measured depth"
        elif not np.isfinite(inc[i]):
            reason = "no inclination"
        elif not 0.0 <= inc[i] <= 180.0:
            reason = "inclination outside 0 to 180 degrees"
        elif cols["azi"] is not None and not _is_blank(df[cols["azi"]].iloc[i]) \
                and np.isfinite(azi[i]) and not 0.0 <= azi[i] <= 360.0:
            reason = "azimuth outside 0 to 360 degrees"
        if reason:
            result.excluded.append((lines[i], reason))
            continue
        key = group_key(wells[i], cols["kind"]) if wells else ""
        groups.setdefault(key, []).append(
            [md[i] * (M_TO_FT if unit == "M" else 1.0), inc[i],
             azi[i] if np.isfinite(azi[i]) else None])
    spellings = group_well_names(wells, cols["kind"]) if wells else {"": [""]}
    for key, rows in groups.items():
        part = SurveyPart(spellings[key][0])
        for row in sorted(rows, key=lambda r: r[0]):
            if part.stations and row[0] == part.stations[-1][0]:
                part.duplicates += 1
            else:
                part.stations.append([None if v is None else float(v) for v in row])
        if len(part.stations) >= 2:
            result.parts.append(part)
        else:
            result.excluded.append((lines[0], f"{part.name or 'the file'} has one station only"))
    if not result.parts:
        reasons = "; ".join(dict.fromkeys(r for _, r in result.excluded)) or "it is empty"
        raise ValueError(f"The file has no survey with two usable stations: {reasons}.")
    return result
