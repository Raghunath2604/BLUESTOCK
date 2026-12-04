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


def test_risk_parity_category_caps_diversification_and_edge_guards():
    # Diagonal covariance with distinct volatilities (5%, 10%, 20%, 40%)
    vols = np.array([0.05, 0.10, 0.20, 0.40])
    cov = np.diag(vols**2)
    mu = np.array([0.08, 0.10, 0.12, 0.15])

    w_iv, iv_info = optimise.optimise(mu, cov, objective="inverse_volatility", w_min=0.05, w_max=0.60)
    assert iv_info["solved"] is True
    assert w_iv[0] > w_iv[1] > w_iv[2] > w_iv[3]

    w_rp, rp_info = optimise.optimise(mu, cov, objective="risk_parity", w_min=0.05, w_max=0.60)
    assert rp_info["solved"] is True
    div_rp = optimise.diversification_analysis(w_rp, cov, categories=["Debt", "Hybrid", "Large", "Small"])
    rc = np.asarray(div_rp["risk_contributions"])
    assert rc.sum() == pytest.approx(1.0, abs=1e-6)
    assert div_rp["diversification_ratio"] >= 1.0 - 1e-6
    # Unconstrained ERC equalises risk contributions toward 0.25 each
    w_rp_free, _ = optimise.optimise(mu, cov, objective="risk_parity", w_min=0.01, w_max=0.95)
    div_free = optimise.diversification_analysis(w_rp_free, cov)
    assert np.allclose(div_free["risk_contributions"], 0.25, atol=0.01)

    # Category cap enforcement & infeasibility error
    cats = ["Large Cap", "Large Cap", "Mid Cap", "Mid Cap"]
    w_capped, cap_info = optimise.optimise(
        mu,
        cov,
        objective="max_sharpe",
        w_min=0.05,
        w_max=0.45,
        categories=cats,
        max_category_weight=0.55,
    )
    assert cap_info["solved"] is True
    div_cap = optimise.diversification_analysis(w_capped, cov, categories=cats)
    assert div_cap["category_weights"]["Large Cap"] <= 0.55 + 1e-5
    assert div_cap["category_weights"]["Mid Cap"] <= 0.55 + 1e-5
    assert div_cap["effective_n"] == pytest.approx(1.0 / div_cap["hhi"], rel=1e-3)

    with pytest.raises(ValueError, match="Category cap"):
        optimise.optimise(mu, cov, w_min=0.05, w_max=0.45, categories=cats, max_category_weight=0.40)

    # Turnover, cost, benchmark comparison & assumptions note
    costs = optimise.turnover_and_cost_analysis(
        target_weights=np.array([0.40, 0.30, 0.20, 0.10]),
        current_weights=np.array([0.25, 0.25, 0.25, 0.25]),
        expense_ratios=[0.5, 0.7, 1.0, 1.5],
        exit_loads=[1.0, 1.0, 1.0, 1.0],
    )
    assert costs["one_way_turnover"] == pytest.approx(0.20, abs=1e-4)
    assert costs["estimated_exit_load_pct"] == pytest.approx(0.20, abs=1e-3)
    assert costs["ter_delta_pct"] < 0.0

    rng = np.random.default_rng(19)
    bm_r = rng.normal(0.009, 0.035, 36)
    p_r = 0.9 * bm_r + rng.normal(0.001, 0.01, 36)
    bm_cmp = optimise.benchmark_comparison(bm_r, p_r, rf=0.065)
    assert bm_cmp is not None and bm_cmp["corr"] > 0.7 and bm_cmp["beta"] > 0.5
    notes = optimise.covariance_assumptions_note(n_obs=24, n_funds=4, cov_method="ledoit_wolf")
    assert notes["obs_per_fund"] == 6.0 and len(notes["limitations"]) >= 3

    # Invalid return matrix / shape / weight order guards
    with pytest.raises(ValueError):
        optimise.estimate_inputs(np.array([0.01, 0.02]))
    with pytest.raises(ValueError):
        optimise.optimise(mu, cov[:3, :3])
    with pytest.raises(ValueError):
        optimise.optimise(mu, cov, w_min=0.50, w_max=0.20)

