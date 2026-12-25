"""Section titles: one look for every titled section of a tool.

A title is a caption in capitals in the muted text colour (docs/design.md, Typography). There
are two carriers of it and they are drawn the same:

* ``section_label(text)``: a ``QLabel#SectionLabel`` over a form or a list.
* ``SectionBox(title)``: a ``QGroupBox`` (flat: the theme draws no border) that owns its body.

Write the title in sentence case; the capitals are added here (QSS has no ``text-transform``).
"""

from PyQt6.QtCore import QSettings, Qt, pyqtSignal
from PyQt6.QtWidgets import QGroupBox, QLabel, QStyle, QStyleOptionGroupBox

from themes.tokens import SPACING as SP

QWIDGETSIZE_MAX = 16777215


def section_label(text: str = "") -> QLabel:
    """A section title over a form."""
    label = QLabel(str(text).upper())
    label.setObjectName("SectionLabel")
    return label


def subsection_label(text: str = "") -> QLabel:
    """A title one level below a section, or a line that names what a panel shows (the well,
    the scope, the model). Mixed case, so its text can be set freely."""
    label = QLabel(str(text))
    label.setObjectName("SubsectionLabel")
    return label


FOLDED, OPEN = "\u25B8 ", "\u25BE "         # the mark before the title of a foldable section


def _settings() -> QSettings:
    return QSettings(QSettings.defaultFormat(), QSettings.Scope.UserScope, "Petrophyter Team",
                     "Petrophyter")


class SectionBox(QGroupBox):
    """A titled section that owns its body.

    ``setTitle(title, detail)``: the title is drawn in capitals; the detail follows it as it
    is written, for names from the data (a well, a zone, a count) whose case must not change.
    ``plain_title`` is the title as it was given, and ``detail`` the detail.

    ``set_foldable(key)`` makes the title a switch: a click on it folds the section to its
    title line and a second click opens it. The state is remembered under ``key`` (settings
    ``ui/folded/<key>``), so a section the user does not read stays out of the way. A folded
    section keeps its widgets (they are clipped, not hidden), so code that fills them is
    not affected.
    """

    folded_changed = pyqtSignal(bool)

    def __init__(self, title: str = "", parent=None):
        super().__init__(parent)
        self._plain = self._detail = ""
        self._fold_key = None
        self._folded = False
        self.setTitle(title)

    # ------------------------------------------------------------------ title
    def setTitle(self, title: str, detail: str = "") -> None:      # noqa: N802 (Qt name)
        self._plain, self._detail = str(title or ""), str(detail or "")
        self._show_title()

    def _show_title(self):
        shown = self._plain.upper()
        if self._detail:
            shown = f"{shown}  {self._detail}" if shown else self._detail
        if self._fold_key:
            shown = (FOLDED if self._folded else OPEN) + shown
        super().setTitle(shown)

    def plain_title(self) -> str:
        return self._plain

    def detail(self) -> str:
        return self._detail

    # ------------------------------------------------------------------- fold
    def set_foldable(self, key: str, folded: bool = False) -> None:
        """Let the user fold this section; ``folded`` is the state before any choice."""
        self._fold_key = str(key)
        stored = _settings().value(f"ui/folded/{self._fold_key}")
        if stored is not None:
            folded = str(stored).lower() in ("true", "1")
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setToolTip("")
        self._apply_fold(bool(folded))

    def is_foldable(self) -> bool:
        return self._fold_key is not None

    def is_folded(self) -> bool:
        return self._folded

    def set_folded(self, folded: bool) -> None:
        """Fold or open the section and remember it."""
        if not self._fold_key or bool(folded) == self._folded:
            return
        self._apply_fold(bool(folded))
        _settings().setValue(f"ui/folded/{self._fold_key}", self._folded)
        self.folded_changed.emit(self._folded)

    def _title_bottom(self) -> int:
        option = QStyleOptionGroupBox()
        self.initStyleOption(option)
        rect = self.style().subControlRect(QStyle.ComplexControl.CC_GroupBox, option,
                                           QStyle.SubControl.SC_GroupBoxLabel, self)
        bottom = rect.bottom() if rect.isValid() and rect.height() > 0 else 0
        return max(bottom, self.fontMetrics().height()) + SP["xs"]

    def _apply_fold(self, folded: bool):
        self._folded = folded
        self._show_title()
        if folded:
            self.setFixedHeight(self._title_bottom())
        else:
            self.setMinimumHeight(0)
            self.setMaximumHeight(QWIDGETSIZE_MAX)
        self.updateGeometry()

    def mousePressEvent(self, event):                              # noqa: N802 (Qt name)
        if (self._fold_key and event.button() == Qt.MouseButton.LeftButton
                and event.position().y() <= self._title_bottom()):
            self.set_folded(not self._folded)
            event.accept()
            return
        super().mousePressEvent(event)
