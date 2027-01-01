"""
Data QC Tab for Petrophyter PyQt
"""

from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QTableView,
    QScrollArea,
    QHeaderView,
)
from PyQt6.QtCore import Qt
import pandas as pd

from ..widgets.info_strip import InfoStrip
from ..widgets.plot_widget import TripleComboPlot
from ..widgets.table_model import PandasTableModel
from themes.helpers import set_status
from ui.widgets.section import SectionBox, subsection_label
from ui.widgets.tables import style_table


def splice_tables(report):
    """``(splices, overlaps)`` of a merge report as tables. A curve that comes from one file has
    no splice and is left out of the first."""
    splices, overlaps = [], []
    for curve, audit in (getattr(report, "splice", None) or {}).items():
        unit = ((report.curve_info or {}).get(curve) or {}).get("unit") or ""
        if len({row["file"] for row in audit["intervals"]}) > 1:
            splices += [{"Curve": curve, "Interval (ft)": f"{row['top']:.1f} - {row['bottom']:.1f}",
                         "Source": row["file"], "Samples": row["samples"]}
                        for row in audit["intervals"]]
        for row in audit["overlaps"]:
            if row["units_differ"]:
                offset = typical = "units differ"
            elif row["log10"]:
                offset, typical = f"x {row['offset']:.3g}", f"x {row['typical']:.3g}"
            else:
                offset = f"{row['offset']:+.3g} {unit}".strip()
                typical = f"{row['typical']:.3g} {unit}".strip()
            overlaps.append({"Curve": curve, "Other file": row["file"],
                             "Used": report.curves[curve]["source_file"],
                             "Samples": row["samples"], "Median difference": offset,
                             "Typical size": typical})
    return pd.DataFrame(splices), pd.DataFrame(overlaps)


