"""Read-only database access layer for NAV matrices, funds, predictions, runs, and UI queries."""

import datetime as dt
import json
import sqlite3
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import pandas as pd


def nav_wide(con: sqlite3.Connection, fund_ids: Iterable[int] | None = None) -> pd.DataFrame:
    """Daily NAV as a dates x fund_id matrix, forward-filled over market holidays."""
    if fund_ids is not None:
        ids = [int(i) for i in fund_ids]
        if not ids:
            return pd.DataFrame()
        placeholders = ",".join("?" for _ in ids)
        query = f"SELECT fund_id, nav_date, nav FROM nav_history WHERE fund_id IN ({placeholders})"
        df = pd.read_sql(query, con, params=ids)
    else:
        df = pd.read_sql("SELECT fund_id, nav_date, nav FROM nav_history", con)
    if df.empty:
        return pd.DataFrame()
    wide = df.pivot(index="nav_date", columns="fund_id", values="nav")
    wide.index = pd.to_datetime(wide.index, format="mixed")
    wide.index.name = "nav_date"
    return wide.sort_index().ffill()


def monthly_returns(nav: pd.DataFrame, fund_ids: Iterable[int]) -> pd.DataFrame:
    """Compute month-end simple returns for the selected fund IDs."""
    cols = [int(i) for i in fund_ids]
    if nav.empty or not cols:
        return pd.DataFrame(columns=cols)
    me = nav[cols].groupby(nav.index.to_period("M")).tail(1)
    return me.pct_change().dropna(how="all")


def load_funds(con: sqlite3.Connection, include_held_out: bool = True) -> pd.DataFrame:
    """Load fund master rows from SQLite."""
    query = "SELECT * FROM funds" if include_held_out else "SELECT * FROM funds WHERE COALESCE(hold_out, 0) = 0"
    return pd.read_sql(query, con)


def benchmark_wide(con: sqlite3.Connection) -> pd.DataFrame:
    """Daily benchmark index levels as a dates x benchmark_name matrix, forward-filled."""
    df = pd.read_sql("SELECT benchmark_name, nav_date, close_value FROM benchmarks", con)
    if df.empty:
        return pd.DataFrame()
    wide = df.pivot(index="nav_date", columns="benchmark_name", values="close_value")
    wide.index = pd.to_datetime(wide.index, format="mixed")
    wide.index.name = "nav_date"
    return wide.sort_index().ffill()


def load_sip_records(con: sqlite3.Connection, fund_id: int | None = None) -> pd.DataFrame:
    """Load SIP transaction records joined with fund metadata."""
    base = """
        SELECT s.sip_id, s.fund_id, f.scheme_code, f.scheme_name,
               s.sip_date, s.amount, s.nav_at_buy, s.units,
               COALESCE(s.is_synthetic, 0) AS is_synthetic,
               COALESCE(s.flagged, 0) AS flagged, s.flag_reason
        FROM sip_records s
        JOIN funds f USING (fund_id)
    """
    if fund_id is not None:
        return pd.read_sql(base + " WHERE s.fund_id = ? ORDER BY s.sip_date DESC", con, params=[int(fund_id)])
    return pd.read_sql(base + " ORDER BY s.sip_date DESC", con)


def market_data_version(con: sqlite3.Connection) -> str:
    """Return version token for market/model tables (excludes saved portfolios and SIP ledgers)."""
    nav_row = con.execute("SELECT COALESCE(MAX(nav_date), ''), COUNT(*) FROM nav_history").fetchone()
    pred_row = con.execute("SELECT COUNT(*), COALESCE(MAX(model_version), '') FROM predictions").fetchone()
    bm_cnt = con.execute("SELECT COUNT(*) FROM benchmarks").fetchone()[0]
    feat_cnt = con.execute("SELECT COUNT(*) FROM features").fetchone()[0]
    return f"{nav_row[0]}:{nav_row[1]}:{pred_row[0]}:{pred_row[1]}:{bm_cnt}:{feat_cnt}"


def portfolio_version(con: sqlite3.Connection) -> str:
    """Return version token for saved portfolios."""
    port_row = con.execute("SELECT COUNT(*), COALESCE(MAX(portfolio_id), 0) FROM portfolios").fetchone()
    return f"{port_row[0]}:{port_row[1]}"


def sip_version(con: sqlite3.Connection) -> str:
    """Return version token for ingested SIP transaction rows."""
    sip_cnt = con.execute("SELECT COUNT(*), COALESCE(MAX(sip_id), 0) FROM sip_records").fetchone()
    return f"{sip_cnt[0]}:{sip_cnt[1]}"


