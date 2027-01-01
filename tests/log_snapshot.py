"""What the Interactive log shows, as plain data: the guard that the Standard Evaluation
template stays the log it was before there were templates (v2.3.5).

``python -m tests.log_snapshot`` writes ``tests/golden/standard_evaluation.json`` again. Do that
only when Standard Evaluation is meant to change.
"""
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

GOLDEN = Path(__file__).parent / "golden" / "standard_evaluation.json"


def _digest(values) -> str:
    values = np.round(np.asarray(values, dtype=float), 6) + 0.0       # no negative zero
    return hashlib.sha256(values.tobytes()).hexdigest()[:16]


def describe(log) -> list:
    """One entry per track that is shown: title, headers, scales, ticks, pens and samples."""
    out = []
    for i, plot in enumerate(log.plot_widgets):
        if not log.track_shown(i):
            continue
        rows = [[r.label, r.color.name(), r.style.name, r.kind, r.left, r.right, bool(r.log)]
                for r in log.headers[i].rows]
        curves = []
        for name, item in log.curve_items.items():
            if log._track_of[name] == i:
                x, y = log._full[name]
                pen = item.opts["pen"]
                curves.append([name, pen.color().name(), pen.style().name,
                               float(log._widths[name]), _digest(x), _digest(y),
                               name in log._fills])
        ticks = {side: [[round(float(v), 6), t] for v, t in (
            getattr(plot.getAxis(side), "_real_ticks", None) or [])] for side in ("bottom", "top")}
        out.append({
            "title": log.headers[i].title, "rows": rows, "curves": curves, "ticks": ticks,
            "x": [round(float(v), 4) for v in plot.getViewBox().viewRange()[0]],
            "labels": [plot.getAxis(s).labelText for s in ("bottom", "top")],
        })
    return out


def frames() -> dict:
    """The results that are compared: every kind of curve Standard Evaluation knows."""
    from tests.test_log_display_controls import _model

    results = _model().results.copy()
    full = results.copy()
    n = len(full)
    wave = 0.5 + 0.4 * np.sin(np.linspace(0, 20, n))
    for name in ("VLAM", "NPHI_ML", "PHIT_ML", "PHIE_ML", "VSH_ML", "SW_SHF", "SW_ML", "SW_PAY",
                 "SW_BASE"):
        full[name] = wave
    full["RHOB_ML"] = 2.2 + 0.3 * wave
    for name in ("RS", "RT_SW", "RT_SAND", "RT_PYR", "RT_INV", "RXO_INV", "RT_DECON", "RT_CUT"):
        full[name] = 10 * wave
    for name in ("LRLC_FLAG", "ELASTIC_FLAG", "WATER_FREE_FLAG"):
        full[name] = (wave > 0.6).astype(float)
    full["ROCK_TYPE"] = np.clip((wave * 4).astype(int), 0, 3)
    full["FZI"] = wave
    full["SW_SHF_RESID"] = wave - 0.5
    gaps = full.copy()
    gaps.loc[gaps.index[n // 3: n // 2], ["GR", "PHIE", "SW", "RT"]] = np.nan
    raw = results[[c for c in ("DEPTH", "GR", "NPHI", "RHOB", "RT") if c in results.columns]]
    return {"results": results, "full": full, "gaps": gaps, "raw": raw}


def snapshot() -> dict:
    """Standard Evaluation of ``frames()`` in both themes, straight and through the tab."""
    from tests.test_log_display_controls import _model
    from themes.colors import get_current_theme, set_current_theme
    from ui.tabs.log_display_tab import LogDisplayTab
    from ui.widgets.interactive_log import InteractiveLogPlot

    before, out = get_current_theme(), {}
    try:
        for theme in ("light", "dark"):
            set_current_theme(theme)
            log = InteractiveLogPlot(n_tracks=8)
            for name, frame in frames().items():
                log.plot_curves(frame)
                out[f"{theme}/{name}"] = describe(log)
            tab = LogDisplayTab(_model())
            tab.update_display()
            for mode in range(tab.hcpv_mode_combo.count()):
                tab.hcpv_mode_combo.setCurrentIndex(mode)
                out[f"{theme}/tab/{tab.hcpv_mode_combo.currentText()}"] = describe(
                    tab.interactive_log)
            tab.show_hcpv_check.setChecked(False)
            out[f"{theme}/tab/no HCPV"] = describe(tab.interactive_log)
            for widget in (log, tab):
                widget.deleteLater()
    finally:
        set_current_theme(before)
    return json.loads(json.dumps(out))


if __name__ == "__main__":
    import os
    import sys

    from PyQt6.QtWidgets import QApplication

    os.environ.setdefault("PETROPHYTER_RENDERING", "software")
    app = QApplication(sys.argv)
    lines = ",\n".join(f"{json.dumps(key)}: {json.dumps(value, ensure_ascii=False)}"
                       for key, value in snapshot().items())
    GOLDEN.write_text("{\n" + lines + "\n}\n", encoding="utf-8", newline="\n")
    print(GOLDEN, GOLDEN.stat().st_size)
    sys.stdout.flush()
    os._exit(0)
