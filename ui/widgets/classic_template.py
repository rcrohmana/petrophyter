"""The Classic (matplotlib) picture of a log template other than Standard Evaluation.

It draws the curve configuration of the Interactive engine
(``InteractiveLogPlot.template_curve_config``), so both engines show the same curves on the same
scales. As there, a curve with a scale is drawn on 0 to 1 and the ticks carry its real values,
which also lets a fill compare two curves of different scales. Standard Evaluation keeps its
own drawing, ``CompositeLogPlot.plot_petrophysics_summary``.
"""

import numpy as np
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

from modules.bulk_volume import ORDER as BULK_ORDER, bulk_volumes
from themes.colors import get_plot_color

from . import track_specs as ts
from . import track_templates as tt
from .interactive_log import BULK_LAYERS, FILL_ALPHA
from .plot_widget import LABEL_SIZE, TITLE_SIZE

LEGEND_SIZE, TICK_SIZE = 6, 6
TITLE_PAD = 34              # points between a track and its title, for the scale above it
MOST_DECADES = 5            # more labels of a log scale would run into each other
CORE_KINDS = {"porosity": (("porosity", "CORE_POR"),),
              "resistivity": (("permeability", "CORE_PERM"),)}


def shown_tracks(template, columns, config) -> list:
    """The numbers of the tracks that are drawn: one made of results the run did not give is
    left out, as in the Interactive view."""
    needed = {"rock_type": "ROCK_TYPE", "shf_residual": "SW_SHF_RESID"}
    shown = []
    for i, track in enumerate(template.tracks):
        if track.content in needed and needed[track.content] not in columns:
            continue
        if track.content == "hcpv" and not any(c[0] in columns for c in config.get(i, ())):
            continue
        shown.append(i)
    return shown


def draw_template(plot, frame, template, config, depth_range=None, formation_tops=None,
                  rt_margin_min=0.05, rt_count=None, core_points=None):
    """Draw ``template`` on the ``CompositeLogPlot`` ``plot``. ``frame`` has DEPTH and the
    curves; ``config`` maps a track number to its curves."""
    plot.figure.clear()
    if "DEPTH" not in frame.columns:
        return
    if depth_range:
        frame = frame[(frame["DEPTH"] >= depth_range[0]) & (frame["DEPTH"] <= depth_range[1])]
    depth = frame["DEPTH"].to_numpy(dtype=float)
    shown = shown_tracks(template, frame.columns, config)
    if not shown:
        return
    grid = plot.figure.add_gridspec(1, len(shown),
                                    width_ratios=[template.tracks[i].width for i in shown])
    axes = []
    for place in range(len(shown)):
        ax = plot.figure.add_subplot(grid[0, place], sharey=axes[0] if axes else None)
        ax.grid(True, alpha=0.3)
        plot._style_axes(ax)
        ax.tick_params(axis="both", labelsize=TICK_SIZE, labelleft=not axes)
        axes.append(ax)
    axes[0].invert_yaxis()
    axes[0].set_ylabel("Depth (ft)", fontsize=LABEL_SIZE)
    if "TVD_CALC" in frame.columns:
        plot._label_depth_with_tvd(axes[0], depth, frame["TVD_CALC"].to_numpy())

    for ax, i in zip(axes, shown):
        track, curves = template.tracks[i], config.get(i, [])
        if track.content == "flags":
            plot._plot_flags(ax, frame, depth)
        elif track.content == "hcpv":
            plot._plot_hcpv(ax, frame, depth, curves)
        elif track.content == "rock_type":
            plot._plot_rock_type_track(ax, depth, frame, rt_margin_min, rt_count)
        elif track.content == "shf_residual":
            plot._plot_residual(ax, frame, depth)
        elif track.content == "bulk_volume":
            _bulk_volume(ax, frame, depth)
        else:
            _curves(plot, ax, track, curves, frame, depth, core_points)
        ax.set_title(track.title, fontsize=TITLE_SIZE)
    plot._plot_tops(axes, formation_tops, depth_range)
    if len(plot.figure.axes) > len(axes):       # some track has a second scale, above it
        for ax in axes:
            ax.set_title(ax.get_title(), fontsize=TITLE_SIZE, y=1.0, pad=TITLE_PAD)
        room = (TITLE_PAD + 2 * TITLE_SIZE) / 72 / plot.figure.get_figheight()
        plot._finish(axes, depth_range, top=1.0 - min(room, 0.3))
    else:
        plot._finish(axes, depth_range)


def _scale_ticks(axis_of, lo, hi, scale, label):
    ticks = ts.axis_ticks(lo, hi, scale)
    axis_of.set_xlim(0, 1)
    step = 2 if scale == "log" and len(ticks) > MOST_DECADES else 1
    axis_of.set_xticks([at for at, _text in ticks],
                       [text if i % step == 0 else "" for i, (_at, text) in enumerate(ticks)])
    axis_of.set_xlabel(label, fontsize=LABEL_SIZE)


