"""A menu whose tick items leave it open, so several can be switched in one visit."""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QMenu


class CheckMenu(QMenu):
    def _switch(self) -> bool:
        """Trigger the tick item under the pointer or the keyboard; False for another item."""
        action = self.activeAction()
        if action is None or not action.isCheckable() or not action.isEnabled():
            return False
        action.trigger()
        return True

    def mouseReleaseEvent(self, event):                            # noqa: N802 (Qt name)
        if not self._switch():
            super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):                                # noqa: N802 (Qt name)
        keys = (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter)
        if event.key() not in keys or not self._switch():
            super().keyPressEvent(event)
