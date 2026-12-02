"""Shared session state, version-keyed cached data loaders, and navigation helpers."""

from __future__ import annotations

from typing import Any

import joblib
import numpy as np
import pandas as pd
import streamlit as st

from bluestock import data, db, ingest, optimise, predict, simulate

OBJECTIVE_MAP = {
    "Best return for risk": "max_sharpe",
    "Best return for the risk": "max_sharpe",
    "Lowest risk": "min_variance",
    "Target return": "target_return",
}


def go_to(page_name: str) -> None:
    """Switch active page in session state."""
    st.session_state["active_page"] = page_name
    st.rerun()


@st.cache_resource
def ensure_db_ready(db_path: str) -> bool:
    """Guarantee SQLite schema and column migrations exist once per database path."""
    con = db.connect(db_path)
    try:
        db.init_db(con)
        return True
    finally:
        con.close()


def get_data_version(db_path: str) -> str:
    """Fetch current DB full data version token (pipeline status / runs / counts)."""
    ensure_db_ready(db_path)
    con = db.connect(db_path)
    try:
        return data.data_version(con)
    finally:
        con.close()


def get_market_version(db_path: str) -> str:
    """Fetch version token covering NAV, benchmarks, features, and predictions only."""
    ensure_db_ready(db_path)
    con = db.connect(db_path)
    try:
        return data.market_data_version(con)
    finally:
        con.close()


def get_portfolio_version(db_path: str) -> str:
    """Fetch version token for saved portfolios only."""
    ensure_db_ready(db_path)
    con = db.connect(db_path)
    try:
        return data.portfolio_version(con)
    finally:
        con.close()


def get_sip_version(db_path: str) -> str:
    """Fetch version token for ingested SIP rows only."""
    ensure_db_ready(db_path)
    con = db.connect(db_path)
    try:
        return data.sip_version(con)
    finally:
        con.close()


@st.cache_data(show_spinner=False)
def get_pipeline_status(db_path: str, version: str) -> dict[str, Any]:
    con = db.connect(db_path)
    try:
        return data.load_pipeline_status(con)
    finally:
        con.close()


@st.cache_data(show_spinner=False)
def get_screener_df(db_path: str, version: str, horizon_m: int = 36) -> pd.DataFrame:
    nav = get_nav_matrix(db_path, version)
    con = db.connect(db_path)
    try:
        return data.load_fund_screener_data(con, horizon_m=horizon_m, nav=nav)
    finally:
        con.close()


@st.cache_data(show_spinner=False)
def get_predictions_df(db_path: str, version: str, horizon_m: int = 36) -> pd.DataFrame:
    con = db.connect(db_path)
    try:
        return data.load_latest_predictions(con, horizon_m=horizon_m)
    finally:
        con.close()


@st.cache_data(show_spinner=False)
def get_features_df(db_path: str, version: str, offset: int = 0) -> pd.DataFrame:
    con = db.connect(db_path)
    try:
        return data.load_latest_features(con, offset=offset)
    finally:
        con.close()


@st.cache_data(show_spinner=False)
def get_nav_matrix(db_path: str, version: str) -> pd.DataFrame:
    con = db.connect(db_path)
    try:
        return data.nav_wide(con)
    finally:
        con.close()


@st.cache_data(show_spinner=False)
def get_benchmark_matrix(db_path: str, version: str) -> pd.DataFrame:
    con = db.connect(db_path)
    try:
        return data.benchmark_wide(con)
    finally:
        con.close()


@st.cache_data(show_spinner=False)
def get_sip_records(db_path: str, version: str, fund_id: int | None = None) -> pd.DataFrame:
    con = db.connect(db_path)
    try:
        return data.load_sip_records(con, fund_id=fund_id)
    finally:
        con.close()


@st.cache_data(show_spinner=False)
def get_macro_sip_df(db_path: str, version: str) -> pd.DataFrame:
    con = db.connect(db_path)
    try:
        return data.load_macro_sip_inflows(con)
    finally:
        con.close()


@st.cache_data(show_spinner=False)
def get_saved_portfolios(db_path: str, version: str) -> pd.DataFrame:
    con = db.connect(db_path)
    try:
        return optimise.list_portfolios(con)
    finally:
        con.close()


@st.cache_data(show_spinner=False)
def get_champion_and_runs(horizon_m: int = 36, store_stamp: str = "") -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    _ = store_stamp
    return data.load_champion_meta(horizon_m), data.load_model_runs(horizon_m)


