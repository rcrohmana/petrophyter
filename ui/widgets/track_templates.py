"""Track templates: which tracks a log shows, and what is on them.

A template is a list of tracks. A track either lists its curves, each with its scale, colour and
line, and the fills between them, or it takes its *content* from the results: the porosity
track of Standard Evaluation, for example, draws whichever porosities the run gave. The three
built-in templates cannot be changed. Templates of the user are kept on this computer and can be
written to and read from JSON files.

Pure module apart from the two functions at the end that read and write the settings.
"""

import json
import math
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from themes.tokens import PLOT_COLORS

from .track_specs import TRACK_SPECS

FORMAT = "petrophyter_track_template"
FORMAT_VERSION = 1

CURVES = "curves"                    # a track with its own list of curves
# Contents that come from the results, with the title they have by default.
CONTENTS: Dict[str, str] = {
    "gr_vsh": "GR/Vsh",
    "porosity": "Porosity",
    "sw": "Sw",
    "resistivity": "RT/Perm",
    "flags": "Flags",
    "hcpv": "HCPV",
    "rock_type": "Rock Type",
    "shf_residual": "Sw − Sw SHF",
    "bulk_volume": "Bulk Volume",
}
# These tracks are there only when the results have something for them.
WHEN_PRESENT = ("hcpv", "rock_type", "shf_residual")
SCALES = ("linear", "log")
STYLES = ("solid", "dashed", "dotted")
MAX_TRACKS, MAX_CURVES, MAX_FILLS = 12, 12, 6
MIN_WIDTH, MAX_WIDTH = 0.5, 4.0
MAX_NAME = 60


class TemplateError(ValueError):
    """A template that cannot be used; the message says why, in words for the user."""


@dataclass(frozen=True)
class TemplateCurve:
    """A curve of a track. ``lo`` is at the left edge and ``hi`` at the right, so ``lo > hi``
    is a reversed scale. ``color`` is a name in ``PLOT_COLORS``."""

    name: str
    lo: float
    hi: float
    unit: str = ""
    scale: str = "linear"
    color: str = "SW_DEFAULT"
    style: str = "solid"

    @property
    def label(self) -> str:
        return f"{self.name} ({self.unit})" if self.unit else self.name


@dataclass(frozen=True)
class TemplateFill:
    """Shading where the curve ``left`` runs to the left of the curve ``right`` on the track."""

    name: str
    left: str
    right: str
    color: str


@dataclass(frozen=True)
class TemplateTrack:
    id: str
    title: str
    content: str = CURVES
    width: float = 1.0
    curves: Tuple[TemplateCurve, ...] = ()
    fills: Tuple[TemplateFill, ...] = ()


@dataclass(frozen=True)
class TrackTemplate:
    id: str
    name: str
    tracks: Tuple[TemplateTrack, ...]
    builtin: bool = field(default=False, compare=False)

    @property
    def needs_run(self) -> bool:
        """Whether it shows results, so there is nothing to see before a run."""
        return any(track.content != CURVES for track in self.tracks)

    def index_of(self, content: str) -> Optional[int]:
        """The track with this content from the results, or None."""
        return next((i for i, t in enumerate(self.tracks) if t.content == content), None)

    def curve_names(self) -> List[str]:
        """The curves the tracks list by name, each once."""
        return list(dict.fromkeys(c.name for t in self.tracks for c in t.curves))


def _auto(content: str, width: float = 1.0) -> TemplateTrack:
    return TemplateTrack(content, CONTENTS[content], content, width)


STANDARD = TrackTemplate("standard", "Standard Evaluation", tuple(
    _auto(content) for content in ("gr_vsh", "porosity", "sw", "resistivity", "flags", "hcpv",
                                   "rock_type", "shf_residual")), builtin=True)

