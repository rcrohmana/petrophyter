"""The build spec's Qt clean-up must not drop files of other packages.

A bare Qt pattern ('position') once matched sklearn/decomposition and removed its compiled
modules from the built app, where every scikit-learn import then failed.
"""
from pathlib import Path

import pytest

SPEC = Path(__file__).resolve().parents[1] / "petrophyter_pyqt_2.spec"


@pytest.fixture(scope="module")
def filters():
    text = SPEC.read_text(encoding="utf-8")
    start = text.index("unwanted_plugins = [")
    end = text.index("# Filter binaries")
    scope = {}
    exec(text[start:end], scope)
    return scope


@pytest.mark.parametrize("name", [
    r"sklearn\decomposition\_online_lda_fast.cp313-win_amd64.pyd",
    r"sklearn\decomposition\_cdnmf_fast.cp313-win_amd64.pyd",
    "sklearn/utils/_typedefs.cp313-win_amd64.pyd",
    r"scipy\spatial\_distance_wrap.cp313-win_amd64.pyd",
    "matplotlib/backends/_backend_agg.cp313-win_amd64.pyd",
])
def test_compiled_modules_of_other_packages_are_kept(filters, name):
    assert not filters["should_exclude_binary"](name)
    assert not filters["should_exclude_data"](name)


@pytest.mark.parametrize("name", [
    r"PyQt6\Qt6\plugins\position\qtposition_winrt.dll",
    r"PyQt6\Qt6\plugins\sqldrivers\qsqlite.dll",
    r"PyQt6\Qt6\bin\Qt6Network.dll",
    r"PyQt6\Qt6\bin\msvcp140.dll",
])
def test_unwanted_qt_files_are_still_removed(filters, name):
    assert filters["should_exclude_binary"](name)


def test_sklearn_tests_and_datasets_stay_out(filters):
    assert filters["should_exclude_data"]("sklearn/decomposition/tests/test_pca.py")
    assert filters["should_exclude_data"](r"sklearn\datasets\data\iris.csv")