class QCTab(QWidget):
    """Data QC Tab - displays QC report and data quality metrics."""

    def __init__(self, model, parent=None):
        super().__init__(parent)
        self.model = model
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)

        # Scroll area for content
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        content_layout = QVBoxLayout(content)

        # =====================================================================
        # WELL INFO METRICS
        # =====================================================================
        self.info_strip = InfoStrip()
        self.info_strip.add_block("well", "Well Name")
        self.info_strip.add_block("depth", "Depth Range")
        self.info_strip.add_block("points", "Total Points")
        self.info_strip.add_block("qc", "Quality Score")
        content_layout.addWidget(self.info_strip)

        # =====================================================================
        # CURVE AVAILABILITY
        # =====================================================================
        curves_layout = QHBoxLayout()

        available_group = SectionBox("Available Curves")
        available_group.set_foldable("qc.available_curves")
        available_layout = QVBoxLayout(available_group)
        self.available_label = QLabel("-")
        self.available_label.setWordWrap(True)
        available_layout.addWidget(self.available_label)
        curves_layout.addWidget(available_group, alignment=Qt.AlignmentFlag.AlignTop)

        missing_group = SectionBox("Missing Required Curves")
        missing_group.set_foldable("qc.missing_required_curves")
        missing_layout = QVBoxLayout(missing_group)
        self.missing_label = QLabel("-")
        self.missing_label.setWordWrap(True)
        missing_layout.addWidget(self.missing_label)
        curves_layout.addWidget(missing_group, alignment=Qt.AlignmentFlag.AlignTop)

        content_layout.addLayout(curves_layout)

        # =====================================================================
        # QC SUMMARY TABLE & FORMATION TOPS (SIDE BY SIDE)
        # =====================================================================
        tables_layout = QHBoxLayout()

        # Curve Statistics (left)
        table_group = SectionBox("Curve Statistics")
        table_group.set_foldable("qc.curve_statistics")
        table_layout = QVBoxLayout(table_group)

        self.qc_table = QTableView()
        style_table(self.qc_table)
        self.qc_table_model = PandasTableModel()
        self.qc_table.setModel(self.qc_table_model)
        self.qc_table.setMinimumHeight(250)
        self.qc_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        table_layout.addWidget(self.qc_table)

        tables_layout.addWidget(table_group, 2, Qt.AlignmentFlag.AlignTop)

        # Formation Tops (right)
        self.tops_group = SectionBox("Formation Tops")
        self.tops_group.set_foldable("qc.formation_tops")
        tops_layout = QVBoxLayout(self.tops_group)

        self.tops_table = QTableView()
        style_table(self.tops_table)
        self.tops_table_model = PandasTableModel(float_decimals=1)
        self.tops_table.setModel(self.tops_table_model)
        self.tops_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        self.tops_table.setMinimumHeight(250)
        tops_layout.addWidget(self.tops_table)

        self.tops_group.setVisible(False)
        tables_layout.addWidget(self.tops_group, 1, Qt.AlignmentFlag.AlignTop)

        content_layout.addLayout(tables_layout)

        # =====================================================================
        # NULL VALUE INFO
        # =====================================================================
        null_layout = QHBoxLayout()

        self.null_value_label = QLabel("Declared NULL value: -")
        null_layout.addWidget(self.null_value_label)

        null_info = QLabel(
            "Common null values (-999.25, -9999, etc.) auto-replaced with NaN"
        )
        set_status(null_info, "success")
        null_layout.addWidget(null_info)
        null_layout.addStretch()

        content_layout.addLayout(null_layout)

        # =====================================================================
        # MERGE REPORT (conditional)
        # =====================================================================
        self.merge_group = SectionBox("LAS Merge Report")
        self.merge_group.set_foldable("qc.las_merge_report")
        merge_layout = QVBoxLayout(self.merge_group)

        self.merge_strip = InfoStrip()
        self.merge_strip.add_block("files", "Files Merged")
        self.merge_strip.add_block("min", "Depth Min")
        self.merge_strip.add_block("max", "Depth Max")
        self.merge_strip.add_block("points", "Depth Points")
        merge_layout.addWidget(self.merge_strip)

        self.merge_table = QTableView()
        style_table(self.merge_table)
        self.merge_table_model = PandasTableModel()
        self.merge_table.setModel(self.merge_table_model)
        self.merge_table.setMaximumHeight(150)
        merge_layout.addWidget(self.merge_table)

        # Splice audit: which file each interval came from, and how the files differ where
        # they overlap. It reports; nothing is changed by it.
        self.splice_title = subsection_label("Splices: the file behind each interval")
        merge_layout.addWidget(self.splice_title)
        self.splice_table = QTableView()
        style_table(self.splice_table)
        self.splice_table_model = PandasTableModel()
        self.splice_table.setModel(self.splice_table_model)
        self.splice_table.setMinimumHeight(130)
        self.splice_table.setMaximumHeight(200)
        merge_layout.addWidget(self.splice_table)
        self.overlap_title = subsection_label("Overlaps: the other file against the one used")
        self.overlap_title.setToolTip(
            "Median difference where both files have the curve, and its typical size. Resistivity "
            "is compared as a ratio")
        merge_layout.addWidget(self.overlap_title)
        self.overlap_table = QTableView()
        style_table(self.overlap_table)
        self.overlap_table_model = PandasTableModel()
        self.overlap_table.setModel(self.overlap_table_model)
        self.overlap_table.setMinimumHeight(130)
        self.overlap_table.setMaximumHeight(200)
        merge_layout.addWidget(self.overlap_table)

        self.merge_group.setVisible(False)
        content_layout.addWidget(self.merge_group)

        # =====================================================================
        # TRIPLE COMBO LOG
        # =====================================================================
        log_group = SectionBox("Triple Combo Log (QC Preview)")
        log_group.set_foldable("qc.triple_combo_log_qc_preview")
        log_layout = QVBoxLayout(log_group)

        self.triple_combo_plot = TripleComboPlot()
        self.triple_combo_plot.setMinimumHeight(400)
        log_layout.addWidget(self.triple_combo_plot)

        content_layout.addWidget(log_group)

        # Placeholder message
        self.placeholder = QLabel("Load a LAS file to begin.")
        self.placeholder.setObjectName("PlaceholderLabel")
        self.placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        content_layout.addWidget(self.placeholder)

        content_layout.addStretch()

        scroll.setWidget(content)
        layout.addWidget(scroll)

    def refresh_theme(self):
        if hasattr(self, "triple_combo_plot"):
            self.triple_combo_plot.refresh_theme()

    def update_display(self):
        """Update display with current model data."""

        qc = self.model.qc_report

        if qc is None:
            self.reset_ui()
            return

        self.placeholder.setVisible(False)

        # Update metrics
        self.info_strip.set_value("well", qc.well_name)
        self.info_strip.set_value(
            "depth", f"{qc.depth_range[0]:.1f} - {qc.depth_range[1]:.1f}"
        )
        self.info_strip.set_value("points", str(qc.total_points))
        score = qc.overall_quality_score
        self.info_strip.set_value("qc", f"{score:.0f}/100")
        self.info_strip.set_status(
            "qc", "success" if score >= 90 else "warning" if score >= 70 else "error"
        )

        # Update curve availability
        self.available_label.setText(", ".join(qc.curves_available))

        if qc.curves_missing:
            self.missing_label.setText(", ".join(qc.curves_missing))
            set_status(self.missing_label, "warning")
        else:
            self.missing_label.setText("All required curves available")
            set_status(self.missing_label, "success")

        # Update QC table
        if qc.curve_results:
            qc_data = []
            for curve, result in qc.curve_results.items():
                qc_data.append(
                    {
                        "Curve": curve,
                        "Valid %": f"{(1 - result.null_percentage / 100) * 100:.1f}%",
                        "Min": f"{result.min_value:.2f}",
                        "Max": f"{result.max_value:.2f}",
                        "Mean": f"{result.mean_value:.2f}",
                        "Std": f"{result.std_value:.2f}",
                        "Score": f"{result.quality_score:.0f}",
                    }
                )
            self.qc_table_model.set_dataframe(pd.DataFrame(qc_data))

        # Update null value info
        if self.model.las_parser:
            null_val = self.model.las_parser.null_value
            self.null_value_label.setText(f"Declared NULL value: {null_val}")

        # Update merge report
        merge_report = self.model.merge_report
        if merge_report:
            self.merge_group.setVisible(True)
            self.merge_strip.set_value("files", str(len(merge_report.files_processed)))
            self.merge_strip.set_value("min", f"{merge_report.master_depth['min']:.1f} ft")
            self.merge_strip.set_value("max", f"{merge_report.master_depth['max']:.1f} ft")
            self.merge_strip.set_value("points", str(merge_report.master_depth["points"]))

            # Curve sources table
            curve_data = []
            for curve, info in merge_report.curves.items():
                curve_data.append(
                    {
                        "Curve": curve,
                        "Source": info["source_file"],
                        "Coverage": f"{info['coverage'] * 100:.1f}%",
                        "QC Score": f"{info['qc_score']:.0f}",
                        "Gaps Filled": info.get("gaps_filled_from", "-"),
                    }
                )
            if curve_data:
                self.merge_table_model.set_dataframe(pd.DataFrame(curve_data))
            self._show_splices(merge_report)
        else:
            self.merge_group.setVisible(False)

        # Update triple combo plot
        if self.model.las_data is not None:
            self.triple_combo_plot.plot_triple_combo(
                self.model.las_data, self.model.curve_mapping
            )

        # Update formation tops
        if self.model.formation_tops:
            self.tops_group.setVisible(True)
            tops_df = self.model.formation_tops.to_dataframe()
            self.tops_table_model.set_dataframe(tops_df)
        else:
            self.tops_group.setVisible(False)

    def _show_splices(self, report):
        """Curves that come from more than one file, and the overlaps of every curve."""
        splices, overlaps = splice_tables(report)
        for frame, model, widgets in (
                (splices, self.splice_table_model, (self.splice_title, self.splice_table)),
                (overlaps, self.overlap_table_model, (self.overlap_title, self.overlap_table))):
            model.set_dataframe(frame)
            widgets[1].resizeColumnsToContents()
            for widget in widgets:
                widget.setVisible(len(frame) > 0)

    def reset_ui(self):
        """Reset UI to fresh state for New Project."""
        # Reset metric cards
        for key in ("well", "depth", "points", "qc"):
            self.info_strip.set_value(key, "-")
        self.info_strip.set_status("qc", None)

        # Reset curve availability labels
        self.available_label.setText("-")
        self.missing_label.setText("-")
        set_status(self.missing_label, None)

        # Clear QC table
        self.qc_table_model.set_dataframe(pd.DataFrame())

        # Reset null value info
        self.null_value_label.setText("Declared NULL value: -")

        # Reset merge report section
        for key in ("files", "min", "max", "points"):
            self.merge_strip.set_value(key, "-")
        self.merge_table_model.set_dataframe(pd.DataFrame())
        self._show_splices(None)
        self.merge_group.setVisible(False)

        # Clear triple combo plot
        self.triple_combo_plot.clear()

        # Reset formation tops section
        self.tops_table_model.set_dataframe(pd.DataFrame())
        self.tops_group.setVisible(False)

        # Show placeholder
        self.placeholder.setVisible(True)
