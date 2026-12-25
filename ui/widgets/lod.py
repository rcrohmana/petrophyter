"""Fewer points for a long curve: the envelope of the samples that share a pixel.

A log curve is drawn against depth. When a well has more samples than the track has pixel
rows, several samples fall on one row and only their lowest and highest value can be seen.
``envelope`` keeps those two per bucket, so the picture is the same and far fewer points are
drawn. Buckets are made by position in the array, so nothing is assumed about the depths.
"""

import math
import warnings

import numpy as np

BUCKETS_PER_PIXEL = 1               # a bucket gives two points: its lowest and highest value
MIN_SAMPLES_PER_BUCKET = 4          # below this the raw samples are as cheap


def buckets_for(pixel_rows: int, visible_fraction: float) -> int:
    """Buckets over the whole curve so that the visible part has ``BUCKETS_PER_PIXEL`` per
    pixel row. Rounded up to a power of two, so that small zoom steps change nothing."""
    fraction = min(1.0, max(float(visible_fraction), 1e-6))
    needed = max(1.0, BUCKETS_PER_PIXEL * max(1, int(pixel_rows)) / fraction)
    return 2 ** math.ceil(math.log2(needed))


def envelope(values, depth, buckets: int):
    """``(values, depth)`` reduced to the lowest and highest value of each bucket.

    Returns the inputs unchanged when there is nothing to gain. A bucket of missing values
    stays missing, so a gap in the curve stays a gap. The first and the last depth are kept.
    """
    values = np.asarray(values, dtype=float)
    depth = np.asarray(depth, dtype=float)
    count = len(values)
    if buckets < 1 or len(depth) != count or count < buckets * MIN_SAMPLES_PER_BUCKET:
        return values, depth
    size = -(-count // buckets)                 # samples per bucket, rounded up
    whole = count // size                       # buckets that are full
    used = whole * size
    block = values[:used].reshape(whole, size)
    rows = depth[:used].reshape(whole, size)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)      # a bucket of missing values
        low, high = np.nanmin(block, axis=1), np.nanmax(block, axis=1)
        rest = values[used:]
        rest_low, rest_high = (np.nanmin(rest), np.nanmax(rest)) if len(rest) else (None, None)
    extra = 2 if len(rest) else 0
    out_values = np.empty(2 * whole + extra + 1)
    out_depth = np.empty_like(out_values)
    out_values[0:2 * whole:2], out_values[1:2 * whole:2] = low, high
    out_depth[0:2 * whole:2], out_depth[1:2 * whole:2] = rows[:, 0], rows[:, size // 2]
    if extra:
        out_values[2 * whole:2 * whole + 2] = rest_low, rest_high
        out_depth[2 * whole:2 * whole + 2] = depth[used], depth[used + len(rest) // 2]
    out_values[-1], out_depth[-1] = values[-1], depth[-1]     # the curve ends where it ended
    return out_values, out_depth

def covered_window(depth, low: float, high: float):
    """Index range of the samples to draw for the visible depths ``low``..``high``: the
    visible span and one more span on each side, so a small pan needs no new data.

    ``depth`` must rise. Returns ``(start, stop, covered_low, covered_high)``; the covered
    depths reach to infinity where the window touches an end of the curve.
    """
    low, high = min(low, high), max(low, high)
    span = high - low
    want_low, want_high = low - span, high + span
    start = max(0, int(np.searchsorted(depth, want_low, side="left")) - 1)
    stop = min(len(depth), int(np.searchsorted(depth, want_high, side="right")) + 1)
    covered_low = want_low if start > 0 else -math.inf
    covered_high = want_high if stop < len(depth) else math.inf
    return start, stop, covered_low, covered_high


def rises(depth) -> bool:
    """Whether the depths are finite and never fall, so they can be searched."""
    depth = np.asarray(depth, dtype=float)
    return bool(len(depth) > 1 and np.all(np.isfinite(depth)) and np.all(np.diff(depth) >= 0))
