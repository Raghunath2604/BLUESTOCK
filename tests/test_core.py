import numpy as np
import pandas as pd
import pytest

from bluestock import db, features, ingest, labels, optimise, simulate, sip, train


def synth_nav(n=1200, k=6, seed=0):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2020-01-01", periods=n)
    return pd.DataFrame(100 * np.cumprod(1 + rng.normal(4e-4, 0.01, (n, k)), axis=0), index=idx, columns=range(1, k + 1))

def funds_df(k=6):
    return pd.DataFrame({"fund_id": range(1, k + 1), "category": ["a"] * 3 + ["b"] * (k - 3), "expense_ratio": 1.0,
                         "aum_cr": 1000.0, "launch_date": "2015-01-01"})

def test_features_have_no_lookahead():
    nav = synth_nav(); full = features.build_features(nav, funds_df())
    t = full["asof_date"].iloc[-60]
    cut = features.build_features(nav.loc[:t], funds_df())
    a = full[full.asof_date == t].set_index("fund_id").drop(columns="asof_date").sort_index()
    b = cut[cut.asof_date == t].set_index("fund_id").drop(columns="asof_date").sort_index()
    pd.testing.assert_frame_equal(a, b)

@pytest.mark.parametrize("h", [12, 24])
def test_walk_forward_embargo(h):
    dates = pd.date_range("2015-01-31", periods=120, freq="ME")
    for tr, te in train.walk_forward_splits(dates, 5, 12, h):
        gap_months = (te.min().year - tr.max().year) * 12 + te.min().month - tr.max().month
        assert gap_months >= h

def test_optimiser_respects_constraints():
    rng = np.random.default_rng(1); R = rng.normal(0.01, 0.04, (60, 5))
    mu, cov = optimise.estimate_inputs(R)
    for obj in ("max_sharpe", "min_variance"):
        w, info = optimise.optimise(mu, cov, obj, w_min=0.05, w_max=0.45)
        assert abs(w.sum() - 1) < 1e-6 and (w >= 0.05 - 1e-6).all() and (w <= 0.45 + 1e-6).all()
    w_eq = np.ones(5) / 5
    assert info["vol"] <= np.sqrt(w_eq @ cov @ w_eq) + 1e-9

def test_sip_closed_form_and_inverse():
    c, r, y = 10000, 0.12, 10
    i = (1 + r) ** (1 / 12) - 1; n = 12 * y
    assert sip.future_value(c, r, y) == pytest.approx(c * ((1 + i) ** n - 1) / i * (1 + i))
    assert sip.future_value(sip.required_sip(2e6, r, y, 0.05), r, y, 0.05) == pytest.approx(2e6)
    dts = pd.date_range("2024-01-01", periods=14, freq="MS")
    # Constant daily compounding at 12% nominal annual -> real-NAV SIP XIRR matches ~12%
    nav_s = pd.Series(100.0 * (1.12 ** ((dts - dts[0]).days / 365.25)), index=dts)
    sum_df, sched_df = sip.historical_sip_backtest(nav_s, monthly_amount=10000.0, horizons_y=(1,))
    assert len(sum_df) == 1 and int(sum_df.iloc[0]["months"]) == 12
    assert sum_df.iloc[0]["xirr"] == pytest.approx(0.12, abs=1e-3)
    assert len(sched_df) == 12

def test_simulation_percentiles_and_zero_return_case():
    R = np.zeros((60, 3)); v = simulate.simulate_paths(R, np.ones(3) / 3, 100000, 5000, months=24, n_paths=50)
    assert v[:, -1] == pytest.approx(100000 + 5000 * 24)
    R = np.random.default_rng(2).normal(0.01, 0.04, (60, 3))
    s = simulate.summarise(simulate.simulate_paths(R, np.ones(3) / 3, 1e5, 5e3, n_paths=2000), goal=5e5, v0=1e5, sip=5e3)
    assert (s["p5"] <= s["p50"]).all() and (s["p50"] <= s["p95"]).all() and 0 <= s["prob_goal"] <= 1

