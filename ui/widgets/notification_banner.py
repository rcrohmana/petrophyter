"""Non-modal inline banner. Success/warning/info only — errors stay modal.

The banner shows the latest message and keeps the last few: **Earlier (n)** lists the ones
it replaced, so a message that was overwritten by the next one can still be read.
"""
import datetime

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMenu, QPushButton

from themes.icon_loader import get_icon
from themes.tokens import SPACING as SP

_KIND_ICONS = {"success": "circle-check", "warning": "triangle-alert", "info": "info"}
_KIND_TOKENS = {"success": "success", "warning": "warning", "info": "accent"}
HISTORY_LIMIT = 10


class NotificationBanner(QFrame):
    closed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("NotificationBanner")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(SP["sm"], SP["xs"], SP["sm"], SP["xs"])
        layout.setSpacing(SP["sm"])
        self.icon_label = QLabel()
        self.message_label = QLabel()
        self.message_label.setWordWrap(True)
        self._kind = None
        self._on_action = None
        self.action_btn = QPushButton()
        self.action_btn.setProperty("variant", "ghost")
        self.action_btn.clicked.connect(self._run_action)
        self.action_btn.hide()
        self._history = []            # (time text, kind, message), oldest first
        self.history_btn = QPushButton()
        self.history_btn.setProperty("variant", "link")
        self.history_btn.setToolTip("Messages shown before this one")
        self.history_btn.clicked.connect(self._show_history)
        self.history_btn.hide()
        close_btn = QPushButton()
        self.close_btn = close_btn
        close_btn.setProperty("variant", "ghost")
        close_btn.setIcon(get_icon("x"))
        close_btn.setFixedSize(22, 22)
        close_btn.clicked.connect(self.clear)
        layout.addWidget(self.icon_label)
        layout.addWidget(self.message_label, stretch=1)
        layout.addWidget(self.action_btn)
        layout.addWidget(self.history_btn)
        layout.addWidget(close_btn)
        self.hide()

    def show_message(self, kind: str, message: str, action_text: str = None, on_action=None):
        """Show ``message``; with ``action_text`` and ``on_action`` also a ghost button."""
        if kind not in _KIND_ICONS:
            raise ValueError(f"banner kind {kind!r} not allowed (errors are modal)")
        self._kind = kind
        self.setProperty("kind", kind)
        self.style().unpolish(self)
        self.style().polish(self)
        self.icon_label.setPixmap(
            get_icon(_KIND_ICONS[kind], _KIND_TOKENS[kind]).pixmap(16, 16)
        )
        self.message_label.setText(message)
        has_action = bool(action_text) and on_action is not None
        self._on_action = on_action if has_action else None
        self.action_btn.setText(action_text if has_action else "")
        self.action_btn.setVisible(has_action)
        last = self._history[-1] if self._history else None
        if last is None or (last[1], last[2]) != (kind, message):
            now = datetime.datetime.now().strftime("%H:%M")
            self._history = (self._history + [(now, kind, message)])[-HISTORY_LIMIT:]
        earlier = len(self._history) - 1
        self.history_btn.setText(f"Earlier ({earlier})")
        self.history_btn.setVisible(earlier > 0)
        self.show()

    def history(self) -> list:
        """``(time, kind, message)`` of the last messages, oldest first, the shown one last."""
        return list(self._history)

    def clear_history(self):
        self._history = []
        self.history_btn.hide()

    def _history_menu(self) -> QMenu:
        menu = QMenu(self)
        for when, kind, message in reversed(self._history[:-1]):
            first = message.splitlines()[0] if message else ""
            text = first if len(first) <= 110 else first[:107] + "…"
            action = menu.addAction(get_icon(_KIND_ICONS[kind], _KIND_TOKENS[kind]),
                                    f"{when}  {text}")
            action.setToolTip(message)
            action.triggered.connect(
                lambda _=False, k=kind, m=message: self.show_message(k, m))
        menu.setToolTipsVisible(True)
        return menu

    def _show_history(self):
        menu = self._history_menu()
        menu.exec(self.history_btn.mapToGlobal(self.history_btn.rect().bottomLeft()))

    def refresh_theme(self):
        self.close_btn.setIcon(get_icon("x"))
        if self._kind is not None:
            self.icon_label.setPixmap(
                get_icon(_KIND_ICONS[self._kind], _KIND_TOKENS[self._kind]).pixmap(16, 16)
            )

    def _run_action(self):
        if self._on_action is not None:
            self._on_action()

    def clear(self):
        self._on_action = None
        self.hide()
        self.closed.emit()
