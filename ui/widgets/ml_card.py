"""Model card view of the Machine Learning tab: banners, metrics per held-out well, confusion
matrix, training range and the notes a model carries. Read-only; it shows a ``MLSpec``."""

import numpy as np
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget

from modules.ml.models import FAMILY_LABELS
from modules.ml.registry import MLSpec
from modules.references import format_short
from modules.ml.validation import BLIND, SCHEME_LABELS, SINGLE_WELL_BANNER, TWO_FOLD_WARNING
from themes.colors import get_plot_chrome, get_plot_color
from .lrlc_common import fmt, item, make_table, note
from .plot_widget import PlotWidget
from ui.widgets.section import SectionBox, subsection_label

TASK_TITLES = {"impute": "Log imputation", "perm": "Permeability", "rocktype": "Rock type",
               "property": "Interpreted property"}
REGRESSION_COLUMNS = ("Held-out", "Samples", "RMSE", "R2", "MAE", "Bias", "Spearman")
PERM_EXTRA = ("Within 2x", "Within 3x")
CLASS_COLUMNS = ("Held-out", "Samples", "Macro F1", "Balanced accuracy", "Accuracy")
PLOT_MAX_POINTS = 5000      # held-out samples drawn per plot; more are thinned evenly
PLOT_MIN_HEIGHT = 320
PLOTS_NOT_KEPT = ("The predicted-vs-observed and residual plots need the held-out predictions, "
                  "which are not saved in the session file. Retrain the model to see them.")
WELL_COLOR_KEYS = ("PAY", "SW_ARCHIE", "BVW", "LRLC_FLAG", "GR", "NPHI", "RHOB", "DT")
HEADLINE_KEY = {"impute": "rmse", "perm": "rmse", "rocktype": "macro_f1", "property": "rmse"}


def unit_of(value):
    """Short text for a metric value: empty for None or NaN."""
    return fmt(value, 3)

MODE_TEXT = {"lowo": "each well in turn (LOWO)", "group_kfold": "groups of wells in turn (grouped K-fold)",
             "block": "depth blocks of one well", BLIND: "chosen test wells (blind test)"}


