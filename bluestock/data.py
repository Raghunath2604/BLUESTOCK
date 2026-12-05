"""Read-only database access layer for NAV matrices, funds, predictions, runs, and UI queries."""

import datetime as dt
import json
import sqlite3
import threading
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from . import db, metrics

_MEM_CACHE_LOCK = threading.Lock()
_NAV_MEM_CACHE: dict[tuple[str, str], pd.DataFrame] = {}
_DQ_MEM_CACHE: dict[tuple[str, str, int], dict[str, Any]] = {}


def _db_file_id(con: sqlite3.Connection) -> str | None:
    """Return resolved on-disk database path for safe process caching, or None for in-memory DBs."""
    try:
        rows = con.execute("PRAGMA database_list").fetchall()
    except sqlite3.Error:
        return None
    for _, name, filename in rows:
        if name == "main":
            f = str(filename or "").strip()
            return f if f else None
    return None


def _nav_cache_version(con: sqlite3.Connection) -> str:
    """Internal version key including fund master counts for strict in-process cache invalidation."""
    fund_row = con.execute("SELECT COUNT(*), COALESCE(SUM(is_active), 0), COALESCE(SUM(hold_out), 0) FROM funds").fetchone()
    return f"{market_data_version(con)}:{fund_row[0]}:{fund_row[1]}:{fund_row[2]}"


