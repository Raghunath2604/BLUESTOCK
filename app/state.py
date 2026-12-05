"""Shared session state, version-keyed cached data loaders, and navigation helpers."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import streamlit as st

from bluestock import data, db, explain, ingest, optimise, pipeline, predict, simulate

OBJECTIVE_MAP = {
    "Best return for risk": "max_sharpe",
    "Best return for the risk": "max_sharpe",
    "Lowest risk": "min_variance",
    "Target return": "target_return",
    "Risk parity (ERC)": "risk_parity",
    "Inverse volatility": "inverse_volatility",
}

PAGE_ALIASES: dict[str, str] = {
    "Overview": "Executive Dashboard",
    "Fund explorer": "Mutual Fund Explorer",
    "Fund detail": "Fund Risk Analysis",
    "Model picks": "ML Prediction Center",
    "Portfolio builder": "Portfolio Builder",
    "Optimiser": "Portfolio Optimizer",
    "Simulator": "Monte Carlo Simulator",
    "SIP planner": "SIP Planner",
    "Model health": "Model Performance",
    "Data pipeline": "Data Quality Monitor",
    "Reports": "Reports and Exports",
    "Settings": "Application Settings",
}


def go_to(page_name: str) -> None:
    """Switch active page in session state, normalizing legacy route aliases."""
    st.session_state["active_page"] = PAGE_ALIASES.get(page_name, page_name)
    st.rerun()


def _with_db(db_path: str, fn: Callable[[Any], Any], *, ensure_init: bool = False) -> Any:
    """Open a database connection cleanly, run callback `fn(con)`, and close reliably."""
    con = db.connect(db_path)
    try:
        if ensure_init:
            db.init_db(con)
        return fn(con)
    finally:
        con.close()


@st.cache_resource
def ensure_db_ready(db_path: str) -> bool:
    """Guarantee SQLite schema and column migrations exist once per database path."""
    return bool(_with_db(db_path, lambda con: True, ensure_init=True))


def get_data_version(db_path: str) -> str:
    """Fetch current DB full data version token (pipeline status / runs / counts)."""
    ensure_db_ready(db_path)
    return _with_db(db_path, data.data_version)


def get_market_version(db_path: str) -> str:
    """Fetch version token covering NAV, benchmarks, features, and predictions only."""
    ensure_db_ready(db_path)
    return _with_db(db_path, data.market_data_version)


def get_portfolio_version(db_path: str) -> str:
    """Fetch version token for saved portfolios only."""
    ensure_db_ready(db_path)
    return _with_db(db_path, data.portfolio_version)


def get_sip_version(db_path: str) -> str:
    """Fetch version token for ingested SIP rows only."""
    ensure_db_ready(db_path)
    return _with_db(db_path, data.sip_version)


@st.cache_data(show_spinner=False)
def get_pipeline_status(db_path: str, version: str) -> dict[str, Any]:
    return _with_db(db_path, data.load_pipeline_status)


@st.cache_data(show_spinner=False)
def get_screener_df(db_path: str, version: str, horizon_m: int = 36) -> pd.DataFrame:
    nav = get_nav_matrix(db_path, version)
    return _with_db(db_path, lambda con: data.load_fund_screener_data(con, horizon_m=horizon_m, nav=nav))


@st.cache_data(show_spinner=False)
def get_predictions_df(db_path: str, version: str, horizon_m: int = 36) -> pd.DataFrame:
    return _with_db(db_path, lambda con: data.load_latest_predictions(con, horizon_m=horizon_m))


@st.cache_data(show_spinner=False)
def get_features_df(db_path: str, version: str, offset: int = 0) -> pd.DataFrame:
    return _with_db(db_path, lambda con: data.load_latest_features(con, offset=offset))


@st.cache_data(show_spinner=False)
def get_nav_matrix(db_path: str, version: str) -> pd.DataFrame:
    return _with_db(db_path, data.nav_wide)


@st.cache_data(show_spinner=False)
def get_benchmark_matrix(db_path: str, version: str) -> pd.DataFrame:
    return _with_db(db_path, data.benchmark_wide)


@st.cache_data(show_spinner=False)
def get_sip_records(db_path: str, version: str, fund_id: int | None = None) -> pd.DataFrame:
    return _with_db(db_path, lambda con: data.load_sip_records(con, fund_id=fund_id))


@st.cache_data(show_spinner=False)
def get_macro_sip_df(db_path: str, version: str) -> pd.DataFrame:
    return _with_db(db_path, data.load_macro_sip_inflows)


@st.cache_data(show_spinner=False)
def get_data_quality_report(db_path: str, version: str) -> dict[str, Any]:
    return _with_db(db_path, data.load_data_quality_report)


@st.cache_data(show_spinner=False)
def get_saved_portfolios(db_path: str, version: str) -> pd.DataFrame:
    return _with_db(db_path, optimise.list_portfolios)


@st.cache_data(show_spinner=False)
def get_champion_and_runs(horizon_m: int = 36, store_stamp: str = "") -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    _ = store_stamp
    return data.load_champion_meta(horizon_m), data.load_model_runs(horizon_m)


@st.cache_resource
def _load_champion_model_cached(model_path: str, mtime_ns: int):
    _ = mtime_ns
    model = joblib.load(model_path)
    predict._force_single_job(model)
    return model


@st.cache_data(show_spinner=False)
def compute_fund_drivers_for_row(fund_id: int, horizon_m: int = 36, db_path: str = "data/bluestock.db", version: str = "") -> list[dict[str, Any]]:
    """Load champion model and compute feature perturbation drivers for one fund."""
    champ = data.load_champion_meta(horizon_m)
    if not champ or not champ.get("model_path"):
        return []
    m_path = Path(str(champ["model_path"]))
    if not m_path.exists():
        return []
    feats = get_features_df(db_path, version)
    row = feats[feats["fund_id"] == int(fund_id)]
    if row.empty:
        return []
    try:
        model = _load_champion_model_cached(str(m_path), m_path.stat().st_mtime_ns)
        return predict.explain_fund_drivers(model, row.iloc[[0]], champ.get("feature_stats"))
    except (OSError, KeyError, ValueError):
        return []


def build_fund_explanation_for_ui(
    fund_row: dict[str, Any] | pd.Series,
    risk_summary: dict[str, Any] | None,
    horizon_m: int,
    db_path: str,
    version: str,
) -> dict[str, Any]:
    """Assemble structured explainability bundle for one fund without leaking DB access into UI."""
    fid = int(fund_row["fund_id"])
    drivers = compute_fund_drivers_for_row(fid, horizon_m=horizon_m, db_path=db_path, version=version)
    champ = data.load_champion_meta(horizon_m)
    return explain.explain_fund(fund_row, risk_summary=risk_summary, drivers=drivers, champ_meta=champ)


def build_portfolio_explanation_for_ui(
    weights,
    names: list[str],
    categories: list[str] | None,
    opt_result: dict[str, Any],
) -> dict[str, Any]:
    """Assemble diversification verdict, weakness flags, stress tests, and assumptions for a portfolio."""
    return explain.explain_portfolio(weights=weights, names=names, categories=categories, opt_result=opt_result)


def run_optimise_for_selection(
    db_path: str,
    version: str,
    fund_ids: list[int],
    lookback_y: int,
    cov_method: str,
    w_min: float,
    w_max: float,
    rf: float,
    shrink_mu: float,
    objective: str = "max_sharpe",
    target: float | None = None,
    max_category_weight: float | None = None,
) -> dict[str, Any]:
    """Run shrinkage estimation, constrained optimisation, risk parity, diversification, and benchmark comparison."""
    nav = get_nav_matrix(db_path, version)
    R_df = data.monthly_returns(nav, fund_ids).tail(lookback_y * 12).dropna()
    if len(R_df) < 6:
        raise ValueError("Selected funds have fewer than 6 overlapping monthly return observations.")
    R = R_df.values
    ordered_fids = [int(c) for c in R_df.columns]

    screener = get_screener_df(db_path, version, 36)
    meta_idx = screener.set_index("fund_id") if not screener.empty else pd.DataFrame()
    categories = [str(meta_idx.at[fid, "category"] or "Uncategorised") if fid in meta_idx.index else "Uncategorised" for fid in ordered_fids]
    exp_ratios = [float(meta_idx.at[fid, "expense_ratio"]) if fid in meta_idx.index and pd.notna(meta_idx.at[fid, "expense_ratio"]) else 0.0 for fid in ordered_fids]
    exit_loads = [float(meta_idx.at[fid, "exit_load_pct"]) if fid in meta_idx.index and "exit_load_pct" in meta_idx.columns and pd.notna(meta_idx.at[fid, "exit_load_pct"]) else 0.0 for fid in ordered_fids]

    cat_cap = float(max_category_weight) if max_category_weight is not None and float(max_category_weight) < 0.999 else None

    mu, cov = optimise.estimate_inputs(R, shrink_mu=shrink_mu, cov_method=cov_method)
    w, info = optimise.optimise(
        mu,
        cov,
        objective=objective,
        rf=rf,
        w_min=w_min,
        w_max=w_max,
        target=target,
        categories=categories,
        max_category_weight=cat_cap,
    )
    w_eq, _eq_info = optimise.equal_weight_stats(mu, cov, rf=rf)
    min_w, min_info = optimise.optimise(
        mu,
        cov,
        objective="min_variance",
        rf=rf,
        w_min=w_min,
        w_max=w_max,
        categories=categories,
        max_category_weight=cat_cap,
    )
    rp_w, rp_info = optimise.optimise(
        mu,
        cov,
        objective="risk_parity",
        rf=rf,
        w_min=w_min,
        w_max=w_max,
        categories=categories,
        max_category_weight=cat_cap,
    )
    port_m = optimise.portfolio_metrics(w, R, mu, cov, rf=rf)
    eq_m = optimise.portfolio_metrics(w_eq, R, mu, cov, rf=rf)
    min_m = optimise.portfolio_metrics(min_w, R, mu, cov, rf=rf)
    rp_m = optimise.portfolio_metrics(rp_w, R, mu, cov, rf=rf)

    div_opt = optimise.diversification_analysis(w, cov, categories=categories)
    div_eq = optimise.diversification_analysis(w_eq, cov, categories=categories)
    div_rp = optimise.diversification_analysis(rp_w, cov, categories=categories)
    cost_info = optimise.turnover_and_cost_analysis(w, current_weights=w_eq, expense_ratios=exp_ratios, exit_loads=exit_loads)

    bm_df = get_benchmark_matrix(db_path, version)
    bm_comp = None
    bm_label = "NIFTY 500"
    if not bm_df.empty:
        bm_col = "NIFTY 500" if "NIFTY 500" in bm_df.columns else bm_df.columns[0]
        bm_label = str(bm_col)
        b_s = bm_df[bm_col].dropna()
        b_me = b_s.groupby(b_s.index.to_period("M")).tail(1).pct_change().dropna()
        b_me.index = b_me.index.to_period("M")
        p_ser = pd.Series(R @ w, index=R_df.index.to_period("M"))
        bm_comp = optimise.benchmark_comparison(b_me, p_ser, rf=rf)

    frontier = optimise.efficient_frontier(
        mu,
        cov,
        rf=rf,
        w_min=w_min,
        w_max=w_max,
        n_points=24,
        categories=categories,
        max_category_weight=cat_cap,
    )
    cloud = optimise.sample_random_portfolios(
        mu,
        cov,
        rf=rf,
        w_min=w_min,
        w_max=w_max,
        n_samples=350,
        categories=categories,
        max_category_weight=cat_cap,
    )
    return {
        "fund_ids": ordered_fids,
        "categories": categories,
        "weights": w,
        "eq_weights": w_eq,
        "min_weights": min_w,
        "rp_weights": rp_w,
        "info": info,
        "eq_metrics": eq_m,
        "opt_metrics": port_m,
        "min_metrics": min_m,
        "rp_metrics": rp_m,
        "min_info": min_info,
        "rp_info": rp_info,
        "diversification": div_opt,
        "eq_diversification": div_eq,
        "rp_diversification": div_rp,
        "cost_analysis": cost_info,
        "benchmark_label": bm_label,
        "benchmark_comp": bm_comp,
        "cov_notes": optimise.covariance_assumptions_note(len(R_df), len(ordered_fids), cov_method),
        "frontier": frontier,
        "cloud": cloud,
        "monthly_returns": R,
        "mu": mu,
        "cov": cov,
    }


def get_or_run_optimisation(
    cfg,
    db_path: str,
    version: str,
    fund_ids: list[int],
    objective_label: str | None = None,
    target: float | None = None,
) -> dict[str, Any]:
    """Return cached optimisation matching the full current constraint signature, or recompute."""
    ss = st.session_state
    obj_lbl = objective_label or ss.get("builder_objective", "Best return for risk")
    obj_code = OBJECTIVE_MAP.get(obj_lbl, "max_sharpe")
    tgt_val = float(target if target is not None else ss.get("builder_target_ret", 0.12))
    cat_max = float(ss.get("builder_cat_max", 1.0))
    sig = (
        tuple(int(f) for f in fund_ids),
        int(ss["builder_lookback_y"]),
        str(ss["builder_cov_method"]),
        round(float(ss["builder_w_min"]), 4),
        round(float(ss["builder_w_max"]), 4),
        round(cat_max, 4),
        round(float(ss["risk_free_rate"]), 4),
        round(float(cfg.optimiser["shrink_mu"]), 4),
        obj_code,
        round(tgt_val, 4) if obj_code == "target_return" else None,
        version,
    )
    cached = ss.get("last_optimisation")
    if cached and cached.get("cache_sig") == sig:
        return cached
    opt = run_optimise_for_selection(
        db_path,
        version,
        list(fund_ids),
        int(ss["builder_lookback_y"]),
        str(ss["builder_cov_method"]),
        float(ss["builder_w_min"]),
        float(ss["builder_w_max"]),
        float(ss["risk_free_rate"]),
        float(cfg.optimiser["shrink_mu"]),
        objective=obj_code,
        target=tgt_val if obj_code == "target_return" else None,
        max_category_weight=cat_max,
    )
    opt["objective_label"] = obj_lbl
    opt["cache_sig"] = sig
    ss["last_optimisation"] = opt
    return opt


@st.cache_data(show_spinner=False)
def get_cached_simulation(
    returns_bytes: bytes,
    returns_shape: tuple[int, int],
    weights_tuple: tuple[float, ...],
    v0: float,
    sip: float,
    goal: float,
    months: int,
    n_paths: int,
    seed: int,
    method: str,
    step_up: float = 0.0,
    scenario: str = "base",
    inflation: float = 0.0,
) -> tuple[dict[str, Any], str, str | None]:
    """Cached Monte Carlo path simulation with step-up, market scenario, and inflation-adjusted odds."""
    r_mat = np.frombuffer(returns_bytes, dtype=np.float64).reshape(returns_shape)
    w_arr = np.asarray(weights_tuple, dtype=float)
    paths, used_method, warn_msg = simulate.simulate_with_fallback(
        r_mat,
        w_arr,
        float(v0),
        float(sip),
        months=int(months),
        n_paths=int(n_paths),
        seed=int(seed),
        method=str(method),
        step_up=float(step_up),
        scenario=str(scenario),
    )
    sim_sum = simulate.summarise(
        paths,
        goal=float(goal),
        v0=float(v0),
        sip=float(sip),
        step_up=float(step_up),
        inflation=float(inflation),
    )
    return sim_sum, used_method, warn_msg


@st.cache_data(show_spinner=False)
def get_cached_scenario_comparison(
    returns_bytes: bytes,
    returns_shape: tuple[int, int],
    weights_tuple: tuple[float, ...],
    v0: float,
    sip: float,
    goal: float,
    months: int,
    seed: int,
    method: str,
    step_up: float = 0.0,
    inflation: float = 0.0,
) -> list[dict[str, Any]]:
    """Cached Base / Bull / Bear / Crash scenario matrix under matched assumptions."""
    r_mat = np.frombuffer(returns_bytes, dtype=np.float64).reshape(returns_shape)
    w_arr = np.asarray(weights_tuple, dtype=float)
    return simulate.simulate_scenarios(
        r_mat,
        w_arr,
        v0=float(v0),
        sip=float(sip),
        months=int(months),
        n_paths=2500,
        seed=int(seed),
        method=str(method),
        step_up=float(step_up),
        inflation=float(inflation),
        goal=float(goal),
    )


def trigger_live_nav_refresh(db_path: str, horizon: int = 36) -> dict[str, Any]:
    """Delegate live AMFI NAV fetch, incremental benchmarks, and all-horizon scoring to core pipeline."""
    return pipeline.run_nightly_refresh(
        db_path=db_path,
        fetch_live=True,
        horizon=horizon,
        auto_score=True,
        all_horizons=True,
        fetch_benchmarks=True,
    )


def ingest_nav_upload(db_path: str, raw_bytes: bytes, filename: str = "nav_upload.csv", require_master: bool = True) -> dict[str, Any]:
    """Read, validate (Q1-Q9), and ingest an uploaded AMFI TXT or NAV CSV file."""
    df = ingest.read_nav_bytes(raw_bytes, filename=filename)
    return _with_db(db_path, lambda con: ingest.load_nav(con, df, source=filename, require_master=require_master), ensure_init=True)


def ingest_sip_upload(db_path: str, csv_bytes: bytes, source_name: str = "sip_upload") -> dict[str, Any]:
    """Read, validate (Q2/Q3/Q8/Q10/Q11), and ingest uploaded real SIP transactions."""
    df = ingest.read_sip_bytes(csv_bytes)
    return _with_db(db_path, lambda con: ingest.load_sip(con, df, source=source_name, is_synthetic=False), ensure_init=True)


def save_portfolio_for_ui(
    db_path: str,
    name: str,
    fund_ids: list[int],
    weights: list[float] | np.ndarray,
    params: dict[str, Any] | None = None,
) -> int:
    """Save a portfolio via the persistence layer cleanly."""
    return int(_with_db(db_path, lambda con: optimise.save_portfolio(con, name, fund_ids, weights, params)))


def load_portfolio_for_ui(db_path: str, portfolio_id: int) -> dict[str, Any]:
    """Load a saved portfolio and compute metrics against current lookback return matrix."""
    return _with_db(db_path, lambda con: optimise.load_portfolio(con, portfolio_id))


def init_session_state(cfg, db_path: str, version: str) -> None:
    """Seed st.session_state defaults so all 16 screens share selections and settings smoothly."""
    ss = st.session_state
    ss.setdefault("active_page", "Executive Dashboard")
    ss.setdefault("picks_horizon", 36)
    ss.setdefault("risk_free_rate", float(cfg.risk_free_rate))
    ss.setdefault("builder_lookback_y", 5)
    ss.setdefault("builder_cov_method", "ledoit_wolf")
    ss.setdefault("builder_objective", "Best return for risk")
    ss.setdefault("builder_w_max", float(cfg.optimiser["w_max"]))
    ss.setdefault("builder_w_min", float(cfg.optimiser["w_min"]))
    ss.setdefault("builder_cat_max", 1.0)
    ss.setdefault("builder_target_ret", 0.12)
    ss.setdefault("sim_v0", 840000.0)
    ss.setdefault("sim_sip", 15000.0)
    ss.setdefault("sim_goal", 2000000.0)
    ss.setdefault("sim_months", int(cfg.simulation["months"]))
    ss.setdefault("sim_n_paths", int(cfg.simulation["n_paths"]))
    ss.setdefault("sim_seed", int(cfg.simulation["seed"]))
    ss.setdefault("sim_method", "bootstrap")
    ss.setdefault("sim_step_up", 0.0)
    ss.setdefault("sim_inflation", 0.06)
    ss.setdefault("sim_scenario", "base")
    ss.setdefault("currency_style", "lakh_crore")
    ss.setdefault("direct_first", True)
    ss.setdefault("warn_short_history", True)
    ss.setdefault("compare_fund_ids", [])

    preds = get_predictions_df(db_path, version, 36)
    if "selected_fund_id" not in ss or ss["selected_fund_id"] is None:
        if not preds.empty:
            ss["selected_fund_id"] = int(preds.iloc[0]["fund_id"])
        else:
            screener = get_screener_df(db_path, version, 36)
            ss["selected_fund_id"] = int(screener.iloc[0]["fund_id"]) if not screener.empty else None

    if "portfolio_fund_ids" not in ss or not ss["portfolio_fund_ids"]:
        if not preds.empty:
            # Pick top 4 scored funds across distinct categories where possible
            chosen = []
            seen_cats = set()
            for _, r in preds.iterrows():
                if r["category"] not in seen_cats:
                    chosen.append(int(r["fund_id"]))
                    seen_cats.add(r["category"])
                if len(chosen) == 4:
                    break
            if len(chosen) < 4:
                for _, r in preds.iterrows():
                    if int(r["fund_id"]) not in chosen:
                        chosen.append(int(r["fund_id"]))
                    if len(chosen) == 4:
                        break
            ss["portfolio_fund_ids"] = chosen
        else:
            ss["portfolio_fund_ids"] = []
