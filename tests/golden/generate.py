"""Regenerate golden pipeline outputs.

Run only when a deliberate formula or default change is made, and commit the
diff with the change that caused it:

    QT_QPA_PLATFORM=offscreen .venv/bin/python -m tests.golden.generate
"""

import json
import pathlib

import numpy as np

from models.app_model import AppModel
from services.analysis_service import AnalysisWorker
from tests.golden.cases import CASES, ML_CASES, apply_to_model, build_case, build_ml_model

HERE = pathlib.Path(__file__).resolve().parent


def run_worker(name, data, mapping, params, tops):
    model = AppModel()
    model.las_data = data
    model.curve_mapping = mapping
    model.formation_tops = tops
    apply_to_model(model, name, params)
    return run_model(model)


def run_model(model):
    out, errors = [], []
    worker = AnalysisWorker(model)
    worker.signals.completed.connect(lambda r, s: out.append((r, s)))
    worker.signals.error.connect(errors.append)
    worker.run()
    assert not errors, errors
    return out[0]


def _json_default(value):
    if isinstance(value, (np.floating, np.integer)):
        return value.item()
    if isinstance(value, np.ndarray):
        return value.tolist()
    raise TypeError(type(value))


def main(names=None):
    for name in names or [*CASES, *ML_CASES]:
        if name in ML_CASES:
            results, summary = run_model(build_ml_model(name))
        else:
            results, summary = run_worker(name, *build_case(name))
        results.to_csv(HERE / f"{name}.results.csv", float_format="%.17g")
        (HERE / f"{name}.summary.json").write_text(
            json.dumps(summary, indent=1, sort_keys=True, default=_json_default) + "\n"
        )
        print(f"{name}: {results.shape[0]} rows, {results.shape[1]} cols")


if __name__ == "__main__":
    import sys
    main(sys.argv[1:])
