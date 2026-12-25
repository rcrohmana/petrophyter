"""
Pytest Fixtures for Petrophyter Tests
"""

import gc
import os

# Model training in the tests runs in several pytest-xdist workers at once; one OpenMP thread
# per worker keeps them from competing for the same cores (set before scikit-learn loads).
os.environ.setdefault("OMP_NUM_THREADS", "1")

import pytest
import pandas as pd
import numpy as np
import sys
import os

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture(scope="session", autouse=True)
def _english_us_locale():
    """Same default locale as main.py, so tests don't depend on the host locale."""
    from PyQt6.QtCore import QLocale

    locale = QLocale(QLocale.Language.English, QLocale.Country.UnitedStates)
    locale.setNumberOptions(QLocale.NumberOption.OmitGroupSeparator)
    QLocale.setDefault(locale)
    yield


@pytest.fixture(autouse=True)
def _isolated_qsettings(tmp_path, monkeypatch):
    """Point QSettings at a throwaway ini dir so tests never touch the user's settings."""
    from PyQt6.QtCore import QSettings

    previous = QSettings.defaultFormat()
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(
        QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path / "qsettings")
    )
    yield
    QSettings.setDefaultFormat(previous)


@pytest.fixture(autouse=True)
def _software_rendering(monkeypatch):
    """The Interactive log view draws in software in every test, whatever GPU the PC has, so
    the suite behaves the same everywhere. A test that wants another mode sets it itself."""
    monkeypatch.setenv("PETROPHYTER_RENDERING", "software")


@pytest.fixture(autouse=True)
def _collect_garbage():
    """Free dead Qt widgets between tests.

    Without this, windows from earlier tests pile up (tens of thousands of
    widgets) and the cyclic GC can run inside QApplication.setStyleSheet()
    while Qt iterates over every widget, deleting one under it (segfault).

    ``gc.collect()`` alone is not enough: a widget closed with ``deleteLater()``
    stays alive until its DeferredDelete event is delivered, and no event loop
    runs between tests. One file could leave 200 000 widgets behind, which made
    every later collection slow and a theme switch (a restyle of every live
    widget) take minutes to hours. Delivering those events here keeps the count
    near zero. A process that has not created a QApplication has nothing to free.

    Do not skip the collection for tests that leave no widget alive. With it
    skipped, the suite hung in 2 of 5 runs; the one hang that was traced was in
    tests/test_batch_run.py, the worker stuck while pytest released the fixtures
    with a native thread still alive. The likely cause is that the collection
    gives a pool thread time to end before the runner that owns it is destroyed.
    """
    yield
    widgets = sys.modules.get("PyQt6.QtWidgets")
    if widgets is None or widgets.QApplication.instance() is None:
        return
    from PyQt6.QtCore import QCoreApplication, QEvent

    gc.collect()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture(autouse=True)
def _no_quit_prompt(monkeypatch):
    """Closing a window with a run still in flight must not block on the quit prompt.

    Offscreen, a real QMessageBox never returns. Tests of the prompt itself
    patch ``MainWindow._confirm_quit`` back.
    """
    try:
        from ui.main_window import MainWindow
    except ImportError:
        yield
        return
    monkeypatch.setattr(MainWindow, "_confirm_quit", lambda self, kind: True)
    yield


@pytest.fixture(autouse=True)
def _no_discard_prompt(monkeypatch):
    """Closing a window with unsaved changes must not block on the Save / Discard prompt.

    Tests of the prompt itself patch ``MainWindow._confirm_discard`` back.
    """
    try:
        from ui.main_window import MainWindow
    except ImportError:
        yield
        return
    monkeypatch.setattr(MainWindow, "_confirm_discard", lambda self, action: True)
    yield


@pytest.fixture(autouse=True)
def _no_relocate_prompt(monkeypatch):
    """A session with a missing source must not open the "Locate ..." file dialog.

    Offscreen, a real QFileDialog never returns. The default is Skip (None); tests of
    the relocation patch ``MainWindow._prompt_relocate`` back.
    """
    try:
        from ui.main_window import MainWindow
    except ImportError:
        yield
        return
    monkeypatch.setattr(MainWindow, "_prompt_relocate", lambda self, path: None)
    yield


