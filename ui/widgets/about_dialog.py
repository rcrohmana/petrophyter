from PyQt6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QLabel,
    QPushButton,
    QHBoxLayout,
    QFrame,
    QScrollArea,
    QWidget,
    QTextEdit,
    QApplication,
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QIcon, QPixmap, QFont
import os
from themes.colors import get_color
from themes.helpers import set_status
from themes.icon_loader import get_icon
from themes.tokens import TYPOGRAPHY, SPACING as SP
from version import APP_VERSION, APP_VERSION_DISPLAY
from .section import subsection_label


class AboutDialog(QDialog):
    """
    Dialog to display information about the software.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("About Petrophyter")
        self.setMinimumSize(600, 500)
        self.setModal(True)

        # Setup layout
        layout = QVBoxLayout(self)
        layout.setSpacing(SP["lg"])
        layout.setContentsMargins(0, 0, 0, 0)

        # --- Header Section (Logo & Title) ---
        header = QFrame()
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(SP["lg"], SP["lg"], SP["lg"], SP["lg"])

        # Logo (if available, otherwise just use text)
        icon_label = QLabel()
        # Try to find the icon
        icon_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
            "icons",
            "app_icon.png",
        )
        if os.path.exists(icon_path):
            pixmap = QPixmap(icon_path)
            if not pixmap.isNull():
                icon_label.setPixmap(
                    pixmap.scaled(
                        64,
                        64,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )

        # Title Text
        title_container = QWidget()
        title_layout = QVBoxLayout(title_container)
        title_layout.setSpacing(SP["xs"])
        title_layout.setContentsMargins(SP["sm"], 0, 0, 0)

        app_title = QLabel("Petrophyter")
        app_title.setObjectName("AboutTitle")

        app_subtitle = subsection_label(f"Petrophysics Master - v{APP_VERSION_DISPLAY}")

        title_layout.addWidget(app_title)
        title_layout.addWidget(app_subtitle)

        header_layout.addWidget(icon_label)
        header_layout.addWidget(title_container)
        header_layout.addStretch()

        layout.addWidget(header)

        # --- Content Section ---
        content_area = QScrollArea()
        content_area.setWidgetResizable(True)
        content_area.setFrameShape(QFrame.Shape.NoFrame)
        content_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        content_widget = QWidget()
        content_layout = QVBoxLayout(content_widget)
        content_layout.setContentsMargins(SP["xxl"], SP["sm"], SP["xxl"], SP["lg"])
        content_layout.setSpacing(SP["lg"])

        # 1. History Info (paling atas)
        history_group = self._create_info_section("History & Development")
        history_text = (
            "<p style='margin-bottom: 8px;'><b>Version History:</b></p>"
            f"<p style='margin: 0 0 8px 0;'><b>v{APP_VERSION_DISPLAY} - Current Version</b></p>"
            "<ul style='margin: 0 0 10px 20px; padding: 0;'>"
            "<li>Conditioning: a bad-hole flag, despiked curves and the depth shift of the core</li>"
            "<li>Statistics can leave bad hole out</li>"
            "<li>The merge report shows the splices and how the files differ</li>"
            "</ul>"
            "<p style='margin: 0 0 8px 0;'><b>v2.4.0 (Build 20270101)</b></p>"
            "<ul style='margin: 0 0 10px 20px; padding: 0;'>"
            "<li>Log templates: Raw Triple-Combo before a run, and a CPI with bulk volumes</li>"
            "<li>A Track Editor for templates of your own, shared as JSON files</li>"
            "<li>Templates in both plot engines</li>"
            "</ul>"
            "<p style='margin: 0 0 8px 0;'><b>v2.3.5 (Build 20270101)</b></p>"
            "<ul style='margin: 0 0 10px 20px; padding: 0;'>"
            "<li>Log Display keeps its depths when curves, zones or the plot engine change</li>"
            "<li>A zone is exported for the active well only</li>"
            "<li>The docked Parameters window has room for long well names</li>"
            "</ul>"
            "<p style='margin: 0 0 8px 0;'><b>v2.3.4 (Build 20270101)</b></p>"
            "<ul style='margin: 0 0 10px 20px; padding: 0;'>"
            "<li>A depth scroll bar in Log Display; the wheel and the keys move along the well</li>"
            "<li>Core plugs in the Classic log, which is no longer drawn upside down</li>"
            "<li>A log that keeps its scales and its size under the pointer</li>"
            "</ul>"
            "<p style='margin: 0 0 8px 0;'><b>v2.3.3 (Build 20270101)</b></p>"
            "<ul style='margin: 0 0 10px 20px; padding: 0;'>"
            "<li>Parameters window beside the workspace, or floating on its own</li>"
            "<li>Layouts that open the tools of a kind of work side by side</li>"
            "<li>Rock Typing and Machine Learning in four numbered steps</li>"
            "</ul>"
            "<p style='margin: 0 0 8px 0;'><b>v2.3.2 (Build 20261231)</b></p>"
            "<ul style='margin: 0 0 10px 20px; padding: 0;'>"
            "<li>Log Display with a header above each track and one depth track</li>"
            "<li>Core plugs on the porosity and permeability tracks</li>"
            "<li>Tracks and curves of the log can be hidden</li>"
            "</ul>"
            "<p style='margin: 0 0 8px 0;'><b>v2.3.1 (Build 20261231)</b></p>"
            "<ul style='margin: 0 0 10px 20px; padding: 0;'>"
            "<li>Run Analysis in the Parameters window, whose pages follow the calculation</li>"
            "<li>Zone and vertical scale lists in Log Display; a double-click on a formation "
            "shows it there</li>"
            "<li>Clickable status bar, a button that opens a tool, and dropping of sessions and "
            "tables on the window</li>"
            "</ul>"
            "<p style='margin: 0 0 8px 0;'><b>v2.3.0 (Build 20261231)</b></p>"
            "<ul style='margin: 0 0 10px 20px; padding: 0;'>"
            "<li>True vertical depth from a deviation survey, for formation temperature and "
            "saturation-height</li>"
            "<li>Monte Carlo can vary the porosity points, the GR baselines and the temperature "
            "gradient, with shared, independent or correlated draws between wells</li>"
            "<li>Fit of the saturation exponent n to a reference Sw; a warning for Rt "
            "deconvolution on an already enhanced curve</li>"
            "</ul>"
            "<p style='margin: 0 0 8px 0;'><b>v2.2.0 (Build 20261226)</b></p>"
            "<ul style='margin: 0 0 10px 20px; padding: 0;'>"
            "<li>Saturation-Height and the LRLC Workbench in four numbered steps, Diagnostics "
            "as tabs, each with a status dot and a line that says what to do next</li>"
            "<li>The Cutoffs page shows the distributions and the thickness a cutoff would "
            "give; notes appear as a card in the Data Browser; new application icon</li>"
            "<li>Fixes to LRLC Remediation, sessions, closing, the workspace, theme changes "
            "and small windows</li>"
            "</ul>"
            "<p style='margin: 0 0 8px 0;'><b>v2.1.0 (Build 20261225)</b></p>"
            "<ul style='margin: 0 0 10px 20px; padding: 0;'>"
            "<li>A workspace of tool windows: tools are opened from the Interpretation menu, "
            "shown in tabs or side by side as windows, and the layout is remembered</li>"
            "<li>A disabled action says why and links to where the missing thing is set; one "
            "vocabulary (Apply, Out of date) and fewer message boxes</li>"
            "<li>Denser forms with fold sections; the main window fits a 1366 x 768 screen; "
            "the LRLC screening is part of every run</li>"
            "</ul>"
            "<p style='margin: 0 0 8px 0;'><b>v2.0.0 (Build 20261225)</b></p>"
            "<ul style='margin: 0 0 10px 20px; padding: 0;'>"
            "<li>Machine Learning tab: models that fill gaps in the log curves, predict "
            "permeability from core, and propagate core rock types; all optional, scored on "
            "wells the model was not trained on</li>"
            "<li>A run can take a filled curve, the model permeability or the model rock types; "
            "samples that rest on a model are flagged and left out of well-level estimates</li>"
            "<li>Model outputs are marked synthetic in the log views and in every export; "
            "session format 2.11 stores the model descriptions, not the trained models</li>"
            "</ul>"
            "<p style='margin: 0 0 8px 0;'><b>v1.15.0 (Build 20261115)</b></p>"
            "<ul style='margin: 0 0 10px 20px; padding: 0;'>"
            "<li>Warnings where a number could be wrong: a deviated well without TVD, "
            "saturation-height pay with a permeability from the resistivity Sw, built-in fluid "
            "values, thin beds in the deconvolution, the core porosity scale</li>"
            "<li>Resolved shale beds are left out of the laminated-zone check; the Doll response "
            "is corrected; the mapped RT can be marked invasion corrected (session format 2.9)</li>"
            "<li>Session file name in the window title; limits stated at the controls</li>"
            "</ul>"
            "<p style='margin: 0 0 8px 0;'><b>v1.14.0 (Build 20261115)</b></p>"
            "<ul style='margin: 0 0 10px 20px; padding: 0;'>"
            "<li>Rt deconvolution for thin beds as a correction step: reference curve, tool "
            "presets, response width, proposed bed boundaries you can edit, and a line showing how "
            "the result moves with the response width</li>"
            "<li>Elastic flag on Screening from AI and Vp/Vs (needs a shear slowness curve); iso-Sw "
            "curves on the Pickett plot from the variable m model</li>"
            "<li>LRLC sheet and three CSV files in the export; session format 2.8</li>"
            "</ul>"
            "<p style='margin: 0 0 8px 0;'><b>v1.13.0 (Build 20261113)</b></p>"
            "<ul style='margin: 0 0 10px 20px; padding: 0;'>"
            "<li>Variable m and n per sample (formula, Shell for carbonates, n from Vsh) with a "
            "variable-m fit to the Pickett wet points</li>"
            "<li>Radial invasion correction of Rt from deep, medium and shallow resistivity, with "
            "Rmf at formation temperature and a mud filtrate proposal from the LAS header</li>"
            "<li>Monte Carlo on m and n in curve mode; session format 2.7</li>"
            "</ul>"
            "<p style='margin: 0 0 8px 0;'><b>v1.12.0 (Build 20261105)</b></p>"
            "<ul style='margin: 0 0 10px 20px; padding: 0;'>"
            "<li>Laminated sands: Thomas-Stieber laminar and dispersed shale, Hagiwara "
            "laminated-sand Rt, Sw on the sand laminae, a shoulder-bed guard</li>"
            "<li>Pyrite volume from RHOB and PEF with a pyrite Rt correction; Qv from shale CEC "
            "with core CEC calibration</li>"
            "<li>Workbench Diagnosis, Remediation and Validation panels: probable cause per zone, "
            "Apply by scope, pay before and after; new application icon; session format 2.6</li>"
            "</ul>"
            "<p style='margin: 0 0 8px 0;'><b>v1.11.0 (Build 20261105)</b></p>"
            "<ul style='margin: 0 0 10px 20px; padding: 0;'>"
            "<li>LRLC Workbench (Interpretation menu, Ctrl+7): screening score and flag for "
            "low-resistivity low-contrast pay, Rt cutoff from the Sw model, bulk volume water "
            "with a water-free flag and Buckles plot</li>"
            "<li>Pickett plot with a wet-point fit that can be applied to m and Rw; Help &gt; "
            "Scientific References with BibTeX export</li>"
            "<li>Rt cutoff and shaded LRLC flags on the log; session format 2.5 only when LRLC "
            "is used</li>"
            "</ul>"
            "<p style='margin: 0 0 8px 0;'><b>v1.10.0 (Build 20261021)</b></p>"
            "<ul style='margin: 0 0 10px 20px; padding: 0;'>"
            "<li>Saturation-height modelling: capillary pressure import, Leverett J fits per "
            "rock type, Sw from height above the free water level</li>"
            "<li>Saturation-Height tab with fluids, contacts per zone and an FWL estimate; Sw SHF "
            "and a residual track on the log; an SHF sheet in the Excel export</li>"
            "<li>Optional use of saturation-height Sw for pay and HCPV; the uncertainty setup is "
            "saved even with every distribution off</li>"
            "</ul>"
            "<p style='margin: 0 0 8px 0;'><b>v1.9.0 (Build 20261021)</b></p>"
            "<ul style='margin: 0 0 10px 20px; padding: 0;'>"
            "<li>Uncertainty analysis: Monte Carlo P90, P50 and P10 of HCPV, net pay and pay "
            "averages for the field, each well and each zone</li>"
            "<li>Histogram, exceedance curve and tornado on the Uncertainty tab; Uncertainty and "
            "Tornado sheets in the Excel export</li>"
            "<li>Faster Simandoux for an exponent n other than 2, with identical results</li>"
            "</ul>"
            "<p style='margin: 0 0 8px 0;'><b>v1.8.0 (Build 20261013)</b></p>"
            "<ul style='margin: 0 0 10px 20px; padding: 0;'>"
            "<li>Rock typing from core: RQI and FZI, rock types fitted once and applied to every "
            "well, Winland R35, Lorenz and SMLP</li>"
            "<li>Permeability per rock type and a Primary permeability choice; pay and HCPV per "
            "rock type in the Summary and the Excel export</li>"
            "<li>Rock Type log track; sessions from a newer Petrophyter are refused with a "
            "clear message</li>"
            "</ul>"
            "<p style='margin: 0 0 8px 0;'><b>v1.7.3 (Build 20261011)</b></p>"
            "<ul style='margin: 0 0 10px 20px; padding: 0;'>"
            "<li>Curve Mapping shows each curve's unit, coverage, range, and auto or manual mapping</li>"
            "<li>Changes since the last run in the Parameters window, with Revert to last run</li>"
            "<li>Plot engine under Advanced; quieter Sw bound warning in small zones</li>"
            "</ul>"
            "<p style='margin: 0 0 8px 0;'><b>v1.7.2 (Build 20261011)</b></p>"
            "<ul style='margin: 0 0 10px 20px; padding: 0;'>"
            "<li>Calculation corrections: total porosity on every path, Waxman-Smits and "
            "Dual-Water on PHIT with effective Sw, auto Rw from a water leg</li>"
            "<li>One thickness rule for pay and HCPV, weighted pay averages, Swirr method "
            "used for permeability</li>"
            "<li>Log tracks in real units, Sw bound counts in Diagnostics, source file "
            "fingerprints in sessions</li>"
            "</ul>"
            "<p style='margin: 0 0 8px 0;'><b>v1.7.1 (Build 20261011)</b></p>"
            "<ul style='margin: 0 0 10px 20px; padding: 0;'>"
            "<li>Run issues with Review, parameters used in the last run, Stop analysis</li>"
            "<li>Export freshness check and provenance in Excel, LAS, and CSV exports</li>"
            "<li>Safer input (values &le; 0, core nulls, unit and depth checks), honest LAS merging, "
            "unsaved-changes prompt and Save As</li>"
            "</ul>"
            "<p style='margin: 0 0 8px 0;'><b>v1.7.0 (Build 20261010)</b></p>"
            "<ul style='margin: 0 0 10px 20px; padding: 0;'>"
            "<li>Multi-well projects: load many wells, Run All Wells, Wells table with field total</li>"
            "<li>Parameter scopes (project, well, zone, well &middot; zone) with per-zone runs</li>"
            "<li>Multi-well tops and core import, formation temperature on TVD, session format 2.x</li>"
            "</ul>"
            "<p style='margin: 0 0 8px 0;'><b>v1.6.0 (Build 20261009)</b></p>"
            "<ul style='margin: 0 0 10px 20px; padding: 0;'>"
            "<li>New interface: menu bar, toolbar, Data Browser, and a modeless Parameters window</li>"
            "<li>Token-based design system with theme-aware Lucide icons</li>"
            "<li>Status bar progress, QC chip, stale-results indicator, and notification banners</li>"
            "</ul>"
            "<p style='margin: 0 0 8px 0;'><b>v1.5.0 (Build 20260814)</b></p>"
            "<ul style='margin: 0 0 10px 20px; padding: 0;'>"
            "<li>Hardened LAS, core, formation-top, export, and session data handling</li>"
            "<li>Added configurable neutron matrix responses and saturation solver warnings</li>"
            "<li>Improved theme-aware plots, UI state restoration, and rotating file logging</li>"
            "</ul>"
            "<p style='margin: 0 0 8px 0;'><b>v1.4.0 (Build 20260113)</b></p>"
            "<ul style='margin: 0 0 10px 20px; padding: 0;'>"
            "<li>Added Light and Dark themes</li>"
            "<li>Theme-aware refresh for panels, tabs, metric cards, and export buttons</li>"
            "<li>Collapsible parameter groups fixed to show Advanced Parameters content</li>"
            "</ul>"
            "<p style='margin: 0 0 8px 0;'><b>v1.3.0 (Build 20260109)</b></p>"
            "<ul style='margin: 0 0 10px 20px; padding: 0;'>"
            "<li>New Project button to reset application state</li>"
            "<li>Porosity Method selector in the Parameters window (choose primary PHIE)</li>"
            "<li>Sw histogram overlay with density mode</li>"
            "</ul>"
            "<p style='margin: 0 0 8px 0;'><b>v1.2 (Build 20260106)</b></p>"
            "<ul style='margin: 0 0 10px 20px; padding: 0;'>"
            "<li>HCPV calculation with multiple display modes</li>"
            "<li>Waxman-Smits and Dual-Water saturation models</li>"
            "<li>PyQtGraph OpenGL GPU acceleration (~30 FPS throttling)</li>"
            "</ul>"
            "<p style='margin: 0 0 8px 0;'><b>v1.1 (Dec 30, 2025)</b></p>"
            "<ul style='margin: 0 0 10px 20px; padding: 0;'>"
            "<li>Interactive Log Display (PyQtGraph, 6-track composite)</li>"
            "<li>Session Save/Load (JSON), Gas Correction for PHIE</li>"
            "<li>Async background calculations, Unit tests foundation</li>"
            "</ul>"
            "<p style='margin: 0 0 8px 0;'><b>v1.0 Final (Dec 23, 2025) - Initial Release</b></p>"
            "<ul style='margin: 0 0 10px 20px; padding: 0;'>"
            "<li>LAS file loading, Multi-LAS merging with quality scoring</li>"
            "<li>VShale (4 methods), Porosity (4 methods), Sw (Archie, Indonesian, Simandoux)</li>"
            "<li>Permeability (Timur, Wyllie-Rose), Net Pay Analysis, QC with outlier detection</li>"
            "<li>Excel/CSV/LAS export, Classic Log Display (Matplotlib)</li>"
            "</ul>"
            "<p style='margin-top: 12px;'><b>Purpose:</b></p>"
            "<p>Academic software for teaching <i>Well Log Analysis</i> and <i>Formation Evaluation</i>, "
            "and research within the Petrophysics TAU Research Group. Built with scalability for future commercial use.</p>"
        )
        history_label = QLabel(history_text)
        history_label.setTextFormat(Qt.TextFormat.RichText)
        history_label.setWordWrap(True)
        history_group.layout().addWidget(history_label)
        content_layout.addWidget(history_group)

        # Rendering in use (View > Rendering), for support questions
        from ..rendering import rendering

        render_group = self._create_info_section("Rendering")
        self.rendering_label = QLabel(
            f"Interactive log view: {rendering().describe()}. Other plots are drawn on the "
            "processor.")
        self.rendering_label.setWordWrap(True)
        self.rendering_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        render_group.layout().addWidget(self.rendering_label)
        content_layout.addWidget(render_group)

        # 2. Author Info (setelah history)
        author_group = self._create_info_section("Developed by:")
        author_text = (
            "<p><b>Rian Cahya Rohmana</b> — Petroleum Engineering, Tanri Abeng University "
            "(Petrophysics TAU Research Group)</p>"
        )
        author_label = QLabel(author_text)
        author_label.setTextFormat(Qt.TextFormat.RichText)
        author_label.setOpenExternalLinks(True)
        author_label.setWordWrap(True)
        author_group.layout().addWidget(author_label)
        content_layout.addWidget(author_group)

        # 3. Citation Info (paling akhir)
        citation_group = self._create_info_section("How to Cite")
        citation_text = (
            "Rohmana, R. C. (2027). Petrophyter: An Application for "
            f"Petrophysical Analysis (Version {APP_VERSION}). "
            "Petrophysics TAU Research Group, Petroleum Engineering, Tanri Abeng University."
        )
        citation_box = QTextEdit()
        citation_box.setPlainText(citation_text)
        citation_box.setReadOnly(True)
        citation_box.setFixedHeight(70)
        citation_box.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        citation_box.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        citation_box.setFont(QFont(TYPOGRAPHY["font_mono"], TYPOGRAPHY["font_body"]))
        citation_group.layout().addWidget(citation_box)

        # Copy button
        copy_btn = QPushButton("Copy Citation")
        copy_btn.setIcon(get_icon("copy"))
        copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        copy_btn.clicked.connect(lambda: self._copy_to_clipboard(citation_text))
        citation_group.layout().addWidget(copy_btn)
        content_layout.addWidget(citation_group)

        # 4. License Info (after citation)
        license_group = self._create_info_section("License")
        border = get_color("border")
        license_text = (
            "<p><b>This project is dual-licensed under your choice of:</b></p>"
            "<table style='border-collapse: collapse; margin: 10px 0; width: 100%; background-color: transparent;'>"
            f"<thead>"
            "<tr style='background-color: transparent;'>"
            f"<th style='padding: 8px; border: 1px solid {border}; text-align: left; background-color: transparent;'>License</th>"
            f"<th style='padding: 8px; border: 1px solid {border}; text-align: left; background-color: transparent;'>File</th>"
            f"<th style='padding: 8px; border: 1px solid {border}; text-align: left; background-color: transparent;'>Use Case</th>"
            "</tr>"
            "</thead>"
            "<tbody>"
            "<tr>"
            f"<td style='padding: 8px; border: 1px solid {border};'><b>Apache-2.0</b></td>"
            f"<td style='padding: 8px; border: 1px solid {border};'>LICENSE-APACHE-2.0</td>"
            f"<td style='padding: 8px; border: 1px solid {border};'>Permissive reuse of core modules</td>"
            "</tr>"
            "<tr>"
            f"<td style='padding: 8px; border: 1px solid {border};'><b>GPL-3.0</b></td>"
            f"<td style='padding: 8px; border: 1px solid {border};'>LICENSE-GPL-3.0</td>"
            f"<td style='padding: 8px; border: 1px solid {border};'>Full application with PyQt6</td>"
            "</tr>"
            "</tbody>"
            "</table>"
            "<p style='margin-top: 12px;'><b>Note:</b></p>"
            "<ul style='margin-top: 5px;'>"
            "<li>If you use the <b>core calculation modules only</b> (modules/petrophysics.py, etc.) without PyQt6 UI: "
            "You may use <b>Apache-2.0</b> (permissive, no copyleft).</li>"
            "<li>If you use the <b>complete application</b> (including PyQt6 UI): <b>GPL-3.0 applies</b> due to PyQt6's licensing terms.</li>"
            "<li>If you want to use PyQt6 without GPL: Purchase a commercial PyQt6 license.</li>"
            "</ul>"
            "<p style='margin-top: 12px;'><b>Third-Party Licenses:</b></p>"
            "<p>See <b>NOTICE</b> file for complete list of third-party components and their licenses.</p>"
        )
        license_label = QLabel(license_text)
        license_label.setTextFormat(Qt.TextFormat.RichText)
        license_label.setWordWrap(True)
        license_group.layout().addWidget(license_label)
        content_layout.addWidget(license_group)

        # Footer Note
        footer_label = QLabel(
            "<i>© 2024-2026 Rian Cahya Rohmana. All rights reserved.</i>"
        )
        footer_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        set_status(footer_label, "muted")
        content_layout.addWidget(footer_label)

        content_layout.addStretch()
        content_area.setWidget(content_widget)
        layout.addWidget(content_area)

        # --- Bottom Button ---
        button_layout = QHBoxLayout()
        button_layout.setContentsMargins(SP["lg"], SP["sm"], SP["lg"], SP["lg"])
        button_layout.addStretch()

        close_btn = QPushButton("Close")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setFixedWidth(100)
        close_btn.clicked.connect(self.accept)
        button_layout.addWidget(close_btn)

        layout.addLayout(button_layout)

    def _create_info_section(self, title):
        """Helper to create a titled section with a separator rule."""
        group = QFrame()
        layout = QVBoxLayout(group)
        layout.setContentsMargins(0, SP["sm"], 0, SP["sm"])

        title_lbl = subsection_label(title)
        layout.addWidget(title_lbl)

        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFrameShadow(QFrame.Shadow.Plain)
        layout.addWidget(line)

        return group

    def _copy_to_clipboard(self, text: str):
        """Copy text to clipboard and show feedback."""
        clipboard = QApplication.clipboard()
        clipboard.setText(text)
        # Brief visual feedback could be added here if needed
