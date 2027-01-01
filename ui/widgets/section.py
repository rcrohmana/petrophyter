"""Section titles: one look for every titled section of a tool.

A title is a caption in capitals in the muted text colour (docs/design.md, Typography). There
are two carriers of it and they are drawn the same:

* ``section_label(text)``: a ``QLabel#SectionLabel`` over a form or a list.
* ``SectionBox(title)``: a ``QGroupBox`` (flat: the theme draws no border) that owns its body.

Write the title in sentence case; the capitals are added here (QSS has no ``text-transform``).
"""

from PyQt6.QtCore import QEvent, QSettings, Qt, pyqtSignal
from PyQt6.QtWidgets import QGroupBox, QLabel, QSizePolicy, QStyle, QStyleOptionGroupBox, QWidget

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


class ReadoutLabel(QLabel):
    """The wrapped values under the log, in a height that fits the longest text the well can
    give. Were it as high as its text, every change of the number of lines under the moving
    pointer would resize the log above it."""

    def __init__(self):
        super().__init__("")
        self.setObjectName("SubsectionLabel")
        self._longest = ""
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def reserve(self, longest: str):
        self._longest = longest
        self.setFixedHeight(self._height_of(longest))

    def _height_of(self, text: str) -> int:
        box = self.contentsRect()
        lines = self.fontMetrics().boundingRect(
            0, 0, max(box.width(), 1), QWIDGETSIZE_MAX, Qt.TextFlag.TextWordWrap, text or " ")
        return lines.height() + self.height() - box.height()

    def setText(self, text: str):                        # noqa: N802 (Qt name)
        super().setText(text)
        if self._height_of(text) > self.height():        # never cut off
            self.setFixedHeight(self._height_of(text))

    def resizeEvent(self, event):                        # noqa: N802 (Qt name)
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self.reserve(self._longest)


FOLDED, OPEN = "\u25B8 ", "\u25BE "         # the mark before the title of a foldable section

# Set by Qt once somebody shows or hides a widget; cleared on the widgets a fold hides, so that
# a later hide() by their owner can be told apart from the fold.
_OWNER_SPOKE = Qt.WidgetAttribute.WA_WState_ExplicitShowHide


def _settings() -> QSettings:
    return QSettings(QSettings.defaultFormat(), QSettings.Scope.UserScope, "Petrophyter Team",
                     "Petrophyter")


class _TitleArea(QWidget):
    """Lies over a foldable title to carry the hand cursor. A class of its own, because the
    style sheet paints the background of a plain QWidget, which would cover the title."""


class SectionBox(QGroupBox):
    """A titled section that owns its body.

    ``setTitle(title, detail)``: the title is drawn in capitals; the detail follows it as it
    is written, for names from the data (a well, a zone, a count) whose case must not change.
    ``plain_title`` is the title as it was given, and ``detail`` the detail.

    ``set_foldable(key)`` makes the title a switch: a click on it folds the section to its
    title line and a second click opens it. The state is remembered under ``key`` (settings
    ``ui/folded/<key>``), so a section the user does not read stays out of the way. A folded
    section keeps its widgets, so code that fills them is not affected, but hides them, so
    that none can take the focus or a key. They come back when it opens, except those their
    owner hid.
    """

    folded_changed = pyqtSignal(bool)

    def __init__(self, title: str = "", parent=None):
        super().__init__(parent)
        self._plain = self._detail = ""
        self._fold_key = None
        self._folded = False
        self._min_height, self._max_height = 0, QWIDGETSIZE_MAX     # as the owner asked
        self._hidden = {}          # child hidden by the fold -> its own "keeps its room" flag
        self._title_area = None    # carries the hand cursor over a foldable title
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

    # ----------------------------------------------------------------- height
    def setMinimumHeight(self, height: int) -> None:               # noqa: N802 (Qt name)
        self._min_height = int(height)
        if not self._folded:
            super().setMinimumHeight(self._min_height)

    def setMaximumHeight(self, height: int) -> None:               # noqa: N802 (Qt name)
        self._max_height = int(height)
        if not self._folded:
            super().setMaximumHeight(self._max_height)

    # ------------------------------------------------------------------- fold
    def set_foldable(self, key: str, folded: bool = False) -> None:
        """Let the user fold this section; ``folded`` is the state before any choice."""
        self._fold_key = str(key)
        stored = _settings().value(f"ui/folded/{self._fold_key}")
        if stored is not None:
            folded = str(stored).lower() in ("true", "1")
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setToolTip("")
        if self._title_area is None:
            # No handler of its own: a click passes on to the section.
            self._title_area = _TitleArea(self)
            self._title_area.setCursor(Qt.CursorShape.PointingHandCursor)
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
            for child in self.children():
                self._hide_child(child)
        else:
            super().setMinimumHeight(self._min_height)
            super().setMaximumHeight(self._max_height)
            self._show_children()
        self._place_title_area()
        self.updateGeometry()

    # -------------------------------------------------------- hidden content
    def _hide_child(self, child):
        if not isinstance(child, QWidget) or child is self._title_area or child.isWindow():
            return                                  # not content
        child.installEventFilter(self)              # to hide it again if its owner shows it
        if child.isHidden() and child.testAttribute(_OWNER_SPOKE):
            return                                  # hidden by its owner
        if child not in self._hidden:
            policy = child.sizePolicy()
            self._hidden[child] = policy.retainSizeWhenHidden()
            policy.setRetainSizeWhenHidden(True)    # the section keeps its width
            child.setSizePolicy(policy)
        child.hide()
        child.setAttribute(_OWNER_SPOKE, False)

    def _show_children(self):
        hidden, self._hidden = self._hidden, {}
        for child in self.children():
            if isinstance(child, QWidget):
                child.removeEventFilter(self)
        for child, retained in hidden.items():
            try:
                policy = child.sizePolicy()
                policy.setRetainSizeWhenHidden(retained)
                child.setSizePolicy(policy)
                if not child.testAttribute(_OWNER_SPOKE):
                    child.show()
            except RuntimeError:                    # deleted while the section was folded
                pass

    def eventFilter(self, obj, event):                             # noqa: N802 (Qt name)
        # The owner shows a child of a folded section: it stays hidden until the section opens.
        if event.type() == QEvent.Type.ShowToParent and self._folded and obj.parent() is self:
            self._hide_child(obj)
        return super().eventFilter(obj, event)

    def _place_title_area(self):
        if self._title_area is not None:
            self._title_area.setGeometry(0, 0, self.width(), self._title_bottom())
            self._title_area.raise_()

    def event(self, event):
        handled = super().event(event)
        kind = event.type()
        if kind == QEvent.Type.ChildPolished and self._folded:
            self._hide_child(event.child())         # added to a section that is folded
        elif kind in (QEvent.Type.Polish, QEvent.Type.StyleChange, QEvent.Type.FontChange,
                      QEvent.Type.Resize) and self._fold_key:
            # The title has its real height only once the style sheet is applied.
            if self._folded and self.maximumHeight() != self._title_bottom():
                self.setFixedHeight(self._title_bottom())
            self._place_title_area()
        return handled

    def mousePressEvent(self, event):                              # noqa: N802 (Qt name)
        if (self._fold_key and event.button() == Qt.MouseButton.LeftButton
                and event.position().y() <= self._title_bottom()):
            self.set_folded(not self._folded)
            event.accept()
            return
        super().mousePressEvent(event)
