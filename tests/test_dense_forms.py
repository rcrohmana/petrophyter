"""W8: one spacing scale, one look for section titles and tables, one spelling of each unit,
and the primary action of a tool in view at the minimum size of its window."""
import pathlib
import re

import pytest
from PyQt6.QtCore import QPoint, QRect, Qt
from PyQt6.QtWidgets import QTableWidget

from themes.tokens import METRICS, SPACING
from ui.main_window import MainWindow
from ui.widgets.section import SectionBox, section_label, subsection_label
from ui.widgets.tables import style_table
from ui.workspace import TOOL_BY_ID, VIEW_WINDOWS

UI = pathlib.Path(__file__).resolve().parent.parent / "ui"
SOURCES = sorted(UI.rglob("*.py"))


def _text(path):
    return path.read_text(encoding="utf-8")


# ---- spacing ---------------------------------------------------------------------------------
SPACING_CALL = re.compile(
    r"\.(setContentsMargins|setSpacing|setHorizontalSpacing|setVerticalSpacing|addSpacing)"
    r"\(([^()]*)\)")


def test_spacing_scale():
    assert SPACING == {"xxs": 2, "xs": 4, "sm": 8, "md": 12, "lg": 16, "xl": 24, "xxl": 32}


def test_margins_and_spacing_come_from_the_tokens():
    bad = []
    for path in SOURCES:
        for match in SPACING_CALL.finditer(_text(path)):
            for arg in (a.strip() for a in match.group(2).split(",")):
                if re.fullmatch(r"\d+", arg) and arg != "0":
                    bad.append(f"{path.name}: {match.group(0)}")
    assert not bad, bad


# ---- units -----------------------------------------------------------------------------------
def test_one_spelling_of_each_unit():
    wrong = re.compile(r"Ω\.?m|ohm·m|ohm-m|\bohmm\b|degF|degC|\bus/(ft|m)\b|g/cm3|g/cm³")
    bad = [f"{p.name}: {m.group(0)}" for p in SOURCES for m in wrong.finditer(_text(p))]
    assert not bad, bad                       # ohm.m, °F, µs/ft, g/cc


# ---- section titles --------------------------------------------------------------------------
def test_section_titles_are_made_in_one_place():
    bad = []
    for path in SOURCES:
        if path.name == "section.py":
            continue
        text = _text(path)
        if re.search(r"\bQGroupBox\(", text) or "(QGroupBox)" in text:
            bad.append(f"{path.name}: QGroupBox")
        if 'setObjectName("SectionLabel")' in text:
            bad.append(f"{path.name}: SectionLabel")
    assert not bad, bad


def test_section_titles_are_capitals_and_data_names_keep_their_case(qtbot):
    label = section_label("Fit settings")
    qtbot.addWidget(label)
    assert label.text() == "FIT SETTINGS" and label.objectName() == "SectionLabel"
    sub = subsection_label("Well: Alpha-1")
    qtbot.addWidget(sub)
    assert sub.text() == "Well: Alpha-1" and sub.objectName() == "SubsectionLabel"
    box = SectionBox("Evidence")
    qtbot.addWidget(box)
    assert box.title() == "EVIDENCE" and box.plain_title() == "Evidence"
    box.setTitle("Evidence", "Upper sand")
    assert box.title() == "EVIDENCE  Upper sand" and box.detail() == "Upper sand"


def test_a_section_folds_to_its_title_and_remembers_it(qtbot):
    from PyQt6.QtWidgets import QLabel, QVBoxLayout

    def make():
        box = SectionBox("Net pay")
        QVBoxLayout(box).addWidget(QLabel("a\nb\nc\nd"))
        box.set_foldable("test.net_pay")
        qtbot.addWidget(box)
        box.show()
        qtbot.waitExposed(box)
        return box

    box = make()
    assert box.is_foldable() and not box.is_folded()
    open_height = box.height()
    with qtbot.waitSignal(box.folded_changed, timeout=500):
        qtbot.mouseClick(box, Qt.MouseButton.LeftButton, pos=QPoint(20, 6))    # on the title
    assert box.is_folded() and box.height() < open_height
    assert box.title().startswith("\u25B8")
    assert box.findChild(QLabel).isHidden()                # no focus or keys inside
    again = make()                                          # the next start
    assert again.is_folded()
    again.set_folded(False)
    assert not again.is_folded() and again.title().startswith("\u25BE")
    plain = SectionBox("Plain")                             # not foldable: a click does nothing
    qtbot.addWidget(plain)
    plain.show()
    qtbot.mouseClick(plain, Qt.MouseButton.LeftButton, pos=QPoint(20, 6))
    assert not plain.is_folded() and plain.title() == "PLAIN"


def test_report_sections_fold(qtbot):
    w = MainWindow()
    qtbot.addWidget(w, before_close_func=lambda w: w._set_busy(None))
    # Diagnostics is not here: each of its sections has a page of its own (tabs).
    for tab in (w.summary_tab, w.qc_tab, w.petro_tab):
        boxes = tab.findChildren(SectionBox)
        top = [b for b in boxes if not isinstance(b.parentWidget(), SectionBox)]
        assert top and all(b.is_foldable() for b in top), type(tab).__name__


