"""The Track Editor: the template of the log, track by track.

A window beside the log, not a dialog that blocks it. It edits the template the log shows, and
a change is written and drawn at once; there is nothing to save. A change that cannot be used
yet (an empty scale value, say) is explained in a line and waits. Built-in templates, and one
that came with a session, are shown but cannot be changed: a copy of them can.
"""

import math
import re
from dataclasses import replace

from PyQt6.QtCore import QEvent, QTimer
from PyQt6.QtGui import QColor, QIcon, QPixmap
from PyQt6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QListWidget, QMenu, QMessageBox, QPushButton, QScrollArea,
    QVBoxLayout, QWidget,
)

from themes.colors import get_plot_color
from themes.tokens import SPACING as SP

from . import track_templates as tt
from .lrlc_common import make_table
from .reason_line import ReasonLine
from .section import SectionBox
from .survey_dialog import _number

WRITE_MS = 300              # a change is written this long after the last one
CURVE_COLUMNS = ("Curve", "Left", "Right", "Unit", "Scale", "Colour", "Line")
CURVE_WIDTHS = (112, 74, 74, 74, 98, 0, 104)         # 0: the room that is left
FILL_COLUMNS = ("Name", "Shaded where", "is left of", "Colour")
SCALE_TEXTS = {"linear": "Linear", "log": "Log"}
STYLE_TEXTS = {"solid": "Solid", "dashed": "Dashed", "dotted": "Dotted"}


def _scale_text(value) -> str:
    """A scale value in its box; empty when what was typed there is not a number."""
    return "" if value is None or not math.isfinite(value) else f"{value:.10g}"


def _swatch(color_key: str) -> QIcon:
    pixmap = QPixmap(16, 16)
    pixmap.fill(QColor(get_plot_color(color_key)))
    return QIcon(pixmap)


def _choice(texts: dict, value: str) -> QComboBox:
    combo = QComboBox()
    for key, text in texts.items():
        combo.addItem(text, key)
    combo.setCurrentIndex(max(combo.findData(value), 0))
    return combo


