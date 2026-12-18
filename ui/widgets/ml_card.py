"""Model card view of the Machine Learning tab: banners, metrics per held-out well, confusion
matrix, training range and the notes a model carries. Read-only; it shows a ``MLSpec``."""

import numpy as np
from PyQt6.QtWidgets import QGroupBox, QLabel, QVBoxLayout, QWidget

from modules.ml.models import FAMILY_LABELS
from modules.ml.registry import MLSpec
from modules.references import format_short
from modules.ml.validation import SCHEME_LABELS, SINGLE_WELL_BANNER, TWO_FOLD_WARNING
from .lrlc_common import fmt, item, make_table, note

TASK_TITLES = {"impute": "Log imputation", "perm": "Permeability", "rocktype": "Rock type"}
REGRESSION_COLUMNS = ("Held-out", "Samples", "RMSE", "R2", "MAE", "Bias", "Spearman")
PERM_EXTRA = ("Within 2x", "Within 3x")
CLASS_COLUMNS = ("Held-out", "Samples", "Macro F1", "Balanced accuracy", "Accuracy")
HEADLINE_KEY = {"impute": "rmse", "perm": "rmse", "rocktype": "macro_f1"}


def unit_of(value):
    """Short text for a metric value: empty for None or NaN."""
    return fmt(value, 3)


