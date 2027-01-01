"""Monte Carlo uncertainty on HCPV and pay: distributions, sampling, kernel, statistics, tornado.

Pure module: numpy, scipy and pandas only, never Qt. Parameters (a, m, n, Rw, Rsh, the three
cutoffs, the porosity points, the GR baseline and the temperature gradient) become distributions
defined once for the project. A realisation draws one perturbation per parameter and applies it to
the resolved value of every segment, so the scopes, presets and auto estimates the resolver produced
are kept: an auto Rw, Rsh, shale point or baseline is perturbed, never estimated again. The draw of a
parameter is the same for every well (shared), or each well has its own for the parameters marked
"per well" (independent), or a mixture of both (correlated). The deterministic results and summary are
never touched.

Convention: P90 is the low case (exceeded with 90 % probability), P10 the high case.
"""

from __future__ import annotations

import hashlib
import math
import time
import warnings
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from scipy import stats

from modules.issue_codes import IssueLog
from modules.las_utils import mask_nonpositive
from modules.lrlc.chain import rerun_chain
from modules.petrophysics import PetrophysicsCalculator, depth_increments, pay_summary
from modules.pipeline import (
    GR_MANUAL, PARAM_DEFAULTS, PipelineError, SandBasis, _compute_porosity, _compute_vsh,
    _filter_formations, _has, _ml_calc, _primary_sw, _sw_effective_inputs, resolve_nphi_matrix,
    resolve_vsh_primary, run_pipeline, with_gradient,
)
from modules.statistics_utils import MIN_GR_SEPARATION

# Canonical parameter order: sampling columns follow this order, never the UI order.
# The names from rho_matrix on came later: they stay at the end, so a setup without them keeps its draws.
PARAM_ORDER: Tuple[str, ...] = (
    "a", "m", "n", "rw", "rsh", "vsh_cutoff", "phi_cutoff", "sw_cutoff",
    "rho_matrix", "rho_fluid", "rho_shale", "nphi_shale", "nphi_matrix", "gr_min", "gr_max",
    "temp_gradient")

# Parameters that act on the saturation stage (class S), on the pay flags only (class C), and on
# Vsh and porosity, which are then calculated again (class P).
SATURATION_PARAMS = ("a", "m", "n", "rw", "rsh", "temp_gradient")
CUTOFF_PARAMS = ("vsh_cutoff", "phi_cutoff", "sw_cutoff")
POROSITY_PARAMS = ("rho_matrix", "rho_fluid", "rho_shale", "nphi_shale", "nphi_matrix")
GR_PARAMS = ("gr_min", "gr_max")
LATER_PARAMS = POROSITY_PARAMS + GR_PARAMS + ("temp_gradient",)     # session format 2.12

# How the draws of the wells relate, and the parameters that are "per well" unless the user says
# otherwise. Rw is not: independent errors of one aquifer would cancel in the field sum. The
# temperature gradient is per well only where it comes from the well's own header temperature.
WELL_DRAWS = ("shared", "independent", "correlated")
PER_WELL_DEFAULT = ("rsh", "rho_shale", "nphi_shale", "gr_min", "gr_max")
HEADER_GRADIENT = "auto (LAS header)"

# Default perturbation mode: relative for positive, skewed quantities, additive otherwise.
DEFAULT_MODES: Dict[str, str] = {
    "a": "relative", "m": "additive", "n": "additive", "rw": "relative", "rsh": "relative",
    "vsh_cutoff": "additive", "phi_cutoff": "additive", "sw_cutoff": "additive",
    "rho_matrix": "additive", "rho_fluid": "additive", "rho_shale": "additive",
    "nphi_shale": "additive", "nphi_matrix": "additive", "gr_min": "additive", "gr_max": "additive",
    "temp_gradient": "relative",
}

# Hard physical bounds applied after perturbation, per segment. (low, high, low_open, high_open):
# an open end excludes the bound itself (a cutoff of 0 means nothing passes).
BOUNDS: Dict[str, Tuple[float, float, bool, bool]] = {
    "a": (0.1, 5.0, False, False),
    "m": (1.0, 4.0, False, False),
    "n": (1.0, 4.0, False, False),
    "rw": (1e-3, 100.0, False, False),
    "rsh": (0.05, 5000.0, False, False),
    "vsh_cutoff": (0.0, 1.0, True, False),
    "phi_cutoff": (0.0, 0.5, False, False),
    "sw_cutoff": (0.0, 1.0, True, False),
    "rho_matrix": (2.0, 5.0, False, False),
    "rho_fluid": (0.1, 1.6, False, False),
    "rho_shale": (1.0, 4.0, False, False),
    "nphi_shale": (0.0, 1.0, False, False),
    "nphi_matrix": (-0.2, 0.2, False, False),
    "gr_min": (0.0, 1e4, False, False),
    "gr_max": (0.0, 1e4, False, False),       # and at least MIN_GR_SEPARATION above gr_min
    "temp_gradient": (0.01, 20.0, False, False),
}

# Triangular [low, mid, high] offsets the "Suggested ranges" button fills (fractions for relative).
SUGGESTED_RANGES: Dict[str, Tuple[float, float, float]] = {
    "a": (-0.10, 0.0, 0.10),
    "m": (-0.15, 0.0, 0.15),
    "n": (-0.20, 0.0, 0.20),
    "rw": (-0.20, 0.0, 0.25),
    "rsh": (-0.20, 0.0, 0.25),
    "vsh_cutoff": (-0.05, 0.0, 0.05),
    "phi_cutoff": (-0.02, 0.0, 0.02),
    "sw_cutoff": (-0.05, 0.0, 0.05),
    "rho_matrix": (-0.02, 0.0, 0.02),
    "rho_fluid": (-0.02, 0.0, 0.02),
    "rho_shale": (-0.03, 0.0, 0.03),
    "nphi_shale": (-0.03, 0.0, 0.03),
    "nphi_matrix": (-0.01, 0.0, 0.01),
    "gr_min": (-10.0, 0.0, 10.0),
    "gr_max": (-10.0, 0.0, 10.0),
    "temp_gradient": (-0.15, 0.0, 0.15),
}

KINDS = ("triangular", "normal", "uniform")
MODES = ("relative", "additive")
SAMPLINGS = ("lhs", "random")

N_MIN, N_MAX = 50, 5000
DEFAULT_N = 300        # owner rule: 500 unless the 10-well Simandoux varying-n run exceeds 30 s
DEFAULT_SEED = 12345
NORMAL_TRUNCATION_SD = 3.0
CONVERGENCE_TOLERANCE = 0.02   # half-sample percentiles within 2 % of P50

# Inputs held at their base value in every realisation (stated in the result header and exports).
NOT_VARIED = ("porosity inputs (densities, shale point, NPHI matrix, gas correction), GR baseline, "
              "temperature, depth")
NOT_VARIED_SHF = "SHF Sw where used for pay"


RSH_LAMINATED_NOTE = "Rsh also varies the laminated-sand Rt"
LRLC_TV_VLAM = "Thomas-Stieber Vlam"
LRLC_PYRITE = "pyrite volume and correction"
LRLC_QV = "estimated Qv"
LRLC_MN_CURVE = "m/n curve shape (coefficients; only a whole-curve offset is varied)"
LRLC_INVASION = "invasion-corrected Rt (frozen)"
LRLC_DECON = "deconvolved Rt (frozen)"
NO_TEMPERATURE = ("The temperature gradient has no effect: the temperature correction of Rw and the "
                  "Waxman-Smits B from temperature are off.")
CURVE_RELATIVE_ERROR = "m and n are curves in this well: use additive offsets"


def _held_inputs(names) -> str:
    """:data:`NOT_VARIED` without the inputs in ``names``, which the run varies."""
    if not any(n in LATER_PARAMS for n in names):
        return NOT_VARIED
    held = [text for name, text in (
        ("rho_matrix", "matrix density"), ("rho_fluid", "fluid density"),
        ("rho_shale", "shale density"), ("nphi_shale", "shale neutron"),
        ("nphi_matrix", "NPHI matrix")) if name not in names]
    items = [f"porosity inputs ({', '.join(held + ['sonic points', 'gas correction'])})"]
    gr = [text for name, text in (("gr_min", "GR clean baseline"), ("gr_max", "GR shale baseline"))
          if name not in names]
    items += ["GR baseline"] if len(gr) == 2 else gr
    items.append("surface temperature" if "temp_gradient" in names else "temperature")
    return ", ".join(items + ["depth"])


