"""How the Interactive log view draws: with the GPU (OpenGL) or in software.

A probe creates an OpenGL context off screen once and reads what answers. The user's choice
(View > Rendering: Automatic, GPU, Software) and the probe give the mode in use. An OpenGL
error while drawing switches the session to software (``fall_back``).

Only the Interactive (pyqtgraph) log view is concerned. Matplotlib plots are always drawn on
the processor.
"""

import os
from dataclasses import dataclass
from typing import Optional

from PyQt6.QtCore import QObject, QSettings, pyqtSignal

AUTO, GPU, SOFTWARE = "auto", "gpu", "software"
CHOICES = (AUTO, GPU, SOFTWARE)
ENV = "PETROPHYTER_RENDERING"            # overrules the saved choice, for support cases
KEY = "ui/rendering"

# Renderer names of OpenGL implementations that run on the processor.
SOFTWARE_RENDERERS = ("llvmpipe", "softpipe", "swiftshader", "swrast", "software",
                      "gdi generic", "microsoft basic render", "mesa offscreen")
MIN_VERSION = (2, 0)


@dataclass(frozen=True)
class Probe:
    kind: str                 # "gpu", "software" (an OpenGL that runs on the processor), "none"
    renderer: str = ""
    version: str = ""
    detail: str = ""          # why, when the kind is not "gpu"
    usable: bool = True       # False: the log view cannot draw with it, whatever is chosen

    def describe(self) -> str:
        if self.kind == "none":
            return f"no OpenGL ({self.detail})" if self.detail else "no OpenGL"
        text = f"{self.renderer or 'unknown renderer'}, OpenGL {self.version or '?'}"
        return f"{text} ({self.detail})" if self.detail else text


def classify(renderer: str, version: str) -> Probe:
    """Decide from the renderer name and the version string what kind of OpenGL answered."""
    renderer, version = (renderer or "").strip(), (version or "").strip()
    name = renderer.lower()
    if version.startswith("OpenGL ES"):
        return Probe("software", renderer, version, "OpenGL ES", usable=False)
    numbers = []
    for part in version.split(" ")[0].split(".")[:2]:
        if not part.isdigit():
            break
        numbers.append(int(part))
    old = len(numbers) == 2 and tuple(numbers) < MIN_VERSION
    if any(word in name for word in SOFTWARE_RENDERERS):
        return Probe("software", renderer, version, "software renderer", usable=not old)
    if len(numbers) < 2:
        return Probe("software", renderer, version, "version not recognised")
    if old:
        return Probe("software", renderer, version, "OpenGL older than 2.0", usable=False)
    return Probe("gpu", renderer, version)


def _text(value) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return "" if value is None else str(value)


def run_probe() -> Probe:
    """Create an OpenGL context off screen and read its renderer and version.

    Any failure counts as no OpenGL; the probe must never stop the application.
    """
    context = surface = None
    try:
        from PyQt6.QtGui import QGuiApplication, QOffscreenSurface, QOpenGLContext

        if QGuiApplication.instance() is None:
            return Probe("none", detail="no application")
        if QGuiApplication.platformName() in ("offscreen", "minimal"):
            return Probe("none", detail=f"'{QGuiApplication.platformName()}' platform")
        context = QOpenGLContext()
        if not context.create():
            return Probe("none", detail="no context")
        surface = QOffscreenSurface()
        surface.setFormat(context.format())
        surface.create()
        if not surface.isValid() or not context.makeCurrent(surface):
            return Probe("none", detail="context not usable")
        import OpenGL.GL as gl

        probe = classify(_text(gl.glGetString(gl.GL_RENDERER)), _text(gl.glGetString(gl.GL_VERSION)))
        if context.isOpenGLES():
            return Probe("software", probe.renderer, probe.version, "OpenGL ES", usable=False)
        return probe
    except Exception as error:                      # a driver or binding problem
        return Probe("none", detail=type(error).__name__)
    finally:
        try:
            if context is not None:
                context.doneCurrent()
            if surface is not None:
                surface.destroy()       # after the context has let go of it
        except Exception:
            pass


