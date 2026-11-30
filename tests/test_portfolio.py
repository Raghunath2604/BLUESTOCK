import numpy as np
import pytest

from bluestock import db, ingest, optimise, simulate


def test_efficient_frontier_monotone_and_dominates_current_mix():
    rng = np.random.default_rng(10)
    R = rng.normal(0.01, 0.04, (60, 5))
    mu, cov = optimise.estimate_inputs(R)
    frontier = optimise.efficient_frontier(mu, cov, rf=0.065, w_min=0.05, w_max=0.45, n_points=15)
    assert len(frontier) >= 5
    # Frontier return is monotonically non-decreasing; volatility stays non-decreasing along upper branch
    assert np.all(np.diff(frontier["ret"].to_numpy()) >= -1e-7)
    assert np.all(np.diff(frontier["vol"].to_numpy()) >= -1e-5)

    # Current equal-weight mix must lie on or below the frontier (higher or equal vol at same return)
    _, eq_info = optimise.equal_weight_stats(mu, cov, rf=0.065)
    _, same_ret_info = optimise.optimise(
        mu, cov, objective="target_return", rf=0.065, w_min=0.05, w_max=0.45, target=eq_info["ret"]
    )
    assert eq_info["vol"] >= same_ret_info["vol"] - 1e-6

    # Random portfolios lie on or below the frontier
    cloud = optimise.sample_random_portfolios(mu, cov, rf=0.065, w_min=0.05, w_max=0.45, n_samples=50)
    assert not cloud.empty
    assert (cloud["ret"] <= frontier["ret"].max() + 1e-5).all()


def test_parametric_simulation_and_short_window_fallback():
    rng = np.random.default_rng(3)
    R_short = rng.normal(0.01, 0.04, (8, 3))
    w = np.ones(3) / 3
    v, used_method, warning = simulate.simulate_with_fallback(R_short, w, 100000, 10000, months=24, n_paths=1000, method="bootstrap")
    assert used_method == "parametric" and warning is not None
    s = simulate.summarise(v, goal=400000, v0=100000, sip=10000)
    assert np.all(s["p5"] <= s["p25"]) and np.all(s["p25"] <= s["p50"])
    assert np.all(s["p50"] <= s["p75"]) and np.all(s["p75"] <= s["p95"])
    assert s["cvar95"] >= s["var95"] - 1e-6
    assert 0.0 <= s["prob_goal"] <= 1.0


def test_portfolio_save_and_reload_roundtrip():
    con = db.connect(":memory:")
    db.init_db(con)
    for code, name in [("F1", "Fund One"), ("F2", "Fund Two"), ("F3", "Fund Three")]:
        ingest.load_fund_master(
            con,
            ingest.pd.DataFrame([{"scheme_code": code, "scheme_name": name, "category": "Flexi cap", "launch_date": "2015-01-01"}]),
        )
    fids = [r[0] for r in con.execute("SELECT fund_id FROM funds ORDER BY fund_id").fetchall()]
    weights = [0.40, 0.35, 0.25]
    pid = optimise.save_portfolio(con, "Growth mix", fids, weights, {"w_max": 0.45, "lookback_y": 5})
    loaded = optimise.load_portfolio(con, pid)
    assert loaded["name"] == "Growth mix"
    assert loaded["params"]["w_max"] == 0.45
    assert loaded["weights_df"]["weight"].sum() == pytest.approx(1.0)
    assert len(optimise.list_portfolios(con)) == 1