def not_varied_text(shf_pay: bool = False, lrlc: Tuple[str, ...] = (),
                    ml: Tuple[str, ...] = (), names: Tuple[str, ...] = ()) -> str:
    """The "not varied" list; ``shf_pay`` adds the SHF Sw held for pay, ``lrlc`` the laminated-sand
    and mineral inputs that stay at their base values (see :func:`lrlc_not_varied`), ``ml`` the
    modelled inputs whose model error is not varied (see :func:`ml_not_varied`), ``names`` the
    parameters the run varies."""
    out = _held_inputs(names or ())
    if shf_pay:
        out = f"{out}, {NOT_VARIED_SHF}"
    if lrlc:
        out = f"{out}, " + ", ".join(lrlc)
    if ml:
        out = f"{out}, " + ", ".join(ml)
    return out


ML_ROCK_TYPES = "ML rock types"
ML_PERM = "ML permeability"
ML_SPREAD_NOTE = ("an imputed porosity input is held at the model's value, so the spread is "
                  "understated more than for measured inputs")


def ml_not_varied(frozen_wells) -> Tuple[str, ...]:
    """The modelled inputs the wells consumed, e.g. ``imputed NPHI (model error)``."""
    items: List[str] = []
    for fw in frozen_wells:
        ml = (fw.base_summary or {}).get("ml") or {}
        for ctype, row in (ml.get("inputs") or {}).items():
            if row.get("available") and row.get("n_imputed"):
                items.append(f"imputed {ctype} (model error)")
        if (ml.get("rock_type") or {}).get("n_ml"):
            items.append(ML_ROCK_TYPES)
        if (ml.get("perm") or {}).get("n_ml"):
            items.append(ML_PERM)
    return tuple(dict.fromkeys(items))


def lrlc_not_varied(frozen_wells) -> Tuple[Tuple[str, ...], bool]:
    """``(items, laminated)`` for the wells: the LRLC inputs held fixed and whether a laminated
    step is active (Rsh then also moves the laminated-sand Rt).

    Read from each well's base summary chain and the frozen segments: Vlam when a laminated step
    ran or a sand basis is in use, pyrite when a pyrite step ran, Qv when per-sample Qv is carried,
    the m / n curve shape when a segment carries exponent curves, and the invasion-corrected Rt
    when the invasion step ran (it is part of the frozen chain output).
    """
    steps, qv, basis, curves = set(), False, False, False
    for fw in frozen_wells:
        block = (fw.base_summary or {}).get("lrlc") or {}
        steps.update(rec.get("step") for rec in block.get("chain") or [])
        for seg in fw.segments:
            qv = qv or seg.qv_values is not None
            basis = basis or seg.sand_basis is not None
            curves = curves or seg.m_values is not None or seg.n_values is not None
    laminated = "laminated" in steps
    items = []
    if laminated or basis:
        items.append(LRLC_TV_VLAM)
    if "pyrite" in steps:
        items.append(LRLC_PYRITE)
    if qv:
        items.append(LRLC_QV)
    if curves:
        items.append(LRLC_MN_CURVE)
    if "decon" in steps:
        items.append(LRLC_DECON)
    if "invasion" in steps:
        items.append(LRLC_INVASION)
    return tuple(items), laminated


def curve_mn_in_params(params) -> bool:
    """True when the LRLC settings of a well put any zone in variable m / n curve mode."""
    lrlc = (params or {}).get("lrlc") or {}
    res = lrlc.get("resolved") or {}
    levels = [res.get("default") or {}] + list((res.get("zones") or {}).values())
    return any((level or {}).get("mn_mode") == "curve" for level in levels)


@dataclass
class Distribution:
    """One parameter's perturbation; offsets are fractions (relative) or absolute units (additive)."""

    name: str
    enabled: bool = False
    kind: str = "triangular"     # "triangular" | "normal" | "uniform"
    mode: str = "relative"       # "relative" | "additive"
    low: float = 0.0             # triangular/uniform lower offset; normal: unused
    mid: float = 0.0             # triangular mode offset; normal: mean offset
    high: float = 0.0            # triangular/uniform upper offset
    sd: float = 0.0              # normal only (truncated at +/- NORMAL_TRUNCATION_SD)
    per_well: Optional[bool] = None    # own draw per well; None: the default of the parameter


def default_distributions() -> Dict[str, Distribution]:
    """Every parameter, disabled, with its default mode."""
    return {name: Distribution(name=name, mode=DEFAULT_MODES[name]) for name in PARAM_ORDER}


@dataclass
class UncertaintyConfig:
    n: int = DEFAULT_N
    seed: int = DEFAULT_SEED
    sampling: str = "lhs"
    distributions: Dict[str, Distribution] = field(default_factory=default_distributions)
    # Pairwise rank correlation applied by a Gaussian copula, keyed by a pair in PARAM_ORDER order.
    correlations: Dict[Tuple[str, str], float] = field(default_factory=dict)
    well_draws: str = "shared"         # one of WELL_DRAWS
    well_rho: float = 0.5              # rank correlation between wells, for "correlated"

    def enabled_names(self) -> Tuple[str, ...]:
        """Enabled parameters in canonical order."""
        return tuple(n for n in PARAM_ORDER
                     if n in self.distributions and self.distributions[n].enabled)

    def is_per_well(self, name: str, header_gradient: bool = False) -> bool:
        """Whether ``name`` is marked "per well". ``header_gradient``: the temperature gradient of
        the well comes from its own header temperature."""
        own = self.distributions[name].per_well
        if own is not None:
            return own
        return header_gradient if name == "temp_gradient" else name in PER_WELL_DEFAULT


# ---------------------------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------------------------

def _active_correlations(cfg: UncertaintyConfig, names: Tuple[str, ...]) -> dict:
    """Correlations whose two parameters are both enabled; the others are ignored."""
    out = {}
    for key, rho in cfg.correlations.items():
        try:
            a, b = key
        except (TypeError, ValueError):
            continue
        if a in names and b in names and a != b:
            out[(a, b)] = rho
    return out


def _copula_matrix(cfg: UncertaintyConfig, names: Tuple[str, ...]) -> np.ndarray:
    """Gaussian-copula correlation matrix for the requested Spearman rhos.

    A Gaussian copula with Pearson rho_g has Spearman 6/pi * asin(rho_g / 2), so the requested
    rank correlation is converted with rho_g = 2 sin(pi * rho / 6).
    """
    idx = {n: i for i, n in enumerate(names)}
    k = len(names)
    r = np.eye(k)
    for (a, b), rho in _active_correlations(cfg, names).items():
        g = 2.0 * math.sin(math.pi * float(rho) / 6.0)
        r[idx[a], idx[b]] = r[idx[b], idx[a]] = g
    return r


def _is_pd(r: np.ndarray) -> bool:
    try:
        np.linalg.cholesky(r)
        return True
    except np.linalg.LinAlgError:
        return False