def nav_wide(con: sqlite3.Connection, fund_ids: Iterable[int] | None = None) -> pd.DataFrame:
    """Daily NAV as a dates x fund_id matrix, forward-filled over market holidays."""
    db_file = _db_file_id(con)
    ver = _nav_cache_version(con) if db_file is not None else None
    if fund_ids is None and db_file is not None and ver is not None:
        with _MEM_CACHE_LOCK:
            hit = _NAV_MEM_CACHE.get((db_file, ver))
        if hit is not None:
            return hit.copy(deep=False)

    if fund_ids is not None:
        ids = [int(i) for i in fund_ids]
        if not ids:
            return pd.DataFrame()
        if db_file is not None and ver is not None:
            with _MEM_CACHE_LOCK:
                hit = _NAV_MEM_CACHE.get((db_file, ver))
            if hit is not None:
                avail = [i for i in ids if i in hit.columns]
                return hit[avail].dropna(how="all") if avail else pd.DataFrame()
        placeholders = ",".join("?" for _ in ids)
        rows = con.execute(f"SELECT fund_id, nav_date, nav FROM nav_history WHERE fund_id IN ({placeholders})", ids).fetchall()
    else:
        rows = con.execute("SELECT fund_id, nav_date, nav FROM nav_history").fetchall()

    if not rows:
        return pd.DataFrame()

    raw_dts = [str(r[1]) for r in rows]
    u_dts = sorted(set(raw_dts))
    dt_map = {d: i for i, d in enumerate(u_dts)}
    u_fids = sorted({int(r[0]) for r in rows})
    fid_map = {f: i for i, f in enumerate(u_fids)}

    mat = np.full((len(u_dts), len(u_fids)), np.nan, dtype=np.float64)
    for fid_val, dt_val, nav_val in rows:
        mat[dt_map[str(dt_val)], fid_map[int(fid_val)]] = float(nav_val)

    try:
        idx = pd.to_datetime(u_dts, format="%Y-%m-%d")
    except ValueError:
        idx = pd.to_datetime(u_dts, format="mixed")
    wide = pd.DataFrame(mat, index=idx, columns=u_fids)
    wide.index.name = "nav_date"
    if not wide.index.is_monotonic_increasing:
        wide = wide.sort_index()
    wide = wide.ffill()

    if fund_ids is None and db_file is not None and ver is not None:
        with _MEM_CACHE_LOCK:
            if len(_NAV_MEM_CACHE) >= 4:
                _NAV_MEM_CACHE.clear()
            _NAV_MEM_CACHE[(db_file, ver)] = wide
        return wide.copy(deep=False)
    return wide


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
               p.asof_date, p.horizon_m, p.model_version, p.prob_outperform, p.rank,
               p.prob_std, p.prob_low, p.prob_high, p.confidence_label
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
    preds_all = load_latest_predictions(con, horizon_m=horizon_m)
    if not preds_all.empty and preds_all["fund_id"].duplicated().any():
        # If multiple model versions share the latest asof_date, prefer the highest rank/latest version rows
        preds_all = preds_all.sort_values(["model_version", "rank"], ascending=[False, True]).drop_duplicates(
            subset=["fund_id"], keep="first"
        )
    preds = preds_all[
        ["fund_id", "prob_outperform", "rank", "model_version", "prob_low", "prob_high", "confidence_label"]
    ]
    feats = pd.read_sql(
        """
        SELECT fund_id, ret_12m, ret_36m, vol_12m, mdd_12m, sharpe_12m, sortino_12m,
               rank_12m_cat, fund_age_years, beta_12m, alpha_12m, consistency_36m, sip_xirr_3y
        FROM features
        WHERE asof_date = (SELECT MAX(asof_date) FROM features)
        """,
        con,
    ).drop_duplicates(subset=["fund_id"], keep="first")

    if not nav.empty and not nav.index.is_monotonic_increasing:
        nav = nav.sort_index()

    def _fast_cagr(
        dts_arr: pd.DatetimeIndex,
        vals_arr: np.ndarray,
        end_ts: pd.Timestamp,
        end_v: float,
        years: int,
    ) -> tuple[float | None, int | None]:
        target_dt = end_ts - pd.DateOffset(years=years)
        if dts_arr[0] > target_dt:
            return None, None
        pos = max(0, int(dts_arr.searchsorted(target_dt, side="right")) - 1)
        delta = (end_ts - dts_arr[pos]).days
        if delta < 1 or vals_arr[pos] <= 0.0:
            return None, pos
        return float((end_v / float(vals_arr[pos])) ** (metrics.CALENDAR_DAYS_PER_YEAR / delta) - 1.0), pos

    records = []
    for frow_id in funds["fund_id"].astype(int).tolist():
        if nav.empty or frow_id not in nav.columns:
            records.append(
                {
                    "fund_id": frow_id,
                    "ret_1y_ann": None,
                    "ret_3y_ann": None,
                    "ret_5y_ann": None,
                    "worst_fall_5y": None,
                    "calmar_3y": None,
                    "history_years": 0.0,
                }
            )
            continue

        arr = nav[frow_id].to_numpy(dtype=np.float64)
        mask = np.isfinite(arr) & (arr > 0.0)
        if not mask.any():
            records.append(
                {
                    "fund_id": frow_id,
                    "ret_1y_ann": None,
                    "ret_3y_ann": None,
                    "ret_5y_ann": None,
                    "worst_fall_5y": None,
                    "calmar_3y": None,
                    "history_years": 0.0,
                }
            )
            continue

        vals = arr[mask]
        dts = nav.index[mask]
        if len(vals) >= 2:
            end_dt = dts[-1]
            end_val = float(vals[-1])
            years_hist = max(1, int((end_dt - dts[0]).days)) / metrics.CALENDAR_DAYS_PER_YEAR

            r1, _ = _fast_cagr(dts, vals, end_dt, end_val, 1)
            r3, pos3 = _fast_cagr(dts, vals, end_dt, end_val, 3)
            r5, _ = _fast_cagr(dts, vals, end_dt, end_val, 5)

            target_5y = end_dt - pd.DateOffset(months=60)
            pos_5y = 0 if dts[0] >= target_5y else max(0, int(dts.searchsorted(target_5y, side="right")) - 1)
            v_5y = vals[pos_5y:]
            worst_fall = metrics.max_drawdown(v_5y) if len(v_5y) >= 2 else None

            if r3 is not None and pos3 is not None:
                mdd_3y = abs(metrics.max_drawdown(vals[pos3:]))
                calmar_3y = 0.0 if mdd_3y <= 1e-12 else float(r3 / mdd_3y)
            else:
                calmar_3y = None
        else:
            years_hist = 0.0
            r1 = r3 = r5 = worst_fall = calmar_3y = None

        records.append(
            {
                "fund_id": frow_id,
                "ret_1y_ann": r1,
                "ret_3y_ann": r3,
                "ret_5y_ann": r5,
                "worst_fall_5y": worst_fall,
                "calmar_3y": calmar_3y,
                "history_years": years_hist,
            }
        )

    perf_df = pd.DataFrame(records)
    out = funds.merge(perf_df, on="fund_id", how="left").merge(feats, on="fund_id", how="left").merge(preds, on="fund_id", how="left")
    out = out.drop_duplicates(subset=["fund_id"], keep="first")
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


