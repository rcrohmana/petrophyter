"""
One line that says why something cannot be done yet, with a link to where it is fixed.

Used beside disabled actions and under "needs X first" messages, so the reason is read
without hovering and the fix is one click away. ``target`` is a navigation target of the
main window (``MainWindow._on_goto_target``): ``tool.<id>``, ``params.<page>``,
``action.<key>``, ``lrlc.<panel>.<section>`` or ``ml.<task>``.
"""

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSizePolicy, QWidget

from themes.helpers import set_status, set_variant
from themes.tokens import SPACING as SP


class ReasonLine(QWidget):
    """Hidden while there is nothing to say."""

    link_activated = pyqtSignal(str)     # the target of the link

    def __init__(self, parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(SP["sm"])
        self.label = QLabel("")
        self.label.setWordWrap(True)
        self.label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        set_status(self.label, "muted")
        self.link = QPushButton("")
        set_variant(self.link, "link")
        self.link.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.link.clicked.connect(lambda: self.link_activated.emit(self._target))
        row.addWidget(self.label, 1)
        row.addWidget(self.link, 0)
        self._target = ""
        self.set_reason("")

    def set_reason(self, text: str, link_text: str = "", target: str = "", status: str = "muted"):
        """Show ``text`` (hide the line when empty) and, with both given, the link."""
        text = text or ""
        self._target = target or ""
        self.label.setText(text)
        set_status(self.label, status)
        has_link = bool(text and link_text and target)
        self.link.setText(link_text if has_link else "")
        self.link.setVisible(has_link)
        self.setVisible(bool(text))

    def text(self) -> str:
        return self.label.text()

    def link_text(self) -> str:
        return self.link.text()

    def target(self) -> str:
        return self._target if self.link.text() else ""