@pytest.fixture
def sample_log_data():
    """Generate sample log data for testing."""
    np.random.seed(42)
    n_samples = 100
    
    depth = np.linspace(1000, 1100, n_samples)
    
    # Create realistic log data
    data = pd.DataFrame({
        'DEPTH': depth,
        'GR': 50 + 30 * np.random.random(n_samples) + 20 * np.sin(depth / 10),
        'RHOB': 2.3 + 0.2 * np.random.random(n_samples),
        'NPHI': 0.2 + 0.1 * np.random.random(n_samples),
        'DT': 80 + 20 * np.random.random(n_samples),
        'RT': 10 + 90 * np.random.random(n_samples)
    })
    
    return data


@pytest.fixture
def clean_sand_data():
    """Generate data representing clean sand (low shale)."""
    np.random.seed(42)
    n_samples = 50
    
    data = pd.DataFrame({
        'DEPTH': np.linspace(1000, 1050, n_samples),
        'GR': 20 + 10 * np.random.random(n_samples),  # Low GR
        'RHOB': 2.0 + 0.1 * np.random.random(n_samples),  # Low density
        'NPHI': 0.25 + 0.05 * np.random.random(n_samples),  # High porosity
        'DT': 100 + 10 * np.random.random(n_samples),
        'RT': 50 + 50 * np.random.random(n_samples)  # High resistivity
    })
    
    return data


@pytest.fixture
def shaly_data():
    """Generate data representing shaly formation."""
    np.random.seed(42)
    n_samples = 50
    
    data = pd.DataFrame({
        'DEPTH': np.linspace(1000, 1050, n_samples),
        'GR': 100 + 20 * np.random.random(n_samples),  # High GR
        'RHOB': 2.6 + 0.1 * np.random.random(n_samples),  # High density
        'NPHI': 0.35 + 0.05 * np.random.random(n_samples),  # High NPHI
        'DT': 120 + 10 * np.random.random(n_samples),
        'RT': 2 + 5 * np.random.random(n_samples)  # Low resistivity
    })
    
    return data


@pytest.fixture
def gas_zone_data():
    """Generate data representing gas zone (N-D crossover)."""
    np.random.seed(42)
    n_samples = 50
    
    data = pd.DataFrame({
        'DEPTH': np.linspace(1000, 1050, n_samples),
        'GR': 30 + 10 * np.random.random(n_samples),  # Low GR (clean)
        'RHOB': 1.8 + 0.1 * np.random.random(n_samples),  # Very low density (gas)
        'NPHI': 0.05 + 0.05 * np.random.random(n_samples),  # Low NPHI (gas effect)
        'DT': 150 + 20 * np.random.random(n_samples),
        'RT': 200 + 100 * np.random.random(n_samples)  # Very high RT
    })
    
    return data


@pytest.fixture
def dual_water_data():
    """Moderately shaly sand (Vsh 0.2-0.4 on a 20/120 API baseline) with density-neutron porosity."""
    np.random.seed(7)
    n_samples = 60

    data = pd.DataFrame({
        'DEPTH': np.linspace(2000, 2060, n_samples),
        'GR': 40 + 20 * np.random.random(n_samples),
        'RHOB': 2.28 + 0.12 * np.random.random(n_samples),
        'NPHI': 0.20 + 0.08 * np.random.random(n_samples),
        'DT': 85 + 15 * np.random.random(n_samples),
        'RT': 1.5 * 27 ** np.random.random(n_samples),  # 1.5-40 ohm.m, log-uniform
    })

    return data


def _skip_reason(report):
    longrepr = report.longrepr
    if isinstance(longrepr, tuple) and len(longrepr) == 3:
        return str(longrepr[2])
    return str(longrepr)


def _fail_release_skip(report):
    if os.environ.get("RELEASE") == "1" and report.skipped and not hasattr(report, "wasxfail"):
        report.outcome = "failed"
        report.longrepr = f"RELEASE=1: a skipped test is a failure. {_skip_reason(report)}"


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """With RELEASE=1 (build gate, CI) a skipped test is a failure, not a pass."""
    outcome = yield
    _fail_release_skip(outcome.get_result())


@pytest.hookimpl(hookwrapper=True)
def pytest_make_collect_report(collector):
    """Same for a module skipped at import time (pytest.importorskip)."""
    outcome = yield
    _fail_release_skip(outcome.get_result())
