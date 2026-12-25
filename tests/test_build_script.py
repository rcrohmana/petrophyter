import os
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_build_uses_pyinstaller_from_selected_conda_python():
    source = (ROOT / "scripts" / "build-installer.ps1").read_text(encoding="utf-8")

    assert (
        "conda run -n $CondaEnv --no-capture-output python -m PyInstaller"
        in source
    )
    assert "--no-capture-output pyinstaller" not in source


def test_spec_excludes_stale_msvc_runtime_from_qt_bin():
    source = (ROOT / "petrophyter_pyqt_2.spec").read_text(encoding="utf-8")

    assert '"pyqt6/qt6/bin/"' in source
    assert 'filename.startswith(("msvcp140", "vcruntime140"))' in source


def test_spec_bundles_the_mkl_runtime_libraries():
    # libblas/liblapack forward to mkl_rt, which loads these at run time; any
    # MKL major version (mkl_rt.2 / mkl_rt.3) must match.
    source = (ROOT / "petrophyter_pyqt_2.spec").read_text(encoding="utf-8")

    for pattern in ("mkl_rt.*.dll", "mkl_core.*.dll", "mkl_sequential.*.dll",
                    "mkl_def.*.dll", "mkl_mc3.*.dll", "mkl_avx2.*.dll", "mkl_avx512.*.dll"):
        assert f'"{pattern}"' in source, pattern
    assert "+ mkl_binaries" in source
    assert "runtime_hooks=['installer/rth_mkl_sequential.py']" in source


def test_mkl_runtime_hook_selects_the_sequential_layer(monkeypatch):
    monkeypatch.delenv("MKL_THREADING_LAYER", raising=False)
    monkeypatch.delenv("LOKY_MAX_CPU_COUNT", raising=False)
    hook = ROOT / "installer" / "rth_mkl_sequential.py"
    exec(compile(hook.read_text(encoding="utf-8"), str(hook), "exec"), {})
    assert os.environ["MKL_THREADING_LAYER"] == "SEQUENTIAL"
    assert os.environ["LOKY_MAX_CPU_COUNT"] == str(os.cpu_count() or 1)


def test_installer_registry_follows_selected_install_mode():
    source = (ROOT / "installer" / "Petrophyter.iss").read_text(encoding="utf-8")

    assert "Root: HKA;" in source
    assert "Root: HKLM;" not in source


def test_spec_bundles_scipy_cluster_for_rock_typing():
    # fit_rock_types uses scipy.cluster.vq.kmeans2; the frozen build lists scipy submodules.
    source = (ROOT / "petrophyter_pyqt_2.spec").read_text(encoding="utf-8")

    assert "'scipy.cluster'," in source
    assert "'scipy.cluster.vq'," in source


def test_spec_bundles_scipy_qmc_for_uncertainty():
    # modules.uncertainty draws Latin hypercube samples with scipy.stats.qmc.
    source = (ROOT / "petrophyter_pyqt_2.spec").read_text(encoding="utf-8")

    assert "'scipy.stats.qmc'," in source


def test_spec_collects_scikit_learn_without_a_fallback():
    # A build without scikit-learn must fail instead of shipping an app with the ML tab disabled.
    source = (ROOT / "petrophyter_pyqt_2.spec").read_text(encoding="utf-8").replace("\r\n", "\n")

    assert "collect_all('sklearn')" in source
    assert "try:\n    sk_datas" not in source
    assert "+ sk_binaries" in source and "+ mkl_binaries" in source
    assert "+ sk_datas" in source and "+ sk_hiddenimports" in source
    assert "'sklearn.tests'," in source and "'sklearn.datasets'," in source
    assert "sklearn/datasets/data" in source


def test_requirements_carry_scikit_learn():
    assert "scikit-learn>=1.5,<2.0" in (ROOT / "requirements.txt").read_text(encoding="utf-8")
    lock = (ROOT / "requirements-lock.txt").read_text(encoding="utf-8")
    for pin in ("scikit-learn==", "joblib==", "threadpoolctl=="):
        assert pin in lock, pin
