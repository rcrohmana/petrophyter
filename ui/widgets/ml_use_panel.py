"""Where a registered model feeds the analysis: per-well filled curves, the
rock-type propagation choice, or a pointer to Primary permeability. Each switch is an explicit
write through ``services.ml_service``; the wells concerned show as out of date afterwards."""

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget)

from modules.ml import RUN_INPUT_TYPES
from modules.ml.config import propagation
from services import ml_service as svc
from .lrlc_common import make_table, note, item
from ui.widgets.section import SectionBox

PERM_POINTER = ("Choose ML under Primary permeability in the Parameters window to use this "
                "model's permeability in the analysis.")
DISPLAY_TEXT = "A display-only model cannot feed the analysis."
RISK_HEADING = "Before you use this model in the analysis:"


def risk_text(spec) -> str:
    """The risks of ``spec`` as shown beside every switch that lets it feed a run."""
    risks = list(getattr(spec, "risks", []) or [])
    return "" if not risks else RISK_HEADING + "\n" + "\n".join(f"- {r}." for r in risks)

NEEDS_TRAINING_TEXT = "Retrain the model before using it in the analysis."
CUTOFF_LABEL = "Log cutoffs (no model)"


class UsePanel(SectionBox):
    changed = pyqtSignal(list)           # well keys whose analysis settings changed
    navigate_requested = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__("Use in the analysis", parent)
        self.model = None
        self.model_id = None
        self._updating = False
        v = QVBoxLayout(self)
        self.text_label = note("", "muted")
        v.addWidget(self.text_label)
        self.risk_label = note("", "warning")
        v.addWidget(self.risk_label)
        self.well_table = make_table(("Well", "Use the filled curve"))
        v.addWidget(self.well_table)
        row = QHBoxLayout()
        self.prop_label = QLabel("Rock-type propagation")
        self.prop_combo = QComboBox()
        self.prop_combo.activated.connect(self._on_propagation)
        row.addWidget(self.prop_label)
        row.addWidget(self.prop_combo, 1)
        v.addLayout(row)
        self.open_button = QPushButton("Open Parameters")
        self.open_button.setProperty("variant", "ghost")
        self.open_button.clicked.connect(lambda: self.navigate_requested.emit("params.perm"))
        v.addWidget(self.open_button, 0, Qt.AlignmentFlag.AlignLeft)
        self.set_model(None, None)

    # ------------------------------------------------------------------ public
    def set_model(self, model, model_id):
        self.model, self.model_id = model, model_id
        self._updating = True
        try:
            self._render()
        finally:
            self._updating = False

    # ------------------------------------------------------------------ render
    def _render(self):
        spec = svc.spec_of(self.model, self.model_id) if self.model is not None and self.model_id else None
        for w in (self.well_table, self.prop_label, self.prop_combo, self.open_button):
            w.setVisible(False)
        self.setVisible(spec is not None)
        if spec is None:
            self.risk_label.setText("")
            return
        trained = self.model_id in self.model.project.ml_models
        self.risk_label.setText("" if spec.display_only else risk_text(spec))
        self.risk_label.setVisible(bool(self.risk_label.text()))
        if spec.display_only:
            self.text_label.setText(DISPLAY_TEXT)
        elif not trained:
            self.text_label.setText(NEEDS_TRAINING_TEXT)
        elif spec.task == "impute" and spec.target in RUN_INPUT_TYPES:
            self.text_label.setText(f"Apply the model in fill mode to a well, then tick it here "
                                    f"to use the filled {spec.target} in that well's analysis.")
            self._render_wells(spec)
        elif spec.task == "rocktype":
            self.text_label.setText("Choose where the rock type of each log sample comes from. "
                                    "Core labels always win.")
            self.prop_combo.clear()
            self.prop_combo.addItem(CUTOFF_LABEL, ("cutoff", None))
            self.prop_combo.addItem(f"Classifier {spec.model_id}", ("ml", spec.model_id))
            current = propagation(svc._ml(self.model))
            self.prop_combo.setCurrentIndex(
                1 if current["mode"] == "ml" and current["model_id"] == spec.model_id else 0)
            self.prop_label.setVisible(True)
            self.prop_combo.setVisible(True)
        else:
            self.text_label.setText(PERM_POINTER)
            self.open_button.setVisible(True)

    def _render_wells(self, spec):
        wells = [ds for ds in self.model.project.wells if ds.las_data is not None]
        self.well_table.setVisible(True)
        self.well_table.setRowCount(len(wells))
        for i, ds in enumerate(wells):
            self.well_table.setItem(i, 0, item(ds.display_name or ds.key))
            box = QCheckBox()
            can = svc.can_feed_run(self.model, ds, spec.model_id, spec.target)
            using = ((getattr(ds, "ml_inputs", None) or {}).get(spec.target) or {}).get(
                "model_id") == spec.model_id
            box.setChecked(using)
            box.setEnabled(can or using)
            if not (can or using):
                box.setToolTip("Apply the model to this well in fill mode first")
            box.toggled.connect(lambda on, k=ds.key: self._on_well_toggled(k, on))
            self.well_table.setCellWidget(i, 1, box)

    # ------------------------------------------------------------------ writes
    def _on_well_toggled(self, key, on):
        if self._updating or self.model is None:
            return
        ds = self.model.project.get(key)
        spec = svc.spec_of(self.model, self.model_id)
        if ds is None or spec is None:
            return
        try:
            svc.set_input(self.model, ds, spec.target, self.model_id if on else None)
        except ValueError as exc:
            self.text_label.setText(str(exc))
            self.set_model(self.model, self.model_id)
            return
        self.changed.emit([key])

    def _on_propagation(self, index):
        if self._updating or self.model is None:
            return
        mode, model_id = self.prop_combo.itemData(index)
        try:
            svc.set_propagation(self.model, mode, model_id)
        except ValueError as exc:
            self.text_label.setText(str(exc))
            return
        self.changed.emit([ds.key for ds in self.model.project.wells])
