"""The start page: what the workspace shows while no well is loaded.

It offers the two ways in (open LAS files, load a session), the files used recently, and the
steps that follow. It holds no data of its own; the main window does the opening.
"""

import os

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from themes.icon_loader import get_icon
from themes.helpers import set_status

from .recent_files import recent_files
from themes.tokens import SPACING as SP

STEPS = (
    "Open one or more LAS files. Each file becomes a well.",
    "Check the curves and their mapping in Data QC.",
    "Set the parameters in the Parameters Window.",
    "Run Analysis, then read the results in the Interpretation tools.",
)
_KIND_ICON = {"las": "folder-open", "session": "folder-input"}


class StartPage(QWidget):
    open_las_requested = pyqtSignal()
    load_session_requested = pyqtSignal()
    recent_requested = pyqtSignal(str, str)         # path, kind
    clear_recent_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("StartPage")
        outer = QVBoxLayout(self)
        outer.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        column = QWidget()
        column.setMinimumWidth(320)
        column.setMaximumWidth(560)
        v = QVBoxLayout(column)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(SP["md"])

        heading = QLabel("Start a project")
        font = heading.font()
        font.setPointSizeF(font.pointSizeF() * 1.4)
        font.setBold(True)
        heading.setFont(font)
        v.addWidget(heading)
        intro = QLabel("No well is loaded. Open LAS files to begin, or load a saved session.")
        intro.setWordWrap(True)
        set_status(intro, "muted")
        v.addWidget(intro)

        buttons = QHBoxLayout()
        buttons.setSpacing(SP["sm"])
        self.open_button = QPushButton("Open LAS File(s)…")
        self.session_button = QPushButton("Load Session…")
        for button, icon, signal in ((self.open_button, "folder-open", self.open_las_requested),
                                     (self.session_button, "folder-input",
                                      self.load_session_requested)):
            button.setProperty("icon_name", icon)
            button.setIcon(get_icon(icon))
            button.clicked.connect(lambda _=False, s=signal: s.emit())
            buttons.addWidget(button)
        buttons.addStretch(1)
        v.addLayout(buttons)

        v.addSpacing(SP["sm"])
        self.recent_heading = self._subheading("Recent")
        v.addWidget(self.recent_heading)
        self._recent_box = QVBoxLayout()
        self._recent_box.setSpacing(SP["xxs"])
        v.addLayout(self._recent_box)
        self.recent_buttons = []
        self.clear_button = QPushButton("Clear recent files")
        self.clear_button.setProperty("variant", "link")
        self.clear_button.clicked.connect(lambda: self.clear_recent_requested.emit())
        v.addWidget(self.clear_button, 0, Qt.AlignmentFlag.AlignLeft)

        v.addSpacing(SP["sm"])
        v.addWidget(self._subheading("Next steps"))
        for number, text in enumerate(STEPS, 1):
            step = QLabel(f"{number}.  {text}")
            step.setWordWrap(True)
            set_status(step, "muted")
            v.addWidget(step)

        row.addWidget(column, 100)
        row.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(2)
        self.refresh()

    @staticmethod
    def _subheading(text: str) -> QLabel:
        label = QLabel(text)
        font = label.font()
        font.setBold(True)
        label.setFont(font)
        return label

    def refresh(self):
        """Read the recent files again."""
        for button in self.recent_buttons:
            self._recent_box.removeWidget(button)
            button.deleteLater()
        self.recent_buttons = []
        for entry in recent_files():
            path, kind = entry["path"], entry["kind"]
            found = os.path.isfile(path)
            folder = os.path.basename(os.path.dirname(path)) or os.path.dirname(path)
            label = f"{os.path.basename(path)}  ·  {folder}"
            button = QPushButton(label if found else f"{label}  (not found)")
            button.setProperty("variant", "ghost")
            button.setProperty("icon_name", _KIND_ICON[kind])
            button.setIcon(get_icon(_KIND_ICON[kind]))
            button.setToolTip(path)
            button.setEnabled(found)
            button.clicked.connect(lambda _=False, p=path, k=kind: self.recent_requested.emit(p, k))
            self._recent_box.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft)
            self.recent_buttons.append(button)
        has_recent = bool(self.recent_buttons)
        self.recent_heading.setVisible(has_recent)
        self.clear_button.setVisible(has_recent)

    def refresh_theme(self):
        """Icons are coloured for the theme when they are made."""
        for button in [self.open_button, self.session_button] + self.recent_buttons:
            button.setIcon(get_icon(button.property("icon_name")))
