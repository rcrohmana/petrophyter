"""Deviation Survey dialog: assign the surveys of a file to wells, or edit a well's own.

Nothing is written before OK; the caller stores :meth:`SurveyDialog.records`.
"""

import math

from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout,
)

from modules.deviation_survey import make_record, station_issues, survey_path
from modules.param_scopes import SURVEY_SWITCH, header_deviation_degrees, inclination_curve_hint
from themes.tokens import SPACING
from .lrlc_common import fmt, item, make_table, note

COLUMNS = ("Survey", "Loaded well", "Stations", "MD (ft)", "Max incl. (°)", "Last TVD (ft)",
           "Tie-in MD (ft)", "Tie-in TVD (ft)")
STATION_COLUMNS = ("MD (ft)", "Inclination (°)", "Azimuth (°)", "TVD (ft)")
UNITS = (("From the file", "Auto"), ("Feet", "FT"), ("Meters", "M"))
C_WELL, C_TVD, C_TIE_MD, C_TIE_TVD = 1, 5, 6, 7
TIE_TIP = ("A point of known TVD. Leave both empty when the survey starts at the surface; a "
           "survey that starts deeper is then taken as vertical above its first station.")


def _number(text):
    """The number in a tie-in field: None when empty, NaN when it is not a number."""
    text = text.strip().replace(",", ".")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return math.nan


