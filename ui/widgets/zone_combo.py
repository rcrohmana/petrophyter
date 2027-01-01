"""The Zone list of a depth filter: "All depths" and the zones of the active well."""
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QComboBox

from modules.param_scopes import UNZONED, normalize_zone
from services.export_service import ALL_DEPTHS


def zone_spans(results, tops) -> list:
    """[(zone, top, bottom)] from the results' ZONE column, else the well's tops."""
    spans = []
    if (results is not None and "ZONE" in results.columns
            and "DEPTH" in results.columns):
        zone = results["ZONE"]
        depth = results["DEPTH"]
        for name in zone.dropna().astype(str).unique():
            if not name.strip():
                continue
            d = depth[zone.astype(str) == name].dropna()
            if len(d):
                spans.append((name, float(d.min()), float(d.max())))
    if not spans:
        for fm in getattr(tops, "formations", None) or []:
            spans.append((fm.name, float(fm.top_depth), float(fm.bottom_depth)))
    return sorted(spans, key=lambda s: s[1])


def current_zone_spans(results, tops) -> list:
    """``zone_spans`` by the tops the well has now: they may be newer than the run, whose ZONE
    column then has other zones or none. The samples are shared out as in a run."""
    if tops is not None and results is not None and "DEPTH" in results.columns:
        from modules.pipeline import assign_zones

        labels, _warnings = assign_zones(results["DEPTH"], tops)
        return zone_spans(results[["DEPTH"]].assign(ZONE=labels), tops)
    return zone_spans(results, tops)


class ZoneCombo(QComboBox):
    """``zone_chosen(top, bottom)`` fires only on a user choice; "All depths" gives the ends
    of the log. A depth range set in another way shows as "Custom"."""

    zone_chosen = pyqtSignal(float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setPlaceholderText("Custom")
        self.setMinimumContentsLength(12)
        self.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self._spans = []
        self._blocked = ""
        self.activated.connect(self._on_activated)
        self.set_spans([], 0.0, 0.0)

    def set_spans(self, spans, top: float, bottom: float):
        """List ``spans`` (see ``zone_spans``) of a log from ``top`` to ``bottom``. The choice
        is kept while its zone is still there with the same depths."""
        entries = [(ALL_DEPTHS, float(top), float(bottom))] + [
            s for s in spans            # the samples between the zones are not one interval
            if s[0] != UNZONED and s[2] > s[1] and s[2] > top and s[1] < bottom]
        if entries == self._spans:
            return
        self._spans = entries
        self.blockSignals(True)
        try:
            self.clear()
            self.addItems([name for name, _t, _b in entries])
            self.setCurrentIndex(0)
        finally:
            self.blockSignals(False)
        self._sync_enabled()

    def set_blocked(self, reason: str = ""):
        """A ``reason`` why no zone can be chosen now; "" when one can."""
        self._blocked = reason
        self._sync_enabled()

    def _sync_enabled(self):
        has_zones = len(self._spans) > 1
        self.setEnabled(has_zones and not self._blocked)
        self.setToolTip(self._blocked or (
            "Go to the depths of a zone" if has_zones
            else "No formation tops are loaded for this well"))

    def span_of(self, zone: str):
        """``(index, top, bottom)`` of a zone by name, or None."""
        wanted = normalize_zone(zone)
        for index, (name, top, bottom) in enumerate(self._spans[1:], start=1):
            if normalize_zone(name) == wanted:
                return index, top, bottom
        return None

    def set_custom(self):
        self.setCurrentIndex(-1)

    def follow(self, top: float, bottom: float, tolerance: float = 0.11):
        """Show the entry whose depths these are, else "Custom"."""
        for index, (_name, t, b) in enumerate(self._spans):
            if abs(t - top) <= tolerance and abs(b - bottom) <= tolerance:
                if index != self.currentIndex():
                    self.setCurrentIndex(index)
                return
        self.set_custom()

    def _on_activated(self, index: int):
        if 0 <= index < len(self._spans):
            _name, top, bottom = self._spans[index]
            self.zone_chosen.emit(top, bottom)