def test_ingestion_is_idempotent():
    con = db.connect(":memory:"); db.init_db(con)
    df = pd.DataFrame({"scheme_code": ["1", "1", "2", "2"], "scheme_name": ["A", "A", "B", "B"],
                       "nav": [10.0, 10.0, -1.0, 12.0], "nav_date": pd.to_datetime(["2026-01-02"] * 2 + ["2026-01-02", "2026-01-03"])})
    r1 = ingest.load_nav(con, df); r2 = ingest.load_nav(con, df)
    assert r1["added"] == 2 and r1["rejected"] == 2 and r2["added"] == 0

def test_labels_missing_until_horizon_complete():
    nav = synth_nav(); y = labels.build_labels(nav, funds_df(), horizon=12)
    last_me = features.month_end_index(nav)[-1]
    assert y["asof_date"].max() <= features.month_end_index(nav)[-13] and last_me not in set(y["asof_date"])
    assert set(y["label"].unique()) <= {0, 1}


def test_data_access_and_metrics_core(tmp_path):
    from bluestock import data, metrics

    assert metrics.sharpe([0.01, 0.02, 0.015, 0.012]) > 0
    assert metrics.sharpe([0.01, 0.01, 0.01]) == 0.0

    db_file = tmp_path / "core_data.db"
    con = db.connect(db_file)
    try:
        db.init_db(con)
        fm = pd.DataFrame(
            [
                {"scheme_code": "101", "scheme_name": "Fund Alpha", "amc": "AMC1", "category": "Flexi cap", "plan": "Direct", "launch_date": "2018-01-01", "expense_ratio": 0.6, "aum_cr": 1500.0, "benchmark": "NIFTY 500"},
                {"scheme_code": "102", "scheme_name": "Fund Beta", "amc": "AMC1", "category": "Flexi cap", "plan": "Direct", "launch_date": "2018-01-01", "expense_ratio": 0.8, "aum_cr": 1200.0, "benchmark": "NIFTY 500"},
            ]
        )
        ingest.load_fund_master(con, fm)
        idx = pd.bdate_range("2020-01-01", periods=900)
        nav_rows = pd.concat(
            [
                pd.DataFrame({"scheme_code": c, "scheme_name": nm, "nav": 100.0 + i * 0.05 + pd.Series(range(len(idx))) * 0.03, "nav_date": idx})
                for i, (c, nm) in enumerate([("101", "Fund Alpha"), ("102", "Fund Beta")])
            ],
            ignore_index=True,
        )
        ingest.load_nav(con, nav_rows, source="unit_test", today="2027-01-01", require_master=True)
        ingest.load_benchmarks(con, pd.DataFrame({"benchmark_name": "NIFTY 500", "nav_date": idx, "close_value": 10000.0 + pd.Series(range(len(idx))) * 2.0}))
        ingest.load_sip(con, pd.DataFrame([{"scheme_code": "101", "sip_date": "2023-06-05", "amount": 5000.0, "nav_at_buy": 120.0, "units": round(5000.0 / 120.0, 4)}]), today="2027-01-01")

        funds_tbl = data.load_funds(con)
        nav_mat = data.nav_wide(con, funds_tbl["fund_id"].tolist())
        bm_mat = data.benchmark_wide(con)
        ret_m = data.monthly_returns(nav_mat, funds_tbl["fund_id"].tolist())
        feat_df = features.build_features(nav_mat, funds_tbl, benchmarks=bm_mat)
        lbl_df = labels.build_labels(nav_mat, funds_tbl, horizon=12)
        assert features.save_features(con, feat_df) == len(feat_df)
        assert labels.save_labels(con, lbl_df) == len(lbl_df)
        assert not bm_mat.empty and not ret_m.empty
        assert len(data.load_sip_records(con, fund_id=int(funds_tbl.iloc[0]["fund_id"]))) == 1
        latest_f = data.load_latest_features(con)
        assert len(latest_f) == 2
        assert {"aum_log", "expense_ratio", "ret_12m", "vol_12m"}.issubset(latest_f.columns)
        scr = data.load_fund_screener_data(con, horizon_m=12, nav=nav_mat)
        assert len(scr) == 2
        st_info = data.load_pipeline_status(con)
        assert st_info["counts"]["Fund details"] == 2
        assert ingest.load_macro_sip_inflows(
            con,
            pd.DataFrame([{"month": "2026-11", "sip_inflow_crore": 25000.0, "active_sip_accounts_crore": 9.8, "new_sip_accounts_lakh": 60.0, "sip_aum_lakh_crore": 13.5, "yoy_growth_pct": 42.0}]),
        ) == 1
        assert len(data.load_macro_sip_inflows(con)) == 1
        assert db.check_integrity(con) == []
    finally:
        con.close()


