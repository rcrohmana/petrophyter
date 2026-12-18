"""Model columns in an export: provenance lines, LAS descriptions, the model table."""
import numpy as np
import pandas as pd

from modules.ml.provenance import (
    ML_SHEET, SYNTHETIC_NOTE, ml_curve_descriptions, ml_models_frame, ml_provenance,
    with_ml_columns)
from services.export_service import ExportService, provenance_block
from tests.golden.cases import build_ml_model
from tests.ml_synth import inject_output, run_model_well


def ran(name):
    model = build_ml_model(name)
    ds = model._well
    (ds.results, ds.summary), _ = run_model_well(model, ds)
    ds.calculated = True
    return model, ds


def test_provenance_names_what_the_run_consumed():
    model, ds = ran("ml_fill_nphi")
    block = provenance_block(ds)
    assert "NPHI gaps filled by model" in block["ML inputs"] and "scikit-learn" in block
    assert "ML rock types" in provenance_block(ran("ml_rock_type")[1])
    assert "PERM_ML of model" in provenance_block(ran("ml_perm_primary")[1])["ML permeability"]
    assert ml_provenance({"rw": 0.05}) == {}


def test_a_run_without_ml_has_no_ml_line():
    from models.app_model import AppModel
    from tests.golden.cases import apply_to_model, build_case
    data, mapping, params, tops = build_case("defaults_whole_well")
    model = AppModel()
    model.las_data, model.curve_mapping, model.formation_tops = data, mapping, tops
    apply_to_model(model, "defaults_whole_well", params)
    ds = model._well
    (ds.results, ds.summary), _ = run_model_well(model, ds)
    assert not [k for k in provenance_block(ds) if k.startswith("ML") or k == "scikit-learn"]


def test_las_descriptions_mark_synthetic_curves(tmp_path):
    model, ds = ran("ml_fill_nphi")
    specs = model.project.ml["specs"]
    text = ml_curve_descriptions(ds, specs)
    assert text["NPHI_ML"].startswith("SYNTHETIC ML-PREDICTED NPHI")
    assert "GAPS FILLED BY NPHI_ML" in text["NPHI_FILLED"]
    service = ExportService()
    service.ml_specs = specs
    assert service.export_las_wells([ds], str(tmp_path))
    las = next(tmp_path.glob("*.las")).read_text()
    assert "SYNTHETIC ML-PREDICTED NPHI" in las and "ML inputs NPHI gaps filled" in las
    line = next(l for l in las.splitlines() if l.strip().startswith("NPHI_ML"))
    assert "V/V" in line
    # The measured curve of the well is untouched.
    assert "NPHI_FILLED" not in ds.las_data.columns


def test_models_sheet_and_sidecar(tmp_path):
    model, ds = ran("ml_perm_primary")
    specs = model.project.ml["specs"]
    frame = ml_models_frame(specs)
    assert len(frame) == 1 and frame["Note"].iloc[0] == SYNTHETIC_NOTE
    assert frame["Task"].iloc[0] == "Permeability"
    service = ExportService()
    service.ml_specs = specs
    xlsx, csv = tmp_path / "out.xlsx", tmp_path / "out.csv"
    assert service.export_excel_wells([ds], str(xlsx))
    sheets = pd.read_excel(xlsx, sheet_name=None)
    assert ML_SHEET in sheets and len(sheets[ML_SHEET]) == 1
    assert service.export_csv_wells([ds], str(csv))
    assert (tmp_path / "out.ml_models.csv").exists()
    # Without a model output no sheet and no sidecar are written.
    ds.ml_applied, ds.summary = {}, {k: v for k, v in ds.summary.items() if k != "ml"}
    assert service.export_excel_wells([ds], str(tmp_path / "plain.xlsx"))
    assert ML_SHEET not in pd.read_excel(tmp_path / "plain.xlsx", sheet_name=None)