_OHMM = dict(lo=0.2, hi=2000.0, unit="ohm.m", scale="log")
RAW = TrackTemplate("raw_triple_combo", "Raw Triple-Combo", (
    TemplateTrack("lithology", "Lithology", curves=(
        TemplateCurve("GR", 0.0, 150.0, "API", color="GR"),
        TemplateCurve("CALI", 6.0, 16.0, "in", color="CALI", style="dashed"),
        TemplateCurve("BS", 6.0, 16.0, "in", color="BIT_SIZE"),
    ), fills=(TemplateFill("Washout", "BS", "CALI", "WASHOUT_FILL"),)),
    TemplateTrack("resistivity", "Resistivity", curves=(
        TemplateCurve("RT", color="RT", **_OHMM),
        TemplateCurve("RM", color="RM", style="dashed", **_OHMM),
        TemplateCurve("RS", color="SW_DEFAULT", style="dashed", **_OHMM),
        TemplateCurve("RXO", color="RXO", style="dotted", **_OHMM),
    )),
    TemplateTrack("neutron_density", "Neutron-Density", curves=(
        TemplateCurve("RHOB", 1.95, 2.95, "g/cc", color="RHOB"),
        TemplateCurve("NPHI", 0.45, -0.15, "v/v", color="NPHI_TRACK", style="dashed"),
    ), fills=(
        TemplateFill("Crossover", "RHOB", "NPHI", "GAS_CROSSOVER"),
        TemplateFill("Shale", "NPHI", "RHOB", "SHALE_FILL"),
    )),
), builtin=True)

CPI = TrackTemplate("cpi_summary", "CPI Interpretation Summary", (
    _auto("gr_vsh"), _auto("resistivity"), _auto("porosity"), _auto("sw"),
    _auto("bulk_volume", 1.5), _auto("flags"), _auto("rock_type"),
), builtin=True)

BUILTINS: Tuple[TrackTemplate, ...] = (STANDARD, RAW, CPI)
BUILTIN_IDS = frozenset(t.id for t in BUILTINS)


# ---- what the Track Editor offers ----------------------------------------------------------
# Colours by the word for them; each is a name in PLOT_COLORS, so it follows the theme.
CURVE_COLORS: Dict[str, str] = {
    "GR": "Green", "PHIT": "Lime", "PHIN": "Teal", "PHIE": "Light blue", "RM": "Mid blue",
    "NPHI_TRACK": "Blue", "SW": "Purple", "DT": "Magenta", "RT_SW": "Pink",
    "RHOB": "Red", "RXO": "Dark red", "PERM_WR": "Orange", "CALI": "Rust", "VSH": "Brown",
    "PERM": "Gold", "BIT_SIZE": "Blue grey", "SW_DEFAULT": "Grey",
    "RT": "Black or white",
}
FILL_COLORS: Dict[str, str] = {
    "GAS_CROSSOVER": "Yellow", "SHALE_FILL": "Brown", "WASHOUT_FILL": "Blue grey",
    "BV_HYDROCARBON": "Green", "BV_FREE_WATER": "Light blue", "BV_BOUND_WATER": "Dark blue",
    "BV_MATRIX": "Sand", "PHID": "Red",
}


def default_curve(name: str, values=None, unit: str = "") -> TemplateCurve:
    """``name`` on its usual scale, else on one that holds nearly all of ``values``."""
    for curve in (c for t in RAW.tracks for c in t.curves):
        if curve.name == name:
            return curve
    color = name if name in PLOT_COLORS else "SW_DEFAULT"
    for spec in TRACK_SPECS.values():
        for c in spec.curves:
            if c.name == name:
                return TemplateCurve(name, c.lo, c.hi, c.unit, c.scale, color)
    lo, hi = 0.0, 1.0
    if values is not None:
        values = np.asarray(values, dtype=float)
        values = values[np.isfinite(values)]
        if len(values):
            low, high = (float(v) for v in np.percentile(values, (1, 99)))
            step = 10.0 ** math.floor(math.log10(max(high - low, abs(high) * 0.1, 1e-3)))
            lo = round(math.floor(low / step) * step, 6)
            hi = round(math.ceil(high / step) * step, 6)
            if hi <= lo:
                hi = round(lo + step, 6)
    return TemplateCurve(name[:MAX_NAME], lo, hi, unit[:MAX_NAME], color=color)