def compute_fund_drivers_for_row(fund_id: int, horizon_m: int = 36, db_path: str = "data/bluestock.db", version: str = "") -> list[dict[str, Any]]:
    """Load champion model and compute feature perturbation drivers for one fund."""
    champ = data.load_champion_meta(horizon_m)
    if not champ:
        return []
    feats = get_features_df(db_path, version)
    row = feats[feats["fund_id"] == int(fund_id)]
    if row.empty:
        return []
    try:
        model = joblib.load(champ["model_path"])
        return predict.explain_fund_drivers(model, row.iloc[[0]], champ.get("feature_stats"))
    except (OSError, KeyError, ValueError):
        return []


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
) -> dict[str, Any]:
    """Run shrinkage input estimation, constrained SLSQP, equal-weight comparison, and frontier."""
    nav = get_nav_matrix(db_path, version)
    R_df = data.monthly_returns(nav, fund_ids).tail(lookback_y * 12).dropna()
    if len(R_df) < 6:
        raise ValueError("Selected funds have fewer than 6 overlapping monthly return observations.")
    R = R_df.values
    mu, cov = optimise.estimate_inputs(R, shrink_mu=shrink_mu, cov_method=cov_method)
    w, info = optimise.optimise(mu, cov, objective=objective, rf=rf, w_min=w_min, w_max=w_max, target=target)
    w_eq, _eq_info = optimise.equal_weight_stats(mu, cov, rf=rf)
    min_w, min_info = optimise.optimise(mu, cov, objective="min_variance", rf=rf, w_min=w_min, w_max=w_max)
    port_m = optimise.portfolio_metrics(w, R, mu, cov, rf=rf)
    eq_m = optimise.portfolio_metrics(w_eq, R, mu, cov, rf=rf)
    frontier = optimise.efficient_frontier(mu, cov, rf=rf, w_min=w_min, w_max=w_max, n_points=24)
    cloud = optimise.sample_random_portfolios(mu, cov, rf=rf, w_min=w_min, w_max=w_max, n_samples=350)
    return {
        "fund_ids": list(fund_ids),
        "weights": w,
        "eq_weights": w_eq,
        "min_weights": min_w,
        "info": info,
        "eq_metrics": eq_m,
        "opt_metrics": port_m,
        "min_info": min_info,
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
    sig = (
        tuple(int(f) for f in fund_ids),
        int(ss["builder_lookback_y"]),
        str(ss["builder_cov_method"]),
        round(float(ss["builder_w_min"]), 4),
        round(float(ss["builder_w_max"]), 4),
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
) -> tuple[dict[str, Any], str, str | None]:
    """Cached Monte Carlo path simulation and percentile/risk summary."""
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
    )
    sim_sum = simulate.summarise(paths, goal=float(goal), v0=float(v0), sip=float(sip))
    return sim_sum, used_method, warn_msg


def trigger_live_nav_refresh(db_path: str, horizon: int = 36) -> dict[str, Any]:
    """Delegate live AMFI NAV fetch, incremental benchmarks, and all-horizon scoring to nightly_job."""
    from scripts.nightly_job import run_nightly

    return run_nightly(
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
    con = db.connect(db_path)
    try:
        db.init_db(con)
        return ingest.load_nav(con, df, source=filename, require_master=require_master)
    finally:
        con.close()


def ingest_sip_upload(db_path: str, csv_bytes: bytes, source_name: str = "sip_upload") -> dict[str, Any]:
    """Read, validate (Q2/Q3/Q8/Q10/Q11), and ingest uploaded real SIP transactions."""
    df = ingest.read_sip_bytes(csv_bytes)
    con = db.connect(db_path)
    try:
        db.init_db(con)
        return ingest.load_sip(con, df, source=source_name, is_synthetic=False)
    finally:
        con.close()


def save_portfolio_for_ui(
    db_path: str,
    name: str,
    fund_ids: list[int],
    weights: list[float] | np.ndarray,
    params: dict[str, Any] | None = None,
) -> int:
    """Save a portfolio via the persistence layer cleanly."""
    con = db.connect(db_path)
    try:
        return optimise.save_portfolio(con, name, fund_ids, weights, params)
    finally:
        con.close()


def load_portfolio_for_ui(db_path: str, portfolio_id: int) -> dict[str, Any]:
    """Load a saved portfolio and compute metrics against current lookback return matrix."""
    con = db.connect(db_path)
    try:
        return optimise.load_portfolio(con, portfolio_id)
    finally:
        con.close()


def init_session_state(cfg, db_path: str, version: str) -> None:
    """Seed st.session_state defaults so all 12 screens share selections and settings smoothly."""
    ss = st.session_state
    ss.setdefault("active_page", "Overview")
    ss.setdefault("picks_horizon", 36)
    ss.setdefault("risk_free_rate", float(cfg.risk_free_rate))
    ss.setdefault("builder_lookback_y", 5)
    ss.setdefault("builder_cov_method", "ledoit_wolf")
    ss.setdefault("builder_objective", "Best return for risk")
    ss.setdefault("builder_w_max", float(cfg.optimiser["w_max"]))
    ss.setdefault("builder_w_min", float(cfg.optimiser["w_min"]))
    ss.setdefault("builder_target_ret", 0.12)
    ss.setdefault("sim_v0", 840000.0)
    ss.setdefault("sim_sip", 15000.0)
    ss.setdefault("sim_goal", 2000000.0)
    ss.setdefault("sim_months", int(cfg.simulation["months"]))
    ss.setdefault("sim_n_paths", int(cfg.simulation["n_paths"]))
    ss.setdefault("sim_seed", int(cfg.simulation["seed"]))
    ss.setdefault("sim_method", "bootstrap")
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