def validate_config(cfg: UncertaintyConfig, curve_mn: bool = False) -> List[str]:
    """Return a list of human-readable errors; empty when the configuration can run.

    ``curve_mn`` is True when a well evaluated with the configuration has m / n curves: the
    exponents are then varied as whole-curve additive offsets only.
    """
    errors: List[str] = []
    names = cfg.enabled_names()
    if not names:
        errors.append("Enable at least one parameter distribution.")
    try:
        n_ok = N_MIN <= int(cfg.n) <= N_MAX
    except (TypeError, ValueError):
        n_ok = False
    if not n_ok:
        errors.append(f"Number of realisations must be between {N_MIN} and {N_MAX}.")
    if cfg.sampling not in SAMPLINGS:
        errors.append(f"Unknown sampling '{cfg.sampling}'.")
    if cfg.well_draws not in WELL_DRAWS:
        errors.append(f"Unknown draws between wells '{cfg.well_draws}'.")
    elif cfg.well_draws == "correlated" and not (
            isinstance(cfg.well_rho, (int, float)) and 0.0 <= cfg.well_rho <= 1.0):
        errors.append("The correlation between wells must be between 0 and 1.")
    for name in names:
        d = cfg.distributions[name]
        ok_kind = d.kind in KINDS
        if not ok_kind:
            errors.append(f"{name}: unknown distribution kind '{d.kind}'.")
        if d.mode not in MODES:
            errors.append(f"{name}: unknown mode '{d.mode}'.")
        elif curve_mn and name in ("m", "n") and d.mode != "additive":
            errors.append(f"{name}: {CURVE_RELATIVE_ERROR}.")
        if not ok_kind:
            continue
        vals = (d.low, d.mid, d.high, d.sd)
        if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in vals):
            errors.append(f"{name}: distribution values must be finite numbers.")
        elif d.kind == "triangular" and not (d.low <= d.mid <= d.high):
            errors.append(f"{name}: triangular needs low <= mode <= high.")
        elif d.kind == "uniform" and not (d.low <= d.high):
            errors.append(f"{name}: uniform needs low <= high.")
        elif d.kind == "normal" and d.sd < 0:
            errors.append(f"{name}: normal needs sd >= 0.")
    corr_ok = True
    for key, rho in cfg.correlations.items():
        try:
            a, b = key
        except (TypeError, ValueError):
            errors.append(f"Invalid correlation key {key!r}.")
            corr_ok = False
            continue
        if a not in names or b not in names:
            continue    # a correlation with a disabled parameter is ignored, not an error
        if a == b:
            errors.append(f"Correlation {a}-{b}: the two parameters must be different.")
            corr_ok = False
        elif not (isinstance(rho, (int, float)) and abs(rho) < 1):
            errors.append(f"Correlation {a}-{b}: |rho| must be below 1.")
            corr_ok = False
    if corr_ok and names and _active_correlations(cfg, names):
        if not _is_pd(_copula_matrix(cfg, names)):
            errors.append("Correlation matrix is not positive definite.")
    return errors


# ---------------------------------------------------------------------------------------------
# Sampling
# ---------------------------------------------------------------------------------------------

@dataclass
class ParamDraws:
    """Perturbation draws for the enabled parameters.

    offsets: (n, k) perturbation offsets (fractions or absolute units per mode), not applied values.
    uniforms: (n, k) uniforms fed to the marginals (after the copula when correlations are set;
        for lhs without correlations each column hits every one of the n strata exactly once).
    """

    names: Tuple[str, ...]
    offsets: np.ndarray
    uniforms: np.ndarray


def marginal_quantile(dist: Distribution, q):
    """Offset at quantile q (scalar or array) of one distribution; zero width gives a constant."""
    q = np.asarray(q, dtype=float)
    if dist.kind == "triangular":
        scale = dist.high - dist.low
        if scale <= 0:
            return np.full(q.shape, float(dist.low)) if q.ndim else float(dist.low)
        c = min(max((dist.mid - dist.low) / scale, 0.0), 1.0)
        out = stats.triang.ppf(q, c, loc=dist.low, scale=scale)
    elif dist.kind == "normal":
        if dist.sd <= 0:
            return np.full(q.shape, float(dist.mid)) if q.ndim else float(dist.mid)
        t = NORMAL_TRUNCATION_SD
        out = stats.truncnorm.ppf(q, -t, t, loc=dist.mid, scale=dist.sd)
    elif dist.kind == "uniform":
        out = dist.low + q * (dist.high - dist.low)
    else:
        raise ValueError(f"Unknown distribution kind '{dist.kind}'.")
    return out if q.ndim else float(out)


def sample_parameters(cfg: UncertaintyConfig, n: Optional[int] = None,
                      seed: Optional[int] = None) -> ParamDraws:
    """Draw perturbation offsets for the enabled parameters; identical (cfg, seed) is bit-identical."""
    names = cfg.enabled_names()
    k = len(names)
    n = int(cfg.n if n is None else n)
    seed = cfg.seed if seed is None else seed
    if k == 0:
        raise ValueError("No enabled distribution to sample.")
    if cfg.sampling not in SAMPLINGS:
        raise ValueError(f"Unknown sampling '{cfg.sampling}'.")
    rng = np.random.default_rng(seed)
    if cfg.sampling == "lhs":
        u = stats.qmc.LatinHypercube(d=k, seed=rng).random(n)
    else:
        u = rng.random((n, k))
    eps = 1e-12
    u = np.clip(u, eps, 1.0 - eps)
    if _active_correlations(cfg, names):
        r = _copula_matrix(cfg, names)
        try:
            chol = np.linalg.cholesky(r)
        except np.linalg.LinAlgError:
            raise ValueError("Correlation matrix is not positive definite.") from None
        z = stats.norm.ppf(u) @ chol.T
        u = np.clip(stats.norm.cdf(z), eps, 1.0 - eps)
    offsets = np.empty((n, k), dtype=float)
    for j, name in enumerate(names):
        offsets[:, j] = marginal_quantile(cfg.distributions[name], u[:, j])
    return ParamDraws(names=names, offsets=offsets, uniforms=u)


def header_gradient(params) -> bool:
    """True when the temperature gradient of a well was derived from its own header temperature."""
    info = ((params or {}).get("param_info") or {}).get("temp_gradient") or {}
    return info.get("source") == HEADER_GRADIENT


def _well_rng(seed: int, key: str):
    """A generator that depends on the seed and the well key only, not on the other wells."""
    digest = hashlib.sha256(str(key).encode("utf-8")).digest()
    return np.random.default_rng([int(seed), *np.frombuffer(digest[:16], dtype="<u4").tolist()])


def sample_well(cfg: UncertaintyConfig, draws: ParamDraws, key: str,
                per_well: Tuple[str, ...]) -> np.ndarray:
    """Offsets (n, k) of one well: ``draws`` with its own values for the ``per_well`` parameters.

    In normal scores the per-well block splits into the part the shared parameters explain and a
    residual. The residual is mixed as ``sqrt(g) * shared + sqrt(1 - g) * own``, so each well keeps
    the marginals and the requested correlations between parameters, and two wells correlate with
    ``well_rho`` (0 for independent). At 1 the shared draw is returned unchanged.
    """
    rho = float(cfg.well_rho) if cfg.well_draws == "correlated" else 0.0
    own = [j for j, nm in enumerate(draws.names) if nm in per_well]
    if not own or cfg.well_draws == "shared" or rho >= 1.0:
        return draws.offsets
    rest = [j for j in range(len(draws.names)) if j not in own]
    n = draws.offsets.shape[0]
    rng = _well_rng(cfg.seed, key)
    if cfg.sampling == "lhs":
        u = stats.qmc.LatinHypercube(d=len(own), seed=rng).random(n)
    else:
        u = rng.random((n, len(own)))
    eps = 1e-12
    e = stats.norm.ppf(np.clip(u, eps, 1.0 - eps))
    z = stats.norm.ppf(draws.uniforms)
    r = _copula_matrix(cfg, draws.names)
    explained = np.zeros((n, len(own)))
    cov = r[np.ix_(own, own)]
    if rest:
        b = np.linalg.solve(r[np.ix_(rest, rest)], r[np.ix_(rest, own)])
        explained = z[:, rest] @ b
        cov = cov - r[np.ix_(own, rest)] @ b
    g = 2.0 * math.sin(math.pi * rho / 6.0)
    mixed = (explained + math.sqrt(g) * (z[:, own] - explained)
             + math.sqrt(1.0 - g) * (e @ np.linalg.cholesky(cov).T))
    uw = np.clip(stats.norm.cdf(mixed), eps, 1.0 - eps)
    out = draws.offsets.copy()
    for i, j in enumerate(own):
        out[:, j] = marginal_quantile(cfg.distributions[draws.names[j]], uw[:, i])
    return out