def unique_name(name: str, taken) -> str:
    """``name``, with a number when another template has it."""
    found, n = name, 2
    while found in taken:
        tail = f" ({n})"
        found, n = name[:MAX_NAME - len(tail)] + tail, n + 1
    return found


# ---- JSON ---------------------------------------------------------------------------------
def to_dict(template: TrackTemplate) -> Dict[str, Any]:
    """The template as plain data for JSON."""
    tracks = []
    for t in template.tracks:
        entry: Dict[str, Any] = {"id": t.id, "title": t.title, "content": t.content,
                                 "width": t.width}
        if t.content == CURVES:
            entry["curves"] = [
                {"name": c.name, "unit": c.unit, "lo": c.lo, "hi": c.hi, "scale": c.scale,
                 "color": c.color, "style": c.style} for c in t.curves]
            entry["fills"] = [{"name": f.name, "left": f.left, "right": f.right,
                               "color": f.color} for f in t.fills]
        tracks.append(entry)
    return {"format": FORMAT, "version": FORMAT_VERSION, "id": template.id,
            "name": template.name, "tracks": tracks}


def _text(value, what: str, empty_ok: bool = False) -> str:
    if not isinstance(value, str) or (not value.strip() and not empty_ok):
        raise TemplateError(f"{what} is missing")
    if len(value) > MAX_NAME:
        raise TemplateError(f"{what} is longer than {MAX_NAME} characters")
    return value.strip()


