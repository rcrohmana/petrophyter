# tests/test_design_compliance.py
"""Design-system enforcement (docs/design.md §5 Prohibitions).

These tests scan source text. If one fails, fix the source — never widen
a whitelist without a design.md amendment.
"""
import ast
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
UI_FILES = sorted((ROOT / "ui").rglob("*.py"))
SCAN_FILES = UI_FILES + [ROOT / "main.py"] + sorted((ROOT / "services").rglob("*.py"))

EMOJI_RE = re.compile(
    "[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\u25A0-\u25FF\uFE0F"
    "\u2705\u274C\u2753\u2757]"
)
HEX_RE = re.compile(r"""["'][^"']*#[0-9A-Fa-f]{3,8}\b""")
NAMED_COLOR_RE = re.compile(r"color:\s*(green|orange|red|white|black|gray|grey|blue|yellow)\b")
FONT_SIZE_RE = re.compile(r"font-size")

SETSTYLESHEET_WHITELIST: set[str] = set()  # relative paths; keep empty


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _offending(files, pattern):
    hits = []
    for path in files:
        for i, line in enumerate(_read(path).splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            if pattern.search(line):
                hits.append(f"{path.relative_to(ROOT)}:{i}: {stripped[:80]}")
    return hits


def test_no_emoji():
    assert _offending(SCAN_FILES, EMOJI_RE) == []


def test_no_hex_colors_outside_tokens():
    assert _offending(SCAN_FILES, HEX_RE) == []


def test_no_named_css_colors():
    assert _offending(UI_FILES, NAMED_COLOR_RE) == []


def test_no_inline_stylesheets():
    hits = []
    for path in UI_FILES:
        rel = str(path.relative_to(ROOT)).replace("\\", "/")
        if rel in SETSTYLESHEET_WHITELIST:
            continue
        if "setStyleSheet(" in _read(path):
            hits.append(rel)
    assert hits == []


def test_no_information_messagebox():
    hits = [str(p.relative_to(ROOT)) for p in SCAN_FILES
            if "QMessageBox.information" in _read(p)]
    assert hits == []


def test_no_inline_font_sizes_in_ui():
    assert _offending(UI_FILES, FONT_SIZE_RE) == []


ICON_DIR = ROOT / "icons" / "lucide"
ICON_FILES = UI_FILES + sorted((ROOT / "themes").rglob("*.py")) + [ROOT / "main.py"]
# Where an icon name sits among the positional arguments of the functions that take one.
ICON_ARGUMENT = {"get_icon": 0, "act": 2, "_row": 3, "Tool": 3,
                 "_PrimaryToolButton": 0}
# get_icon() calls whose name is not written at the call. Each is fed by one of the sources
# of icon_names(); a new one must be added there as well as here.
INDIRECT_CALLS = {
    ("ui/data_browser.py", "icon"),                              # _row(..., icon)
    ("ui/main_window.py", "tool.icon"),                          # the tool registry
    ("ui/main_window.py", "icon"),                               # act(key, text, icon)
    ("ui/main_window.py", "name"),                               # MainWindow._action_icons
    ("ui/main_window.py", "self._icon_name"),                    # _PrimaryToolButton(name)
    ("ui/parameters_window.py", "icon"),                         # PAGES, EXTRA_PAGES
    ("ui/parameters_window.py", "icons[key]"),                   # PAGES, EXTRA_PAGES
    ("ui/start_page.py", "icon"),                                # "for ..., icon, ... in"
    ("ui/start_page.py", "_KIND_ICON[kind]"),
    ("ui/start_page.py", "button.property('icon_name')"),        # the two sources above
    ("ui/widgets/notification_banner.py", "_KIND_ICONS[kind]"),
    ("ui/widgets/notification_banner.py", "_KIND_ICONS[self._kind]"),
    ("ui/widgets/parameter_groups.py", "name"),                  # self._icons
    ("ui/widgets/plot_widget.py", "_TOOLBAR_ICONS[key]"),
    ("ui/workspace.py", "TOOL_BY_ID[tool_id].icon"),             # the tool registry
    ("ui/workspace.py", "tool.icon"),                            # the tool registry
}


def _literals(node) -> set:
    """The strings a written argument can be: a constant, or either side of a conditional."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return {node.value} - {""}
    if isinstance(node, ast.IfExp):
        return _literals(node.body) | _literals(node.orelse)
    return set()


def _called(node: ast.Call) -> str:
    return getattr(node.func, "id", None) or getattr(node.func, "attr", "")


def _scan_icons():
    """``(names written in the source, get_icon calls with no written name)``."""
    names, indirect = set(), set()
    for path in ICON_FILES:
        rel = path.relative_to(ROOT).as_posix()
        for node in ast.walk(ast.parse(_read(path))):
            if isinstance(node, ast.Call):
                called = _called(node)
                position = ICON_ARGUMENT.get(called)
                if position is not None and len(node.args) > position:
                    found = _literals(node.args[position])
                    names |= found
                    if called == "get_icon" and not found:
                        indirect.add((rel, ast.unparse(node.args[0])))
                for keyword in node.keywords:
                    if keyword.arg == "icon":
                        names |= _literals(keyword.value)
                if (called == "append" and ast.unparse(node.func).endswith("_icons.append")
                        and isinstance(node.args[0], ast.Tuple)):
                    names |= _literals(node.args[0].elts[-1])
            elif isinstance(node, ast.For) and isinstance(node.target, ast.Tuple):
                # for ..., icon, ... in ((..., "name", ...), ...)
                targets = [getattr(t, "id", "") for t in node.target.elts]
                if "icon" in targets and isinstance(node.iter, (ast.Tuple, ast.List)):
                    for row in node.iter.elts:
                        names |= _literals(row.elts[targets.index("icon")])
            elif isinstance(node, (ast.Assign, ast.AugAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                text = " ".join(ast.unparse(t) for t in targets)
                if text.endswith("_icons") and isinstance(node.value, ast.List):
                    for row in node.value.elts:          # (widget or action, name)
                        if isinstance(row, ast.Tuple):
                            names |= _literals(row.elts[-1])
                elif re.search(r"_ICONS?$", text) and isinstance(node.value, ast.Dict):
                    for value in node.value.values:      # kind -> name
                        names |= _literals(value)
    return names, indirect


def icon_names(window) -> dict:
    """``{source: names}`` of every icon the application can ask for."""
    from themes.icon_loader import _QSS_ICON_NAMES
    from themes.template import QSS_TEMPLATE
    from ui.parameters_window import EXTRA_PAGES, PAGES
    from ui.workspace import TOOLS

    return {
        "written in the source": _scan_icons()[0],
        "MainWindow._action_icons": set(window._action_icons.values()),
        "tool registry": {tool.icon for tool in TOOLS},
        "parameter pages": {page[-1] for page in PAGES + EXTRA_PAGES},
        "style sheet": set(_QSS_ICON_NAMES)
        | set(re.findall(r"\$qss_icons/([a-z0-9-]+)\.svg", QSS_TEMPLATE)),
    }


@pytest.fixture
def used_icons(qtbot):
    from ui.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)
    return set().union(*icon_names(window).values())


def _bundled() -> set:
    return {path.stem for path in ICON_DIR.glob("*.svg")}


def test_every_indirect_icon_call_has_a_known_source():
    assert _scan_icons()[1] == INDIRECT_CALLS


def test_icon_references_are_bundled(used_icons):
    assert used_icons - _bundled() == set()


def test_every_bundled_icon_is_used(used_icons):
    assert _bundled() - used_icons == set()


def test_style_sheet_icons_are_written_for_it():
    from themes.icon_loader import _QSS_ICON_NAMES
    from themes.template import QSS_TEMPLATE
    asked = set(re.findall(r"\$qss_icons/([a-z0-9-]+)\.svg", QSS_TEMPLATE))
    assert asked - set(_QSS_ICON_NAMES) == set()


def test_bundled_icons_follow_the_design():
    """docs/design.md, iconography: stroke="currentColor", stroke width 1.75."""
    wrong = []
    for path in sorted(ICON_DIR.glob("*.svg")):
        svg = _read(path)
        if ('stroke="currentColor"' not in svg
                or re.findall(r'stroke-width="([^"]*)"', svg) != ["1.75"]):
            wrong.append(path.name)
    assert wrong == []


def test_fetch_script_lists_the_bundled_icons():
    tree = ast.parse(_read(ROOT / "scripts" / "fetch_lucide_icons.py"))
    (listed,) = [ast.literal_eval(node.value) for node in tree.body
                 if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == "ICONS"]
    assert len(listed) == len(set(listed))
    assert set(listed) == _bundled()


def test_each_parameter_page_has_its_own_icon():
    from ui.parameters_window import PAGES
    names = [icon for _key, _title, _menu, icon in PAGES]
    assert len(set(names)) == len(names)


def test_qss_has_menu_icon_and_indicator_rules():
    from themes.renderer import render_qss
    for theme in ("light", "dark"):
        qss = render_qss(theme)
        assert "QMenu::icon" in qss
        assert "QMenu::indicator" in qss
        assert "QMenu::icon:checked" in qss


BROWSER_INPUT_RE = re.compile(
    r"\b(QComboBox|QSpinBox|QDoubleSpinBox|QLineEdit|QCheckBox|QRadioButton|"
    r"QSlider|QPushButton)\b|parameter_groups"
)


def test_data_browser_is_read_only():
    """Spec §2.4: the left panel shows data only, never a parameter control."""
    assert _offending([ROOT / "ui" / "data_browser.py"], BROWSER_INPUT_RE) == []


BOLD_WEIGHT_RE = re.compile(r"""(font)?weight\s*=\s*["']bold["']""")


def test_no_bold_chart_text():
    """Chart titles/labels use normal weight; sizes come from themes.colors constants."""
    assert _offending(UI_FILES, BOLD_WEIGHT_RE) == []