def apply_offset(name: str, base, offset, mode: str):
    """Apply a perturbation to base and clip to the hard bounds.

    Returns (value, clipped) vectorised over arrays; clipped is a boolean array (or bool for scalars)
    that is True where the unclipped value left the bounds. Open ends map to the nearest
    representable value inside the bound.
    """
    if mode == "relative":
        raw = np.asarray(base, dtype=float) * (1.0 + np.asarray(offset, dtype=float))
    elif mode == "additive":
        raw = np.asarray(base, dtype=float) + np.asarray(offset, dtype=float)
    else:
        raise ValueError(f"Unknown mode '{mode}'.")
    low, high, low_open, high_open = BOUNDS[name]
    lo = float(np.nextafter(low, np.inf)) if low_open else float(low)
    hi = float(np.nextafter(high, -np.inf)) if high_open else float(high)
    clipped = (raw < lo) | (raw > hi)
    value = np.clip(raw, lo, hi)
    if value.ndim == 0:
        return float(value), bool(clipped)
    return value, clipped


# ---------------------------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------------------------

def exceedance_stats(values, zero_mask=None) -> Dict[str, float]:
    """P90/P50/P10 (exceedance convention), moments and zero probability of a realisation vector.

    P90 = 10th percentile (low case), P10 = 90th percentile (high case). NaN excluded.
    prob_zero: share of finite values equal to 0, or the mean of zero_mask when given.
    """
    x = np.asarray(values, dtype=float).ravel()
    fin = x[np.isfinite(x)]
    nv = int(fin.size)
    out: Dict[str, float] = {"n": int(x.size), "n_valid": nv}
    if nv == 0:
        for key in ("p90", "p50", "p10", "mean", "std", "min", "max"):
            out[key] = float("nan")
        out["prob_zero"] = float("nan")
    else:
        out["p90"] = float(np.percentile(fin, 10))
        out["p50"] = float(np.percentile(fin, 50))
        out["p10"] = float(np.percentile(fin, 90))
        out["mean"] = float(fin.mean())
        out["std"] = float(fin.std(ddof=1)) if nv > 1 else 0.0
        out["min"] = float(fin.min())
        out["max"] = float(fin.max())
        out["prob_zero"] = float(np.mean(fin == 0.0))
    if zero_mask is not None:
        zm = np.asarray(zero_mask, dtype=bool).ravel()
        out["prob_zero"] = float(zm.mean()) if zm.size else float("nan")
    return out


def convergence_warning(values, tol: float = CONVERGENCE_TOLERANCE) -> Optional[str]:
    """Warn when P90/P50/P10 of the first and second half differ by more than tol * |P50|."""
    x = np.asarray(values, dtype=float).ravel()
    n = int(x.size)
    h = n // 2
    a, b = x[:h], x[h:]
    a, b = a[np.isfinite(a)], b[np.isfinite(b)]
    if a.size < 2 or b.size < 2:
        return None
    p50 = np.percentile(x[np.isfinite(x)], 50)
    limit = max(tol * abs(p50), 1e-9)
    for q in (10, 50, 90):
        if abs(np.percentile(a, q) - np.percentile(b, q)) > limit:
            return f"Percentiles not converged at N = {n}; increase N"
    return None


def tornado_rows(base_value: float, outputs: Dict[str, Tuple[float, float, float, float]]
                 ) -> List[Dict[str, Any]]:
    """One row per parameter, sorted by swing descending (NaN swings last)."""
    rows = []
    for name, (at_low, at_high, low_in, high_in) in outputs.items():
        swing = abs(at_high - at_low)
        vals = [v for v in (at_low, at_high) if np.isfinite(v)]
        rows.append({
            "name": name, "low_input": low_in, "high_input": high_in,
            "at_low_input": at_low, "at_high_input": at_high,
            "bar_min": min(vals) if vals else float("nan"),
            "bar_max": max(vals) if vals else float("nan"),
            "swing": float(swing), "base": base_value,
        })
    rows.sort(key=lambda r: (not np.isfinite(r["swing"]), -r["swing"] if np.isfinite(r["swing"]) else 0.0))
    return rows


def rank_correlations(offsets, names, output) -> Dict[str, float]:
    """Spearman rank correlation of each offset column with the output; NaN-safe."""
    off = np.asarray(offsets, dtype=float)
    y = np.asarray(output, dtype=float).ravel()
    res: Dict[str, float] = {}
    for j, name in enumerate(names):
        x = off[:, j]
        m = np.isfinite(x) & np.isfinite(y)
        if m.sum() < 3 or np.ptp(x[m]) == 0 or np.ptp(y[m]) == 0:
            res[name] = float("nan")
            continue
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            rho = stats.spearmanr(x[m], y[m])[0]
        res[name] = float(rho)
    return res


# ---------------------------------------------------------------------------------------------
# Session (de)serialisation
# ---------------------------------------------------------------------------------------------

def config_to_dict(cfg: UncertaintyConfig) -> Dict[str, Any]:
    """JSON-safe dict; correlations become a list of [a, b, rho].

    What came with session format 2.12 (:data:`LATER_PARAMS`, the per-well marks and the draws
    between wells) is written only where it differs from the default; see :func:`uses_later_setup`.
    """
    blank = default_distributions()
    out = {
        "n": int(cfg.n), "seed": int(cfg.seed), "sampling": cfg.sampling,
        "distributions": {
            name: {"enabled": bool(d.enabled), "kind": d.kind, "mode": d.mode,
                   "low": float(d.low), "mid": float(d.mid), "high": float(d.high), "sd": float(d.sd),
                   **({} if d.per_well is None else {"per_well": bool(d.per_well)})}
            for name, d in cfg.distributions.items()
            if name not in LATER_PARAMS or d != blank[name]
        },
        "correlations": [[a, b, float(r)] for (a, b), r in cfg.correlations.items()],
    }
    if cfg.well_draws != "shared":
        out["well_draws"] = cfg.well_draws
        if cfg.well_draws == "correlated":
            out["well_rho"] = float(cfg.well_rho)
    return out


def uses_later_setup(cfg: UncertaintyConfig) -> bool:
    """True when the setup holds something a session before format 2.12 cannot."""
    d = config_to_dict(cfg)
    return "well_draws" in d or any(
        name in LATER_PARAMS or "per_well" in row for name, row in d["distributions"].items())


def _num(v, default):
    try:
        f = float(v)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


def config_from_dict(d: Optional[Dict[str, Any]]) -> UncertaintyConfig:
    """Tolerant inverse of config_to_dict: unknown or missing fields fall back to defaults."""
    cfg = UncertaintyConfig()
    if not isinstance(d, dict):
        return cfg
    n = int(_num(d.get("n"), cfg.n))
    cfg.n = n if N_MIN <= n <= N_MAX else cfg.n
    cfg.seed = int(_num(d.get("seed"), cfg.seed))
    if d.get("sampling") in SAMPLINGS:
        cfg.sampling = d["sampling"]
    dists = d.get("distributions")
    if isinstance(dists, dict):
        for name in PARAM_ORDER:
            src = dists.get(name)
            if not isinstance(src, dict):
                continue
            dist = cfg.distributions[name]
            dist.enabled = src.get("enabled") is True
            if src.get("kind") in KINDS:
                dist.kind = src["kind"]
            if src.get("mode") in MODES:
                dist.mode = src["mode"]
            for f in ("low", "mid", "high", "sd"):
                setattr(dist, f, _num(src.get(f), getattr(dist, f)))
            if isinstance(src.get("per_well"), bool):
                dist.per_well = src["per_well"]
    if d.get("well_draws") in WELL_DRAWS:
        cfg.well_draws = d["well_draws"]
    rho = _num(d.get("well_rho"), cfg.well_rho)
    cfg.well_rho = rho if 0.0 <= rho <= 1.0 else cfg.well_rho
    corr = d.get("correlations")
    if isinstance(corr, (list, tuple)):
        for item in corr:
            try:
                a, b, r = item
                r = float(r)
                if a in PARAM_ORDER and b in PARAM_ORDER and a != b and abs(r) < 1.0:
                    key = (a, b) if PARAM_ORDER.index(a) < PARAM_ORDER.index(b) else (b, a)
                    cfg.correlations[key] = r
            except (TypeError, ValueError):
                continue
    return cfg


