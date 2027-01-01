"""Work in steps (docs/design.md 4.20): numbered pages, a dot on each that says whether it is
done, and one line above them that says what to do next.

``StepTabs`` is the row of pages. ``GuidedSteps`` is mixed into a tool that has them: the tool
says in ``step_states`` and ``next_step`` how far the work is, the mixin shows it.
"""
from PyQt6.QtCore import QSize, Qt, QTimer
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QHBoxLayout, QTabWidget, QVBoxLayout, QWidget

from themes.tokens import SPACING as SP
from .reason_line import ReasonLine
from .status_dot import dot_pixmap

CONTROLS_MIN_WIDTH = 320
CONTROLS_MAX_WIDTH = 380
STEP_DOTS = {"done": "success", "attention": "warning", "todo": "off"}
STEP_WORDS = {"done": "done", "attention": "needs attention", "todo": "to do"}


class StepTabs(QTabWidget):
    """Tabs as tall as the page that is open. A ``QTabWidget`` is as tall as its tallest page,
    so a step that fits would get the scroll bar of a step with a plot.

    ``fills``: the pages scroll by themselves and share the height there is, whatever it is.
    """

    fills = False

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setIconSize(QSize(8, 8))

    def _current_only(self, size, hint_of):
        page = self.currentWidget()
        if page is None or self.count() == 0:
            return size
        tallest = max(hint_of(self.widget(i)).height() for i in range(self.count()))
        return QSize(size.width(), size.height() - tallest + hint_of(page).height())

    def sizeHint(self):                                            # noqa: N802 (Qt name)
        size = self._current_only(super().sizeHint(), lambda w: w.sizeHint())
        # A wrapped line beside the tabs makes their layout ask for the size hint as it is, so
        # tabs that take the height there is must not ask for more than they need.
        return QSize(size.width(), self.minimumSizeHint().height()) if self.fills else size

    def minimumSizeHint(self):                                     # noqa: N802 (Qt name)
        return self._current_only(super().minimumSizeHint(), lambda w: w.minimumSizeHint())

    def hasHeightForWidth(self):                                   # noqa: N802 (Qt name)
        page = self.currentWidget()
        return not self.fills and page is not None and page.hasHeightForWidth()

    def heightForWidth(self, width):                               # noqa: N802 (Qt name)
        """The open page at ``width`` (its wrapped texts need more lines when it is narrow)."""
        page = self.currentWidget()
        if page is None:
            return super().heightForWidth(width)
        whole = super().sizeHint()
        hints = [self.widget(i).sizeHint() for i in range(self.count())]
        frame_w = whole.width() - max(h.width() for h in hints)
        frame_h = whole.height() - max(h.height() for h in hints)
        return frame_h + page.heightForWidth(max(0, width - frame_w))


def step_page(left: QWidget, right: QWidget, left_stretch: int = 0) -> QWidget:
    """A step: what is set on the left, what it gives on the right."""
    page = QWidget()
    row = QHBoxLayout(page)
    row.setContentsMargins(0, SP["md"], 0, 0)
    row.setSpacing(SP["lg"])
    row.addWidget(left, left_stretch, Qt.AlignmentFlag.AlignTop)
    row.addWidget(right, 1, Qt.AlignmentFlag.AlignTop)
    return page


def column(narrow: bool = False):
    """``(widget, layout)`` of one side of a step; ``narrow`` for the controls."""
    panel = QWidget()
    if narrow:
        panel.setMinimumWidth(CONTROLS_MIN_WIDTH)
        panel.setMaximumWidth(CONTROLS_MAX_WIDTH)
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(0, 0, 0, 0)
    return panel, layout


def at_step(step: int, text: str) -> tuple:
    """What ``next_step`` returns for work on ``step``: the text, with the link to the step."""
    return step, f"Step {step + 1}: {text}", f"Go to step {step + 1}", f"step.{step}"


class GuidedSteps:
    """Mixin of a tool with ``self.steps`` and ``self.guide``.

    The tool gives ``STEP_TITLES``, ``step_states()`` (one of ``done``, ``todo``, ``attention``
    for each step), ``next_step()`` (``(step, text, link text, link target)``; the step is None
    when every step is done) and has the signal ``navigate_requested``. It calls
    ``_render_steps`` whenever one of them may have changed.
    """

    STEP_TITLES = ()
    _opened = False              # the first time it is shown it opens on the next step
    _open_pending = False

    def _build_steps(self, *builders):
        self.guide = ReasonLine()
        self.guide.label.setObjectName("GuideLine")
        self.guide.link_activated.connect(self._on_guide_link)
        self.steps = StepTabs()
        for index, (build, title) in enumerate(zip(builders, self.STEP_TITLES)):
            self.steps.addTab(build(), f"{index + 1}  {title}")
        self.steps.currentChanged.connect(self._on_step_changed)

    def _on_step_changed(self, _index):
        self._open_pending = False    # somebody chose a step before the tool chose one
        self.steps.updateGeometry()   # the page is as tall as the step that is open
        self._render_steps()          # the link to a step is not shown on that step

    def current_step(self) -> int:
        return self.steps.currentIndex()

    def go_to_step(self, step: int):
        self._open_pending = False
        self.steps.setCurrentIndex(int(step))

    def open_next_step(self):
        """Open the step where the work continues (the last one when all are done)."""
        step = self.next_step()[0]
        self.go_to_step(self.steps.count() - 1 if step is None else step)

    def _open_first_time(self):
        """Call when the tool is shown. It opens on the next step once its data is on the
        screen, unless the user (or a link into the tool) chose a step until then."""
        if self._opened:
            return
        self._opened = self._open_pending = True
        QTimer.singleShot(0, self._open_if_pending)

    def restart_steps(self):
        """Another project is open: as the first time, the tool opens on its next step."""
        self._opened = self._open_pending = False
        if self.isVisible():
            self._open_first_time()

    def _open_if_pending(self):
        if self._open_pending:
            self.open_next_step()

    def _render_steps(self):
        for index, state in enumerate(self.step_states()):
            self.steps.setTabIcon(index, QIcon(dot_pixmap(STEP_DOTS[state])))
            self.steps.setTabToolTip(index, f"{self.STEP_TITLES[index]}: {STEP_WORDS[state]}")
        step, text, link, target = self.next_step()
        if step is not None and step == self.current_step() and target.startswith("step."):
            link = target = ""                        # already there
        self.guide.set_reason(text, link, target, "success" if step is None else None)

    def _on_guide_link(self, target: str):
        if target.startswith("step."):
            self.go_to_step(int(target.split(".")[1]))
        else:
            self.navigate_requested.emit(target)