class ModelCardView(QWidget):
    """Shows the validation result and card of one model spec."""

    def __init__(self, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.title_label = QLabel("")
        self.title_label.setObjectName("SectionLabel")
        v.addWidget(self.title_label)
        self.banner_label = note("", "error")          # the single-well banner
        self.warning_label = note("", "warning")       # two folds, weak reasons, warnings
        self.info_label = note("", "muted")            # scheme, wells, notes
        for label in (self.banner_label, self.warning_label, self.info_label):
            v.addWidget(label)
        self.metrics_box = QGroupBox("Held-out metrics")
        mv = QVBoxLayout(self.metrics_box)
        self.metrics_table = make_table(REGRESSION_COLUMNS)
        mv.addWidget(self.metrics_table)
        v.addWidget(self.metrics_box)
        self.confusion_box = QGroupBox("Confusion matrix (rows observed, columns predicted)")
        cv = QVBoxLayout(self.confusion_box)
        self.confusion_table = make_table(("",))
        cv.addWidget(self.confusion_table)
        v.addWidget(self.confusion_box)
        self.domain_box = QGroupBox("Training range")
        dv = QVBoxLayout(self.domain_box)
        self.domain_table = make_table(("Feature", "Low", "High"))
        dv.addWidget(self.domain_table)
        self.domain_note = note("", "muted")
        dv.addWidget(self.domain_note)
        v.addWidget(self.domain_box)
        self.notes_label = note("", "muted")
        v.addWidget(self.notes_label)
        self.show_spec(None)

    # ------------------------------------------------------------------ public
    def show_spec(self, spec, extra_note: str = "") -> None:
        has = spec is not None
        for w in (self.metrics_box, self.confusion_box, self.domain_box, self.banner_label,
                  self.warning_label, self.info_label, self.notes_label):
            w.setVisible(has)
        if not has:
            self.title_label.setText("Select or train a model to see its validation result")
            return
        card = spec.card or {}
        self.title_label.setText(
            f"Model {spec.model_id}: {TASK_TITLES.get(spec.task, spec.task)}"
            + (f" {spec.target}" if spec.task == "impute" else "")
            + f", {FAMILY_LABELS.get(spec.family, spec.family)}")
        scheme = card.get("scheme") or ""
        self.banner_label.setText(SINGLE_WELL_BANNER if scheme == "block" else "")
        self.banner_label.setVisible(scheme == "block")
        warnings = []
        if scheme == "lowo" and len(card.get("folds") or []) == 2:
            warnings.append(TWO_FOLD_WARNING)
        warnings += [w for w in (card.get("warnings") or []) if w != SINGLE_WELL_BANNER
                     and w != TWO_FOLD_WARNING]
        weak = [w for w in spec.weak_reasons if w != "validated on a single well"]
        warnings += [f"weak model: {w}" for w in weak if w not in warnings]
        if spec.display_only:
            warnings.append("display only: this model cannot feed the analysis")
        if spec.uses_rt:
            from modules.ml.features import RT_NOTE
            warnings.append(f"uses resistivity: {RT_NOTE}")
        self.warning_label.setText("\n".join(warnings))
        self.warning_label.setVisible(bool(warnings))
        info = [f"Validation: {SCHEME_LABELS.get(scheme, scheme)}, {card.get('n_train', 0)} "
                f"training samples in {len(spec.training_wells)} well(s): "
                f"{', '.join(spec.training_wells)}"]
        info += list(card.get("feature_notes") or [])
        info += list(card.get("well_notes") or [])
        excluded = card.get("excluded") or {}
        if excluded:
            info.append("Left out: " + ", ".join(f"{n} {r}" for r, n in excluded.items()))
        self.info_label.setText("\n".join(info))
        self._fill_metrics(spec, card)
        self._fill_confusion(spec, card)
        self._fill_domain(card)
        notes = list(card.get("notes") or [])
        gaps = card.get("masked_gap") or {}
        if gaps:
            notes.append(f"Masked-gap test on {len(gaps)} well(s) is in the saved card.")
        refs = []
        for key in card.get("refs") or []:
            try:
                refs.append(format_short(key))
            except KeyError:
                continue
        if refs:
            notes.append("References: " + "; ".join(refs))
        self.notes_label.setText("\n".join(notes))

    # ------------------------------------------------------------------ tables
    def _fill_metrics(self, spec: MLSpec, card: dict) -> None:
        clf = spec.task == "rocktype"
        columns = CLASS_COLUMNS if clf else REGRESSION_COLUMNS + (PERM_EXTRA if spec.task == "perm" else ())
        keys = (("n", "macro_f1", "balanced_accuracy", "accuracy") if clf else
                ("n", "rmse", "r2", "mae", "bias", "spearman")
                + (("within_2", "within_3") if spec.task == "perm" else ()))
        table = self.metrics_table
        table.clear()
        table.setColumnCount(len(columns))
        table.setHorizontalHeaderLabels(list(columns))
        rows = [(label, m) for label, m in (card.get("metrics_by_well") or {}).items()]
        if card.get("metrics_pooled"):
            rows.append(("Pooled", card["metrics_pooled"]))
        for name, entry in (card.get("baselines") or {}).items():
            if entry.get("pooled"):
                rows.append((f"Baseline: {name} (pooled)", entry["pooled"]))
        table.setRowCount(len(rows))
        for r, (label, metrics) in enumerate(rows):
            table.setItem(r, 0, item(label))
            for c, key in enumerate(keys, start=1):
                value = metrics.get(key)
                text = "" if value is None else (str(int(value)) if key == "n" else unit_of(value))
                table.setItem(r, c, item(text, align_right=True))

    def _fill_confusion(self, spec: MLSpec, card: dict) -> None:
        pooled = card.get("metrics_pooled") or {}
        show = spec.task == "rocktype" and pooled.get("confusion")
        self.confusion_box.setVisible(bool(show))
        if not show:
            return
        labels = [f"RT{c}" for c in pooled.get("labels", [])]
        cm = np.asarray(pooled["confusion"])
        table = self.confusion_table
        table.clear()
        table.setColumnCount(len(labels) + 1)
        table.setHorizontalHeaderLabels(["Observed"] + labels)
        table.setRowCount(len(labels))
        for i, name in enumerate(labels):
            table.setItem(i, 0, item(name))
            for j in range(len(labels)):
                table.setItem(i, j + 1, item(int(cm[i, j]), align_right=True))

    def _fill_domain(self, card: dict) -> None:
        domain = card.get("domain") or {}
        names = domain.get("names") or []
        table = self.domain_table
        table.setRowCount(len(names))
        for i, name in enumerate(names):
            table.setItem(i, 0, item(name))
            table.setItem(i, 1, item(fmt(domain["lo"][i], 3), align_right=True))
            table.setItem(i, 2, item(fmt(domain["hi"][i], 3), align_right=True))
        self.domain_note.setText(
            f"Samples more than {int(100 * domain.get('margin', 0.05))}% of the range outside "
            "these limits are flagged as reduced confidence." if names else "")
