"""Non-modal note. Success/warning/info only — errors stay modal.

Two shapes of the same widget:

* the strip (default) lies in a layout, above the content it is about (Parameters window);
* the card (``card=True``) is a small pop-up its owner places over a corner of the window
  (the main window puts it at the bottom of the Data Browser). The owner gives it a width
  with ``fit_width`` whenever ``shown`` fires; a long text scrolls inside the card.

The note shows the latest message and keeps the last few: **Earlier (n)** lists the ones
it replaced, so a message that was overwritten by the next one can still be read.
"""
import datetime

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QBoxLayout, QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QScrollArea, QStyle,
    QStyleOptionButton, QStylePainter, QVBoxLayout, QWIDGETSIZE_MAX, QWidget,
)

from themes.icon_loader import get_icon
from themes.tokens import SPACING as SP

_KIND_ICONS = {"success": "circle-check", "warning": "triangle-alert", "info": "info"}
_KIND_TOKENS = {"success": "success", "warning": "warning", "info": "accent"}
HISTORY_LIMIT = 10
CARD_TEXT_MAX_HEIGHT = 132      # a longer text scrolls inside the card
CARD_SUCCESS_MS = 10000         # a success card leaves by itself; a warning waits to be closed
_ICON = 16
_CLOSE = 22


def _literal(text: str) -> str:
    """``text`` for a button or menu entry, where a single ``&`` marks a mnemonic."""
    return text.replace("&", "&&")


class _ElidingButton(QPushButton):
    """A button that paints a shortened text when it is narrower than its text. ``text()``
    stays whole."""

    def paintEvent(self, event):                     # noqa: N802 (Qt name)
        option = QStyleOptionButton()
        self.initStyleOption(option)
        room = self.style().subElementRect(
            QStyle.SubElement.SE_PushButtonContents, option, self).width()
        # Shortened as it reads, then escaped again: a cut cannot split a "&&".
        option.text = _literal(option.fontMetrics.elidedText(
            option.text.replace("&&", "&"), Qt.TextElideMode.ElideRight, room))
        QStylePainter(self).drawControl(QStyle.ControlElement.CE_PushButton, option)