class TrackEditor(QDialog):
    """``tab``: the Log Display tab, which keeps the templates and draws them."""

    def __init__(self, tab):
        super().__init__(tab)
        self.tab = tab
        self.setWindowTitle("Track Editor")
        self.setModal(False)
        self.setMinimumSize(900, 560)
        self.resize(960, 640)
        self._template = None       # what is stored, or what cannot be changed
        self._before = None         # the template when it was opened here, for Revert
        self._tracks = []
        self._loading = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(WRITE_MS)
        self._timer.timeout.connect(self._write)
        self._setup_ui()
        tab.template_changed.connect(self._follow_log)
        self._load(tab.template)

    # ------------------------------------------------------------------ layout
    def _setup_ui(self):
        page = QVBoxLayout(self)
        page.setContentsMargins(SP["md"], SP["md"], SP["md"], SP["md"])
        page.setSpacing(SP["sm"])

        line = QHBoxLayout()
        line.addWidget(QLabel("Template:"))
        self.template_combo = QComboBox()
        self.template_combo.setMinimumContentsLength(22)
        self.template_combo.activated.connect(self._on_template_chosen)
        line.addWidget(self.template_combo, 1)
        self.copy_btn = self._button(line, "Duplicate", self._duplicate)
        self.delete_btn = self._button(line, "Delete…", self._delete)
        self.import_btn = self._button(line, "Import…", self._import)
        self.export_btn = self._button(line, "Export…", self._export)
        page.addLayout(line)

        line = QHBoxLayout()
        line.addWidget(QLabel("Name:"))
        self.name_edit = QLineEdit()
        self.name_edit.setMaxLength(tt.MAX_NAME)
        self.name_edit.textEdited.connect(self._edited)
        line.addWidget(self.name_edit, 1)
        self.revert_btn = self._button(line, "Revert Changes", self._revert)
        self.revert_btn.setToolTip("Back to the template as it was when you chose it here")
        page.addLayout(line)
        self.reason = ReasonLine()
        self.reason.link_activated.connect(lambda _target: self._duplicate())
        page.addWidget(self.reason)

        body = QHBoxLayout()
        body.setSpacing(SP["md"])
        tracks = SectionBox("Tracks")
        column = QVBoxLayout(tracks)
        self.track_list = QListWidget()
        self.track_list.currentRowChanged.connect(self._show_track)
        column.addWidget(self.track_list, 1)
        line = QHBoxLayout()
        self.add_track_btn = self._button(line, "Add Track", None)
        self.add_menu = QMenu(self.add_track_btn)
        self.add_menu.aboutToShow.connect(self._fill_add_menu)
        self.add_track_btn.setMenu(self.add_menu)
        self.remove_track_btn = self._button(line, "Remove", self._remove_track)
        column.addLayout(line)
        line = QHBoxLayout()
        self.up_btn = self._button(line, "Move Up", lambda: self._move_track(-1))
        self.down_btn = self._button(line, "Move Down", lambda: self._move_track(1))
        column.addLayout(line)
        tracks.setFixedWidth(210)
        body.addWidget(tracks)

        self.track_box = SectionBox("Track")
        inner = QVBoxLayout(self.track_box)
        form = QFormLayout()
        self.title_edit = QLineEdit()
        self.title_edit.setMaxLength(tt.MAX_NAME)
        self.title_edit.textEdited.connect(self._edited)
        form.addRow("Title:", self.title_edit)
        self.width_spin = QDoubleSpinBox()
        self.width_spin.setRange(tt.MIN_WIDTH, tt.MAX_WIDTH)
        self.width_spin.setSingleStep(0.25)
        self.width_spin.setToolTip("The width of the track beside the others; 1 is the usual")
        self.width_spin.valueChanged.connect(self._edited)
        form.addRow("Width:", self.width_spin)
        inner.addLayout(form)
        self.results_note = ReasonLine()
        inner.addWidget(self.results_note)

        self.curves_part = QWidget()
        part = QVBoxLayout(self.curves_part)
        part.setContentsMargins(0, 0, 0, 0)
        curves = SectionBox("Curves")
        column = QVBoxLayout(curves)
        self.curve_table = self._table(CURVE_COLUMNS)
        header = self.curve_table.horizontalHeader()
        header.setStretchLastSection(False)
        for c, width in enumerate(CURVE_WIDTHS):
            if width:
                header.setSectionResizeMode(c, QHeaderView.ResizeMode.Fixed)
                header.resizeSection(c, width)
        column.addWidget(self.curve_table)
        line = QHBoxLayout()
        self.add_curve_btn = self._button(line, "Add Curve", self._add_curve)
        self.remove_curve_btn = self._button(line, "Remove Curve", self._remove_curve)
        line.addStretch(1)
        column.addLayout(line)
        part.addWidget(curves, 3)
        fills = SectionBox("Fills between two curves")
        column = QVBoxLayout(fills)
        self.fill_table = self._table(FILL_COLUMNS)
        column.addWidget(self.fill_table)
        line = QHBoxLayout()
        self.add_fill_btn = self._button(line, "Add Fill", self._add_fill)
        self.remove_fill_btn = self._button(line, "Remove Fill", self._remove_fill)
        line.addStretch(1)
        column.addLayout(line)
        part.addWidget(fills, 2)
        inner.addWidget(self.curves_part, 1)
        inner.addStretch(0)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QScrollArea.Shape.NoFrame)
        area.setWidget(self.track_box)
        body.addWidget(area, 1)
        page.addLayout(body, 1)

    def _button(self, row, text, action) -> QPushButton:
        button = QPushButton(text)
        button.setAutoDefault(False)            # Enter in a field presses nothing
        if action is not None:
            button.clicked.connect(lambda _checked=False: action())
        row.addWidget(button)
        return button

    def _table(self, columns):
        table = make_table(columns)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        header = table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table.setMinimumHeight(110)
        table.currentCellChanged.connect(lambda *_: self._refresh_buttons())
        return table

    # ------------------------------------------------------------ the template
    def editable(self) -> bool:
        return self._template is not None and self.tab.is_user_template(self._template)

    def _follow_log(self):
        """The log shows another template, or another well."""
        if self._loading:
            return
        if self._template is not None and self.tab.template.id != self._template.id:
            self._write_now()               # what was typed belongs to the last one
        if self.tab.template != self._template:
            self._load(self.tab.template)
        else:
            self._fill_templates()
            self._refresh_curve_choices()

    def _load(self, template, keep_row: bool = False):
        row = self.track_list.currentRow() if keep_row else 0
        self._timer.stop()
        self._template = self._before = template
        self._tracks = list(template.tracks)
        self._loading = True
        try:
            self.name_edit.setText(template.name)
            self._fill_templates()
            self._fill_track_list()
        finally:
            self._loading = False
        self.track_list.setCurrentRow(min(max(row, 0), len(self._tracks) - 1))
        self._say_state()
        self._refresh_buttons()

    def _fill_templates(self):
        combo = self.template_combo
        combo.clear()
        for template in self.tab.templates():
            name = template.name
            if self.tab.is_session_template(template):
                name += " (from the session)"
            combo.addItem(name, template.id)
        combo.setCurrentIndex(combo.findData(self._template.id))

    def _fill_track_list(self):
        self.track_list.clear()
        self.track_list.addItems([t.title for t in self._tracks])

    def _say_state(self, problem: str = ""):
        if problem:
            self.reason.set_reason(f"Not used yet: {problem}.", status="warning")
        elif self.editable():
            self.reason.set_reason("Changes show in the log at once.")
        elif self.tab.is_session_template(self._template):
            self.reason.set_reason("This template came with the session. Keep it to change it.",
                                   "Keep on This Computer", "copy")
        else:
            self.reason.set_reason("A built-in template cannot be changed. Duplicate it to make "
                                   "your own.", "Duplicate", "copy")

    def _refresh_buttons(self):
        on, count = self.editable(), len(self._tracks)
        row = self.track_list.currentRow()
        listed = 0 <= row < count and self._tracks[row].content == tt.CURVES
        session = self.tab.is_session_template(self._template)
        self.copy_btn.setText("Keep on This Computer" if session else "Duplicate")
        self.delete_btn.setEnabled(on)
        self.name_edit.setEnabled(on)
        self.revert_btn.setEnabled(on and self._draft() != self._before)
        self.add_track_btn.setEnabled(on and count < tt.MAX_TRACKS)
        self.remove_track_btn.setEnabled(on and count > 1)
        self.up_btn.setEnabled(on and row > 0)
        self.down_btn.setEnabled(on and 0 <= row < count - 1)
        self.track_box.setEnabled(on)
        curves, fills = self.curve_table.rowCount(), self.fill_table.rowCount()
        self.add_curve_btn.setEnabled(on and listed and curves < tt.MAX_CURVES)
        self.remove_curve_btn.setEnabled(
            on and listed and curves > 1 and self.curve_table.currentRow() >= 0)
        self.add_fill_btn.setEnabled(on and listed and curves > 1 and fills < tt.MAX_FILLS)
        self.remove_fill_btn.setEnabled(
            on and listed and fills > 0 and self.fill_table.currentRow() >= 0)

    def _on_template_chosen(self, index: int):
        ident = self.template_combo.itemData(index)
        found = next((t for t in self.tab.templates() if t.id == ident), None)
        if found is not None:
            self.tab.set_template(found)

    def _duplicate(self):
        self._write_now()
        template = self._template
        if not self.tab.is_session_template(template):
            template = replace(template, name=f"{template.name[:tt.MAX_NAME - 5]} copy")
        self.tab.add_template(template)

    def _delete(self):
        name = self._template.name
        reply = QMessageBox.question(
            self, "Delete Template", f"Delete the template {name} from this computer?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            self._timer.stop()
            self.tab.delete_template(self._template)

    def _import(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Import Template", "", "Track templates (*.json);;All files (*)")
        if not path:
            return
        try:
            template = tt.read_file(path)
        except tt.TemplateError as error:
            QMessageBox.warning(self, "Import Error",
                                f"Failed to read the template.\n\n{error}.")
            return
        self._write_now()
        self.tab.add_template(template)

    def _export(self):
        self._write_now()
        name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", self._template.name).strip(" .")
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Template", f"{name or 'template'}.json", "Track templates (*.json)")
        if not path:
            return
        try:
            tt.write_file(self._template, path)
        except OSError as error:
            QMessageBox.critical(self, "Export Error",
                                 f"The template could not be written.\n\n{error}")

    def _revert(self):
        before = self._before
        self._timer.stop()
        row = self.track_list.currentRow()
        self._template = before             # the log then agrees with what is loaded here
        self.tab.store_template(before)
        self._load(before)
        self.track_list.setCurrentRow(min(max(row, 0), len(self._tracks) - 1))

    # ---------------------------------------------------------------- writing
    def _edited(self, *_):
        """A field changed: read the track, and write the template a moment later."""
        if self._loading or not self.editable():
            return
        row = self.track_list.currentRow()
        if 0 <= row < len(self._tracks):
            self._tracks[row] = self._read_track(self._tracks[row])
            self.track_list.item(row).setText(self._tracks[row].title)
        self._refresh_buttons()
        self._timer.start()

    def _draft(self):
        return replace(self._template, name=self.name_edit.text(), tracks=tuple(self._tracks))

    def _write_now(self):
        if self._timer.isActive():
            self._write()

    def _write(self):
        self._timer.stop()
        if not self.editable():
            return
        try:
            checked = tt.from_dict(tt.to_dict(self._draft()))
        except tt.TemplateError as error:
            self._say_state(str(error))
            return
        self._say_state()
        if checked != self._template:
            self._template = checked
            self.tab.store_template(checked)
            self._refresh_buttons()

    def hideEvent(self, event):                                  # noqa: N802 (Qt name)
        self._write_now()
        super().hideEvent(event)

    # ----------------------------------------------------------------- tracks
    def _changed_tracks(self, row: int):
        """Tracks were added, removed or moved: show ``row``."""
        self._loading = True
        try:
            self._fill_track_list()
        finally:
            self._loading = False
        self.track_list.setCurrentRow(row)
        self._refresh_buttons()
        self._timer.start()

    def _fill_add_menu(self):
        self.add_menu.clear()
        self.add_menu.addAction("Track of Curves", lambda: self._add_track(tt.CURVES))
        self.add_menu.addSeparator()
        present = {t.content for t in self._tracks}
        for content, title in tt.CONTENTS.items():
            action = self.add_menu.addAction(title, lambda c=content: self._add_track(c))
            action.setEnabled(content not in present)

    def _add_track(self, content: str):
        taken, n = {t.id for t in self._tracks}, 1
        ident = content if content != tt.CURVES else "track_1"
        while ident in taken:
            n += 1
            ident = f"track_{n}"
        if content == tt.CURVES:
            used = {c.name for t in self._tracks for c in t.curves}
            names = self.tab.available_curves()
            name = next((c for c in names if c not in used), names[0])
            track = tt.TemplateTrack(ident, "New Track", curves=(self.tab.curve_for(name),))
        else:
            track = tt.TemplateTrack(ident, tt.CONTENTS[content], content)
        row = self.track_list.currentRow() + 1
        self._tracks.insert(row, track)
        self._changed_tracks(row)

    def _remove_track(self):
        row = self.track_list.currentRow()
        if len(self._tracks) > 1 and row >= 0:
            del self._tracks[row]
            self._changed_tracks(min(row, len(self._tracks) - 1))

    def _move_track(self, step: int):
        row = self.track_list.currentRow()
        to = row + step
        if row >= 0 and 0 <= to < len(self._tracks):
            self._tracks[row], self._tracks[to] = self._tracks[to], self._tracks[row]
            self._changed_tracks(to)

    def _show_track(self, row: int):
        if self._loading or not 0 <= row < len(self._tracks):
            return
        track = self._tracks[row]
        self._loading = True
        try:
            self.title_edit.setText(track.title)
            self.width_spin.setValue(track.width)
            listed = track.content == tt.CURVES
            self.results_note.set_reason("" if listed else (
                f"The {tt.CONTENTS[track.content]} track is made from the results: its curves "
                "and scales are fixed. Title and width can be changed."
                + (" It shows only when the results have it."
                   if track.content in tt.WHEN_PRESENT else "")))
            self.curves_part.setVisible(listed)
            self._fill_curves(track)
            self._fill_fills(track)
        finally:
            self._loading = False
        self._refresh_buttons()

    # ------------------------------------------------------- curves and fills
    def _put(self, table, row: int, column: int, widget):
        """A field in a table. Working in it makes its row the current one, so Remove takes
        the row the user is in."""
        for part in (widget, widget.lineEdit() if isinstance(widget, QComboBox) else None):
            if part is not None:
                part.installEventFilter(self)
        table.setCellWidget(row, column, widget)

    def eventFilter(self, watched, event):                      # noqa: N802 (Qt name)
        if event.type() == QEvent.Type.FocusIn:
            for table in (self.curve_table, self.fill_table):
                for r in range(table.rowCount()):
                    for c in range(table.columnCount()):
                        field = table.cellWidget(r, c)
                        if field is not None and (
                                field is watched or field is watched.parent()):
                            table.setCurrentCell(r, c)
        return super().eventFilter(watched, event)

    def _color_combo(self, names: dict, value: str) -> QComboBox:
        combo = QComboBox()
        for key, text in names.items():
            combo.addItem(_swatch(key), text, key)
        if combo.findData(value) < 0:               # of an imported template
            combo.addItem(_swatch(value), value, value)
        combo.setCurrentIndex(combo.findData(value))
        combo.currentIndexChanged.connect(self._edited)
        return combo

    def _text_cell(self, text: str) -> QLineEdit:
        edit = QLineEdit(text)
        edit.setMaxLength(tt.MAX_NAME)
        edit.textEdited.connect(self._edited)
        return edit

    def _fill_curves(self, track):
        table, names = self.curve_table, self.tab.available_curves()
        table.setRowCount(0)
        table.setRowCount(len(track.curves))
        for r, curve in enumerate(track.curves):
            name = QComboBox()
            name.setEditable(True)
            name.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
            name.addItems(names)
            name.setCurrentText(curve.name)
            name.lineEdit().setMaxLength(tt.MAX_NAME)
            name.lineEdit().setCursorPosition(0)
            name.editTextChanged.connect(self._edited)
            name.activated.connect(lambda _i, box=name: self._curve_chosen(box))
            scale = _choice(SCALE_TEXTS, curve.scale)
            style = _choice(STYLE_TEXTS, curve.style)
            for combo in (scale, style):
                combo.currentIndexChanged.connect(self._edited)
            for c, widget in enumerate((
                    name, self._text_cell(_scale_text(curve.lo)), self._text_cell(_scale_text(curve.hi)),
                    self._text_cell(curve.unit), scale,
                    self._color_combo(tt.CURVE_COLORS, curve.color), style)):
                self._put(table, r, c, widget)
        table.setCurrentCell(0 if track.curves else -1, 0)

    def _fill_fills(self, track):
        table = self.fill_table
        table.setRowCount(0)
        table.setRowCount(len(track.fills))
        for r, fill in enumerate(track.fills):
            names = {c.name: c.name for c in track.curves}
            left, right = _choice(names, fill.left), _choice(names, fill.right)
            for combo in (left, right):
                combo.currentIndexChanged.connect(self._edited)
            for c, widget in enumerate((self._text_cell(fill.name), left, right,
                                        self._color_combo(tt.FILL_COLORS, fill.color))):
                self._put(table, r, c, widget)
        table.setCurrentCell(0 if track.fills else -1, 0)

    def _read_track(self, track):
        """The track as the fields have it. A renamed curve keeps its fills."""
        title, width = self.title_edit.text(), self.width_spin.value()
        if track.content != tt.CURVES:
            return replace(track, title=title, width=width)
        curves = []
        for r in range(self.curve_table.rowCount()):
            name, lo, hi, unit, scale, color, style = (
                self.curve_table.cellWidget(r, c) for c in range(len(CURVE_COLUMNS)))
            curves.append(tt.TemplateCurve(
                name.currentText().strip(), _number(lo.text()), _number(hi.text()), unit.text(),
                scale.currentData(), color.currentData(), style.currentData()))
        renamed = {old.name: new.name for old, new in zip(track.curves, curves)}
        fills = []
        for r in range(self.fill_table.rowCount()):
            name, left, right, color = (
                self.fill_table.cellWidget(r, c) for c in range(len(FILL_COLUMNS)))
            ends = [renamed.get(box.currentData(), box.currentData()) for box in (left, right)]
            fills.append(tt.TemplateFill(name.text(), *ends, color.currentData()))
        changed = replace(track, title=title, width=width, curves=tuple(curves),
                          fills=tuple(fills))
        if [c.name for c in track.curves] != [c.name for c in curves]:
            self._loading = True
            try:
                self._fill_fills(changed)       # its lists name the curves
            finally:
                self._loading = False
        return changed

    def _curve_chosen(self, box):
        """A curve from the list comes with its usual scale and unit."""
        if self._loading or not self.editable():
            return
        row = next((r for r in range(self.curve_table.rowCount())
                    if self.curve_table.cellWidget(r, 0) is box), None)
        if row is None:
            return
        curve = self.tab.curve_for(box.currentText())
        self._loading = True
        try:
            for column, text in ((1, _scale_text(curve.lo)), (2, _scale_text(curve.hi)),
                                 (3, curve.unit)):
                self.curve_table.cellWidget(row, column).setText(text)
            scale = self.curve_table.cellWidget(row, 4)
            scale.setCurrentIndex(scale.findData(curve.scale))
        finally:
            self._loading = False
        self._edited()

    def _replace_track(self, **changes):
        """Curves or fills were added or removed."""
        row = self.track_list.currentRow()
        self._tracks[row] = replace(self._tracks[row], **changes)
        self._show_track(row)
        self._timer.start()

    def _add_curve(self):
        track = self._tracks[self.track_list.currentRow()]
        used, names = {c.name for c in track.curves}, self.tab.available_curves()
        name = next((c for c in names if c not in used), f"CURVE_{len(used) + 1}")
        self._replace_track(curves=(*track.curves, self.tab.curve_for(name)))
        self.curve_table.setCurrentCell(self.curve_table.rowCount() - 1, 0)

    def _remove_curve(self):
        track, row = self._tracks[self.track_list.currentRow()], self.curve_table.currentRow()
        if len(track.curves) < 2 or row < 0:
            return
        gone = track.curves[row].name
        self._replace_track(
            curves=track.curves[:row] + track.curves[row + 1:],
            fills=tuple(f for f in track.fills if gone not in (f.left, f.right)))

    def _add_fill(self):
        track = self._tracks[self.track_list.currentRow()]
        taken = {f.name for f in track.fills}
        name = tt.unique_name("Fill", taken)
        fill = tt.TemplateFill(name, track.curves[0].name, track.curves[1].name,
                               next(iter(tt.FILL_COLORS)))
        self._replace_track(fills=(*track.fills, fill))
        self.fill_table.setCurrentCell(self.fill_table.rowCount() - 1, 0)

    def _remove_fill(self):
        track, row = self._tracks[self.track_list.currentRow()], self.fill_table.currentRow()
        if row >= 0:
            self._replace_track(fills=track.fills[:row] + track.fills[row + 1:])

    def _refresh_curve_choices(self):
        """Another well, or its results: the lists offer its curves; what was typed stays."""
        names = self.tab.available_curves()
        for r in range(self.curve_table.rowCount()):
            box = self.curve_table.cellWidget(r, 0)
            if [box.itemText(i) for i in range(box.count())] == names:
                continue
            text = box.currentText()
            box.blockSignals(True)
            try:
                box.clear()
                box.addItems(names)
                box.setCurrentText(text)
            finally:
                box.blockSignals(False)

    def refresh_theme(self):
        for table in (self.curve_table, self.fill_table):
            for r in range(table.rowCount()):
                for c in range(table.columnCount()):
                    box = table.cellWidget(r, c)
                    if isinstance(box, QComboBox):
                        for i in range(box.count()):
                            if not box.itemIcon(i).isNull():
                                box.setItemIcon(i, _swatch(box.itemData(i)))
