"""The header of a log track: its title and, for each curve, name, unit, line and scale.

A header stands above its track, in the same column of the plot layout, so it is always as
wide as the track and nothing is drawn over the curves. A curve takes a line with its name and
a line with its scale: the value at the left edge, the pen the curve is drawn with, the value
at the right edge. Curves that follow one another on the same scale show the values once.
"""

from dataclasses import dataclass
from html import escape
from typing import List, Optional

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QFontMetricsF, QPen
from PyQt6.QtWidgets import QApplication

import pyqtgraph as pg

from themes.colors import get_plot_chrome
from themes.tokens import SPACING as SP, TYPOGRAPHY

LINE, FILL, MARKER = "line", "fill", "marker"


@dataclass
class HeaderRow:
    """One curve in a header. ``left``/``right`` are the values at the edges of the track
    ("" for something without a scale, such as a rock type)."""

    label: str
    color: QColor
    style: Qt.PenStyle = Qt.PenStyle.SolidLine
    kind: str = LINE
    left: str = ""
    right: str = ""
    log: bool = False
    hint: str = ""           # more about it, in the tooltip

    @property
    def scale(self) -> tuple:
        return self.left, self.right, self.log

    @property
    def tip(self) -> str:
        if self.hint:
            return f"{self.label}. {self.hint}"
        if not self.left and not self.right:
            return self.label
        return f"{self.label}: {self.left} to {self.right}" + (" (log)" if self.log else "")


def fitted(label: str, metrics: QFontMetricsF, width: float) -> str:
    """``label`` as it fits ``width``: whole, without the unit, or cut with an ellipsis."""
    if metrics.horizontalAdvance(label) <= width:
        return label
    base = label.rsplit(" (", 1)[0]
    return metrics.elidedText(base, Qt.TextElideMode.ElideRight, width)


class TrackHeader(pg.GraphicsWidget):
    """Title and curve rows of one track. All headers of a log get the same height."""

    MAX_ROWS = 8         # more curves than this are counted in a last line and in the tooltip
    THIN = SP["sm"]      # height of a pen sample without values
    DASHES = {Qt.PenStyle.DashLine: (6, 3), Qt.PenStyle.DotLine: (2, 2)}   # px drawn, px left

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.title = title
        self.rows: List[HeaderRow] = []
        self.setMinimumWidth(0)

    # ---- content ----
    def set_title(self, title: str):
        self.title = title
        self.set_rows(self.rows)

    def set_rows(self, rows: List[HeaderRow]):
        self.rows = list(rows)
        lines = [self.title] + [row.tip for row in self.rows]
        self.setToolTip("<br>".join(escape(line) for line in lines))
        self.update()

    def labels(self) -> List[str]:
        return [row.label for row in self.rows]

    def row(self, label: str) -> Optional[HeaderRow]:
        return next((r for r in self.rows if r.label == label), None)

    def _drawn(self) -> List[tuple]:
        """[(row, whether its scale values are written)] of the rows that are drawn."""
        out, before = [], None
        shown = self.rows
        if len(shown) > self.MAX_ROWS:
            shown = shown[:self.MAX_ROWS - 1]
        for row in shown:
            valued = bool(row.left or row.right) and row.scale != before
            out.append((row, valued))
            before = row.scale
        return out

    @staticmethod
    def _font(bold: bool = False) -> QFont:
        font = QFont(QApplication.font())
        font.setPointSize(TYPOGRAPHY["font_caption"])
        font.setBold(bold)
        return font

    def needed_height(self) -> float:
        line = QFontMetricsF(self._font()).height()
        height = QFontMetricsF(self._font(True)).height() + 2 * SP["xxs"]
        drawn = self._drawn()
        for _row, valued in drawn:
            height += line + (line if valued else self.THIN)
        if len(self.rows) > len(drawn):
            height += line
        return height + SP["xxs"]

    # ---- drawing ----
    def paint(self, painter, *_args):
        chrome = get_plot_chrome()
        text = QColor(chrome["text"])
        frame = self.rect()
        painter.setPen(QPen(QColor(chrome["spine"]), 1))
        painter.setBrush(QColor(chrome["axes"]))
        painter.drawRect(frame.adjusted(0.5, 0.5, -0.5, -0.5))
        painter.setBrush(Qt.BrushStyle.NoBrush)

        left, width = frame.left() + SP["xs"], frame.width() - 2 * SP["xs"]
        if width <= 0:
            return
        middle = Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter
        bold = self._font(True)
        metrics = QFontMetricsF(bold)
        y = frame.top() + SP["xxs"]
        painter.setFont(bold)
        painter.setPen(text)
        painter.drawText(QRectF(left, y, width, metrics.height()), middle,
                         metrics.elidedText(self.title, Qt.TextElideMode.ElideRight, width))
        y += metrics.height() + SP["xxs"]

        font = self._font()
        metrics = QFontMetricsF(font)
        line = metrics.height()
        painter.setFont(font)
        drawn = self._drawn()
        for row, valued in drawn:
            painter.setPen(text)
            painter.drawText(QRectF(left, y, width, line), middle,
                             fitted(row.label, metrics, width))
            y += line
            height = line if valued else self.THIN
            start, stop = left, left + width
            if valued:
                box = QRectF(left, y, width, line)
                painter.drawText(box, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                                 row.left)
                painter.drawText(box, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                                 row.right)
                start += metrics.horizontalAdvance(row.left) + SP["xs"]
                stop -= metrics.horizontalAdvance(row.right) + SP["xs"]
            self._sample(painter, row, start, stop, y + height / 2)
            if valued and row.log:
                room = metrics.horizontalAdvance("log") + SP["xs"]
                if stop - start > room + 2 * SP["sm"]:
                    box = QRectF((start + stop - room) / 2, y, room, line)
                    painter.fillRect(box, QColor(chrome["axes"]))
                    painter.setPen(text)
                    painter.drawText(box, middle, "log")
            y += height
        if len(self.rows) > len(drawn):
            painter.setPen(text)
            more = f"+{len(self.rows) - len(drawn)} more"
            painter.drawText(QRectF(left, y, width, line), middle, more)

    def _sample(self, painter, row: HeaderRow, start: float, stop: float, y: float):
        """The line, band or marker the curve is drawn with, between two scale values."""
        if stop - start < 2:
            return
        if row.kind == FILL:
            painter.fillRect(QRectF(start, y - SP["xxs"], stop - start, 2 * SP["xxs"]), row.color)
        elif row.kind == MARKER:
            x, r = (start + stop) / 2, SP["xs"]
            painter.save()
            painter.setRenderHint(painter.RenderHint.Antialiasing)
            painter.setPen(QPen(QColor(get_plot_chrome()["text"]), 1))
            painter.setBrush(row.color)
            painter.drawPolygon([QPointF(x, y - r), QPointF(x + r, y),
                                 QPointF(x, y + r), QPointF(x - r, y)])
            painter.restore()
        else:
            # Filled pieces and not a pen: a thin pen among text comes out in the text colour
            # in some rows when the log is drawn through OpenGL.
            on, off = self.DASHES.get(row.style, (stop - start, 0))
            top, x = round(y) - 1, start
            while x < stop:
                painter.fillRect(QRectF(x, top, min(on, stop - x), 2), row.color)
                x += on + off