class ModelCardView(QWidget):
    """Shows the validation result and card of one model spec."""

    importance_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.title_label = subsection_label()
        v.addWidget(self.title_label)
        self.banner_label = note("", "error")          # the single-well banner
        self.warning_label = note("", "warning")       # two folds, weak reasons, warnings
        self.info_label = note("", "muted")            # scheme, wells, notes
        for label in (self.banner_label, self.warning_label, self.info_label):
            v.addWidget(label)
        self.metrics_box = SectionBox("Held-out metrics")
        mv = QVBoxLayout(self.metrics_box)
        self.metrics_table = make_table(REGRESSION_COLUMNS)
        mv.addWidget(self.metrics_table)
        v.addWidget(self.metrics_box)
        self.confusion_box = SectionBox("Confusion matrix (rows observed, columns predicted)")
        cv = QVBoxLayout(self.confusion_box)
        self.confusion_table = make_table(("",))
        cv.addWidget(self.confusion_table)
        v.addWidget(self.confusion_box)
        self.plots_box = SectionBox("Held-out predictions")
        pv = QVBoxLayout(self.plots_box)
        self.plot = PlotWidget(figsize=(9, 4))
        self.plot.setMinimumHeight(PLOT_MIN_HEIGHT)
        pv.addWidget(self.plot)
        self.plots_note = note("", "muted")
        pv.addWidget(self.plots_note)
        v.addWidget(self.plots_box)
        self._plot_args = None
        self.importance_box = SectionBox("Feature importance (held-out)")
        iv = QVBoxLayout(self.importance_box)
        self.importance_button = QPushButton("Compute feature importance")
        self.importance_button.setToolTip(
            "Refits every validation fold and shuffles one feature at a time in its held-out "
            "samples. Takes about as long as the validation did.")
        self.importance_button.clicked.connect(self.importance_requested)
        iv.addWidget(self.importance_button)
        self.importance_plot = PlotWidget(figsize=(9, 3))
        self.importance_plot.setMinimumHeight(240)
        iv.addWidget(self.importance_plot)
        self.importance_note = note("", "muted")
        iv.addWidget(self.importance_note)
        v.addWidget(self.importance_box)
        self._importance_args = None
        self.domain_box = SectionBox("Training range")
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
    def show_spec(self, spec, extra_note: str = "", predictions=None, importance=None,
                  can_compute: bool = False) -> None:
        """Show one spec. ``predictions`` is the held-out table of its validation (fold, well,
        depth, obs, pred) when this app session still holds it; it is never saved."""
        has = spec is not None
        self._plot_args = (spec, predictions) if has else None
        self._importance_args = (spec, importance, can_compute) if has else None
        self.importance_box.setVisible(has)
        for w in (self.metrics_box, self.confusion_box, self.domain_box, self.banner_label,
                  self.plots_box,
                  self.warning_label, self.info_label, self.notes_label):
            w.setVisible(has)
        if not has:
            self.title_label.setText("Select or train a model to see its validation result")
            return
        card = spec.card or {}
        self.title_label.setText(
            f"Model {spec.model_id}: {TASK_TITLES.get(spec.task, spec.task)}"
            + (f" {spec.target}" if spec.task in ("impute", "property") else "")
            + f", {FAMILY_LABELS.get(spec.family, spec.family)}")
        scheme = card.get("scheme") or ""
        self.banner_label.setText(SINGLE_WELL_BANNER if scheme == "block" else "")
        self.banner_label.setVisible(scheme == "block")
        warnings = []
        if scheme == "lowo" and len(card.get("folds") or []) == 2:
            warnings.append(TWO_FOLD_WARNING)
        warnings += [w for w in (card.get("warnings") or []) if w != SINGLE_WELL_BANNER
                     and w != TWO_FOLD_WARNING]
        warnings += [str(n) for n in (card.get("blind_notes") or [])]
        weak = [w for w in spec.weak_reasons if w != "validated on a single well"]
        warnings += [f"weak model: {w}" for w in weak if w not in warnings]
        if spec.display_only:
            warnings.append("display only: this model cannot feed the analysis")
        else:
            warnings += [f"if used in the analysis: {r}" for r in spec.risks]
        if spec.uses_rt:
            from modules.ml.features import RT_NOTE
            warnings.append(f"uses resistivity: {RT_NOTE}")
        self.warning_label.setText("\n".join(warnings))
        self.warning_label.setVisible(bool(warnings))
        info = [f"Tested by: {MODE_TEXT.get(scheme, SCHEME_LABELS.get(scheme, scheme))}. "
                f"{card.get('n_train', 0)} training samples in {len(spec.training_wells)} "
                f"well(s): {', '.join(spec.training_wells)}"]
        if scheme == BLIND:
            tested = [str(w) for w in (card.get("folds") or [])]
            info.append(f"Test wells, never trained on ({len(tested)}): {', '.join(tested)}")
        info += list(card.get("feature_notes") or [])
        info += list(card.get("well_notes") or [])
        excluded = card.get("excluded") or {}
        if excluded:
            info.append("Left out: " + ", ".join(f"{n} {r}" for r, n in excluded.items()))
        self.info_label.setText("\n".join(info))
        self._fill_metrics(spec, card)
        self._fill_confusion(spec, card)
        self._fill_plots(spec, predictions)
        self._fill_importance(spec, importance, can_compute)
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

    def refresh_theme(self) -> None:
        self.plot.update_theme_colors()
        if self._plot_args is not None:
            self._fill_plots(*self._plot_args)
        self.importance_plot.update_theme_colors()
        if self._importance_args is not None:
            self._fill_importance(*self._importance_args)

    def _fill_importance(self, spec: MLSpec, importance, can_compute: bool) -> None:
        """Bar per feature: mean drop in the held-out score when the feature is shuffled."""
        fig = self.importance_plot.figure
        fig.clear()
        have = bool(importance)
        self.importance_plot.setVisible(have)
        self.importance_button.setVisible(not have)
        self.importance_button.setEnabled(can_compute)
        if not have:
            self.importance_note.setText(
                "Computed on request from the held-out samples." if can_compute else
                "Feature importance needs the training data of this app session. "
                "Retrain the model to compute it.")
            self.importance_plot.canvas.draw_idle()
            return
        names = sorted(importance, key=lambda n: importance[n])
        values = [importance[n] for n in names]
        ax = fig.add_subplot(111)
        self.importance_plot._style_axes(ax)
        ax.barh(names, values, color=get_plot_color("PAY"))
        ax.axvline(0.0, color=get_plot_chrome()["spine"], linewidth=1.0)
        measure = "balanced accuracy" if spec.task == "rocktype" else "RMSE"
        ax.set_xlabel(f"Loss of held-out {measure} when the feature is shuffled")
        fig.tight_layout()
        self.importance_plot._apply_text_chrome()
        self.importance_plot.canvas.draw_idle()
        self.importance_note.setText(
            "A value near zero or below means the model does not rely on that feature. "
            "Correlated features share their importance, so a low bar is not proof that a "
            "log is useless.")

    # ------------------------------------------------------------------ plots
    def _fill_plots(self, spec: MLSpec, predictions) -> None:
        """Predicted vs observed and residual vs depth of the held-out samples (regression)."""
        regression = spec.task != "rocktype"
        self.plots_box.setVisible(regression)
        if not regression:
            return
        fig = self.plot.figure
        fig.clear()
        have = predictions is not None and len(predictions) > 0
        self.plot.setVisible(have)
        if not have:
            self.plots_note.setText(PLOTS_NOT_KEPT)
            self.plot.canvas.draw_idle()
            return
        df = predictions
        total = len(df)
        if total > PLOT_MAX_POINTS:
            df = df.iloc[np.linspace(0, total - 1, PLOT_MAX_POINTS).astype(int)]
        chrome = get_plot_chrome()
        quantity = "log10 k (mD)" if spec.task == "perm" else str(spec.target)
        ax1, ax2 = fig.add_subplot(121), fig.add_subplot(122)
        for ax in (ax1, ax2):
            self.plot._style_axes(ax)
        obs = df["obs"].to_numpy(dtype=float)
        pred = df["pred"].to_numpy(dtype=float)
        wells = [str(w) for w in df["well"]]
        names = sorted(set(wells))
        wells = np.asarray(wells)
        for i, name in enumerate(names):
            sel = wells == name
            color = get_plot_color(WELL_COLOR_KEYS[i % len(WELL_COLOR_KEYS)])
            ax1.scatter(obs[sel], pred[sel], s=10, alpha=0.6, color=color, linewidths=0,
                        label=name)
            ax2.scatter(pred[sel] - obs[sel], df["depth"].to_numpy(dtype=float)[sel], s=10,
                        alpha=0.6, color=color, linewidths=0)
        finite = np.isfinite(obs) & np.isfinite(pred)
        if finite.any():
            lo = float(min(obs[finite].min(), pred[finite].min()))
            hi = float(max(obs[finite].max(), pred[finite].max()))
            ax1.plot([lo, hi], [lo, hi], color=chrome["spine"], linewidth=1.0, linestyle="--")
        ax1.set_xlabel(f"Observed {quantity}")
        ax1.set_ylabel(f"Predicted {quantity}")
        ax1.set_title("Predicted vs observed")
        if len(names) <= len(WELL_COLOR_KEYS):
            ax1.legend(fontsize=8, loc="best")
        ax2.axvline(0.0, color=chrome["spine"], linewidth=1.0, linestyle="--")
        ax2.invert_yaxis()
        ax2.set_xlabel(f"Predicted - observed {quantity}")
        ax2.set_ylabel("Depth")
        ax2.set_title("Residual vs depth")
        fig.tight_layout()
        self.plot._apply_text_chrome()
        self.plot.canvas.draw_idle()
        text = "Each point is a sample the model did not see when it was fitted."
        if total > PLOT_MAX_POINTS:
            text += f" {PLOT_MAX_POINTS} of {total} samples are drawn."
        self.plots_note.setText(text)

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