def test_config_env_overrides_and_architecture_boundaries(tmp_path, monkeypatch):
    import pathlib
    import re

    from bluestock.config import load_config

    env_file = tmp_path / ".env"
    env_file.write_text(
        "BLUESTOCK_DB_PATH=tmp_from_dotenv.db\nBLUESTOCK_MODEL_DIR=custom_models\nBLUESTOCK_LOG_LEVEL=DEBUG\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("BLUESTOCK_DB_PATH", "tmp_from_env.db")
    monkeypatch.setenv("BLUESTOCK_RISK_FREE_RATE", "0.072")
    monkeypatch.delenv("BLUESTOCK_MODEL_DIR", raising=False)
    monkeypatch.delenv("BLUESTOCK_LOG_LEVEL", raising=False)

    cfg = load_config("config.yaml", env_file=env_file)
    assert cfg.db_path == "tmp_from_env.db"
    assert cfg.risk_free_rate == pytest.approx(0.072)
    assert cfg.model_dir == "custom_models"
    assert cfg.log_level == "DEBUG"

    monkeypatch.setenv("BLUESTOCK_RISK_FREE_RATE", "0.95")
    with pytest.raises(ValueError, match="BLUESTOCK_RISK_FREE_RATE"):
        load_config("config.yaml", env_file=env_file)

    for p in pathlib.Path("app").rglob("*.py"):
        txt = p.read_text(encoding="utf-8")
        assert not re.search(r"\bfrom scripts\b|\bimport scripts\b", txt), f"UI layer imports CLI scripts in {p}"
        assert not re.search(r"\bsqlite3\b|\bread_sql\b|\.execute\(", txt), f"UI layer runs SQL directly in {p}"


def test_financial_metrics_formulas_and_edge_cases(tmp_path):
    from bluestock import data, db, ingest, metrics

    # 1. Exact calendar-date CAGR even on sparse/holiday-gapped business-day series
    dates = pd.bdate_range("2022-01-03", "2026-01-05")
    start_dt = dates[0]
    days_elapsed = (dates - start_dt).days.to_numpy(dtype=float)
    nav_12pct = pd.Series(100.0 * (1.12 ** (days_elapsed / metrics.CALENDAR_DAYS_PER_YEAR)), index=dates)
    cagr_3y = metrics.cagr(nav_12pct, years=3)
    assert cagr_3y == pytest.approx(0.12, rel=1e-3)
    assert metrics.cagr(nav_12pct, years=5) is None
    assert metrics.cagr(nav_12pct.iloc[:1]) is None

    # 2. Volatility, Sharpe, Sortino, and Calmar edge guards
    assert metrics.annualized_volatility([0.01]) == 0.0
    assert metrics.sharpe([0.005, 0.005, 0.005], rf=0.065, periods=12) == 0.0
    assert metrics.sortino([0.02, 0.03, 0.04], rf=0.06, periods=12) == 0.0
    assert metrics.calmar(nav_12pct, years=3) == 0.0  # monotonic -> 0 drawdown -> safe 0.0

    # Series with an explicit drawdown so Calmar == CAGR / |MDD|
    dip_vals = nav_12pct.to_numpy(dtype=float).copy()
    dip_vals[len(dip_vals) // 2] *= 0.80
    dip_nav = pd.Series(dip_vals, index=dates)
    expected_calmar = metrics.cagr(dip_nav, years=3) / abs(
        metrics.max_drawdown(metrics.slice_calendar_window(dip_nav, months=36).to_numpy(dtype=float))
    )
    assert metrics.calmar(dip_nav, years=3) == pytest.approx(expected_calmar, rel=1e-6)

    # 3. CAPM Beta/Alpha & Tracking Error / Information Ratio
    rng = np.random.default_rng(7)
    r_idx = pd.bdate_range("2025-01-01", periods=60)
    rf = 0.065
    bm_r = pd.Series(rng.normal(0.0005, 0.01, size=len(r_idx)), index=r_idx)
    rf_daily = rf / metrics.TRADING_DAYS_PER_YEAR
    fund_r = pd.Series(rf_daily + 1.5 * (bm_r - rf_daily), index=r_idx)

    beta, alpha = metrics.capm_beta_alpha(fund_r, bm_r, rf=rf, periods=metrics.TRADING_DAYS_PER_YEAR)
    assert beta == pytest.approx(1.5, rel=1e-6)
    assert alpha == pytest.approx(0.0, abs=1e-9)
    assert metrics.capm_beta_alpha(fund_r.iloc[:10], bm_r.iloc[:10]) == (None, None)
    flat_bm = pd.Series(0.0002, index=r_idx)
    assert metrics.capm_beta_alpha(fund_r, flat_bm) == (None, None)

    te, ir = metrics.tracking_error_and_info_ratio(fund_r, bm_r, periods=metrics.TRADING_DAYS_PER_YEAR)
    assert te is not None and te > 0.0 and ir is not None
    te_zero, ir_zero = metrics.tracking_error_and_info_ratio(bm_r, bm_r)
    assert te_zero == 0.0 and ir_zero is None

    # 4. Rolling risk-return & fund_risk_summary
    bm_nav = pd.Series(1000.0 * (1.09 ** (days_elapsed / metrics.CALENDAR_DAYS_PER_YEAR)), index=dates)
    roll = metrics.rolling_risk_return(dip_nav, bm_nav, window_months=12, rf=0.065)
    assert not roll.empty
    assert {"asof_date", "fund_roll_ret", "fund_roll_vol", "fund_roll_sharpe", "fund_roll_mdd", "excess_roll_ret"} <= set(roll.columns)

    summary = metrics.fund_risk_summary(dip_nav, bm_nav, rf=0.065)
    assert summary["ret_3y"] is not None
    assert summary["calmar_3y"] == pytest.approx(expected_calmar, rel=1e-6)
    assert summary["bm_ret_3y"] == pytest.approx(0.09, rel=1e-3)

    # 5. Screener integration emits calendar-based calmar_3y and returns
    con = db.connect(tmp_path / "metrics_screener.db")
    db.init_db(con)
    nav_df = pd.DataFrame(
        {
            "scheme_code": ["F100"] * len(dates),
            "scheme_name": ["Calendar Edge Fund - Direct - Growth"] * len(dates),
            "amc": ["Edge AMC"] * len(dates),
            "category": ["Flexi Cap"] * len(dates),
            "plan": ["Direct"] * len(dates),
            "option": ["Growth"] * len(dates),
            "nav_date": dates,
            "nav": dip_nav.to_numpy(dtype=float),
        }
    )
    ingest.load_nav(con, nav_df)
    screener = data.load_fund_screener_data(con)
    con.close()
    assert len(screener) == 1
    assert "calmar_3y" in screener.columns
    assert screener.loc[0, "ret_3y_ann"] == pytest.approx(summary["ret_3y"], rel=1e-6)
    assert screener.loc[0, "calmar_3y"] == pytest.approx(summary["calmar_3y"], rel=1e-6)