# ---------------------------------------------------------------------------------------------
# Kernel: freeze a well once, evaluate any number of realisations
# ---------------------------------------------------------------------------------------------

METRICS: Tuple[str, ...] = ("hcpv_net_pay", "hcpv_net_res", "net_pay", "net_res",
                            "avg_phie_pay", "avg_sw_pay", "phih_pay")
TORNADO_METRICS: Tuple[str, ...] = ("hcpv_net_pay", "net_pay")
METRIC_LABELS: Dict[str, str] = {
    "hcpv_net_pay": "HCPV net pay (ft)", "hcpv_net_res": "HCPV net reservoir (ft)",
    "net_pay": "Net pay (ft)", "net_res": "Net reservoir (ft)",
    "avg_phie_pay": "Avg PHIE in pay", "avg_sw_pay": "Avg Sw in pay",
    "phih_pay": "PHIH in pay (ft)",
}
TORNADO_QUANTILES = (0.10, 0.90)


class UncertaintyExcluded(Exception):
    """A well that cannot be evaluated (no RT, no PHIE, pipeline failure); str() is the reason."""


@dataclass
class _Segment:
    """One saturation segment: its samples, resolved parameters and a private calculator."""

    positions: np.ndarray
    params: Dict[str, Any]
    rw: float
    rsh: float
    rsh_auto: bool
    tctx: Any
    has_rt: bool
    data: pd.DataFrame
    vsh_s: pd.Series
    vsh: np.ndarray
    phie: np.ndarray
    calc: PetrophysicsCalculator
    sw_base: Optional[np.ndarray] = None
    rw_quality: Optional[str] = None     # auto-Rw quality of this segment, None for a fixed Rw
    sw_hold: Optional[np.ndarray] = None  # Sw held fixed per sample (NaN = resistivity Sw)
    rt_sw: Optional[np.ndarray] = None    # frozen LRLC chain output (None: no step ran)
    chain_replay: Any = None              # ChainReplay when a step that ran has varied parameters
    qv_values: Optional[np.ndarray] = None  # frozen per-sample Qv for Waxman-Smits
    sand_basis: Any = None                # frozen SandBasis the Sw models read
    m_values: Optional[np.ndarray] = None   # frozen M_VAR (None: scalar m)
    n_values: Optional[np.ndarray] = None   # frozen N_VAR (None: scalar n)
    # A second calculator for realisations that vary porosity or GR, made on first use. ``calc``
    # keeps the base porosity for the others.
    phi_calc: Optional[PetrophysicsCalculator] = None


@dataclass
class FrozenWell:
    """Everything one well needs for any number of realisations.

    ``base_summary`` is the summary of the base ``run_pipeline`` call (the deterministic column).
    ``zones`` are the zone labels in depth order. The remaining fields are internals; each
    segment holds its own calculator, so one FrozenWell must not be evaluated from two threads.
    """

    key: str
    name: str
    base_summary: dict
    zones: list
    segments: list = field(default_factory=list, repr=False)
    dz: Any = field(default=None, repr=False)
    vsh: Any = field(default=None, repr=False)
    phie: Any = field(default=None, repr=False)
    zone_idx: Dict[str, np.ndarray] = field(default_factory=dict, repr=False)
    curve_mapping: Dict[str, str] = field(default_factory=dict, repr=False)


def _primary_sw_values(seg: _Segment, frozen_mapping, sp, rw, rsh, warn,
                       rt_values=None, qv_values=None, basis=None,
                       m_values=None, n_values=None, calc=None, vsh_s=None,
                       tctx=None) -> np.ndarray:
    """The primary Sw. ``calc`` (with its porosity), ``vsh_s`` and ``tctx`` replace the segment's."""
    sw, _, _, _ = _primary_sw(calc if calc is not None else seg.calc, seg.data, frozen_mapping, sp,
                              vsh_s if vsh_s is not None else seg.vsh_s, rw, rsh,
                              tctx if tctx is not None else seg.tctx, warn, seg.rsh_auto,
                              only_primary=True,
                              rt_values=rt_values, qv_values=qv_values, basis=basis,
                              m_values=m_values, n_values=n_values)
    return np.asarray(sw, dtype=float)


def freeze_well(key, name, data, curve_mapping, params, formation_tops=None, ml=None) -> FrozenWell:
    """Run the pipeline once with capture and keep what any realisation needs.

    Raises UncertaintyExcluded when the well cannot be evaluated: no RT, no PHIE, or a
    pipeline failure. Inputs are not modified.
    """
    capture: list = []
    try:
        results, summary = run_pipeline(data, curve_mapping, params, None, formation_tops,
                                        capture=capture, ml=ml)
    except PipelineError as exc:
        raise UncertaintyExcluded(f"analysis failed: {exc}") from exc
    if not capture or not any(b.has_rt for b in capture):
        raise UncertaintyExcluded("no RT curve")
    if not any(np.isfinite(b.phie).any() for b in capture):
        raise UncertaintyExcluded("no effective porosity (PHIE)")

    # The data the pipeline's segments saw: non-positive resistivity, density and slowness are
    # NaN, then the formation filter (positions in the capture refer to these rows).
    p = {**PARAM_DEFAULTS, **params}
    filt = data.copy()
    for logical in ("RT", "RHOB", "DT"):
        mask_nonpositive(filt, [curve_mapping.get(logical, logical)])
    filt = _filter_formations(filt, p, formation_tops)
    n = len(filt)
    if n != len(results):
        raise UncertaintyExcluded("internal: sample count differs from the pipeline result")

    if "DEPTH" in filt.columns:
        dz = depth_increments(filt["DEPTH"]).to_numpy(dtype=float)
    else:
        dz = np.full(n, 0.1)

    vsh_all = np.full(n, np.nan)
    phie_all = np.full(n, np.nan)
    segments: List[_Segment] = []
    for b in capture:
        seg_data = filt.iloc[b.positions]
        calc = _ml_calc(PetrophysicsCalculator(seg_data), seg_data, b.params)
        calc.results["PHIE"] = pd.Series(b.phie, index=seg_data.index)
        calc.results["PHIT"] = pd.Series(b.phit, index=seg_data.index)
        seg_params = {k: v for k, v in b.params.items() if k not in ("_ml_masked", "_bad_hole", "_zone")}
        if seg_params["vsh_baseline_method"] != GR_MANUAL:
            # The baseline the run estimated, so that a repeated Vsh does not estimate it again.
            seg_params.update(vsh_baseline_method=GR_MANUAL, gr_min_manual=summary["gr_min"],
                              gr_max_manual=summary["gr_max"])
        seg = _Segment(
            positions=np.asarray(b.positions, dtype=np.intp), params=seg_params,
            rw=b.rw, rsh=b.rsh, rsh_auto=bool(b.rsh_auto), tctx=b.tctx, has_rt=bool(b.has_rt),
            data=seg_data, vsh_s=pd.Series(b.vsh, index=seg_data.index),
            vsh=np.asarray(b.vsh, dtype=float), phie=np.asarray(b.phie, dtype=float), calc=calc,
            rw_quality=(str(b.rw_quality) if b.rw_quality else None),
            sw_hold=(None if b.sw_hold is None else np.asarray(b.sw_hold, dtype=float)),
            rt_sw=(None if b.rt_sw is None else np.asarray(b.rt_sw, dtype=float)),
            chain_replay=b.chain_replay,
            qv_values=(None if b.qv_values is None else np.asarray(b.qv_values, dtype=float)),
            sand_basis=b.sand_basis,
            m_values=(None if b.m_values is None else np.asarray(b.m_values, dtype=float)),
            n_values=(None if b.n_values is None else np.asarray(b.n_values, dtype=float)))
        vsh_all[seg.positions] = seg.vsh
        phie_all[seg.positions] = seg.phie
        if seg.has_rt:
            sp = seg.params
            seg.sw_base = _primary_sw_values(seg, curve_mapping, sp, seg.rw, seg.rsh, IssueLog(),
                                             rt_values=seg.rt_sw, qv_values=seg.qv_values,
                                             basis=seg.sand_basis, m_values=seg.m_values,
                                             n_values=seg.n_values)
        segments.append(seg)

    zones = [row["zone"] for row in summary.get("zones") or []]
    zone_idx: Dict[str, np.ndarray] = {}
    if zones:
        if "ZONE" not in results.columns:
            raise UncertaintyExcluded("internal: zoned summary without a ZONE column")
        labels = results["ZONE"].to_numpy()
        for z in zones:
            zone_idx[z] = np.flatnonzero(labels == z)
    return FrozenWell(key=key, name=name, base_summary=summary, zones=zones, segments=segments,
                      dz=dz, vsh=vsh_all, phie=phie_all, zone_idx=zone_idx,
                      curve_mapping=dict(curve_mapping))


