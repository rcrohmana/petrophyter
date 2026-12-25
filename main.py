"""
Petrophyter PyQt - Desktop Petrophysics Application
Main entry point.

Author: Petrophyter Team
Version metadata: version.py
"""

import sys
import os

# Add the current directory to path for module imports
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def resource_path(relative_path):
    """Get absolute path to resource, works for dev and for PyInstaller."""
    try:
        # PyInstaller creates a temp folder and stores path in _MEIPASS
        base_path = sys._MEIPASS
    except AttributeError:
        base_path = os.path.dirname(os.path.abspath(__file__))

    return os.path.join(base_path, relative_path)


if "--self-test" in sys.argv[1:]:
    # Smoke test of a build: offscreen, no dialogs, throwaway settings. Must run
    # before anything creates a QApplication.
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from services.self_test import run_cli

    sys.exit(run_cli(sys.argv[1:]))

if "--rendering-probe" in sys.argv[1:]:
    # Support check: which OpenGL answers on this PC, on the real display (the self-test
    # runs off screen and cannot tell). Prints one line, or writes it with --probe-log PATH.
    from ui.rendering import probe_cli

    sys.exit(probe_cli(sys.argv[1:]))

from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import Qt, QLocale
from PyQt6.QtGui import QIcon

from ui.main_window import MainWindow
from themes import ThemeManager
from services.logging_setup import configure_logging
from version import APP_VERSION


def main():
    """Main application entry point."""
    # Enable high DPI scaling
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    # English (US) numbers app-wide, independent of the Windows locale.
    # Must run before any widget exists.
    locale = QLocale(QLocale.Language.English, QLocale.Country.UnitedStates)
    locale.setNumberOptions(QLocale.NumberOption.OmitGroupSeparator)
    QLocale.setDefault(locale)

    # Create application
    app = QApplication(sys.argv)
    app.setFont(QFont("Segoe UI", 9))
    app.setApplicationName("Petrophyter")
    app.setOrganizationName("Petrophyter Team")
    app.setApplicationVersion(APP_VERSION)
    configure_logging()

    # Application icon (window title bar and taskbar; the exe uses app_icon.ico)
    icon_path = resource_path(os.path.join("icons", "app_icon.png"))
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))

    # Set application style
    app.setStyle("Fusion")

    # Build absolute path to icons for stylesheet (forward slashes for Qt URLs)
    icons_dir = resource_path("icons").replace("\\", "/")

    # Initialize theme manager
    theme_manager = ThemeManager(app, icons_dir)

    # Apply saved theme (or default light theme)
    theme_manager.set_theme(theme_manager.get_current_theme())

    # OLD CODE - Now handled by ThemeManager
    # Keep this commented for reference
    # OLD CODE - Now handled by ThemeManager
    # Keep this commented for reference if needed
    # """

    # Create and show main window
    window = MainWindow(theme_manager)
    window.show()

    # Run application
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