class SurveyDialog(QDialog):
    """``rows`` are ``{"name", "stations", "target" (well key or None), "tie_in"}``.

    ``reread(unit)`` returns ``(rows, notes)`` for another depth unit of the file; without it
    the dialog edits the survey of one well (``edit=True`` adds Remove Survey).
    """

    def __init__(self, wells, rows, notes=(), reread=None, use=True, edit=False,
                 title="Import Deviation Survey", parent=None):
        super().__init__(parent)
        self.wells = {ds.key: ds for ds in wells}
        self._reread, self._edit = reread, edit
        self.removed = False
        self.setWindowTitle(title)
        self.setMinimumSize(1000, 520)
        v = QVBoxLayout(self)
        v.setSpacing(SPACING["sm"])
        self.unit_combo = QComboBox()
        for text, value in UNITS:
            self.unit_combo.addItem(text, value)
        if reread is not None:
            line = QHBoxLayout()
            line.addWidget(QLabel("Depth unit of the file"))
            line.addWidget(self.unit_combo)
            line.addStretch(1)
            v.addLayout(line)
        self.table = make_table(COLUMNS)
        self.table.setSelectionBehavior(self.table.SelectionBehavior.SelectRows)
        self.table.setMaximumHeight(170)
        v.addWidget(self.table)
        v.addWidget(QLabel("Stations of the selected survey"))
        self.stations = make_table(STATION_COLUMNS)
        v.addWidget(self.stations, 1)
        self.notes_label = note("", "muted")
        self.warning_label = note("", "warning")
        v.addWidget(self.notes_label)
        v.addWidget(self.warning_label)
        self.use_check = QCheckBox(SURVEY_SWITCH)
        self.use_check.setChecked(use)
        self.use_check.setToolTip("Heights above the free water level and formation temperature "
                                  "then read the TVD of the survey instead of measured depth.")
        v.addWidget(self.use_check)
        v.addWidget(note("Net pay and HCPV stay on measured depth. Wells that have been run show "
                         "as out of date until they are run again."))
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                        | QDialogButtonBox.StandardButton.Cancel)
        self.ok_button = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        if edit:
            self.remove_button = self.buttons.addButton(
                "Remove Survey", QDialogButtonBox.ButtonRole.DestructiveRole)
            self.remove_button.clicked.connect(self._remove)
        self.reason_label = note("", "warning")
        v.addWidget(self.reason_label)
        v.addWidget(self.buttons)
        self.unit_combo.currentIndexChanged.connect(self._change_unit)
        self.table.itemSelectionChanged.connect(self._show_stations)
        self._set_rows(rows, notes)

    # ------------------------------------------------------------------ rows
    def _set_rows(self, rows, notes):
        self.rows, self._file_notes = list(rows), list(notes)
        self.tie_edits, self.well_combos = [], []
        self.table.setRowCount(0)
        self.table.setRowCount(len(self.rows))
        for r, row in enumerate(self.rows):
            st = row["stations"]
            cells = (row["name"] or "(no well column)", "", len(st),
                     f"{st[0][0]:,.0f} to {st[-1][0]:,.0f}", fmt(max(s[1] for s in st), 1), "")
            for c, value in enumerate(cells):
                self.table.setItem(r, c, item(value, align_right=c > C_WELL))
            edits = []
            for c, value in zip((C_TIE_MD, C_TIE_TVD), row.get("tie_in") or ("", "")):
                edit = QLineEdit("" if value == "" else f"{value:g}")
                edit.setPlaceholderText("automatic")
                edit.setToolTip(TIE_TIP)
                edit.textChanged.connect(self._refresh)
                self.table.setCellWidget(r, c, edit)
                edits.append(edit)
            self.tie_edits.append(edits)
            combo = QComboBox()
            combo.setMinimumWidth(190)
            if not self._edit:
                combo.addItem("Do not import", None)
            for key, ds in self.wells.items():
                combo.addItem(ds.display_name or key, key)
            combo.setCurrentIndex(max(combo.findData(row.get("target")), 0))
            combo.setEnabled(not self._edit)
            combo.currentIndexChanged.connect(self._refresh)
            self.table.setCellWidget(r, C_WELL, combo)
            self.well_combos.append(combo)
        if self.rows:
            self.table.selectRow(0)
        self._refresh()

    def _change_unit(self, *_):
        targets = {row["name"]: c.currentData() for row, c in zip(self.rows, self.well_combos)}
        try:
            rows, notes = self._reread(self.unit_combo.currentData())
        except (OSError, ValueError) as exc:
            self.reason_label.setText(str(exc))
            self.ok_button.setEnabled(False)
            return
        for row in rows:
            row["target"] = targets.get(row["name"], row.get("target"))
        self._set_rows(rows, notes)

    def tie_in(self, r):
        """The tie-in typed for row ``r``, or None for the automatic one."""
        md, tvd = (_number(e.text()) for e in self.tie_edits[r])
        return None if md is None and tvd is None else [md, tvd]

    # ------------------------------------------------------------------ state
    def _refresh(self, *_):
        problem, warnings, infos = "", [], list(self._file_notes)
        chosen = [c.currentData() for c in self.well_combos]
        for r, row in enumerate(self.rows):
            name = row["name"] or "The survey"
            ds = self.wells.get(chosen[r])
            try:
                path = survey_path(row["stations"], self.tie_in(r))
            except ValueError as exc:
                self.table.item(r, C_TVD).setText("")
                if ds is not None:
                    problem = problem or f"{name}: {exc}"
                continue
            self.table.item(r, C_TVD).setText(f"{path.tvd[-1]:,.1f}")
            if ds is None:
                continue
            label = ds.display_name or ds.key
            for code, text in station_issues(row["stations"], self._deviation(ds)):
                (infos if code.endswith("INFO") else warnings).append(f"{label}: {text}")
            if path.note:
                warnings.append(f"{label}: {path.note}")
            curve = (ds.curve_mapping or {}).get("TVD")
            if curve and curve != "None":
                infos.append(f"{label}: the mapped TVD curve {curve} comes first; the survey is "
                             "used only if that curve cannot be read.")
            if getattr(ds, "survey", None) and not self._edit:
                infos.append(f"{label}: replaces the survey the well has now.")
        used = [k for k in chosen if k]
        if not used:
            problem = problem or "Choose a loaded well for at least one survey."
        elif len(set(used)) < len(used):
            problem = problem or "Two surveys are assigned to the same well."
        self.notes_label.setText("\n".join(infos))
        self.notes_label.setVisible(bool(infos))
        self.warning_label.setText("\n".join(warnings))
        self.warning_label.setVisible(bool(warnings))
        self.reason_label.setText(problem)
        self.reason_label.setVisible(bool(problem))
        self.ok_button.setEnabled(not problem)
        self._show_stations()

    @staticmethod
    def _deviation(ds):
        hint = inclination_curve_hint(ds.las_data)
        angles = [header_deviation_degrees(ds.well_info), hint[1] if hint else None]
        return max((a for a in angles if a), default=None)

    def _show_stations(self):
        r = self.table.currentRow()
        if not 0 <= r < len(self.rows):
            self.stations.setRowCount(0)
            return
        rows = self.rows[r]["stations"]
        try:
            tvd = survey_path(rows, self.tie_in(r)).at([s[0] for s in rows])
        except ValueError:
            tvd = [None] * len(rows)
        self.stations.setRowCount(len(rows))
        for i, (station, depth) in enumerate(zip(rows, tvd)):
            for c, value in enumerate((*station, depth)):
                self.stations.setItem(i, c, item(fmt(value), align_right=True))

    def _remove(self):
        self.removed = True
        self.accept()

    def records(self, source="", sha256=None) -> dict:
        """``{well key: record}`` for the assigned surveys (:func:`make_record`)."""
        return {combo.currentData(): make_record(row["stations"], self.tie_in(r),
                                                 self.use_check.isChecked(), source, sha256)
                for r, (row, combo) in enumerate(zip(self.rows, self.well_combos))
                if combo.currentData()}
