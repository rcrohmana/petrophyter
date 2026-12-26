"""The Cutoffs page of the Parameters window.

One block per cutoff: its name and what it decides, a box to type the value, the distribution of
that curve in the active well's last run with the cutoff drawn on it, the slider, and the share
of the samples that pass. Below the three blocks, the thicknesses these cutoffs would give.

The distribution and the thicknesses are a preview from results that exist: nothing is run or
written here. ``set_preview`` gives the curves; without them the page says what to do.
"""
from typing import Dict, Optional

import numpy as np
from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import (
    QDoubleSpinBox, QGridLayout, QHBoxLayout, QLabel, QSizePolicy, QSlider, QVBoxLayout,
    QWidget,
)

from modules.pipeline import cutoff_preview
from themes.colors import get_color
from themes.helpers import set_status
from themes.tokens import SPACING as SP
from ui.widgets.section import section_label, subsection_label

# key, title, what it decides, slider maximum (hundredths), default (hundredths), passes below
ROWS = (
    ("vsh", "Shale volume (Vsh)", "Gross sand: Vsh below the cutoff", 100, 40, True),
    ("phi", "Effective porosity (PHIE)",
     "Net reservoir: gross sand, PHIE above the cutoff", 30, 8, False),
    ("sw", "Water saturation (Sw)", "Net pay: net reservoir, Sw below the cutoff",
     100, 60, True),
)
PARAM_OF = {"vsh": "vsh_cutoff", "phi": "phi_cutoff", "sw": "sw_cutoff"}
BINS = 50
HISTOGRAM_HEIGHT = 46
EDGE = 8                    # the slider's handle is centred this far inside its ends
NO_PREVIEW = "Run the analysis to see the distribution of the active well."
NO_RESULT = "Run the analysis to see the thicknesses these cutoffs give."


class CutoffHistogram(QWidget):
    """Distribution of one curve; the samples that pass the cutoff are in the accent colour."""

    def __init__(self, maximum: float, passes_below: bool, parent=None):
        super().__init__(parent)
        self._max = float(maximum)
        self._below = bool(passes_below)
        self._counts = None
        self._cutoff = 0.0
        self.setFixedHeight(HISTOGRAM_HEIGHT)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def set_values(self, values):
        """``values``: the curve's samples (NaN allowed), or None for no preview."""
        counts = None
        if values is not None:
            v = np.asarray(values, dtype=float)
            v = v[np.isfinite(v)]
            if v.size:
                counts, _ = np.histogram(np.clip(v, 0.0, self._max), bins=BINS,
                                         range=(0.0, self._max))
        self._counts = counts
        self.update()

    def set_cutoff(self, value: float):
        self._cutoff = float(value)
        self.update()

    def has_data(self) -> bool:
        return self._counts is not None

    def paintEvent(self, _event):                                  # noqa: N802 (Qt name)
        painter = QPainter(self)
        area = QRectF(EDGE, 1, max(1.0, self.width() - 2 * EDGE), self.height() - 2)
        base = QColor(get_color("border"))
        painter.setPen(QPen(base, 1))
        painter.drawLine(int(area.left()), int(area.bottom()), int(area.right()),
                         int(area.bottom()))
        if self._counts is None:
            painter.setPen(QColor(get_color("text_muted")))
            painter.drawText(area, Qt.AlignmentFlag.AlignCenter, NO_PREVIEW)
            return
        top = float(self._counts.max()) or 1.0
        passing, failing = QColor(get_color("accent")), QColor(get_color("border"))
        if not self.isEnabled():
            passing = QColor(get_color("text_muted"))
        width = area.width() / BINS
        edge = self._cutoff / self._max * BINS      # the cutoff, in bins
        painter.setPen(Qt.PenStyle.NoPen)
        for i, count in enumerate(self._counts):
            if not count:
                continue
            height = max(1.0, count / top * (area.height() - 1))
            centre = i + 0.5
            ok = centre < edge if self._below else centre > edge
            painter.setBrush(passing if ok else failing)
            painter.drawRect(QRectF(area.left() + i * width + 0.5, area.bottom() - height,
                                    max(1.0, width - 1.0), height))
        x = area.left() + min(max(self._cutoff / self._max, 0.0), 1.0) * area.width()
        painter.setPen(QPen(QColor(get_color("text_primary")), 1))
        painter.drawLine(int(x), int(area.top()), int(x), int(area.bottom()))