def _curves(plot, ax, track, curves, frame, depth, core_points):
    """The curves of a track with the fills between them."""
    axes_used, drawn, handles = {}, {}, []
    sw = frame["SW"].to_numpy(dtype=float) if "SW" in frame.columns else None
    for name, color, _log, _span, opts in curves:
        if name not in frame.columns:
            continue
        values = frame[name].to_numpy(dtype=float)
        if opts.get("sw_other") and sw is not None and np.allclose(values, sw, equal_nan=True):
            continue                # the primary's source column repeats the solid line
        label = (ts.sw_primary_label(ts.primary_sw_model(frame)) if opts.get("sw_primary")
                 else opts["label"])
        lo, hi, scale = opts["lo"], opts["hi"], opts["scale"]
        side = opts.get("axis", "bottom")
        if side:
            axes_used.setdefault(side, (lo, hi, scale, opts.get("axis_label", label)))
        else:                       # a third scale has no room at the track
            label += f", {ts.format_value(lo)} to {ts.format_value(hi)}"
        drawn[name] = ts.normalize(values, lo, hi, scale)
        style = ":" if opts.get("dotted") else "--" if opts.get("dashed") else "-"
        line = Line2D([], [], color=color, linewidth=0.8, linestyle=style, label=label)
        ax.plot(drawn[name], depth, color=color, linewidth=0.8, linestyle=style, clip_on=True)
        handles.append(line)
    for fill in track.fills:
        if fill.left in drawn and fill.right in drawn:
            left, right = drawn[fill.left], drawn[fill.right]
            color = get_plot_color(fill.color)
            with np.errstate(invalid="ignore"):
                ax.fill_betweenx(depth, left, right, where=left < right, interpolate=True,
                                 color=color, alpha=FILL_ALPHA / 255, linewidth=0, zorder=1)
            handles.append(Patch(facecolor=color, alpha=FILL_ALPHA / 255, label=fill.name))
    for kind, color_key in CORE_KINDS.get(track.content, ()):
        _core(plot, ax, core_points, kind, color_key, depth, handles)
    ax.set_xlim(0, 1)
    if "bottom" in axes_used:
        _scale_ticks(ax, *axes_used["bottom"])
    else:
        ax.set_xticks([])
    if "top" in axes_used:
        above = ax.twiny()
        plot._style_axes(above)
        above.patch.set_visible(False)
        above.grid(False)
        above.tick_params(axis="both", labelsize=TICK_SIZE)
        _scale_ticks(above, *axes_used["top"])
    if handles:
        ax.legend(handles=handles, loc="upper right", fontsize=LEGEND_SIZE)
    else:
        ax.set_xlabel("No curves in this well", fontsize=LABEL_SIZE)


def _core(plot, ax, points, kind, color_key, depth, handles):
    """Core plugs on the scale of their track, as 0 to 1 like the curves."""
    if not points or kind not in points:
        return
    spec = ts.TRACK_SPECS[kind]
    values = np.asarray(points[kind][1], dtype=float)
    at = ts.normalize(values, spec.lo, spec.hi, spec.scale)
    if spec.scale == "log":
        at = np.where(values <= 0, -1.0, at)        # below any log scale: at the left edge
    scaled = (points[kind][0], at)
    before = len(ax.collections)
    plot._plot_core(ax, {kind: scaled}, kind, color_key, _Unit, depth)
    handles.extend(ax.collections[before:])


class _Unit:
    """The scale of a track that is drawn on 0 to 1."""

    lo, hi = 0.0, 1.0


def _bulk_volume(ax, frame, depth):
    """The layers of the Bulk Volume track from 0 to 1."""
    _scale_ticks(ax, 0.0, 1.0, "linear", "Bulk volume (v/v)")
    if not {"PHIE", "SW", "VSH"} <= set(frame.columns):
        ax.set_xlabel("No curves in this well", fontsize=LABEL_SIZE)
        return
    volumes = bulk_volumes(*(frame[c] for c in ("VSH", "PHIE", "SW")), frame.get("SWIRR"))
    edges = volumes.edges()
    for i, name in enumerate(BULK_ORDER):
        label, color_key = BULK_LAYERS[name]
        # Not smoothed: the layers touch, and a smoothed edge would show a seam.
        ax.fill_betweenx(depth, edges[i], edges[i + 1], color=get_plot_color(color_key),
                         linewidth=0, antialiased=False, label=label, zorder=1)
    if volumes.cut:
        ax.set_xlabel(f"Bulk volume (v/v), Vsh cut: {volumes.cut:,} samples",
                      fontsize=LABEL_SIZE)
    ax.legend(loc="upper right", fontsize=LEGEND_SIZE)