def data_version(con: sqlite3.Connection) -> str:
    """Return a cache-busting version string across market data, runs, predictions, and saved portfolios."""
    run_row = con.execute("SELECT COALESCE(MAX(run_id), 0), COALESCE(MAX(started_at), '') FROM ingestion_runs").fetchone()
    return f"{market_data_version(con)}:{run_row[0]}:{run_row[1]}:{portfolio_version(con)}:{sip_version(con)}"


def model_store_stamp(store_dir: str | Path = "models") -> str:
    """Return a lightweight change token for files in the local model store."""
    base = Path(store_dir)
    if not base.exists():
        return "empty"
    parts = [f"{p.name}:{p.stat().st_mtime_ns}" for p in sorted(base.glob("*.j*"))]
    return "|".join(parts) or "empty"


def load_latest_predictions(con: sqlite3.Connection, horizon_m: int = 36) -> pd.DataFrame:
    """Load latest scored predictions for the requested horizon joined with fund metadata."""
    query = """
        SELECT f.fund_id, f.scheme_code, f.scheme_name, f.amc, f.category, f.plan,
               f.launch_date, f.expense_ratio, f.aum_cr, f.benchmark,
               COALESCE(f.data_source, 'amfi') AS data_source,
               p.asof_date, p.horizon_m, p.model_version, p.prob_outperform, p.rank
        FROM predictions p
        JOIN funds f USING (fund_id)
        WHERE p.horizon_m = ?
          AND p.asof_date = (SELECT MAX(asof_date) FROM predictions WHERE horizon_m = ?)
        ORDER BY p.rank ASC
    """
    return pd.read_sql(query, con, params=[int(horizon_m), int(horizon_m)])


def load_latest_features(con: sqlite3.Connection, offset: int = 0) -> pd.DataFrame:
    """Load latest (or prior by offset) month-end computed features joined with fund master attributes."""
    query = """
        SELECT f.fund_id, f.scheme_code, f.scheme_name, f.amc, f.category, f.plan,
               f.launch_date, COALESCE(ft.expense_ratio, f.expense_ratio) AS expense_ratio,
               f.aum_cr, f.benchmark,
               COALESCE(f.is_active, 1) AS is_active, COALESCE(f.hold_out, 0) AS hold_out,
               COALESCE(f.data_source, 'amfi') AS data_source,
               ft.asof_date, ft.ret_1m, ft.ret_3m, ft.ret_6m, ft.ret_12m, ft.ret_36m,
               ft.vol_12m, ft.mdd_12m, ft.sharpe_12m, ft.sortino_12m, ft.rank_12m_cat,
               ft.aum_log, ft.fund_age_years, ft.beta_12m, ft.alpha_12m, ft.consistency_36m, ft.sip_xirr_3y
        FROM funds f
        LEFT JOIN features ft ON ft.fund_id = f.fund_id
          AND ft.asof_date = (SELECT DISTINCT asof_date FROM features ORDER BY asof_date DESC LIMIT 1 OFFSET ?)
        ORDER BY f.scheme_name
    """
    return pd.read_sql(query, con, params=[int(offset)])