def _gr_baseline(sp, theta, apply, clipped) -> Tuple[float, float]:
    """The perturbed GR baseline, never closer than ``MIN_GR_SEPARATION`` (or than the base pair)."""
    base_lo, base_hi = float(sp["gr_min_manual"]), float(sp["gr_max_manual"])
    lo = apply("gr_min", base_lo) if "gr_min" in theta else base_lo
    hi = apply("gr_max", base_hi) if "gr_max" in theta else base_hi
    gap = min(MIN_GR_SEPARATION, base_hi - base_lo)
    if hi - lo < gap:
        for name in GR_PARAMS:
            if name in theta:
                clipped[name] = True
        if "gr_max" in theta:
            hi = lo + gap
        else:
            lo = hi - gap
    return lo, hi


def _vary_porosity(seg: _Segment, mapping, theta, apply, clipped, warn):
    """``(calc, vsh series, params)`` with Vsh and porosity calculated again by the pipeline's own
    functions at the perturbed porosity points and GR baseline."""
    sp = dict(seg.params)
    if seg.phi_calc is None:
        calc = _ml_calc(PetrophysicsCalculator(seg.data), seg.data, sp)
        _compute_porosity(calc, seg.vsh_s, seg.data, mapping, sp, warn)
        seg.phi_calc = calc
        calc.base_method = calc.phie_method_used
    calc, vsh = seg.phi_calc, seg.vsh_s
    if any(k in theta for k in GR_PARAMS) and _has(mapping.get("GR", "GR"), seg.data):
        sp["gr_min_manual"], sp["gr_max_manual"] = _gr_baseline(sp, theta, apply, clipped)
        # Only the reference method: the others are comparison curves.
        sp["vsh_methods"] = [resolve_vsh_primary(sp["vsh_methods"] or ["Linear"],
                                                 sp.get("vsh_primary_method"))]
        vsh, _, _ = _compute_vsh(calc, None, seg.data, mapping, sp, warn)
    for name in ("rho_matrix", "rho_fluid", "rho_shale", "nphi_shale"):
        if name in theta:
            sp[name] = apply(name, float(sp[name]))
    if "nphi_matrix" in theta:
        sp["nphi_matrix"] = apply("nphi_matrix", float(resolve_nphi_matrix(sp)))
    _compute_porosity(calc, vsh, seg.data, mapping, sp, warn, only=calc.base_method)
    return calc, vsh, sp


def _moved_basis(seg: _Segment, phie, phit, vsh):
    """The sand basis with the new bulk values where it holds the bulk ones; the sand values of a
    laminated sample stay as the run solved them (Thomas-Stieber is not varied)."""
    basis = seg.sand_basis
    if basis is None:
        return None

    def same(a, b):
        return (a == b) | (np.isnan(a) & np.isnan(b))

    bulk = same(basis.phie, seg.phie) & same(basis.vsh, seg.vsh)
    return SandBasis(phie=np.where(bulk, phie, basis.phie), phit=np.where(bulk, phit, basis.phit),
                     vsh=np.where(bulk, vsh, basis.vsh))


def _scope_metrics(vsh, phie, sw, dz, gross, res, pay, hcpv_pay_d, hcpv_res_d, idx) -> Dict[str, float]:
    """Metrics of one scope (idx None = whole well). pay_summary does the thickness/averages."""
    if idx is None:
        ps = pay_summary(gross, res, pay, vsh, phie, sw, dz)
        # Well level: last value of the cumulative, as the pipeline reads it.
        hp = float(np.cumsum(hcpv_pay_d)[-1]) if hcpv_pay_d.size else 0.0
        hr = float(np.cumsum(hcpv_res_d)[-1]) if hcpv_res_d.size else 0.0
    else:
        ps = pay_summary(gross[idx], res[idx], pay[idx], vsh[idx], phie[idx], sw[idx], dz[idx])
        hp = float(hcpv_pay_d[idx].sum())
        hr = float(hcpv_res_d[idx].sum())
    return {"hcpv_net_pay": hp, "hcpv_net_res": hr, "net_pay": ps["net_pay"],
            "net_res": ps["net_reservoir"], "avg_phie_pay": ps["avg_phie_pay"],
            "avg_sw_pay": ps["avg_sw_pay"], "phih_pay": ps["phih_pay"]}


def evaluate(frozen: FrozenWell, theta: Dict[str, float],
             modes: Optional[Dict[str, str]] = None) -> dict:
    """One realisation. ``theta`` = {name: offset} for the varied parameters (missing = 0).

    ``modes`` ({name: "relative" | "additive"}) defaults to DEFAULT_MODES; run_monte_carlo passes
    the configured modes. Returns {"well": metrics, "zones": {zone: metrics},
    "clipped": {name: bool_any_segment_clipped}}.
    """
    mode_of = {**DEFAULT_MODES, **(modes or {})}
    theta = {k: float(v) for k, v in theta.items() if k in BOUNDS}
    clipped = {k: False for k in theta}
    porosity_varied = any(k in POROSITY_PARAMS or k in GR_PARAMS for k in theta)
    saturation_varied = porosity_varied or any(k in SATURATION_PARAMS for k in theta)
    warn = IssueLog()

    def apply(name, base):
        value, was = apply_offset(name, base, theta[name], mode_of[name])
        if np.any(was):
            clipped[name] = True
        return value

    n = len(frozen.dz)
    sw_all = np.full(n, np.nan)
    gross = np.zeros(n, dtype=bool)
    res = np.zeros(n, dtype=bool)
    pay = np.zeros(n, dtype=bool)
    vsh_all, phie_all = frozen.vsh, frozen.phie
    if porosity_varied:
        vsh_all, phie_all = vsh_all.copy(), phie_all.copy()
    for seg in frozen.segments:
        sp = seg.params
        calc, vsh_s, basis, vsh, phie = None, None, seg.sand_basis, seg.vsh, seg.phie
        if porosity_varied:
            calc, vsh_s, sp = _vary_porosity(seg, frozen.curve_mapping, theta, apply, clipped, warn)
            vsh = vsh_s.to_numpy(dtype=float)
            phie = calc.results["PHIE"].to_numpy(dtype=float)
            basis = _moved_basis(seg, phie, calc.results["PHIT"].to_numpy(dtype=float)
                                 if "PHIT" in calc.results else np.full(len(phie), np.nan), vsh)
            vsh_all[seg.positions], phie_all[seg.positions] = vsh, phie
        c_v = apply("vsh_cutoff", sp["vsh_cutoff"]) if "vsh_cutoff" in theta else sp["vsh_cutoff"]
        c_phi = apply("phi_cutoff", sp["phi_cutoff"]) if "phi_cutoff" in theta else sp["phi_cutoff"]
        c_sw = apply("sw_cutoff", sp["sw_cutoff"]) if "sw_cutoff" in theta else sp["sw_cutoff"]
        if not seg.has_rt:
            sw = np.ones(len(seg.positions))
        elif not saturation_varied:
            sw = seg.sw_base
        else:
            p2 = dict(sp)
            for nm in ("a", "m", "n"):
                if nm in theta:
                    p2[nm] = apply(nm, sp[nm])
            # Exponent curves: the same offset moves the whole curve, bounded per sample.
            m_values, n_values = seg.m_values, seg.n_values
            if "m" in theta and m_values is not None:
                m_values = apply("m", m_values)
            if "n" in theta and n_values is not None:
                n_values = apply("n", n_values)
            rw = apply("rw", seg.rw) if "rw" in theta else seg.rw
            rsh = apply("rsh", seg.rsh) if "rsh" in theta else seg.rsh
            tctx = seg.tctx
            if "temp_gradient" in theta and tctx is not None:
                tctx = with_gradient(tctx, sp, apply("temp_gradient", float(sp["temp_gradient"])),
                                     seg.data.index)
            rt_values = seg.rt_sw
            if seg.chain_replay is not None and any(
                    k in theta for k in ("rsh", "rw", "temp_gradient")):
                eff = _sw_effective_inputs(p2, rw, rsh, seg.rsh_auto, tctx, seg.data)
                rt_values = rerun_chain(seg.chain_replay, {"rsh": eff.rsh, "rw": eff.rw})
            solver = calc if calc is not None else seg.calc
            solver.sw_rows = (vsh < c_v) & (phie > c_phi)      # no metric reads Sw elsewhere
            try:
                sw = _primary_sw_values(seg, frozen.curve_mapping, p2, rw, rsh, warn,
                                        rt_values=rt_values, qv_values=seg.qv_values,
                                        basis=basis, m_values=m_values,
                                        n_values=n_values, calc=calc, vsh_s=vsh_s, tctx=tctx)
            finally:
                solver.sw_rows = None
        if seg.sw_hold is not None:
            sw = np.where(np.isfinite(seg.sw_hold), seg.sw_hold, sw)
        pos = seg.positions
        g = vsh < c_v
        r = g & (phie > c_phi)
        pay_seg = r & (sw < c_sw)
        sw_all[pos] = sw
        gross[pos], res[pos], pay[pos] = g, r, pay_seg

    with np.errstate(invalid="ignore"):
        frac = np.clip(phie_all * (1.0 - sw_all), 0.0, 1.0)
        d_pay = np.nan_to_num(np.where(pay, frac, 0.0) * frozen.dz, nan=0.0)
        d_res = np.nan_to_num(np.where(res, frac, 0.0) * frozen.dz, nan=0.0)
    args = (vsh_all, phie_all, sw_all, frozen.dz, gross, res, pay, d_pay, d_res)
    return {
        "well": _scope_metrics(*args, None),
        "zones": {z: _scope_metrics(*args, frozen.zone_idx[z]) for z in frozen.zones},
        "clipped": clipped,
    }


