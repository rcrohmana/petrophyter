"""The pyrite "set to zero" count does not depend on the last digit of the solve."""
import numpy as np



def test_counts_through_the_real_solve():
    from modules.lrlc import pyrite
    kw = dict(rho_f=1.0, u_fluid=0.4, rho_ma=2.65, pef_ma=1.8, rho_py=5.0, pef_py=17.0,
              rho_sh=2.5, pef_sh=3.0, pef_max=20.0, neg_tol=0.01, vpyr_max=0.5)
    # Forward model of clean rock with pyrite volumes 0 (rounding), -0.005 (within the
    # tolerance) and 0.03.
    phi = 0.2
    rows = []
    for v in (0.0, 0.0, 0.0, -0.005, 0.03):
        vma = 1.0 - phi - v
        rhob = phi * 1.0 + vma * 2.65 + v * 5.0
        u = phi * 0.4 + vma * 1.8 * 2.65 + v * 17.0 * 5.0
        rows.append((rhob, u / rhob))
    rhob, pef = map(np.array, zip(*rows))
    # Push the zero samples a hair below zero either way: the count must not move.
    for nudge in (0.0, 1e-15, -1e-15):
        out = pyrite.solve_volumes(rhob + nudge, pef, np.zeros(5), **kw)
        assert out.counts["rounded_zero"] == 1 and out.counts["negative"] == 0
        assert (out.vpyr[:4] >= 0.0).all() and (out.vpyr[:4] < 1e-12).all()
        assert abs(out.vpyr[4] - 0.03) < 1e-9



def test_zero_pyrite_samples_come_out_exactly_zero_on_either_side():
    """Zero-pyrite samples land a hair above or below zero depending on the processor; both
    are zero, so the count of samples the correction leaves unchanged does not move."""
    from modules.lrlc.pyrite import pyrite_rt, solve_volumes
    rng = np.random.default_rng(7)
    phi = rng.uniform(0.05, 0.35, 400)
    kw = dict(rho_f=1.0, u_fluid=0.4, rho_ma=2.65, pef_ma=1.81, rho_py=5.0, pef_py=17.0,
              rho_sh=2.5, pef_sh=3.4)
    rhob = phi * kw["rho_f"] + (1 - phi) * kw["rho_ma"]
    pef = (phi * kw["u_fluid"] + (1 - phi) * kw["pef_ma"] * kw["rho_ma"]) / rhob
    vol = solve_volumes(rhob, pef, np.zeros(400), pef_max=20.0, neg_tol=0.01, vpyr_max=0.3, **kw)
    assert np.all(vol.vpyr == 0.0) and vol.counts["rounded_zero"] == 0
    counts = pyrite_rt(np.full(400, 10.0), vol.vpyr, 1.0, 0.5, 0.5, 0.9)[2]
    assert counts["identity"] == 400