# ---- tables ----------------------------------------------------------------------------------
def test_every_table_gets_the_one_style():
    made = re.compile(r"^( +)([\w\.]+) = (?:QTableWidget|QTableView)\(.*\)\n(.*)$", re.M)
    bad = []
    for path in SOURCES:
        for match in made.finditer(_text(path)):
            if f"style_table({match.group(2)}" not in match.group(3):
                bad.append(f"{path.name}: {match.group(2)}")
    assert not bad, bad


def test_table_style(qtbot):
    table = style_table(QTableWidget(3, 2))
    qtbot.addWidget(table)
    assert table.verticalHeader().isHidden() and not table.alternatingRowColors()
    assert table.rowHeight(0) == METRICS["table_row_height"]
    preview = style_table(QTableWidget(3, 2), row_numbers=True)
    qtbot.addWidget(preview)
    assert not preview.verticalHeader().isHidden()


# ---- the primary action is in view at the minimum size ---------------------------------------
PRIMARY = {
    "shf": lambda w: [w.shf_tab.fit_button, w.shf_tab.fit_logs_button, w.shf_tab.apply_button],
    "rock": lambda w: [w.rock_tab.fit_button, w.rock_tab.apply_button],
    "ml": lambda w: [w.ml_tab.train_button],
    "export": lambda w: [w.export_tab.csv_btn, w.export_tab.excel_btn, w.export_tab.las_btn],
}


# A tool whose work is in steps: the step that holds its primary action is opened first.
PREPARE = {"shf": lambda w: w.shf_tab.go_to_step(1)}


@pytest.mark.parametrize("tool_id", sorted(PRIMARY))
def test_primary_action_is_seen_at_the_minimum_size(qtbot, tool_id):
    w = MainWindow()
    qtbot.addWidget(w, before_close_func=lambda w: w._set_busy(None))
    if w.workspace.is_classic():
        pytest.skip("the classic tab presentation has no tool windows")
    from models.project import WellDataset
    from tests.golden.cases import FULL_MAPPING, fixture_frame

    ds = WellDataset("W:A", "A")
    ds.las_data = fixture_frame("sample_log_data")
    ds.curve_mapping = dict(FULL_MAPPING)
    w.model.project.add_well(ds)
    w.resize(1500, 900)
    w.show()
    qtbot.waitExposed(w)
    ws = w.workspace
    ws.set_view(VIEW_WINDOWS)
    ws.close_all()
    ws.open(tool_id)
    ws._windows[tool_id].setGeometry(QRect(0, 0, *TOOL_BY_ID[tool_id].min_size))
    PREPARE.get(tool_id, lambda _w: None)(w)
    qtbot.wait(150)
    buttons = PRIMARY[tool_id](w)
    assert buttons
    for button in buttons:
        seen = button.visibleRegion().boundingRect()
        assert seen.size() == button.size(), (button.text(), seen, button.size())


def test_rock_typing_settings_fold_and_count_what_differs(qtbot):
    w = MainWindow()
    qtbot.addWidget(w, before_close_func=lambda w: w._set_busy(None))
    tab = w.rock_tab
    fold = tab.settings_fold
    assert not fold.is_expanded() and fold.changed_count() == 0
    assert fold.body.isAncestorOf(tab.r35_check) and fold.body.isAncestorOf(tab.min_phie_spin)
    tab.r35_check.setChecked(not tab.r35_check.isChecked())
    assert fold.changed_count() == 1 and fold.is_expanded()       # nothing changed is hidden
    assert fold.header_text() == "Settings (1 changed)"


def test_lrlc_screening_needs_no_sideways_scroll_at_the_minimum_width(qtbot):
    w = MainWindow()
    qtbot.addWidget(w, before_close_func=lambda w: w._set_busy(None))
    if w.workspace.is_classic():
        pytest.skip("the classic tab presentation has no tool windows")
    box = w.lrlc_tab.screening_box
    assert box.compact and box.title_label.wordWrap() and box.citations.wordWrap()
    w.resize(1500, 900)
    w.show()
    qtbot.waitExposed(w)
    ws = w.workspace
    ws.set_view(VIEW_WINDOWS)
    ws.close_all()
    ws.open("lrlc")
    ws._windows["lrlc"].setGeometry(QRect(0, 0, *TOOL_BY_ID["lrlc"].min_size))
    qtbot.wait(150)
    # The test font differs from the application's, so no pixel width is compared here: the
    # row that could not narrow (title, citations and link on one line) is gone.
    assert box.title_label.parentWidget() is box
    rows = [box.layout().itemAt(i).layout() for i in range(box.layout().count())]
    link_row = next(r for r in rows if r is not None and r.indexOf(box.link) >= 0)
    assert link_row.indexOf(box.title_label) < 0 and link_row.indexOf(box.citations) >= 0
