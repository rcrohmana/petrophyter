"""W8: one spacing scale, one look for section titles and tables, one spelling of each unit,
and the primary action of a tool in view at the minimum size of its window."""
import ast
import os
import pathlib
import re

import pytest
from PyQt6.QtCore import QPoint, QRect, Qt
from PyQt6.QtGui import QFontDatabase
from PyQt6.QtWidgets import QTableView, QTableWidget

from themes.renderer import render_qss
from themes.tokens import METRICS, SPACING
from ui.main_window import MainWindow
from ui.widgets.section import SectionBox, section_label, subsection_label
from ui.widgets.tables import style_table
from ui.workspace import TOOL_BY_ID, TOOLS, VIEW_WINDOWS

ROOT = pathlib.Path(__file__).resolve().parent.parent
UI = ROOT / "ui"
SOURCES = sorted(UI.rglob("*.py"))
# everything whose strings can reach the screen
TEXT_SOURCES = SOURCES + [p for d in ("modules", "services", "models")
                          for p in sorted((ROOT / d).rglob("*.py"))] + [ROOT / "main.py"]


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
# (file, spelling): the string is data or bound to ASCII, not a unit label of the application
OTHER_SPELLINGS = {
    ("modules/core_handler.py", "g/cm³"): "a column header accepted in core files",
    ("modules/table_reader.py", "g/cm3"): "a unit recognised in an imported table",
    ("modules/table_reader.py", "g/cm³"): "a unit recognised in an imported table",
    ("modules/table_reader.py", "ohmm"): "a unit recognised in an imported table",
    ("modules/lrlc/methods.py", "us/ft"): "the method texts are ASCII (test_references.py)",
    ("modules/lrlc/methods.py", "us/m"): "the method texts are ASCII (test_references.py)",
}


def _strings(path):
    """The string constants of a source file, docstrings left out."""
    tree = ast.parse(_text(path))
    docs = set()
    for node in ast.walk(tree):
        if (isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                and node.body and isinstance(node.body[0], ast.Expr)):
            docs.add(id(node.body[0].value))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs:
            yield node


def test_one_spelling_of_each_unit():
    wrong = re.compile(r"Ω\.?m|ohm·m|ohm-m|\bohmm\b|degF|degC|\bus/(?:ft|m)\b|g/cm3|g/cm³")
    bad, allowed = [], set()
    for path in TEXT_SOURCES:
        name = path.relative_to(ROOT).as_posix()
        for node in _strings(path):
            for spelling in wrong.findall(node.value):
                if (name, spelling) in OTHER_SPELLINGS:
                    allowed.add((name, spelling))
                else:
                    bad.append(f"{name}:{node.lineno}: {spelling}")
    assert not bad, bad                       # ohm.m, °F, µs/ft, g/cc
    assert allowed == set(OTHER_SPELLINGS), set(OTHER_SPELLINGS) - allowed


# ---- section titles --------------------------------------------------------------------------
def test_section_titles_are_made_in_one_place():
    bad = []
    for path in SOURCES:
        if path.name == "section.py":
            continue
        text = _text(path)
        if re.search(r"\bQGroupBox\(", text) or "(QGroupBox)" in text:
            bad.append(f"{path.name}: QGroupBox")
        for name in re.findall(r"""setObjectName\(\s*["'](SectionLabel|SubsectionLabel)["']""", text):
            bad.append(f"{path.name}: {name}")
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
# (file, call): a table that differs on purpose
TABLE_EXCEPTIONS = {
    ("lrlc_methods_panel.py", "table.resizeRowsToContents"):
        "the criteria table of a method text wraps its cells, so a row is as tall as its text",
}
ROW_SIZE_CALLS = {"setDefaultSectionSize", "setMinimumSectionSize", "setMaximumSectionSize",
                  "setSectionResizeMode", "resizeSection"}
ROW_CALLS = {"setRowHeight", "resizeRowsToContents", "resizeRowToContents"}


def _call_name(call):
    func = call.func
    return func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")


def _table_classes(trees):
    names = {"QTableWidget", "QTableView"}
    for tree in trees:
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and names & {ast.unparse(b) for b in node.bases}:
                names.add(node.name)
    return names


def _unstyled_tables(tree, classes):
    """Tables that are not passed to ``style_table`` in the function that makes them."""
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and _call_name(node) in classes):
            continue
        parent = parents[node]
        if isinstance(parent, ast.Call) and _call_name(parent) == "style_table":
            continue
        if not isinstance(parent, (ast.Assign, ast.AnnAssign)):
            yield f"line {node.lineno}: a table without a name"
            continue
        target = ast.unparse(parent.targets[0] if isinstance(parent, ast.Assign)
                             else parent.target)
        scope = parent
        while not isinstance(scope, (ast.FunctionDef, ast.Module)):
            scope = parents[scope]
        if not any(isinstance(c, ast.Call) and _call_name(c) == "style_table" and c.args
                   and ast.unparse(c.args[0]) == target for c in ast.walk(scope)):
            yield f"line {node.lineno}: {target}"