def load_data_quality_report(con: sqlite3.Connection, stale_days: int = 5) -> dict[str, Any]:
    """Compute automated completeness, freshness, foreign-key integrity, and scheme anomaly audit."""
    db_file = _db_file_id(con)
    ver = f"{data_version(con)}:{stale_days}" if db_file is not None else None
    if db_file is not None and ver is not None:
        with _MEM_CACHE_LOCK:
            hit = _DQ_MEM_CACHE.get((db_file, ver, stale_days))
        if hit is not None:
            return {**hit, "issues_df": hit["issues_df"].copy()}

    max_nav_date = con.execute("SELECT MAX(nav_date) FROM nav_history").fetchone()[0]
    funds_df = pd.read_sql(
        """
        SELECT fund_id, scheme_code, scheme_name, amc, category, plan,
               launch_date, expense_ratio, aum_cr, benchmark,
               COALESCE(is_active, 1) AS is_active,
               COALESCE(hold_out, 0) AS hold_out
        FROM funds
        ORDER BY scheme_name
        """,
        con,
    )
    nav_agg = pd.read_sql(
        "SELECT fund_id, MAX(nav_date) AS last_nav_date, COUNT(*) AS nav_rows FROM nav_history GROUP BY fund_id",
        con,
    )
    summary_df = funds_df.merge(nav_agg, on="fund_id", how="left")
    summary_df["nav_rows"] = summary_df["nav_rows"].fillna(0).astype(int)
    meta_cols = ("category", "amc", "plan", "launch_date", "expense_ratio", "aum_cr", "benchmark")
    total_funds = len(summary_df)
    fk_violations = len(db.check_integrity(con))
    rejects_total = int(con.execute("SELECT COUNT(*) FROM rejects").fetchone()[0])
    flags_total = int(con.execute("SELECT COUNT(*) FROM quality_flags").fetchone()[0])

    if total_funds == 0:
        return {
            "total_funds": 0,
            "active_funds": 0,
            "held_out_funds": 0,
            "stale_funds": 0,
            "fresh_pct": 100.0,
            "metadata_completeness_pct": 100.0,
            "field_completeness": {c: 100.0 for c in meta_cols},
            "rejects_total": rejects_total,
            "flags_total": flags_total,
            "fk_violations": fk_violations,
            "issues_df": pd.DataFrame(
                columns=["scheme_code", "scheme_name", "category", "last_nav_date", "nav_rows", "lag_days", "hold_out", "missing_fields"]
            ),
        }

    field_comp: dict[str, float] = {}
    missing_masks: dict[str, pd.Series] = {}
    for col in meta_cols:
        s = summary_df[col]
        valid = s.notna() if s.dtype.kind in "fiu" else (s.notna() & (s.astype(str).str.strip() != ""))
        field_comp[col] = round(float(valid.mean()) * 100.0, 1)
        missing_masks[col] = ~valid

    summary_df["missing_fields"] = [
        ", ".join(c for c in meta_cols if bool(missing_masks[c].iloc[i]))
        for i in range(total_funds)
    ]

    active_mask = summary_df["is_active"] == 1
    active_funds = int(active_mask.sum())
    held_out_funds = int((summary_df["hold_out"] == 1).sum())

    if max_nav_date:
        ref_dt = pd.Timestamp(max_nav_date)
        last_dt = pd.to_datetime(summary_df["last_nav_date"], errors="coerce")
        summary_df["lag_days"] = (ref_dt - last_dt).dt.days
    else:
        summary_df["lag_days"] = pd.NA

    stale_mask = active_mask & ((summary_df["nav_rows"] == 0) | (summary_df["lag_days"].fillna(9999) > stale_days))
    stale_funds = int(stale_mask.sum())
    fresh_pct = round(100.0 * max(active_funds - stale_funds, 0) / active_funds, 1) if active_funds > 0 else 100.0

    anomaly_mask = stale_mask | (summary_df["hold_out"] == 1) | (summary_df["missing_fields"] != "")
    issues_df = (
        summary_df.loc[
            anomaly_mask,
            ["scheme_code", "scheme_name", "category", "last_nav_date", "nav_rows", "lag_days", "hold_out", "missing_fields"],
        ]
        .sort_values(["lag_days", "nav_rows"], ascending=[False, True], na_position="first")
        .reset_index(drop=True)
    )
    out = {
        "total_funds": total_funds,
        "active_funds": active_funds,
        "held_out_funds": held_out_funds,
        "stale_funds": stale_funds,
        "fresh_pct": fresh_pct,
        "metadata_completeness_pct": round(sum(field_comp.values()) / len(field_comp), 1),
        "field_completeness": field_comp,
        "rejects_total": rejects_total,
        "flags_total": flags_total,
        "fk_violations": fk_violations,
        "issues_df": issues_df,
    }
    if db_file is not None and ver is not None:
        with _MEM_CACHE_LOCK:
            if len(_DQ_MEM_CACHE) >= 4:
                _DQ_MEM_CACHE.clear()
            _DQ_MEM_CACHE[(db_file, ver, stale_days)] = {**out, "issues_df": issues_df.copy()}
    return out