def test_columns_no_run_consumed_can_be_added_and_stale_ones_are_left_out():
    model, ds = ran("ml_fill_nphi")
    n = len(ds.las_data)
    inject_output(model, ds, "perm", {"PERM_ML": np.full(n, 10.0),
                                      "PERM_ML_FLAG": np.ones(n, dtype=int)})
    assert "PERM_ML" not in ds.results.columns                    # nobody consumed it
    out = with_ml_columns(ds, ds.results)
    assert "PERM_ML" in out.columns and len(out) == len(ds.results)
    assert "PERM_ML" not in with_ml_columns(ds, ds.results, stale=["PERM"]).columns
    assert "PERM_ML" not in ds.results.columns                    # the results are not changed


def test_export_tab_offers_the_ml_columns_and_leaves_stale_ones_out(qtbot, tmp_path):
    from ui.tabs.export_tab import ExportTab
    model, ds = ran("ml_fill_nphi")
    model.calculated = True
    n = len(ds.las_data)
    inject_output(model, ds, "perm", {"PERM_ML": np.full(n, 10.0),
                                      "PERM_ML_FLAG": np.ones(n, dtype=int)})
    tab = ExportTab(model)
    qtbot.addWidget(tab)
    tab.update_display()
    assert not tab.ml_check.isHidden() and tab.ml_check.isChecked()
    tab._prepare_ml()
    service = tab._service
    assert service.ml_stale == {ds.key: []}
    assert service.export_csv_wells([ds], str(tmp_path / "with.csv"))
    assert "PERM_ML" in pd.read_csv(tmp_path / "with.csv").columns
    tab.ml_check.setChecked(False)
    tab._prepare_ml()
    assert service.ml_stale is None
    assert service.export_csv_wells([ds], str(tmp_path / "without.csv"))
    assert "PERM_ML" not in pd.read_csv(tmp_path / "without.csv").columns
    # A stale output is left out and the tab says so.
    tab.ml_check.setChecked(True)
    del model.project.ml["specs"][ds.ml_applied["PERM"]["model_id"]]
    tab.update_display()
    tab._prepare_ml()
    assert "PERM" in service.ml_stale[ds.key] and "left out" in tab.ml_note.text()
    assert service.export_csv_wells([ds], str(tmp_path / "stale.csv"))
    assert "PERM_ML" not in pd.read_csv(tmp_path / "stale.csv").columns


def test_classic_log_draws_a_modelled_curve_dashed_and_hatches_flag_two():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from ui.widgets.plot_widget import _plot_ml_curve, ml_segments
    assert ml_segments([0, 2, 2, 1, 2]) == [(1, 2), (4, 4)]
    model, ds = ran("ml_fill_nphi")
    fig, ax = plt.subplots()
    depth = ds.results["DEPTH"].to_numpy()
    assert _plot_ml_curve(ax, ds.results, depth, "NPHI")
    line = ax.get_lines()[-1]
    assert line.get_linestyle() == "--" and line.get_label() == "NPHI (ML)"
    assert len(ax.patches) == len(ml_segments(ds.results["NPHI_ML_FLAG"]))
    assert not _plot_ml_curve(ax, ds.results, depth, "RHOB")      # no model column: nothing drawn
    plt.close(fig)


def test_interactive_log_adds_the_modelled_curve_dashed(qtbot):
    from ui.widgets.interactive_log import InteractiveLogPlot
    model, ds = ran("ml_fill_nphi")
    widget = InteractiveLogPlot()
    qtbot.addWidget(widget)
    config = widget._default_curve_config(list(ds.results.columns))
    entry = next(e for e in config[1] if e[0] == "NPHI_ML")
    assert entry[4]["dashed"] and entry[4]["label"].startswith("NPHI (ML)")
    plain = widget._default_curve_config([c for c in ds.results.columns if "_ML" not in c])
    assert not [e for e in plain[1] if e[0].endswith("_ML")]