# ---------------------------------------------------------------------------------------------
# Aggregation and Monte Carlo
# ---------------------------------------------------------------------------------------------

def aggregate_field(well_arrays: List[Dict[str, np.ndarray]]) -> Dict[str, np.ndarray]:
    """Field vectors from per-well metric vectors (same rule as export_service.wells_summary_frame).

    Sums for HCPV and thickness; average PHIE weighted by net pay; average Sw weighted by phih_pay,
    falling back to the net pay weights in a realisation where no well has phih_pay > 0; wells
    with an undefined average (or zero weight) are skipped.
    """
    stack = {m: np.vstack([np.atleast_1d(w[m]).astype(float) for w in well_arrays]) for m in METRICS}
    out = {m: stack[m].sum(axis=0) for m in ("hcpv_net_pay", "hcpv_net_res", "net_pay",
                                              "net_res", "phih_pay")}
    net = np.nan_to_num(stack["net_pay"], nan=0.0)
    phih = np.nan_to_num(stack["phih_pay"], nan=0.0)
    use_phih = (phih > 0).any(axis=0)

    def weighted(avg, weights):
        valid = np.isfinite(avg) & (weights > 0)
        den = np.where(valid, weights, 0.0).sum(axis=0)
        num = np.where(valid, np.nan_to_num(avg) * weights, 0.0).sum(axis=0)
        with np.errstate(invalid="ignore", divide="ignore"):
            return np.where(den > 0, num / np.where(den > 0, den, 1.0), np.nan)

    out["avg_phie_pay"] = weighted(stack["avg_phie_pay"], net)
    out["avg_sw_pay"] = weighted(stack["avg_sw_pay"], np.where(use_phih[None, :], phih, net))
    return out


@dataclass
class MCResult:
    config: dict
    n: int
    seed: int
    sampling: str
    names: tuple
    offsets: np.ndarray
    wells: list
    excluded: list
    zones: dict
    values: dict
    deterministic: dict
    stats: dict
    tornado: dict
    rank_corr: dict
    clipped: dict
    warnings: list
    elapsed_s: float
    basis: dict = field(default_factory=dict)
    rw_quality: dict = field(default_factory=dict)    # well key -> sorted auto-Rw qualities
    config_hash: str = ""
    shf_pay: bool = False                 # SHF Sw held for pay in some segment
    lrlc_items: tuple = ()                # laminated-sand / mineral inputs held fixed
    ml_items: tuple = ()                  # modelled inputs held at the model's value
    lrlc_laminated: bool = False          # a laminated step is active (Rsh moves its Rt)
    well_draws: str = "shared"
    per_well: dict = field(default_factory=dict)       # well key -> names with a draw of its own
    well_offsets: dict = field(default_factory=dict)   # well key -> (n, k), only where they differ


def _scope_series(frozen_wells, per_well_zone: Dict[Tuple[int, Optional[str]], Dict[str, np.ndarray]]):
    """{(scope, metric): array} for field, wells and zones from per-(well, zone) metric arrays."""
    out: Dict[Tuple[Any, str], np.ndarray] = {}
    field_in = []
    for wi, fw in enumerate(frozen_wells):
        well = per_well_zone[(wi, None)]
        field_in.append(well)
        for m in METRICS:
            out[(fw.key, m)] = well[m]
        for z in fw.zones:
            for m in METRICS:
                out[((fw.key, z), m)] = per_well_zone[(wi, z)][m]
    for m, v in aggregate_field(field_in).items():
        out[("field", m)] = v
    return out


