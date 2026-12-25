"""The per-scope mode control re-colours its icons when the theme changes."""
from PyQt6.QtWidgets import QDoubleSpinBox, QFormLayout, QWidget

from themes.colors import get_current_theme, set_current_theme
from ui.widgets.parameter_groups import FieldModeControl


def _pixel(icon):
    """The colour of the most opaque pixel of the icon (its stroke)."""
    image = icon.pixmap(16, 16).toImage()
    best = max(((image.pixelColor(x, y).alpha(), x, y)
                for x in range(image.width()) for y in range(image.height())))
    return image.pixelColor(best[1], best[2]).name()


def test_icons_follow_the_theme(qtbot):
    host = QWidget()
    qtbot.addWidget(host)
    form = QFormLayout(host)
    anchor = QDoubleSpinBox()
    form.addRow("Rw", anchor)
    before = get_current_theme()
    try:
        set_current_theme("light")
        control = FieldModeControl("rw", anchor, auto=True)
        targets = [control.button] + list(control.menu.actions())
        targets = [t for t in targets if not getattr(t, "isSeparator", lambda: False)()]
        light = [_pixel(t.icon()) for t in targets]
        assert all(not t.icon().isNull() for t in targets)
        set_current_theme("dark")
        control.refresh_theme()
        dark = [_pixel(t.icon()) for t in targets]
        assert all(a != b for a, b in zip(light, dark))
    finally:
        set_current_theme(before)


def test_parameters_window_refreshes_every_mode_control(qtbot):
    from models.app_model import AppModel
    from ui.parameters_window import ParametersWindow

    window = ParametersWindow(AppModel())
    qtbot.addWidget(window)
    assert window._controls
    before = get_current_theme()
    try:
        set_current_theme("light")
        window.refresh_theme()
        light = {name: _pixel(c.button.icon()) for name, c in window._controls.items()}
        set_current_theme("dark")
        window.refresh_theme()
        dark = {name: _pixel(c.button.icon()) for name, c in window._controls.items()}
        assert all(light[name] != dark[name] for name in light)
    finally:
        set_current_theme(before)
        window.refresh_theme()
