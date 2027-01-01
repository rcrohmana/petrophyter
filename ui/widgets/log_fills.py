"""Filled bands of a log track: shading between two curves, and the layers of a stack.

A band has a left and a right edge at every sample. It is drawn on the same samples as the
curves: for a long well, one bar per bucket of samples that share a pixel row (``lod``), else a
shape that follows both curves from sample to sample and ends where they cross. Each pair of
samples is a shape of its own, so a missing sample leaves a gap and nothing is drawn across it.
"""

import warnings

import numpy as np
import pyqtgraph as pg
from PyQt6.QtCore import QRectF

from .lod import MIN_SAMPLES_PER_BUCKET

REACH, MEAN = "reach", "mean"
OUTSIDE = 2.0             # edges are cut this far outside the track, which is 0 to 1


def _between(left, right, depth):
    """Shapes from sample to sample where the left edge is left of the right edge."""
    known = np.isfinite(left) & np.isfinite(right) & np.isfinite(depth)
    width = np.where(known, right - left, np.nan)
    w0, w1 = width[:-1], width[1:]
    with np.errstate(invalid="ignore"):
        keep = np.flatnonzero((w0 > 0) & (w1 >= 0) | (w0 >= 0) & (w1 > 0) | (w0 * w1 < 0))
    w0, w1 = w0[keep], w1[keep]
    l0, l1, r0, r1 = left[keep], left[keep + 1], right[keep], right[keep + 1]
    d0, d1 = depth[keep], depth[keep + 1]
    with np.errstate(invalid="ignore", divide="ignore"):
        cross = w0 / (w0 - w1)                  # where between the samples the edges meet
    start, stop = np.where(w0 < 0, cross, 0.0), np.where(w1 < 0, cross, 1.0)
    at = [(l0 + (l1 - l0) * t, r0 + (r1 - r0) * t, d0 + (d1 - d0) * t) for t in (start, stop)]
    (la, ra, da), (lb, rb, db) = at
    return np.stack([la, ra, rb, lb], axis=1), np.stack([da, da, db, db], axis=1)


def _bars(left, right, depth, buckets: int, mode: str):
    """One bar per bucket. ``REACH``: as far as the band reaches in the bucket, as the samples
    would cover it. ``MEAN``: the mean edges, so the layers of a stack still add up."""
    count = len(depth)
    size = -(-count // buckets)
    starts = np.arange(0, count, size)
    known = np.isfinite(left) & np.isfinite(right) & np.isfinite(depth)
    if mode == REACH:
        with np.errstate(invalid="ignore"):
            known &= right > left
    padded = len(starts) * size
    edges = []
    for values in (left, right):
        block = np.full(padded, np.nan)
        block[:count] = np.where(known, values, np.nan)
        edges.append(block.reshape(len(starts), size))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)        # a bucket without a sample
        if mode == REACH:
            lo, hi = np.nanmin(edges[0], axis=1), np.nanmax(edges[1], axis=1)
        else:
            lo, hi = np.nanmean(edges[0], axis=1), np.nanmean(edges[1], axis=1)
    top, base = depth[starts], depth[np.append(starts[1:], count - 1)]
    with np.errstate(invalid="ignore"):
        keep = hi > lo
    lo, hi, top, base = lo[keep], hi[keep], top[keep], base[keep]
    return np.stack([lo, hi, hi, lo], axis=1), np.stack([top, top, base, base], axis=1)


def band_shapes(left, right, depth, buckets: int = 0, mode: str = REACH):
    """``(x, y)``, one row of four corners per shape of the band."""
    left, right = (np.clip(np.asarray(v, dtype=float), -OUTSIDE, 1.0 + OUTSIDE)
                   for v in (left, right))
    depth = np.asarray(depth, dtype=float)
    if len(depth) < 2:
        return np.empty((0, 4)), np.empty((0, 4))
    if buckets >= 1 and len(depth) >= buckets * MIN_SAMPLES_PER_BUCKET:
        return _bars(left, right, depth, buckets, mode)
    return _between(left, right, depth)


class BandItem(pg.GraphicsObject):
    """A band on a track, below the curves."""

    def __init__(self, brush, mode: str = REACH):
        super().__init__()
        self.mode = mode
        self._path = None
        self._bounds = QRectF()
        self._brush = brush
        self.setZValue(-5)

    def set_brush(self, brush):
        self._brush = brush
        self.update()

    def set_band(self, left, right, depth, buckets: int = 0):
        x, y = band_shapes(left, right, depth, buckets, self.mode)
        self.prepareGeometryChange()
        self._path, self._bounds = None, QRectF()
        if len(x):
            corners = [0, 1, 2, 3, 0]
            joined = np.tile([1, 1, 1, 1, 0], len(x)).astype(np.int32)
            self._path = pg.arrayToQPath(x[:, corners].ravel(), y[:, corners].ravel(), joined)
            self._bounds = QRectF(x.min(), y.min(), x.max() - x.min(), y.max() - y.min())
        self.informViewBoundsChanged()
        self.update()

    def is_empty(self) -> bool:
        return self._path is None

    def path(self):
        return self._path

    def dataBounds(self, axis, frac=1.0, orthoRange=None):       # noqa: N802 (pyqtgraph name)
        return None                 # the curves set the range of a track

    def boundingRect(self):                                      # noqa: N802 (Qt name)
        return QRectF(self._bounds)

    def paint(self, painter, *_args):
        if self._path is None:
            return
        # Shapes that touch would show a seam between them if their edges were smoothed.
        painter.setRenderHint(painter.RenderHint.Antialiasing, False)
        painter.fillPath(self._path, self._brush)