def _run_batch(frozen_wells, thetas: List[Dict[str, float]], modes, cancel=None, progress=None,
               clipped_out: Optional[Dict[str, np.ndarray]] = None, own=None):
    """Evaluate every theta for every well; returns per-(well, zone) metric arrays or None.

    ``own`` ({well key: thetas}) replaces ``thetas`` for the wells with draws of their own.
    """
    own = own or {}
    n = len(thetas)
    per = {}
    for wi, fw in enumerate(frozen_wells):
        for z in [None] + list(fw.zones):
            per[(wi, z)] = {m: np.full(n, np.nan) for m in METRICS}
    step = max(1, n // 100)
    for i, theta in enumerate(thetas):
        if cancel is not None and cancel():
            return None
        for wi, fw in enumerate(frozen_wells):
            r = evaluate(fw, own[fw.key][i] if fw.key in own else theta, modes)
            for m, v in r["well"].items():
                per[(wi, None)][m][i] = v
            for z, zm in r["zones"].items():
                for m, v in zm.items():
                    per[(wi, z)][m][i] = v
            if clipped_out is not None:
                for name, was in r["clipped"].items():
                    if was:
                        clipped_out[name][i] = True
        if progress is not None and ((i + 1) % step == 0 or i + 1 == n):
            progress(i + 1, n)
    return per


def run_monte_carlo(frozen_wells, cfg: UncertaintyConfig, progress=None, cancel=None,
                    excluded: Optional[list] = None) -> Optional[MCResult]:
    """Monte Carlo over the enabled distributions, single thread.

    progress(done, total) is called at most about every 1 %; cancel() is polled before each
    realisation and a cancelled run returns None. Draws are made before the loop, so results are
    bit-identical for equal (cfg, wells). ``excluded`` ([{"key","name","reason"}]) is recorded in
    the result and its warnings (wells the caller could not freeze). Raises ValueError for an
    invalid configuration or an empty well list.
    """
    t0 = time.perf_counter()
    frozen_wells = list(frozen_wells)
    curve_mn = any(seg.m_values is not None or seg.n_values is not None
                   for fw in frozen_wells for seg in fw.segments)
    errors = validate_config(cfg, curve_mn=curve_mn)
    if errors:
        raise ValueError("; ".join(errors))
    if not frozen_wells:
        raise ValueError("No wells to evaluate.")
    draws = sample_parameters(cfg)
    names = draws.names
    n = draws.offsets.shape[0]
    modes = {nm: cfg.distributions[nm].mode for nm in names}
    thetas = [dict(zip(names, row)) for row in draws.offsets.tolist()]
    clipped_flags = {nm: np.zeros(n, dtype=bool) for nm in names}
    per_well, well_offsets = {}, {}
    if cfg.well_draws != "shared":
        for fw in frozen_wells:
            header = bool(fw.segments) and header_gradient(fw.segments[0].params)
            per_well[fw.key] = tuple(nm for nm in names if cfg.is_per_well(nm, header))
            offsets = sample_well(cfg, draws, fw.key, per_well[fw.key])
            if offsets is not draws.offsets:
                well_offsets[fw.key] = offsets
    own = {key: [dict(zip(names, row)) for row in off.tolist()] for key, off in well_offsets.items()}

    per = _run_batch(frozen_wells, thetas, modes, cancel, progress, clipped_flags, own)
    if per is None:
        return None
    values = _scope_series(frozen_wells, per)

    # Deterministic column: theta = 0, the same kernel (equals each well's base summary).
    det_per = _run_batch(frozen_wells, [{}], modes)
    det_arrays = _scope_series(frozen_wells, det_per)
    deterministic = {k: float(v[0]) for k, v in det_arrays.items()}

    # Statistics; prob_zero is the share of realisations with zero net pay in the scope.
    stats_out = {}
    for (scope, metric), vec in values.items():
        stats_out[(scope, metric)] = exceedance_stats(vec, zero_mask=values[(scope, "net_pay")] == 0)

    # Tornado: one parameter at its own 10th / 90th marginal percentile, the rest at the base.
    tornado: dict = {}
    if names:
        q_low, q_high = TORNADO_QUANTILES
        t_thetas, inputs = [], {}
        for nm in names:
            lo = float(marginal_quantile(cfg.distributions[nm], q_low))
            hi = float(marginal_quantile(cfg.distributions[nm], q_high))
            inputs[nm] = (lo, hi)
            t_thetas += [{nm: lo}, {nm: hi}]
        t_per = _run_batch(frozen_wells, t_thetas, modes, cancel)
        if t_per is None:
            return None
        t_values = _scope_series(frozen_wells, t_per)
        for (scope, metric), vec in t_values.items():
            if metric not in TORNADO_METRICS:
                continue
            outputs = {nm: (float(vec[2 * j]), float(vec[2 * j + 1]), inputs[nm][0], inputs[nm][1])
                       for j, nm in enumerate(names)}
            tornado[(scope, metric)] = tornado_rows(deterministic[(scope, metric)], outputs)

    # With draws per well the field answers to the mean offset of its wells.
    field_offsets = draws.offsets if not well_offsets else np.mean(
        [well_offsets.get(fw.key, draws.offsets) for fw in frozen_wells], axis=0)
    rank_corr = {m: rank_correlations(field_offsets, names, values[("field", m)]) for m in METRICS}
    clipped = {nm: float(clipped_flags[nm].mean()) for nm in names}

    warns: List[str] = []
    for metric, label in (("hcpv_net_pay", "HCPV net pay"), ("net_pay", "Net pay")):
        msg = convergence_warning(values[("field", metric)])
        if msg:
            warns.append(f"{label}: {msg}")
    excluded = [dict(e) for e in (excluded or [])]
    for e in excluded:
        warns.append(f"Well {e.get('name', e.get('key'))} excluded: {e.get('reason', '')}")
    shf_pay = any(seg.sw_hold is not None for fw in frozen_wells for seg in fw.segments)
    lrlc_items, lrlc_laminated = lrlc_not_varied(frozen_wells)
    ml_items = ml_not_varied(frozen_wells)
    if "temp_gradient" in names:
        flat = [fw.name for fw in frozen_wells if all(seg.tctx is None for seg in fw.segments)]
        if flat:
            warns.append(NO_TEMPERATURE if len(flat) == len(frozen_wells) else
                         f"{NO_TEMPERATURE[:-1]} in {', '.join(flat)}.")
    warns.append(f"Not varied: {not_varied_text(shf_pay, lrlc_items, ml_items, names)}")
    if any(item.startswith("imputed") for item in ml_items):
        warns.append(ML_SPREAD_NOTE[0].upper() + ML_SPREAD_NOTE[1:] + ".")
    if lrlc_laminated and "rsh" in names:
        warns.append(RSH_LAMINATED_NOTE)

    return MCResult(
        config=config_to_dict(cfg), n=int(n), seed=int(cfg.seed), sampling=cfg.sampling,
        names=tuple(names), offsets=draws.offsets,
        wells=[{"key": fw.key, "name": fw.name} for fw in frozen_wells], excluded=excluded,
        zones={fw.key: list(fw.zones) for fw in frozen_wells}, values=values,
        deterministic=deterministic, stats=stats_out, tornado=tornado, rank_corr=rank_corr,
        clipped=clipped, warnings=warns, elapsed_s=time.perf_counter() - t0,
        rw_quality={fw.key: sorted({sg.rw_quality for sg in fw.segments if sg.rw_quality})
                    for fw in frozen_wells},
        shf_pay=shf_pay, lrlc_items=lrlc_items, lrlc_laminated=lrlc_laminated,
        ml_items=ml_items, well_draws=cfg.well_draws, per_well=per_well, well_offsets=well_offsets)


def well_draws_text(result) -> str:
    """How the draws of the wells relate in a result, e.g. "Independent (per well: rsh, gr_min)"."""
    kind = getattr(result, "well_draws", "shared")
    if kind == "shared":
        return "Shared"
    if kind == "correlated":
        rho = ((getattr(result, "config", None) or {}).get("well_rho"))
        kind = f"correlated, rho {rho:g}" if rho is not None else kind
    marked = [nm for nm in result.names
              if any(nm in own for own in (result.per_well or {}).values())]
    return f"{kind[0].upper()}{kind[1:]} (per well: {', '.join(marked) or 'none'})"


RW_QUALITY_TEXT = {"water_leg": "from water leg", "uniform": "uniform estimate"}


def rw_quality_text(result) -> str:
    """One line on how the auto Rw was estimated across the wells, "" when none was auto."""
    qmap = getattr(result, "rw_quality", None) or {}
    found = {q for qs in qmap.values() for q in (qs or ())}
    ordered = [q for q in RW_QUALITY_TEXT if q in found] + sorted(found - set(RW_QUALITY_TEXT))
    if not ordered:
        return ""
    return "Auto Rw: " + ", ".join(RW_QUALITY_TEXT.get(q, str(q)) for q in ordered)


# Unit shown after an additive offset; relative offsets are shown as a percentage.
PARAM_UNITS: Dict[str, str] = {
    "a": "", "m": "", "n": "", "rw": "ohm.m", "rsh": "ohm.m",
    "vsh_cutoff": "v/v", "phi_cutoff": "v/v", "sw_cutoff": "v/v",
    "rho_matrix": "g/cc", "rho_fluid": "g/cc", "rho_shale": "g/cc", "nphi_shale": "v/v",
    "nphi_matrix": "v/v", "gr_min": "API", "gr_max": "API", "temp_gradient": "°F/100 ft",
}


def format_offset(name: str, mode: Optional[str], value) -> str:
    """Signed, human-readable perturbation: "-15 %" for relative, "+0.05 v/v" for additive."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return ""
    if not np.isfinite(v):
        return ""
    mode = mode or DEFAULT_MODES.get(name, "additive")
    if mode == "relative":
        return f"{100.0 * v:+.3g} %"
    return f"{v:+.3g} {PARAM_UNITS.get(name, '')}".rstrip()