def _number(value, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise TemplateError(f"{what} is not a number")
    return float(value)


def _choice(value, options, what: str) -> str:
    if not isinstance(value, str) or value not in options:
        raise TemplateError(f"{what} {value!r} is not known")
    return value


def _entries(value, what: str, most: int, least: int = 0) -> list:
    if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
        raise TemplateError(f"{what} are not a list")
    if not least <= len(value) <= most:
        raise TemplateError(f"{what}: {len(value)} given, {least} to {most} possible")
    return value


def _curve(data: dict, where: str) -> TemplateCurve:
    name = _text(data.get("name"), f"{where}: a curve name")
    what = f"{where}, {name}"
    scale = _choice(data.get("scale", "linear"), SCALES, f"{what}: scale")
    lo, hi = (_number(data.get(k), f"{what}: the {side} scale value")
              for k, side in (("lo", "left"), ("hi", "right")))
    if lo == hi:
        raise TemplateError(f"{what}: both scale values are {lo:g}")
    if scale == "log" and min(lo, hi) <= 0:
        raise TemplateError(f"{what}: a log scale needs values above 0")
    return TemplateCurve(
        name, lo, hi, _text(data.get("unit", ""), f"{what}: the unit", empty_ok=True), scale,
        _choice(data.get("color", "SW_DEFAULT"), PLOT_COLORS, f"{what}: colour"),
        _choice(data.get("style", "solid"), STYLES, f"{what}: line style"))


def _track(data: dict, number: int) -> TemplateTrack:
    title = _text(data.get("title"), f"Track {number}: the title")
    where = f"Track {number} ({title})"
    content = _choice(data.get("content", CURVES), (CURVES, *CONTENTS), f"{where}: content")
    width = _number(data.get("width", 1.0), f"{where}: the width")
    if not MIN_WIDTH <= width <= MAX_WIDTH:
        raise TemplateError(f"{where}: the width must be {MIN_WIDTH:g} to {MAX_WIDTH:g}")
    curves: Tuple[TemplateCurve, ...] = ()
    fills: Tuple[TemplateFill, ...] = ()
    if content == CURVES:
        curves = tuple(_curve(c, where) for c in _entries(
            data.get("curves", []), f"{where}: curves", MAX_CURVES, 1))
        names = [c.name for c in curves]
        if len(set(names)) < len(names):
            raise TemplateError(f"{where}: a curve is listed twice")
        fills = tuple(
            TemplateFill(_text(f.get("name"), f"{where}: a fill name"),
                         _choice(f.get("left"), names, f"{where}: fill curve"),
                         _choice(f.get("right"), names, f"{where}: fill curve"),
                         _choice(f.get("color"), PLOT_COLORS, f"{where}: fill colour"))
            for f in _entries(data.get("fills", []), f"{where}: fills", MAX_FILLS))
        if len({f.name for f in fills}) < len(fills):
            raise TemplateError(f"{where}: two fills have the same name")
        if any(f.left == f.right for f in fills):
            raise TemplateError(f"{where}: a fill needs two different curves")
    return TemplateTrack(_text(data.get("id"), f"{where}: the id"), title, content, width,
                         curves, fills)


def from_dict(data) -> TrackTemplate:
    """The template in ``data``; raises ``TemplateError`` with the reason when it is broken."""
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise TemplateError("This is not a Petrophyter track template")
    version = data.get("version")
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise TemplateError("The version of the template is not known")
    if version > FORMAT_VERSION:
        raise TemplateError("The template was made by a newer Petrophyter")
    tracks = tuple(_track(t, i + 1) for i, t in enumerate(
        _entries(data.get("tracks"), "Tracks", MAX_TRACKS, 1)))
    if len({t.id for t in tracks}) < len(tracks):
        raise TemplateError("Two tracks have the same id")
    contents = [t.content for t in tracks if t.content != CURVES]
    if len(set(contents)) < len(contents):
        raise TemplateError("A track with the same content is there twice")
    ident = _text(data.get("id"), "The id of the template")
    return TrackTemplate(ident, _text(data.get("name"), "The name of the template"), tracks)


def read_file(path: str) -> TrackTemplate:
    """The template in a JSON file; ``TemplateError`` when there is none to use."""
    try:
        with open(path, encoding="utf-8-sig") as handle:
            data = json.load(handle)
    except OSError as error:
        raise TemplateError(f"The file could not be read: {error.strerror or error}") from error
    except (ValueError, RecursionError) as error:
        raise TemplateError("The file is not valid JSON") from error
    return from_dict(data)


def write_file(template: TrackTemplate, path: str):
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(to_dict(template), handle, indent=2, ensure_ascii=False)
        handle.write("\n")


def unique_id(name: str, taken) -> str:
    """An id made from ``name`` that is not in ``taken`` or built in."""
    base = "user_" + (re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "template")[:40]
    ident, n = base, 2
    while ident in BUILTIN_IDS or ident in taken:
        ident, n = f"{base}_{n}", n + 1
    return ident


# ---- templates of the user, kept on this computer -------------------------------------------
KEY = "log/track_templates"


def _settings():
    from PyQt6.QtCore import QSettings

    return QSettings(QSettings.defaultFormat(), QSettings.Scope.UserScope, "Petrophyter Team",
                     "Petrophyter")


def load_user() -> Tuple[List[TrackTemplate], List[str]]:
    """``(templates, problems)``. A broken template is left out with a line that says why; the
    others still load."""
    stored = _settings().value(KEY, "")
    if not stored:
        return [], []
    try:
        entries = json.loads(stored)
        if not isinstance(entries, list):
            raise ValueError("no list")
    except (TypeError, ValueError, RecursionError):
        return [], ["The saved log templates could not be read."]
    templates: List[TrackTemplate] = []
    problems = []
    for entry in entries:
        name = entry.get("name") if isinstance(entry, dict) else None
        try:
            template = from_dict(entry)
            if template.id in BUILTIN_IDS or any(t.id == template.id for t in templates):
                raise TemplateError("its id is used by another template")
        except TemplateError as error:
            problems.append(f"Log template {name or 'without a name'} was left out: {error}.")
            continue
        templates.append(template)
    return templates, problems


def save_user(templates) -> None:
    _settings().setValue(KEY, json.dumps([to_dict(t) for t in templates], ensure_ascii=False))
