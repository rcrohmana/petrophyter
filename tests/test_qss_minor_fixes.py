"""Disabled button variants, "&" in the method strip and Apply in the Rw-only fit."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QPushButton, QVBoxLayout, QWidget

from modules.lrlc import pickett
from modules.lrlc.methods import METHOD_TEXT
from themes import ThemeManager
from themes.colors import get_color, get_current_theme
from ui.widgets import method_box
from ui.widgets.lrlc_pickett import PickettPanel
from ui.widgets.method_box import MethodReferenceBox
from tests.test_lrlc_diagnosis import pickett_panel  # noqa: F401


@pytest.fixture
def theme(qapp, tmp_path):
    name, sheet, palette = get_current_theme(), qapp.styleSheet(), qapp.palette()
    manager = ThemeManager(qapp, str(tmp_path))
    manager.set_theme("light")
    yield manager
    manager.set_theme(name)
    qapp.setPalette(palette)
    qapp.setStyleSheet(sheet)


def _colours(widget):
    image = widget.grab().toImage()
    return {image.pixelColor(x, y).name()
            for y in range(image.height()) for x in range(image.width())}


@pytest.mark.parametrize("name", ["light", "dark"])
@pytest.mark.parametrize("variant, enabled_token", [
    (None, "text_primary"), ("primary", "text_on_accent"),
    ("ghost", "text_secondary"), ("link", "accent")])
@pytest.mark.parametrize("page", ["", "ParamsPage"])
def test_disabled_buttons_look_disabled(qtbot, theme, name, variant, enabled_token, page):
    theme.set_theme(name)
    host = QWidget()
    host.setObjectName(page)
    qtbot.addWidget(host)
    layout = QVBoxLayout(host)
    buttons = []
    for enabled in (True, False):
        button = QPushButton("MMMM WWWW")
        if variant:
            button.setProperty("variant", variant)
        button.setEnabled(enabled)
        layout.addWidget(button)
        buttons.append(button)
    host.show()
    QApplication.processEvents()
    on, off = (_colours(b) for b in buttons)
    disabled = get_color("text_disabled").lower()
    assert get_color(enabled_token).lower() in on
    assert disabled in off
    assert get_color(enabled_token).lower() not in off


# ---- "&" in the method strip ----
def test_method_strip_shows_an_ampersand_as_it_is(qtbot, monkeypatch):
    # No shipped citation holds "&" today; the label must be right when one does.
    monkeypatch.setattr(method_box, "citation_text", lambda _keys: "Thomas & Stieber (1975)")
    box = MethodReferenceBox(compact=True)
    qtbot.addWidget(box)
    box.set_method(METHOD_TEXT["thomas_stieber"])
    assert box.citations.textFormat() == Qt.TextFormat.PlainText
    assert "&" in box.citations.text() and "&amp;" not in box.citations.text()
    assert box.title_label.textFormat() == Qt.TextFormat.PlainText


# ---- Apply m in "Rw only (m fixed)" ----
def _panel(qtbot, mode):
    panel = PickettPanel()
    qtbot.addWidget(panel)
    panel._settings["fit_mode"] = mode
    panel.model, panel.ds = object(), object()
    panel._fit = pickett.PickettFit("ok", m=2.0, a_rw=0.05, rw=0.05)
    panel._update_buttons()
    return panel


def test_apply_m_is_off_when_m_is_not_fitted(qtbot):
    panel = _panel(qtbot, "rw_only")
    assert not panel.apply_m_btn.isEnabled() and panel.apply_mrw_btn.isEnabled()
    assert panel.apply_reason.text() == (
        "Apply m is off: m is fixed in this fit, so there is no fitted m to apply.")
    assert not panel.apply_reason.isHidden()
    panel.request_apply(False)
    assert panel.confirm_box.isHidden()
    panel.zone = None
    panel.request_apply(True)                    # Rw was fitted: that button still works
    assert not panel.confirm_box.isHidden()


def test_apply_m_is_on_when_m_is_fitted(qtbot):
    panel = _panel(qtbot, "m_and_rw")
    assert panel.apply_m_btn.isEnabled() and panel.apply_reason.isHidden()


def test_apply_button_label_follows_the_fit_mode(qtbot):
    panel = _panel(qtbot, "m_and_rw")
    panel.model = None                           # no model to store the setting in
    for mode, label in (("rw_only", "Apply Rw"), ("m_and_rw", "Apply m and Rw")):
        panel.fit_mode.setCurrentIndex(panel.fit_mode.findData(mode))
        assert panel.apply_mrw_btn.text() == label


@pytest.mark.parametrize("zone", [None, "LOWER"])
@pytest.mark.parametrize("stored_m", [False, True])
def test_apply_rw_leaves_m_as_it_is_stored(pickett_panel, zone, stored_m):  # noqa: F811
    panel, model, ds = pickett_panel
    panel.set_context(model, ds, zone)
    if stored_m:
        model.set_entry("m", "manual", 1.9, scope="well", zone=zone, well=ds,
                        source="core", method="Core m", date="2026-01-01")

    def entries():
        return (ds.zone_overrides.get(zone, {}) if zone else ds.overrides)

    before = dict(entries().get("m") or {})
    panel.fit_mode.setCurrentIndex(panel.fit_mode.findData("rw_only"))
    assert panel._fit.status == "ok"
    panel.apply_mrw_btn.click()
    text = panel.confirm_label.text()
    assert text.startswith(f"Write Rw = {panel._fit.rw:.4f} ohm.m to ") and "m = " not in text
    panel.confirm_btn.click()
    assert dict(entries().get("m") or {}) == before
    assert entries()["rw"]["source"] == "pickett"
    assert entries()["rw"]["value"] == pytest.approx(round(panel._fit.rw, 4))
    assert panel.status_label.text().startswith("Applied Rw to the well.")
