"""The rock-type summary gains its ML keys only in ML propagation mode."""
from tests.golden.cases import ML_CASES, build_ml_model
from tests.ml_synth import run_model_well
from services import ml_service

CUTOFF_COUNT_KEYS = None


def rows(model):
    (_, summary), _ = run_model_well(model, model._well)
    return summary["rock_types"]


def test_cutoff_mode_has_exactly_the_keys_of_a_run_without_ml():
    model = build_ml_model("ml_rock_type")
    with_ml = rows(model)
    ml_service.set_propagation(model, "cutoff")
    cutoff = rows(model)
    assert "ml" in with_ml["counts"] and "ml" not in cutoff["counts"]
    assert set(with_ml["counts"]) - set(cutoff["counts"]) == {"ml"}
    for a, b in zip(with_ml["by_rt"], cutoff["by_rt"]):
        assert set(a) - set(b) == {"pct_ml"}
