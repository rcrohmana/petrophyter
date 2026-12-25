"""Apply to wells: choose wells and options, preview the counts, then write the outputs.

Nothing is written before the Apply button; the dialog never starts a run. The wells it changes
show as out of date afterwards, which the caller turns into the usual stale re-check.
"""

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QLabel,
    QListWidget, QListWidgetItem, QPushButton, QSpinBox, QVBoxLayout)

from modules.ml import RUN_INPUT_TYPES
from modules.ml.config import propagation
from modules.ml.models import NAN_FAMILIES, PROBA_THRESHOLD
from services import ml_service as svc
from .lrlc_common import fmt, item, make_table, note

REDUCED_SHARE_LIMIT = 0.25
MODES = (("Fill gaps (keep the measured curve)", "fill"),
         ("Predict everywhere (display and QC only)", "everywhere"))
PREVIEW_COLUMNS = ("Well", "Samples", "Predicted", "Reduced confidence", "No complete features",
                   "Outside the training range")
STALE_NOTE = "The wells concerned will show as out of date until the analysis is run again."
PERM_POINTER = ("To use the permeability in the analysis, choose ML under Primary permeability "
                "in the Parameters window.")


class ApplyDialog(QDialog):
    applied = pyqtSignal(list)           # keys of the wells written

    def __init__(self, model, service, trained, parent=None):
        super().__init__(parent)
        self.model, self.service, self.trained = model, service, trained
        self.spec = trained.spec
        self._task = None
        self._results = {}
        self.setWindowTitle(f"Apply model {self.spec.model_id} to wells")
        self.setMinimumWidth(640)
        v = QVBoxLayout(self)
        v.addWidget(QLabel("Wells"))
        self.well_list = QListWidget()
        self.well_list.setMaximumHeight(130)
        v.addWidget(self.well_list)
        form = QFormLayout()
        self.mode_combo = QComboBox()
        for label, value in MODES:
            self.mode_combo.addItem(label, value)
        if self.spec.task == "impute":
            form.addRow("Mode", self.mode_combo)
        self.missing_check = QCheckBox("Predict where a feature is missing (reduced confidence)")
        self.missing_check.setEnabled(self.spec.family in NAN_FAMILIES)
        form.addRow(self.missing_check)
        self.filter_spin = QSpinBox()
        self.filter_spin.setRange(0, 51)
        self.filter_spin.setToolTip("Median filter in samples; 0 is off. It is applied to the "
                                    "output only.")
        self.threshold_spin = QDoubleSpinBox()
        self.threshold_spin.setRange(0.0, 1.0)
        self.threshold_spin.setSingleStep(0.05)
        self.threshold_spin.setValue(PROBA_THRESHOLD)
        if self.spec.task == "rocktype":
            form.addRow("Median filter (samples)", self.filter_spin)
            form.addRow("Confidence threshold", self.threshold_spin)
        v.addLayout(form)
        self.use_check = QCheckBox()
        self.use_note = note("", "muted")
        self._setup_switch()
        v.addWidget(self.use_check)
        v.addWidget(self.use_note)
        from .ml_use_panel import risk_text
        self.risk_note = note("" if self.spec.display_only else risk_text(self.spec), "warning")
        self.risk_note.setVisible(bool(self.risk_note.text()))
        v.addWidget(self.risk_note)
        self.preview_button = QPushButton("Preview")
        self.preview_button.clicked.connect(self.preview)
        v.addWidget(self.preview_button)
        self.preview_reason = note("", "muted")     # why Preview cannot be pressed
        self.preview_reason.setVisible(False)
        v.addWidget(self.preview_reason)
        self.preview_table = make_table(PREVIEW_COLUMNS)
        v.addWidget(self.preview_table)
        self.warning_label = note("", "warning")
        v.addWidget(self.warning_label)
        self.confirm_check = QCheckBox("Apply anyway")
        self.confirm_check.setVisible(False)
        v.addWidget(self.confirm_check)
        self.status_label = note("", "muted")
        v.addWidget(self.status_label)
        v.addWidget(note(STALE_NOTE, "muted"))
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.apply_button = self.buttons.addButton(
            "Apply", QDialogButtonBox.ButtonRole.AcceptRole)
        self.apply_button.setProperty("variant", "primary")
        self.apply_button.setEnabled(False)
        self.apply_button.clicked.connect(self.apply)
        self.buttons.rejected.connect(self.reject)
        v.addWidget(self.buttons)
        self._fill_wells()
        for signal in (self.well_list.itemChanged, self.mode_combo.currentIndexChanged,
                       self.missing_check.toggled, self.filter_spin.valueChanged,
                       self.threshold_spin.valueChanged):
            signal.connect(self._invalidate)
        self.mode_combo.currentIndexChanged.connect(self._sync_switch)
        self.confirm_check.toggled.connect(self._sync_apply)
        service.predicted.connect(self._on_predicted)
        service.failed.connect(self._on_failed)
        service.busy_changed.connect(self._sync_preview)
        self.finished.connect(self._disconnect)
        self._sync_switch()
        self._sync_preview()

    # ------------------------------------------------------------------ setup
    def _setup_switch(self):
        spec = self.spec
        if spec.task == "impute" and not spec.display_only and spec.target in RUN_INPUT_TYPES:
            self.use_check.setText("Use the filled curve in the analysis")
        elif spec.task == "rocktype" and not spec.display_only:
            self.use_check.setText("Use for rock-type propagation")
            self.use_check.setChecked(propagation(svc._ml(self.model)).get("model_id")
                                      == spec.model_id)
        else:
            self.use_check.setVisible(False)
            if spec.task == "perm" and not spec.display_only:
                self.use_note.setText(PERM_POINTER)

    def _fill_wells(self):
        self.well_list.blockSignals(True)
        for ds in self.model.project.wells:
            entry = QListWidgetItem(ds.display_name or ds.key)
            entry.setData(Qt.ItemDataRole.UserRole, ds.key)
            reason = svc.apply_refusal(ds, self.spec)
            if reason:
                entry.setFlags(entry.flags() & ~Qt.ItemFlag.ItemIsEnabled)
                entry.setText(f"{entry.text()} ({reason})")
                entry.setCheckState(Qt.CheckState.Unchecked)
            else:
                entry.setFlags(entry.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                entry.setCheckState(Qt.CheckState.Checked if ds.key in self.spec.apply.get("wells", [])
                                    or ds.key == self.model.project.active_key
                                    else Qt.CheckState.Unchecked)
            self.well_list.addItem(entry)
        self.well_list.blockSignals(False)

    # ------------------------------------------------------------------ state
    def keys(self):
        return [self.well_list.item(i).data(Qt.ItemDataRole.UserRole)
                for i in range(self.well_list.count())
                if self.well_list.item(i).checkState() == Qt.CheckState.Checked]

    def options(self) -> dict:
        return {"mode": self.mode_combo.currentData() if self.spec.task == "impute" else "fill",
                "allow_missing": self.missing_check.isChecked() and self.missing_check.isEnabled(),
                "proba_threshold": self.threshold_spin.value(),
                "median_filter": self.filter_spin.value()}

    def _feeds_run(self) -> bool:
        spec = self.spec
        if spec.display_only:
            return False
        if spec.task == "impute":
            return spec.target in RUN_INPUT_TYPES and self.options()["mode"] == "fill"
        return spec.task == "rocktype"

    def _sync_switch(self, *_):
        self.use_check.setEnabled(self._feeds_run())
        if self.spec.task == "impute" and self.use_check.isVisible():
            if not self._feeds_run():
                self.use_check.setChecked(False)
                self.use_note.setText("Predict-everywhere output is for QC only and cannot feed "
                                      "the analysis.")
            else:
                using = [ds for ds in self.model.project.wells
                         if (getattr(ds, "ml_inputs", None) or {}).get(self.spec.target, {})
                         .get("model_id") == self.spec.model_id]
                self.use_check.setChecked(bool(using))
                self.use_note.setText("")

    def _sync_preview(self, *_):
        busy = self.service.is_busy()
        self.preview_button.setEnabled(not busy and bool(self.keys()))
        self.preview_button.setToolTip("Another machine-learning task is running" if busy else "")
        reason = ("Another machine-learning task is running." if busy
                  else "" if self.keys() else "Tick at least one well to preview.")
        self.preview_reason.setText(reason)
        self.preview_reason.setVisible(bool(reason))

    def _invalidate(self, *_):
        self._results = {}
        self.preview_table.setRowCount(0)
        self.warning_label.setText("")
        self.confirm_check.setVisible(False)
        self.confirm_check.setChecked(False)
        self._sync_apply()
        self._sync_preview()

    def _sync_apply(self, *_):
        need = self.confirm_check.isVisible()
        self.apply_button.setEnabled(bool(self._results)
                                     and (not need or self.confirm_check.isChecked()))
        if not self._results and not self.status_label.text():
            self.status_label.setText("Preview first: Apply writes the previewed curves.")

    # ------------------------------------------------------------------ preview
    def preview(self):
        keys = self.keys()
        if not keys or self.service.is_busy():
            return
        self.status_label.setText("Predicting...")
        self._results = {}
        self._task = self.service.predict(self.trained, svc.well_inputs(self.model, keys),
                                          self.options())
        self._sync_preview()

    def _on_predicted(self, task_id, results):
        if task_id != self._task:
            return
        self._task = None
        self._results = {r.well_key: r for r in results}
        self.status_label.setText("")
        self.preview_table.setRowCount(len(results))
        risky = []
        for i, r in enumerate(results):
            ds = self.model.project.get(r.well_key)
            s = r.stats
            cells = (ds.display_name if ds is not None else r.well_key, s["n_total"],
                     s["n_predicted"], s["n_reduced"], s["n_incomplete"], s.get("dominant") or "")
            for c, value in enumerate(cells):
                self.preview_table.setItem(i, c, item(value, align_right=0 < c < 5))
            if s["share_reduced"] > REDUCED_SHARE_LIMIT:
                risky.append(f"{cells[0]}: {fmt(100 * s['share_reduced'], 0)}% of the predicted "
                             f"samples are outside the training range"
                             + (f" ({s['dominant']})" if s.get("dominant") else ""))
        self.warning_label.setText("\n".join(risky))
        self.confirm_check.setVisible(bool(risky))
        self._sync_apply()
        self._sync_preview()

    def _on_failed(self, task_id, message):
        if task_id == self._task:
            self._task = None
            self.status_label.setText(message)
            self._sync_preview()

    # ------------------------------------------------------------------ apply
    def apply(self):
        project, model, spec = self.model.project, self.model, self.spec
        written, problems = [], []
        for key, result in self._results.items():
            ds = project.get(key)
            if ds is None:
                continue
            try:
                svc.store_output(model, ds, result)
                if self.use_check.isVisible() and spec.task == "impute":
                    wants = self.use_check.isChecked() and self._feeds_run()
                    current = (getattr(ds, "ml_inputs", None) or {}).get(spec.target, {})
                    if wants:
                        svc.set_input(model, ds, spec.target, spec.model_id)
                    elif current.get("model_id") == spec.model_id:
                        svc.set_input(model, ds, spec.target, None)
                written.append(key)
            except ValueError as exc:
                problems.append(f"{ds.display_name or key}: {exc}")
        if spec.task == "rocktype" and self.use_check.isVisible() and written:
            if self.use_check.isChecked():
                svc.set_propagation(model, "ml", spec.model_id)
            elif propagation(svc._ml(model)).get("model_id") == spec.model_id:
                svc.set_propagation(model, "cutoff")
        self._results = {}
        self.preview_table.setRowCount(0)
        self._sync_apply()
        self.status_label.setText("\n".join(problems))
        if written:
            self.applied.emit(written)
        if not problems:
            self.accept()

    def _disconnect(self, *_):
        for signal, slot in ((self.service.predicted, self._on_predicted),
                             (self.service.failed, self._on_failed),
                             (self.service.busy_changed, self._sync_preview)):
            try:
                signal.disconnect(slot)
            except TypeError:
                pass