def _table_overrides(tree):
    """Direct calls that change what ``style_table`` set, as ``(line, "receiver.method")``."""
    numbered, headers = set(), {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _call_name(node) == "style_table" and node.args:
            flags = node.args[1:] + [k.value for k in node.keywords if k.arg == "row_numbers"]
            if any(not (isinstance(f, ast.Constant) and not f.value) for f in flags):
                numbered.add(ast.unparse(node.args[0]))
        if isinstance(node, ast.Assign) and ast.unparse(node.value).endswith(".verticalHeader()"):
            headers[ast.unparse(node.targets[0])] = ast.unparse(node.value)
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        method, receiver = node.func.attr, ast.unparse(node.func.value)
        receiver = headers.get(receiver, receiver)
        arg = node.args[0] if node.args else None
        value = arg.value if isinstance(arg, ast.Constant) else None
        changes = (method == "setAlternatingRowColors" and value is not False) or method in ROW_CALLS
        if receiver.endswith(".verticalHeader()"):
            table = receiver[:-len(".verticalHeader()")]
            shown = {"show": True, "hide": False, "setVisible": value,
                     "setHidden": None if value is None else not value}
            if method in shown:
                changes = shown[method] is not (table in numbered)
            changes = changes or method in ROW_SIZE_CALLS
        if changes:
            yield node.lineno, f"{receiver}.{method}"


def test_every_table_gets_the_one_style():
    trees = {path: ast.parse(_text(path)) for path in SOURCES if path.name != "tables.py"}
    classes = _table_classes(trees.values())
    bad, excepted = [], set()
    for path, tree in trees.items():
        bad += [f"{path.name}: {found}" for found in _unstyled_tables(tree, classes)]
        for line, call in _table_overrides(tree):
            if (path.name, call) in TABLE_EXCEPTIONS:
                excepted.add((path.name, call))
            else:
                bad.append(f"{path.name}:{line}: {call}")
    assert not bad, bad
    assert excepted == set(TABLE_EXCEPTIONS), set(TABLE_EXCEPTIONS) - excepted


def test_the_tables_of_the_window_keep_the_one_style(qtbot):
    w = MainWindow()
    qtbot.addWidget(w, before_close_func=lambda w: w._set_busy(None))
    _load_well(w)
    numbered = (w.export_tab.preview_table, w.petro_tab.results_table)    # previews of samples
    named = (w.params_window.zone_grid.table,)                           # names that stay in view
    tables = w.findChildren(QTableView)
    assert len(tables) > 20
    height = METRICS["table_row_height"]
    bad = []
    for table in tables:
        rows = table.verticalHeader()
        state = (table.alternatingRowColors(), rows.defaultSectionSize(),
                 rows.minimumSectionSize(), not rows.isHidden())
        if state != (False, height, height, table in numbered + named):
            owner = table.parentWidget()
            bad.append((type(owner).__name__, table.objectName(), state))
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
@pytest.fixture()
def real_fonts(qapp):
    """The fonts of the application on the off-screen platform, which has none of its own:
    its stand-in font is wider than what is on a screen."""
    folder = pathlib.Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    files = [folder / f"{name}.ttf" for name in ("segoeui", "segoeuib", "seguisb", "consola")]
    if not all(f.is_file() for f in files):
        pytest.skip("the Windows fonts of the application are not on this computer")
    ids = [QFontDatabase.addApplicationFont(str(f)) for f in files]
    yield
    for font_id in ids:
        QFontDatabase.removeApplicationFont(font_id)


def _load_well(w):
    from models.project import WellDataset
    from tests.golden.cases import FULL_MAPPING, fixture_frame

    ds = WellDataset("W:A", "A")
    ds.las_data = fixture_frame("sample_log_data")
    ds.curve_mapping = dict(FULL_MAPPING)
    w.model.project.add_well(ds)


def _tool_at_minimum_size(qtbot, tool_id):
    """The window with one tool open, its sub-window as small as it gets."""
    w = MainWindow()
    qtbot.addWidget(w, before_close_func=lambda w: w._set_busy(None))
    if w.workspace.is_classic():
        pytest.skip("the classic tab presentation has no tool windows")
    w.setStyleSheet(render_qss("light", ""))          # the sizes of the theme
    _load_well(w)
    # a new window starts maximized, which off screen is a small screen
    w.showNormal()
    qtbot.waitExposed(w)
    w.resize(1500, 900)
    qtbot.wait(50)
    ws = w.workspace
    ws.set_view(VIEW_WINDOWS)
    ws.close_all()
    ws.open(tool_id)
    ws._windows[tool_id].setGeometry(QRect(0, 0, *TOOL_BY_ID[tool_id].min_size))
    # else the workspace cuts the tool window, and what is "not seen" says nothing about it
    width, height = TOOL_BY_ID[tool_id].min_size
    assert ws.width() >= width and ws.height() >= height
    return w


PRIMARY = {
    "cond": lambda w: [w.cond_tab.add_btn],
    "shf": lambda w: [w.shf_tab.fit_button, w.shf_tab.fit_logs_button, w.shf_tab.apply_button],
    "rock": lambda w: [w.rock_tab.fit_button],
    "ml": lambda w: [w.ml_tab.train_button],
    "export": lambda w: [w.export_tab.csv_btn, w.export_tab.excel_btn, w.export_tab.las_btn],
    "uncertainty": lambda w: [w.uncertainty_tab.run_button],
    "lrlc": lambda w: [w.lrlc_tab.run_all_button],
}

NO_PRIMARY = {
    "qc": "a report; it has no button",
    "petro": "a report; Update View only redraws the preview table",
    "log": "the log redraws itself; Update Crossplots belongs to the section under the log",
    "diag": "a report; Update Plot only redraws one plot",
    "summary": "a report; its one button is a link to another tool",
}

def _out_of_date(w):
    """A well whose results are out of date: the LRLC header then has its note and button."""
    for ds in w.model.project.wells:
        ds.calculated = ds.stale = True
    w.lrlc_tab._render_guidance()
    assert not w.lrlc_tab.run_all_button.isHidden()


# What brings the action on the screen: the step that holds it, or (LRLC) out-of-date results.
PREPARE = {"cond": lambda w: w.cond_tab.show_page("despike"), "shf": lambda w: w.shf_tab.go_to_step(1), "lrlc": _out_of_date,
           "rock": lambda w: w.rock_tab.go_to_step(1), "ml": lambda w: w.ml_tab.go_to_step(1)}


def test_every_tool_is_checked_for_a_primary_action_or_says_why_not():
    assert not set(PRIMARY) & set(NO_PRIMARY)
    assert set(PRIMARY) | set(NO_PRIMARY) == {tool.id for tool in TOOLS}


def test_apply_shift_is_seen_at_the_minimum_size(qtbot, real_fonts):
    w = _tool_at_minimum_size(qtbot, "cond")
    w.cond_tab.show_page("core_shift")
    qtbot.wait(150)
    for button in (w.cond_tab.apply_btn, w.cond_tab.clear_btn):
        assert button.visibleRegion().boundingRect().size() == button.size()


@pytest.mark.parametrize("tool_id", sorted(PRIMARY))
def test_primary_action_is_seen_at_the_minimum_size(qtbot, real_fonts, tool_id):
    w = _tool_at_minimum_size(qtbot, tool_id)
    PREPARE.get(tool_id, lambda _w: None)(w)
    qtbot.wait(150)
    buttons = PRIMARY[tool_id](w)
    assert buttons
    for button in buttons:
        seen = button.visibleRegion().boundingRect()
        assert seen.size() == button.size(), (button.text(), seen, button.size())


@pytest.mark.parametrize("tool_id, step, buttons", [
    ("rock", 2, lambda w: [w.rock_tab.apply_button]),
    ("ml", 2, lambda w: [w.ml_tab.register_button, w.ml_tab.apply_button])])
def test_the_action_of_a_later_step_is_seen_at_the_minimum_size(qtbot, real_fonts, tool_id, step,
                                                               buttons):
    w = _tool_at_minimum_size(qtbot, tool_id)
    w.workspace.widget(tool_id).go_to_step(step)
    qtbot.wait(150)
    for button in buttons(w):
        assert button.visibleRegion().boundingRect().size() == button.size(), button.text()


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


def test_lrlc_screening_needs_no_sideways_scroll_at_the_minimum_width(qtbot, real_fonts):
    w = _tool_at_minimum_size(qtbot, "lrlc")
    tab = w.lrlc_tab
    box = tab.screening_box
    assert box.compact and box.title_label.wordWrap() and box.citations.wordWrap()
    tab.show_panel("screening")
    _out_of_date(w)                                   # the header at its widest
    qtbot.wait(150)
    window, page = w.workspace._holders["lrlc"], tab.page_scroll
    for area in (window, page):
        assert area.widget().minimumSizeHint().width() <= area.viewport().width()
        assert area.horizontalScrollBar().maximum() == 0