class CutoffParamsGroup(QWidget):
    """Vsh, PHIE and Sw cutoffs: slider and number box, with a preview of what passes."""

    params_changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._curves = None          # {"vsh": array, "phi": array, "sw": array} of the preview
        self._step = 0.0
        self._caption = ""
        self._setup_ui()

    def _setup_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(SP["md"])
        self.histograms, self.pass_labels = {}, {}
        for key, title, rule, maximum, value, below in ROWS:
            grid = QGridLayout()
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setHorizontalSpacing(SP["sm"])
            grid.setVerticalSpacing(SP["xs"])
            grid.setColumnStretch(0, 1)
            spin = QDoubleSpinBox()
            spin.setObjectName("CutoffValue")
            spin.setRange(0.0, maximum / 100)
            spin.setDecimals(2)
            spin.setSingleStep(0.01)
            spin.setValue(value / 100)
            spin.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            spin.setFixedWidth(84)
            spin.setToolTip(f"Type the cutoff (0 to {maximum / 100:.2f}) or drag the slider")
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(0, maximum)
            slider.setPageStep(5)
            slider.setValue(value)
            histogram = CutoffHistogram(maximum / 100, below)
            histogram.set_cutoff(value / 100)
            # Under the slider: the ends of its range, and between them what the cutoff
            # decides. In a narrow window the sentence is cut, never the layout.
            rule_label = QLabel(rule)
            set_status(rule_label, "muted")
            rule_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            rule_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            rule_label.setToolTip(rule)
            passes = QLabel("")
            set_status(passes, "muted")
            low, high = QLabel("0.00"), QLabel(f"{maximum / 100:.2f}")
            for end in (low, high):
                set_status(end, "muted")
            scale = QHBoxLayout()
            scale.setContentsMargins(0, 0, 0, 0)
            scale.addWidget(low)
            scale.addWidget(rule_label, 1)
            scale.addWidget(high)
            head = QHBoxLayout()
            head.setContentsMargins(0, 0, 0, 0)
            head.setSpacing(SP["sm"])
            head.addWidget(subsection_label(title))
            head.addStretch(1)
            head.addWidget(passes)
            # The scope control of the Parameters window goes right of the number box.
            grid.addLayout(head, 0, 0)
            grid.addWidget(spin, 0, 1)
            grid.addWidget(histogram, 1, 0, 1, 4)
            grid.addWidget(slider, 2, 0, 1, 4)
            grid.addLayout(scale, 3, 0, 1, 4)
            outer.addLayout(grid)
            setattr(self, f"{key}_slider", slider)
            setattr(self, f"{key}_spin", spin)
            self.histograms[key] = histogram
            self.pass_labels[key] = passes
            slider.valueChanged.connect(lambda v, s=spin: s.setValue(v / 100))
            spin.valueChanged.connect(lambda v, k=key: self._on_value(k, v))

        outer.addWidget(section_label("With these cutoffs"))
        self.result_label = QLabel(NO_RESULT)
        self.result_label.setWordWrap(True)
        self.result_caption = QLabel("")
        self.result_caption.setWordWrap(True)
        set_status(self.result_caption, "muted")
        outer.addWidget(self.result_label)
        outer.addWidget(self.result_caption)
        self._refresh_preview()

    # ------------------------------------------------------------------ values
    def _on_value(self, key: str, value: float):
        slider = getattr(self, f"{key}_slider")
        slider.setValue(round(value * 100))          # no-op when the slider moved the box
        self.histograms[key].set_cutoff(value)
        self._refresh_preview()
        self.params_changed.emit()

    def get_params(self) -> Dict:
        return {
            "vsh_cutoff": self.vsh_slider.value() / 100,
            "phi_cutoff": self.phi_slider.value() / 100,
            "sw_cutoff": self.sw_slider.value() / 100,
        }

    def set_params(self, vsh: float, phi: float, sw: float):
        """Restore the cutoffs."""
        self.vsh_slider.setValue(round(vsh * 100))
        self.phi_slider.setValue(round(phi * 100))
        self.sw_slider.setValue(round(sw * 100))

    # ----------------------------------------------------------------- preview
    def set_preview(self, curves: Optional[dict], step: float = 0.0, caption: str = ""):
        """``curves``: ``{"vsh", "phi", "sw"}`` arrays of one well (same length), or None.
        ``step`` is the depth step in ft and ``caption`` names the well and the zone."""
        self._curves = curves or None
        self._step = float(step or 0.0)
        self._caption = caption
        for key, histogram in self.histograms.items():
            histogram.set_values(None if curves is None else curves.get(key))
        self._refresh_preview()

    def preview(self) -> Optional[dict]:
        """What the cutoffs on screen give for the preview curves (``cutoff_preview``)."""
        if self._curves is None:
            return None
        c = self._curves
        return cutoff_preview(c["vsh"], c["phi"], c["sw"], self.get_params(), self._step)

    def _refresh_preview(self):
        out = self.preview()
        if out is None or not out["valid"]:
            for label in self.pass_labels.values():
                label.setText("")
            self.result_label.setText(NO_RESULT)
            self.result_caption.setText("")
            return
        for key, label in self.pass_labels.items():
            fraction = out["pass_" + key]
            label.setText(f"{fraction * 100:.0f}% pass")
            label.setToolTip(f"{fraction * 100:.1f}% of {out['valid']:,} samples pass this "
                             "cutoff alone")
        self.result_label.setText(
            f"Gross sand {out['gross']:,.1f} ft  ·  Net reservoir {out['net_reservoir']:,.1f} ft"
            f"  ·  Net pay {out['net_pay']:,.1f} ft")
        self.result_caption.setText(
            f"{self._caption}. A preview from the curves of the last run: run the analysis "
            "to apply the cutoffs.")