def forced_choice() -> str:
    """The choice the environment fixes, or "" (not set, or not a known value)."""
    value = os.environ.get(ENV, "").strip().lower()
    return value if value in CHOICES else ""


def saved_choice() -> str:
    forced = forced_choice()
    if forced:
        return forced
    settings = QSettings(QSettings.defaultFormat(), QSettings.Scope.UserScope, "Petrophyter Team",
                         "Petrophyter")
    value = str(settings.value(KEY, AUTO, type=str)).lower()
    return value if value in CHOICES else AUTO


class Rendering(QObject):
    """The rendering mode of the session. One instance (``rendering()``)."""

    changed = pyqtSignal(bool)          # use the GPU
    fell_back = pyqtSignal(str)         # once, when a drawing error forced software

    def __init__(self):
        super().__init__()
        self._probe: Optional[Probe] = None
        self._failed = ""               # the drawing error that forced software, if any

    def probe(self) -> Probe:
        if self._probe is None:
            self._probe = run_probe()
        return self._probe

    def choice(self) -> str:
        return saved_choice()

    def fixed_note(self) -> str:
        """The sentence to show when the environment fixes the choice, else ""."""
        forced = forced_choice()
        return (f"Rendering is set by {ENV}={forced}; the menu choice has no effect."
                if forced else "")

    def set_choice(self, choice: str):
        if choice not in CHOICES:
            raise ValueError(choice)
        if forced_choice():
            return          # the menu has no effect: nothing is saved, tried again or signalled
        before = self.use_gpu()
        QSettings(QSettings.defaultFormat(), QSettings.Scope.UserScope, "Petrophyter Team",
                  "Petrophyter").setValue(KEY, choice)
        if choice != SOFTWARE:
            self._failed = ""           # asking again gives the GPU another try
        if self.use_gpu() != before:
            self.changed.emit(self.use_gpu())

    def use_gpu(self) -> bool:
        """Automatic uses the GPU when a real one answers. GPU also accepts an OpenGL that
        runs on the processor. Nothing uses OpenGL when none answers, the one found cannot
        be used (ES, older than 2.0) or drawing failed."""
        if self._failed:
            return False
        choice, probe = self.choice(), self.probe()
        if choice == SOFTWARE or probe.kind == "none" or not probe.usable:
            return False
        return probe.kind == "gpu" or choice == GPU

    def fall_back(self, reason: str):
        """An OpenGL error occurred while drawing: software for the rest of the session."""
        if self._failed or not self.use_gpu():
            return
        self._failed = reason or "OpenGL error"
        self.changed.emit(False)
        self.fell_back.emit(self._failed)

    def describe(self) -> str:
        """One line for the About dialog and the self-test."""
        probe = self.probe()
        fixed = f"; set by {ENV}" if forced_choice() else ""
        if self.use_gpu():
            return f"GPU ({probe.describe()}{fixed})"
        if self._failed:
            why = f"after an OpenGL error: {self._failed}{fixed}"
        elif self.choice() == SOFTWARE:
            why = f"set by {ENV}" if fixed else "chosen in View > Rendering"
        elif self.choice() == GPU and not probe.usable:
            why = f"GPU chosen, but this OpenGL cannot be used: {probe.describe()}{fixed}"
        else:
            why = f"{probe.describe()}{fixed}"
        return f"Software ({why})"


_RENDERING: Optional[Rendering] = None


def rendering() -> Rendering:
    global _RENDERING
    if _RENDERING is None:
        _RENDERING = Rendering()
    return _RENDERING


def probe_cli(argv) -> int:
    """Entry for ``main.py --rendering-probe [--probe-log PATH]``: report what the probe
    finds on the real display. Returns 0 when it ran, whatever it found."""
    import sys

    from PyQt6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication(sys.argv[:1])
    probe = run_probe()
    line = f"rendering probe: {probe.kind}: {probe.describe()} [platform {app.platformName()}]"
    if "--probe-log" in argv and argv.index("--probe-log") + 1 < len(argv):
        with open(argv[argv.index("--probe-log") + 1], "w", encoding="utf-8") as handle:
            handle.write(line + "\n")
    try:
        print(line)
    except Exception:           # a windowed build has no console
        pass
    return 0