class NotificationBanner(QFrame):
    closed = pyqtSignal()
    shown = pyqtSignal()        # a message was shown: the owner of a card places it now

    def __init__(self, parent=None, card: bool = False):
        super().__init__(parent)
        self.setObjectName("NotificationBanner")
        self.card = bool(card)
        self.setProperty("card", self.card)
        self.icon_label = QLabel()
        self.message_label = QLabel()
        self.message_label.setWordWrap(True)
        self._kind = None
        self._on_action = None
        self._leaves = False
        self._action_text = ""
        self.action_btn = _ElidingButton()
        self.action_btn.setProperty("variant", "ghost")
        self.action_btn.clicked.connect(self._run_action)
        self.action_btn.hide()
        self._history = []            # (time text, kind, message), oldest first
        self._shown_entry = None      # (kind, message) on screen, the latest or an earlier one
        self._menu_open = False
        self.history_btn = QPushButton()
        self.history_btn.setProperty("variant", "link")
        self.history_btn.setToolTip("Messages shown before this one")
        self.history_btn.clicked.connect(self._show_history)
        self.history_btn.hide()
        close_btn = QPushButton()
        self.close_btn = close_btn
        close_btn.setProperty("variant", "ghost")
        close_btn.setIcon(get_icon("x"))
        close_btn.setFixedSize(_CLOSE, _CLOSE)
        close_btn.setToolTip("Close")
        close_btn.clicked.connect(self.clear)
        self._leave_timer = QTimer(self)
        self._leave_timer.setSingleShot(True)
        self._leave_timer.setInterval(CARD_SUCCESS_MS)
        self._leave_timer.timeout.connect(self.clear)
        if self.card:
            self._build_card()
        else:
            self._build_strip()
        self.hide()

    def _build_strip(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(SP["sm"], SP["xs"], SP["sm"], SP["xs"])
        layout.setSpacing(SP["sm"])
        layout.addWidget(self.icon_label)
        layout.addWidget(self.message_label, stretch=1)
        layout.addWidget(self.action_btn)
        layout.addWidget(self.history_btn)
        layout.addWidget(self.close_btn)

    def _build_card(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(SP["sm"], SP["sm"], SP["sm"], SP["sm"])
        outer.setSpacing(SP["xs"])
        top = QHBoxLayout()
        top.setSpacing(SP["sm"])
        self.message_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.message_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.message_scroll = QScrollArea()
        self.message_scroll.setObjectName("BannerText")
        self.message_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.message_scroll.setWidgetResizable(True)
        self.message_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.message_scroll.setWidget(self.message_label)
        top.addWidget(self.icon_label, 0, Qt.AlignmentFlag.AlignTop)
        top.addWidget(self.message_scroll, 1)
        top.addWidget(self.close_btn, 0, Qt.AlignmentFlag.AlignTop)
        outer.addLayout(top)
        self.button_row = QWidget()
        self.button_row.setObjectName("BannerButtons")
        # A box whose direction changes: the buttons stack when the card is too narrow.
        row = self._row_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight, self.button_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(SP["sm"])
        row.addStretch(1)
        row.addWidget(self.history_btn, 0, Qt.AlignmentFlag.AlignRight)
        row.addWidget(self.action_btn, 0, Qt.AlignmentFlag.AlignRight)
        outer.addWidget(self.button_row)
        self.button_row.hide()

    def show_message(self, kind: str, message: str, action_text: str = None, on_action=None,
                     record: bool = True, leaves: bool = False):
        """Show ``message``; with ``action_text`` and ``on_action`` also a ghost button.
        ``record=False`` shows a message of the history again without adding it.
        ``leaves=True``: a success card leaves by itself although it has an action, because
        the action is only a shortcut."""
        if kind not in _KIND_ICONS:
            raise ValueError(f"banner kind {kind!r} not allowed (errors are modal)")
        self._kind = kind
        self.setProperty("kind", kind)
        self.style().unpolish(self)
        self.style().polish(self)
        self.icon_label.setPixmap(
            get_icon(_KIND_ICONS[kind], _KIND_TOKENS[kind]).pixmap(_ICON, _ICON)
        )
        self.message_label.setText(message)
        has_action = bool(action_text) and on_action is not None
        self._on_action = on_action if has_action else None
        self._action_text = action_text if has_action else ""
        self.action_btn.setText(_literal(self._action_text))
        self.action_btn.setToolTip("")
        self.action_btn.setVisible(has_action)
        self._shown_entry = (kind, message)
        last = self._history[-1] if self._history else None
        if record and (last is None or (last[1], last[2]) != (kind, message)):
            now = datetime.datetime.now().strftime("%H:%M")
            self._history = (self._history + [(now, kind, message)])[-HISTORY_LIMIT:]
        earlier = len(self._history) - 1
        self.history_btn.setText(f"Earlier ({earlier})")
        self.history_btn.setVisible(earlier > 0)
        if self.card:
            self.button_row.setVisible(has_action or earlier > 0)
            self.message_scroll.verticalScrollBar().setValue(0)
            # Nothing is asked of the user after a success: the card leaves by itself.
            self._leaves = kind == "success" and (leaves or not has_action)
            if self._leaves:
                self._leave_timer.start()
            else:
                self._leave_timer.stop()
        self.show()
        self.shown.emit()

    def fit_width(self, width: int):
        """Card only: take ``width`` and the height its text needs (up to a limit)."""
        if not self.card:
            return
        self.setFixedWidth(int(width))
        margins = self.layout().contentsMargins()
        text_width = max(60, int(width) - margins.left() - margins.right()
                         - _ICON - _CLOSE - 2 * SP["sm"])
        needed = self.message_label.heightForWidth(text_width)
        if needed > CARD_TEXT_MAX_HEIGHT:
            # The scroll bar takes room from the text, so it wraps once more.
            bar = self.message_scroll.verticalScrollBar().sizeHint().width()
            needed = self.message_label.heightForWidth(max(60, text_width - bar))
        self.message_scroll.setFixedHeight(max(_CLOSE, min(needed, CARD_TEXT_MAX_HEIGHT)))
        self._fit_buttons(int(width) - margins.left() - margins.right())
        self.layout().activate()
        self.setFixedHeight(self.layout().sizeHint().height())

    def _fit_buttons(self, room: int):
        """Side by side when they fit in ``room``, else one per row. Only an action too long
        for a row of its own is drawn shortened; its tooltip then holds the whole text."""
        action = self.action_btn
        action.setMinimumWidth(0)
        action.setMaximumWidth(QWIDGETSIZE_MAX)
        action.setToolTip("")
        shown = [b for b in (self.history_btn, action) if not b.isHidden()]
        for button in shown:
            button.ensurePolished()
        need = sum(b.sizeHint().width() for b in shown) + SP["sm"] * max(0, len(shown) - 1)
        self._row_layout.setDirection(QBoxLayout.Direction.TopToBottom if need > room
                                      else QBoxLayout.Direction.LeftToRight)
        if action in shown and action.sizeHint().width() > room:
            action.setFixedWidth(room)
            action.setToolTip(self._action_text)
        self._row_layout.invalidate()

    def history(self) -> list:
        """``(time, kind, message)`` of the last messages, oldest first, the shown one last."""
        return list(self._history)

    def clear_history(self):
        self._history = []
        self._shown_entry = None
        self.history_btn.hide()

    def _history_menu(self) -> QMenu:
        menu = QMenu(self)
        others = list(self._history)
        for index in range(len(others) - 1, -1, -1):    # the one on screen is not "earlier"
            if others[index][1:] == self._shown_entry:
                del others[index]
                break
        for when, kind, message in reversed(others):
            first = message.splitlines()[0] if message else ""
            text = first if len(first) <= 110 else first[:107] + "…"
            action = menu.addAction(get_icon(_KIND_ICONS[kind], _KIND_TOKENS[kind]),
                                    _literal(f"{when}  {text}"))
            action.setToolTip(message)
            action.triggered.connect(
                lambda _=False, k=kind, m=message: self.show_message(k, m, record=False))
        menu.setToolTipsVisible(True)
        return menu

    def _show_history(self):
        menu = self._history_menu()
        # The menu takes the pointer off the card; the card must not leave while it is read.
        self._menu_open = True
        self._leave_timer.stop()
        try:
            menu.exec(self.history_btn.mapToGlobal(self.history_btn.rect().bottomLeft()))
        finally:
            self._menu_open = False
        if not self.underMouse():
            self._start_leaving()

    def refresh_theme(self):
        self.close_btn.setIcon(get_icon("x"))
        if self._kind is not None:
            self.icon_label.setPixmap(
                get_icon(_KIND_ICONS[self._kind], _KIND_TOKENS[self._kind]).pixmap(_ICON, _ICON)
            )

    def enterEvent(self, event):
        """A card being read does not leave."""
        self._leave_timer.stop()
        super().enterEvent(event)

    def _start_leaving(self):
        if self.card and self.isVisible() and self._leaves:
            self._leave_timer.start()

    def leaveEvent(self, event):
        if not self._menu_open:
            self._start_leaving()
        super().leaveEvent(event)

    def _run_action(self):
        if self._on_action is not None:
            self._on_action()

    def clear(self):
        self._leave_timer.stop()
        self._on_action = None
        self.hide()
        self.closed.emit()
