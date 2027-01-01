"""A button and a label that shorten their text where there is no room for all of it."""
from PyQt6.QtCore import QSize, Qt
from PyQt6.QtWidgets import (
    QLabel, QPushButton, QSizePolicy, QStyle, QStyleOptionButton, QStylePainter,
)


def literal(text: str) -> str:
    """``text`` for a button or menu entry, where a single ``&`` marks a mnemonic."""
    return text.replace("&", "&&")


class ElidingButton(QPushButton):
    """A button that paints a shortened text when it is narrower than its text. ``text()``
    stays whole."""

    def paintEvent(self, event):                     # noqa: N802 (Qt name)
        option = QStyleOptionButton()
        self.initStyleOption(option)
        room = self.style().subElementRect(
            QStyle.SubElement.SE_PushButtonContents, option, self).width()
        # Shortened as it reads, then escaped again: a cut cannot split a "&&".
        option.text = literal(option.fontMetrics.elidedText(
            option.text.replace("&&", "&"), Qt.TextElideMode.ElideRight, room))
        QStylePainter(self).drawControl(QStyle.ControlElement.CE_PushButton, option)


class ElidingLabel(QLabel):
    """One line of plain text that asks for its whole width and accepts ``least`` pixels; the
    whole text is then in the tooltip. ``text()`` stays whole."""

    def __init__(self, text: str = "", least: int = 80, parent=None):
        super().__init__(parent)
        self._least = least
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        self.setText(text)

    def setText(self, text: str):                    # noqa: N802 (Qt name)
        super().setText(text)
        self.setToolTip(text)

    def minimumSizeHint(self) -> QSize:              # noqa: N802 (Qt name)
        hint = super().minimumSizeHint()
        return QSize(min(self._least, hint.width()), hint.height())

    def paintEvent(self, event):                     # noqa: N802 (Qt name)
        room = self.contentsRect()
        text = self.fontMetrics().elidedText(
            self.text(), Qt.TextElideMode.ElideRight, room.width())
        QStylePainter(self).drawItemText(room, self.alignment(), self.palette(),
                                         self.isEnabled(), text, self.foregroundRole())