def load_fund_screener_data(
    con: sqlite3.Connection,
    horizon_m: int = 36,
    nav: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Build combined screener table with trailing 1y/3y/5y annualized returns, worst fall, Sharpe, and score."""
    funds = load_funds(con, include_held_out=True)
    if funds.empty:
        return pd.DataFrame()
    if nav is None:
        nav = nav_wide(con, funds["fund_id"].tolist())
    preds = load_latest_predictions(con, horizon_m=horizon_m)[["fund_id", "prob_outperform", "rank", "model_version"]]
    feats = pd.read_sql(
        """
        SELECT fund_id, ret_12m, ret_36m, vol_12m, mdd_12m, sharpe_12m, sortino_12m,
               rank_12m_cat, fund_age_years, beta_12m, alpha_12m, consistency_36m, sip_xirr_3y
        FROM features
        WHERE asof_date = (SELECT MAX(asof_date) FROM features)
        """,
        con,
    )

    records = []
    for _, frow in funds.iterrows():
        fid = int(frow["fund_id"])
        s = nav[fid].dropna() if not nav.empty and fid in nav.columns else pd.Series(dtype=float)
        if len(s) >= 2:
            days = max(1, (s.index[-1] - s.index[0]).days)
            years_hist = days / 365.25
        else:
            years_hist = 0.0

        def _ann_ret(n_days: int, yrs: float, series: pd.Series = s) -> float | None:
            if len(series) <= n_days:
                return None
            ratio = float(series.iloc[-1] / series.iloc[-1 - n_days])
            return ratio ** (1.0 / yrs) - 1.0 if ratio > 0 else None

        r1 = _ann_ret(252, 1.0)
        r3 = _ann_ret(756, 3.0)
        r5 = _ann_ret(1260, 5.0)
        tail_5y = s.iloc[-1260:] if len(s) >= 20 else s
        if len(tail_5y) >= 20:
            worst_fall = float((tail_5y / tail_5y.cummax() - 1.0).min())
        else:
            worst_fall = None

        records.append(
            {
                "fund_id": fid,
                "ret_1y_ann": r1,
                "ret_3y_ann": r3,
                "ret_5y_ann": r5,
                "worst_fall_5y": worst_fall,
                "history_years": years_hist,
            }
        )

    perf_df = pd.DataFrame(records)
    out = funds.merge(perf_df, on="fund_id", how="left").merge(feats, on="fund_id", how="left").merge(preds, on="fund_id", how="left")
    out["short_history"] = (out["history_years"] < 3.0) | out["prob_outperform"].isna()
    return out


def load_pipeline_status(con: sqlite3.Connection) -> dict[str, Any]:
    """Return latest NAV freshness, row counts by table, recent ingestion_runs, and quality flags."""
    max_nav_date = con.execute("SELECT MAX(nav_date) FROM nav_history").fetchone()[0]
    days_stale = None
    if max_nav_date:
        days_stale = (dt.date.today() - dt.date.fromisoformat(str(max_nav_date)[:10])).days

    counts = {
        "NAV history": con.execute("SELECT COUNT(*) FROM nav_history").fetchone()[0],
        "SIP records": con.execute("SELECT COUNT(*) FROM sip_records").fetchone()[0],
        "Fund details": con.execute("SELECT COUNT(*) FROM funds").fetchone()[0],
        "Benchmarks": con.execute("SELECT COUNT(*) FROM benchmarks").fetchone()[0],
        "Features": con.execute("SELECT COUNT(*) FROM features").fetchone()[0],
        "Predictions": con.execute("SELECT COUNT(*) FROM predictions").fetchone()[0],
    }
    runs = pd.read_sql(
        """
        SELECT run_id, source, started_at, rows_read, rows_added, rows_rejected,
               status, COALESCE(duration_s, 0.0) AS duration_s,
               COALESCE(warnings_count, 0) AS warnings_count, checks_json
        FROM ingestion_runs
        ORDER BY run_id DESC
        LIMIT 25
        """,
        con,
    )
    flags = pd.read_sql(
        "SELECT flag_id, run_id, scheme_code, ref_date, rule, severity, action_taken, detail FROM quality_flags ORDER BY flag_id DESC LIMIT 50",
        con,
    )
    rejects = pd.read_sql(
        "SELECT scheme_code, nav_date, nav, rule, run_id FROM rejects ORDER BY rowid DESC LIMIT 50",
        con,
    )
    latest_checks = {}
    if not runs.empty and runs["checks_json"].dropna().any():
        raw_json = runs["checks_json"].dropna().iloc[0]
        latest_checks = json.loads(raw_json)
    sources = {r[0] for r in con.execute("SELECT DISTINCT COALESCE(data_source, 'amfi') FROM funds").fetchall()}
    has_synthetic_sips = con.execute("SELECT COUNT(*) FROM sip_records WHERE COALESCE(is_synthetic, 0) = 1").fetchone()[0] > 0
    return {
        "max_nav_date": max_nav_date,
        "days_stale": days_stale,
        "counts": counts,
        "runs": runs,
        "flags": flags,
        "rejects": rejects,
        "latest_checks": latest_checks,
        "is_synthetic_funds": "synthetic" in sources,
        "has_synthetic_sips": has_synthetic_sips,
    }


def load_model_runs(horizon_m: int = 36, store_dir: str | Path = "models") -> list[dict[str, Any]]:
    """Load recorded model evaluation runs for a horizon from the local model store."""
    hist = Path(store_dir) / f"runs_h{horizon_m}.jsonl"
    if not hist.exists():
        return []
    runs = []
    for line in hist.read_text(encoding="utf-8").splitlines():
        if line.strip():
            runs.append(json.loads(line))
    return runs


def load_champion_meta(horizon_m: int = 36, store_dir: str | Path = "models") -> dict[str, Any] | None:
    """Load metadata JSON for the active champion model at the requested horizon."""
    champ = Path(store_dir) / f"champion_h{horizon_m}.json"
    if not champ.exists():
        return None
    return json.loads(champ.read_text(encoding="utf-8"))


def load_macro_sip_inflows(con: sqlite3.Connection) -> pd.DataFrame:
    """Load monthly AMFI industry-wide SIP inflow statistics ordered newest first."""
    return pd.read_sql(
        """
        SELECT month, sip_inflow_crore, active_sip_accounts_crore,
               new_sip_accounts_lakh, sip_aum_lakh_crore, yoy_growth_pct
        FROM macro_sip_inflows
        ORDER BY month DESC
        """,
        con,
    )
