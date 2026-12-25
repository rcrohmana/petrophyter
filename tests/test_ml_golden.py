"""Golden outputs of the runs that consume model outputs, and the guards on the others."""
import subprocess
import sys

import pytest

from tests.golden.cases import CASES, ML_CASES, build_ml_model
from tests.golden.generate import run_model
from tests.ml_synth import run_model_well
from tests.test_pipeline_regression import ROOT, _assert_matches_golden


@pytest.mark.parametrize("name", sorted(ML_CASES))
def test_worker_matches_golden(name):
    _assert_matches_golden(name, *run_model(build_ml_model(name)))


@pytest.mark.parametrize("name", sorted(ML_CASES))
def test_snapshot_run_matches_golden(name):
    model = build_ml_model(name)
    (results, summary), _ = run_model_well(model, model._well)
    _assert_matches_golden(name, results, summary)


@pytest.mark.parametrize("name", sorted(ML_CASES))
def test_the_case_has_an_ml_block(name):
    model = build_ml_model(name)
    assert model.params_for_well(model._well).get("ml")
    (_, summary), _ = run_model_well(model, model._well)
    assert summary["ml"]


def test_goldens_run_without_scikit_learn():
    """The whole pipeline, ML cases included, never needs scikit-learn at run time."""
    code = (
        "import sys\n"
        "class Block:\n"
        "    def find_spec(self, name, path=None, target=None):\n"
        "        if name == 'sklearn' or name.startswith('sklearn.'):\n"
        "            raise ImportError('blocked')\n"
        "sys.meta_path.insert(0, Block())\n"
        "import modules.ml as ml\n"
        "assert not ml.HAS_SKLEARN\n"
        "from tests.golden.cases import CASES, ML_CASES, build_case, build_ml_model\n"
        "from tests.golden.generate import run_model, run_worker\n"
        "from tests.test_pipeline_regression import _assert_matches_golden\n"
        "for name in CASES:\n"
        "    _assert_matches_golden(name, *run_worker(name, *build_case(name)))\n"
        "for name in ML_CASES:\n"
        "    _assert_matches_golden(name, *run_model(build_ml_model(name)))\n"
        "assert not any(m == 'sklearn' or m.startswith('sklearn.') for m in sys.modules)\n"
        "print('ok')\n"
    )
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True,
                         env={**__import__("os").environ, "QT_QPA_PLATFORM": "offscreen"})
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stderr[-2000:]


@pytest.mark.parametrize("name", sorted(CASES))
def test_an_applied_model_nobody_consumes_changes_nothing(name):
    """A registered and applied model that no setting refers to leaves the run as it was."""
    import numpy as np

    from models.app_model import AppModel
    from tests.golden.cases import apply_to_model, build_case
    from tests.ml_synth import inject_output

    data, mapping, params, tops = build_case(name)
    model = AppModel()
    model.las_data, model.curve_mapping, model.formation_tops = data, mapping, tops
    apply_to_model(model, name, params)
    ds = model._well
    before = model.well_params_hash(ds)
    n = len(ds.las_data)
    inject_output(model, ds, "perm", {"PERM_ML": np.full(n, 10.0), "PERM_ML_FLAG": np.ones(n, int)})
    inject_output(model, ds, "rocktype", {"ROCK_TYPE_ML": np.ones(n, int),
                                          "ROCK_TYPE_ML_P": np.full(n, 0.9),
                                          "ROCK_TYPE_ML_FLAG": np.ones(n, int)})
    if mapping.get("NPHI", "None") != "None":
        inject_output(model, ds, "impute", {"NPHI_ML": np.full(n, 0.2),
                                            "NPHI_ML_FLAG": np.zeros(n, int)}, target="NPHI")
    assert model.well_params_hash(ds) == before
    assert "ml" not in model.params_for_well(ds)
    _assert_matches_golden(name, *run_model(model))
