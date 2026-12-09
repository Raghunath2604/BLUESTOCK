"""FastAPI analytics bridge connecting Bluestock's Python engine to the React web interface."""

from __future__ import annotations

import datetime as dt
import logging
import math
import os
import sqlite3
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import (
    config,
    copilot,
    data,
    db,
    explain,
    metrics,
    optimise,
    predict,
    simulate,
    sip,
)

_CACHE_LOCK = threading.Lock()
_MARKET_CACHE: dict[str, Any] = {
    "key": None,
    "nav": None,
    "bm": None,
    "dq": None,
    "macro": None,
    "status": None,
    "features": None,
    "screener": {},
}


def _clean_json_val(val: Any) -> Any:
    """Convert numpy/pandas scalars cleanly to strict RFC-8259 JSON (no NaN/Inf)."""
    if val is None:
        return None
    if isinstance(val, (bool, np.bool_)):
        return bool(val)
    if isinstance(val, (int, np.integer)):
        return int(val)
    if isinstance(val, (float, np.floating)):
        f = float(val)
        return None if (math.isnan(f) or math.isinf(f)) else round(f, 6)
    if isinstance(val, (pd.Timestamp, dt.date, dt.datetime)):
        return val.isoformat()[:10]
    if isinstance(val, dict):
        return {str(k): _clean_json_val(v) for k, v in val.items()}
    if isinstance(val, (list, tuple, np.ndarray, pd.Series)):
        return [_clean_json_val(x) for x in list(val)]
    return str(val) if pd.notna(val) else None


def _get_market_bundle(db_path: str, horizon: int = 36) -> dict[str, Any]:
    """Load version-keyed NAV matrix, benchmark matrix, and fund screener safely from SQLite."""
    con = db.connect(db_path)
    try:
        db.init_db(con)
        ver = data.market_data_version(con)
        cache_key = f"{db_path}:{ver}"
        with _CACHE_LOCK:
            if _MARKET_CACHE["key"] != cache_key:
                _MARKET_CACHE["key"] = cache_key
                _MARKET_CACHE["nav"] = data.nav_wide(con)
                _MARKET_CACHE["bm"] = data.benchmark_wide(con)
                _MARKET_CACHE["dq"] = data.load_data_quality_report(con)
                _MARKET_CACHE["macro"] = data.load_macro_sip_inflows(con)
                _MARKET_CACHE["status"] = data.load_pipeline_status(con)
                _MARKET_CACHE["features"] = data.load_latest_features(con).drop_duplicates(
                    subset=["fund_id"], keep="first"
                )
                _MARKET_CACHE["screener"] = {}
            if int(horizon) not in _MARKET_CACHE["screener"]:
                scr_h = data.load_fund_screener_data(
                    con, horizon_m=int(horizon), nav=_MARKET_CACHE["nav"]
                )
                if not scr_h.empty:
                    scr_h = scr_h.drop_duplicates(subset=["fund_id"], keep="first")
                _MARKET_CACHE["screener"][int(horizon)] = scr_h
            nav = _MARKET_CACHE["nav"]
            bm = _MARKET_CACHE["bm"]
            dq = _MARKET_CACHE["dq"]
            macro_df = _MARKET_CACHE["macro"]
            status = _MARKET_CACHE["status"]
            scr = _MARKET_CACHE["screener"][int(horizon)]
            feats = _MARKET_CACHE["features"]
    finally:
        con.close()
    return {
        "ver": ver,
        "dq": dq,
        "macro": macro_df,
        "status": status,
        "nav": nav,
        "bm": bm,
        "screener": scr,
        "features": feats,
    }


def _downsample_rebased(series: pd.Series, months: int | None = 36, max_points: int = 90) -> list[dict[str, Any]]:
    sub = series.dropna() if (months is None or int(months) <= 0) else metrics.slice_calendar_window(series, months=months)
    if len(sub) < 2:
        return []
    step = max(1, len(sub) // max_points)
    pts = sub.iloc[::step]
    if pts.index[-1] != sub.index[-1]:
        pts = pd.concat([pts, sub.iloc[[-1]]])
    base = float(pts.iloc[0])
    if base <= 0:
        return []
    return [
        {
            "date": idx.strftime("%Y-%m-%d"),
            "value": round(float(val) / base * 100.0, 2),
            "nav": round(float(val), 4),
        }
        for idx, val in pts.items()
    ]


class PortfolioOptimizeRequest(BaseModel):
    fund_ids: list[int] = Field(min_length=2, max_length=8)
    objective: str = Field(default="max_sharpe", pattern="^(max_sharpe|min_variance|risk_parity|inverse_volatility|target_return)$")
    w_min: float = Field(default=0.05, ge=0.0, le=0.5)
    w_max: float = Field(default=0.45, ge=0.15, le=1.0)
    max_category_weight: float = Field(default=1.0, ge=0.25, le=1.0)
    lookback_y: int = Field(default=5, ge=1, le=15)
    target_return: float | None = Field(default=0.12, ge=0.0, le=0.5)
    v0: float = Field(default=840000.0, ge=0.0, le=1e9)
    sip: float = Field(default=15000.0, ge=0.0, le=5e7)
    step_up: float = Field(default=0.0, ge=0.0, le=0.5)
    months: int = Field(default=60, ge=12, le=360)
    scenario: str = Field(default="base", pattern="^(base|bull|bear|crash)$")
    inflation: float = Field(default=0.06, ge=0.0, le=0.25)
    goal: float = Field(default=2000000.0, ge=1000.0, le=1e10)


class SipPlanRequest(BaseModel):
    goal: float = Field(default=20000000.0, ge=10000.0, le=1e10)
    annual_return: float = Field(default=0.12, ge=0.0, le=0.40)
    years: int = Field(default=15, ge=1, le=40)
    step_up: float = Field(default=0.05, ge=0.0, le=0.30)
    v0: float = Field(default=0.0, ge=0.0, le=1e9)
    inflation: float = Field(default=0.06, ge=0.0, le=0.20)
    goal_in_today_money: bool = False


class AiAskRequest(BaseModel):
    question: str = Field(min_length=2, max_length=500)
    horizon: int = Field(default=36, ge=12, le=60)
    selected_fund_id: int | None = None
    portfolio_result: dict[str, Any] | None = None


def create_app() -> FastAPI:
    """Create the Bluestock FastAPI app serving real analytics APIs and optional built React SPA."""
    @asynccontextmanager
    async def _lifespan(_app: FastAPI):
        if not os.getenv("PYTEST_CURRENT_TEST"):
            def _warm() -> None:
                try:
                    cfg = load_config_safe()
                    if Path(cfg.db_path).exists():
                        _get_market_bundle(cfg.db_path, horizon=36)
                except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
                    logging.getLogger(__name__).debug("Startup warm-up skipped: %s", exc)
            threading.Thread(target=_warm, daemon=True).start()
        yield

    api = FastAPI(
        title="Bluestock Analytics API",
        version="1.1.0",
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        lifespan=_lifespan,
    )
    cors_origins = [
        o.strip()
        for o in os.getenv("BLUESTOCK_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000").split(",")
        if o.strip()
    ]
    api.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )

    @api.get("/favicon.ico", include_in_schema=False)
    def favicon() -> Response:
        svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="8" fill="#2147b8"/><text x="16" y="22" font-family="sans-serif" font-size="18" font-weight="700" text-anchor="middle" fill="#ffffff">B</text></svg>'
        return Response(content=svg, media_type="image/svg+xml")

    @api.get("/api/health")
    @api.get("/health", include_in_schema=False)
    def health() -> dict[str, Any]:
        cfg = load_config_safe()
        bundle = _get_market_bundle(cfg.db_path)
        st_info = bundle["status"]
        dq = bundle["dq"]
        return _clean_json_val(
            {
                "status": "ok",
                "max_nav_date": st_info.get("max_nav_date"),
                "days_stale": st_info.get("days_stale"),
                "active_funds": dq.get("active_funds", 0),
                "total_funds": dq.get("total_funds", 0),
                "fresh_pct": dq.get("fresh_pct", 100.0),
                "metadata_completeness_pct": dq.get("metadata_completeness_pct", 100.0),
                "fk_violations": dq.get("fk_violations", 0),
                "nav_rows": st_info.get("counts", {}).get("NAV history", 0),
                "benchmark_rows": st_info.get("counts", {}).get("Benchmarks", 0),
                "macro_sip_months": len(bundle["macro"]),
                "is_synthetic_funds": st_info.get("is_synthetic_funds", False),
                "has_synthetic_sips": st_info.get("has_synthetic_sips", False),
            }
        )

    @api.get("/api/overview")
    def overview(horizon: int = Query(default=36, ge=12, le=60)) -> dict[str, Any]:
        cfg = load_config_safe()
        bundle = _get_market_bundle(cfg.db_path, horizon=horizon)
        scr = bundle["screener"]
        bm = bundle["bm"]
        dq = bundle["dq"]
        macro = bundle["macro"]
        st_info = bundle["status"]

        top_picks: list[dict[str, Any]] = []
        default_portfolio_ids: list[int] = []
        if not scr.empty:
            ranked = scr.dropna(subset=["prob_outperform"]).sort_values(["rank", "prob_outperform"], ascending=[True, False])
            for _, r in ranked.head(8).iterrows():
                top_picks.append(
                    {
                        "fund_id": int(r["fund_id"]),
                        "scheme_code": r.get("scheme_code"),
                        "scheme_name": r["scheme_name"],
                        "category": r.get("category") or "Uncategorised",
                        "plan": r.get("plan") or "Direct",
                        "benchmark": r.get("benchmark") or "NIFTY 500",
                        "rank": int(r["rank"]) if pd.notna(r.get("rank")) else None,
                        "prob_outperform": r.get("prob_outperform"),
                        "prob_low": r.get("prob_low"),
                        "prob_high": r.get("prob_high"),
                        "confidence_label": r.get("confidence_label"),
                        "ret_1y_ann": r.get("ret_1y_ann"),
                        "ret_3y_ann": r.get("ret_3y_ann"),
                        "ret_5y_ann": r.get("ret_5y_ann"),
                        "worst_fall_5y": r.get("worst_fall_5y"),
                        "sharpe_12m": r.get("sharpe_12m"),
                        "calmar_3y": r.get("calmar_3y"),
                        "expense_ratio": r.get("expense_ratio"),
                        "aum_cr": r.get("aum_cr"),
                    }
                )
            seen_cats: set[str] = set()
            for _, r in ranked.iterrows():
                cat = str(r.get("category") or "")
                if cat not in seen_cats:
                    default_portfolio_ids.append(int(r["fund_id"]))
                    seen_cats.add(cat)
                if len(default_portfolio_ids) == 4:
                    break
            if len(default_portfolio_ids) < 4:
                for _, r in ranked.iterrows():
                    fid = int(r["fund_id"])
                    if fid not in default_portfolio_ids:
                        default_portfolio_ids.append(fid)
                    if len(default_portfolio_ids) == 4:
                        break

        bm_cards = []
        if not bm.empty:
            for col in bm.columns:
                s = bm[col].dropna()
                if len(s) < 2:
                    continue
                r_1y = metrics.slice_calendar_window(s, months=12).pct_change().dropna()
                bm_cards.append(
                    {
                        "name": str(col),
                        "cagr_1y": metrics.cagr(s, years=1),
                        "cagr_3y": metrics.cagr(s, years=3),
                        "vol_1y": metrics.annualized_volatility(r_1y) if len(r_1y) >= 20 else None,
                        "max_dd_5y": metrics.max_drawdown(metrics.slice_calendar_window(s, months=60).to_numpy(dtype=float)),
                        "series_3y": _downsample_rebased(s, months=36, max_points=60),
                    }
                )

        horizons_meta: dict[str, Any] = {}
        for h_m in (12, 24, 36, 60):
            champ = data.load_champion_meta(h_m, store_dir=cfg.model_dir)
            runs = data.load_model_runs(h_m, store_dir=cfg.model_dir)
            diag = champ if (champ and champ.get("model_comparison")) else (runs[-1] if runs else champ)
            if diag:
                horizons_meta[str(h_m)] = {
                    "version": diag.get("version"),
                    "champion_version": champ.get("version") if champ else None,
                    "model_family": diag.get("model_family", "random_forest"),
                    "metrics": diag.get("metrics", {}),
                    "holdout_metrics": diag.get("holdout_metrics", {}),
                    "usefulness_assessment": diag.get("usefulness_assessment", {}),
                    "model_comparison": diag.get("model_comparison", []),
                    "feature_importances": (diag.get("feature_importances") or [])[:8],
                }

        macro_rows = macro.head(24).sort_values("month").to_dict("records") if not macro.empty else []

        return _clean_json_val(
            {
                "horizon": int(horizon),
                "max_nav_date": st_info.get("max_nav_date"),
                "dq": {
                    "active_funds": dq.get("active_funds", 0),
                    "total_funds": dq.get("total_funds", 0),
                    "fresh_pct": dq.get("fresh_pct", 100.0),
                    "metadata_completeness_pct": dq.get("metadata_completeness_pct", 100.0),
                    "stale_funds": dq.get("stale_funds", 0),
                    "held_out_funds": dq.get("held_out_funds", 0),
                    "rejects_total": dq.get("rejects_total", 0),
                    "flags_total": dq.get("flags_total", 0),
                    "fk_violations": dq.get("fk_violations", 0),
                    "nav_rows": st_info.get("counts", {}).get("NAV history", 0),
                    "benchmark_rows": st_info.get("counts", {}).get("Benchmarks", 0),
                    "macro_sip_months": len(macro),
                },
                "default_portfolio_ids": default_portfolio_ids,
                "top_picks": top_picks,
                "benchmarks": bm_cards,
                "models": horizons_meta,
                "macro_sip": macro_rows,
            }
        )

    @api.get("/api/funds")
    def list_funds(
        horizon: int = Query(default=36, ge=12, le=60),
        category: str = Query(default="All"),
        search: str = Query(default=""),
        limit: int = Query(default=250, ge=1, le=500),
    ) -> dict[str, Any]:
        cfg = load_config_safe()
        bundle = _get_market_bundle(cfg.db_path, horizon=horizon)
        scr = bundle["screener"]
        if scr.empty:
            return {"funds": [], "categories": []}

        work = scr.copy()
        cats = sorted([str(c) for c in work["category"].dropna().unique()])
        if category != "All":
            work = work[work["category"] == category]
        if search.strip():
            q = search.strip().lower()
            work = work[work["scheme_name"].astype(str).str.lower().str.contains(q, regex=False)]
        work = work.sort_values(["prob_outperform", "ret_3y_ann"], ascending=[False, False], na_position="last")

        rows = []
        for _, r in work.head(limit).iterrows():
            rows.append(
                {
                    "fund_id": int(r["fund_id"]),
                    "scheme_code": r.get("scheme_code"),
                    "scheme_name": r["scheme_name"],
                    "amc": r.get("amc"),
                    "category": r.get("category"),
                    "plan": r.get("plan"),
                    "benchmark": r.get("benchmark") or "NIFTY 500",
                    "expense_ratio": r.get("expense_ratio"),
                    "aum_cr": r.get("aum_cr"),
                    "history_years": r.get("history_years"),
                    "ret_1y_ann": r.get("ret_1y_ann"),
                    "ret_3y_ann": r.get("ret_3y_ann"),
                    "ret_5y_ann": r.get("ret_5y_ann"),
                    "worst_fall_5y": r.get("worst_fall_5y"),
                    "sharpe_12m": r.get("sharpe_12m"),
                    "calmar_3y": r.get("calmar_3y"),
                    "prob_outperform": r.get("prob_outperform"),
                    "confidence_label": r.get("confidence_label"),
                    "rank": int(r["rank"]) if pd.notna(r.get("rank")) else None,
                    "short_history": bool(r.get("short_history", False)),
                }
            )
        return _clean_json_val({"funds": rows, "categories": cats, "total": len(work)})

    @api.get("/api/funds/{fund_id}")
    def fund_detail(fund_id: int, horizon: int = Query(default=36, ge=12, le=60), months: int = Query(default=36, ge=0, le=360)) -> dict[str, Any]:
        cfg = load_config_safe()
        bundle = _get_market_bundle(cfg.db_path, horizon=horizon)
        scr = bundle["screener"]
        nav = bundle["nav"]
        bm = bundle["bm"]
        feats = bundle["features"]
        if scr.empty or int(fund_id) not in set(scr["fund_id"].astype(int)):
            raise HTTPException(status_code=404, detail=f"Fund {fund_id} not found")

        row = scr[scr["fund_id"] == int(fund_id)].iloc[0]
        bname = str(row.get("benchmark") or "NIFTY 500")
        f_ser = nav[int(fund_id)].dropna() if not nav.empty and int(fund_id) in nav.columns else pd.Series(dtype=float)
        b_ser = bm[bname].dropna() if not bm.empty and bname in bm.columns else None

        risk_sum = metrics.fund_risk_summary(f_ser, b_ser, rf=cfg.risk_free_rate)
        roll_df = metrics.rolling_risk_return(f_ser, b_ser, window_months=12, rf=cfg.risk_free_rate)
        bt_sum, _ = sip.historical_sip_backtest(f_ser, monthly_amount=15000.0)

        champ = data.load_champion_meta(horizon, store_dir=cfg.model_dir)
        drivers: list[dict[str, Any]] = []
        feat_row = feats[feats["fund_id"] == int(fund_id)] if not feats.empty else pd.DataFrame()
        if champ and not feat_row.empty and Path(str(champ.get("model_path", ""))).exists():
            try:
                model = joblib.load(champ["model_path"])
                drivers = predict.explain_fund_drivers(model, feat_row.iloc[[0]], champ.get("feature_stats"))
            except (OSError, KeyError, ValueError):
                drivers = []

        exp_bundle = explain.explain_fund(row, risk_summary=risk_sum, drivers=drivers, champ_meta=champ)

        # Align fund and benchmark series over selected look-back window (months=0 -> MAX available history)
        f_sub = f_ser if int(months) <= 0 else metrics.slice_calendar_window(f_ser, months=months)
        fund_curve = _downsample_rebased(f_ser, months=months, max_points=300)
        bm_curve: list[dict[str, Any]] = []
        if b_ser is not None and not f_sub.empty:
            b_aligned = b_ser.reindex(f_sub.index).ffill().dropna()
            if len(b_aligned) >= 2:
                step = max(1, len(b_aligned) // 300)
                b_pts = b_aligned.iloc[::step]
                if b_pts.index[-1] != b_aligned.index[-1]:
                    b_pts = pd.concat([b_pts, b_aligned.iloc[[-1]]])
                b0 = float(b_pts.iloc[0])
                if b0 > 0:
                    bm_curve = [
                        {
                            "date": idx.strftime("%Y-%m-%d"),
                            "value": round(float(val) / b0 * 100.0, 2),
                            "nav": round(float(val), 2),
                        }
                        for idx, val in b_pts.items()
                    ]

        # Build actual recent daily NAV ledger (latest 90 trading sessions straight from SQLite)
        tail_ser = f_ser.tail(91)
        bm_tail = b_ser.reindex(tail_ser.index).ffill() if b_ser is not None and not tail_ser.empty else None
        recent_daily_navs: list[dict[str, Any]] = []
        if len(tail_ser) >= 2:
            prev_vals = tail_ser.shift(1)
            for idx, nav_v in tail_ser.iloc[1:].items():
                prev_v = prev_vals.loc[idx]
                dpct = (float(nav_v) / float(prev_v) - 1.0) if (pd.notna(prev_v) and float(prev_v) > 0) else None
                bm_v = float(bm_tail.loc[idx]) if (bm_tail is not None and pd.notna(bm_tail.loc[idx])) else None
                recent_daily_navs.append(
                    {
                        "date": idx.strftime("%Y-%m-%d"),
                        "nav": round(float(nav_v), 4),
                        "daily_pct": round(dpct, 6) if dpct is not None else None,
                        "bm_close": round(bm_v, 2) if bm_v is not None else None,
                    }
                )
            recent_daily_navs.reverse()

        nav_stats = {
            "latest_nav": round(float(f_ser.iloc[-1]), 4) if len(f_ser) else None,
            "latest_date": f_ser.index[-1].strftime("%Y-%m-%d") if len(f_ser) else None,
            "window_start_nav": round(float(f_sub.iloc[0]), 4) if len(f_sub) else None,
            "window_start_date": f_sub.index[0].strftime("%Y-%m-%d") if len(f_sub) else None,
            "total_daily_rows": len(f_ser),
            "window_return_pct": (float(f_sub.iloc[-1]) / float(f_sub.iloc[0]) - 1.0) if (len(f_sub) >= 2 and float(f_sub.iloc[0]) > 0) else None,
            "bm_window_return_pct": (float(bm_curve[-1]["value"]) / float(bm_curve[0]["value"]) - 1.0) if len(bm_curve) >= 2 else None,
        }

        return _clean_json_val(
            {
                "fund_id": int(fund_id),
                "scheme_code": row.get("scheme_code"),
                "nav_stats": nav_stats,
                "risk_summary": risk_sum,
                "fund_curve": fund_curve,
                "benchmark_curve": bm_curve,
                "recent_daily_navs": recent_daily_navs,
                "rolling_1y": roll_df.tail(36).to_dict("records") if not roll_df.empty else [],
                "historical_sip_backtest": bt_sum.to_dict("records") if not bt_sum.empty else [],
                "drivers": drivers[:10],
                "explanation": exp_bundle,
            }
        )

    @api.post("/api/portfolio/optimize")
    def optimize_portfolio(req: PortfolioOptimizeRequest) -> dict[str, Any]:
        cfg = load_config_safe()
        bundle = _get_market_bundle(cfg.db_path, horizon=36)
        nav = bundle["nav"]
        scr = bundle["screener"]
        bm = bundle["bm"]
        if nav.empty or scr.empty:
            raise HTTPException(status_code=400, detail="No fund NAV history loaded in active database.")

        valid_ids = [int(f) for f in req.fund_ids if int(f) in nav.columns]
        if len(valid_ids) < 2:
            raise HTTPException(status_code=422, detail="At least 2 valid funds with NAV history are required.")

        r_df = data.monthly_returns(nav, valid_ids).tail(req.lookback_y * 12).dropna()
        if len(r_df) < 6:
            raise HTTPException(status_code=422, detail="Selected funds share fewer than 6 overlapping monthly periods.")

        ordered_ids = [int(c) for c in r_df.columns]
        r_mat = r_df.values
        scr_idx = scr.set_index("fund_id")
        names = [str(scr_idx.at[i, "scheme_name"]) if i in scr_idx.index else f"Fund {i}" for i in ordered_ids]
        plans = [str(scr_idx.at[i, "plan"] or "Direct") if i in scr_idx.index else "Direct" for i in ordered_ids]
        cats = [str(scr_idx.at[i, "category"] or "Uncategorised") if i in scr_idx.index else "Uncategorised" for i in ordered_ids]
        ters = [float(scr_idx.at[i, "expense_ratio"]) if i in scr_idx.index and pd.notna(scr_idx.at[i, "expense_ratio"]) else 0.0 for i in ordered_ids]
        loads = [float(scr_idx.at[i, "exit_load_pct"]) if i in scr_idx.index and "exit_load_pct" in scr_idx.columns and pd.notna(scr_idx.at[i, "exit_load_pct"]) else 0.0 for i in ordered_ids]

        cat_cap = req.max_category_weight if req.max_category_weight < 0.999 else None
        try:
            mu, cov = optimise.estimate_inputs(r_mat, shrink_mu=float(cfg.optimiser["shrink_mu"]))
            w_opt, opt_info = optimise.optimise(
                mu,
                cov,
                objective=req.objective,
                rf=cfg.risk_free_rate,
                w_min=req.w_min,
                w_max=req.w_max,
                target=req.target_return if req.objective == "target_return" else None,
                categories=cats,
                max_category_weight=cat_cap,
            )
            w_rp, _ = optimise.optimise(
                mu, cov, objective="risk_parity", rf=cfg.risk_free_rate, w_min=req.w_min, w_max=req.w_max, categories=cats, max_category_weight=cat_cap
            )
            w_eq, _ = optimise.equal_weight_stats(mu, cov, rf=cfg.risk_free_rate)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        opt_m = optimise.portfolio_metrics(w_opt, r_mat, mu, cov, rf=cfg.risk_free_rate)
        rp_m = optimise.portfolio_metrics(w_rp, r_mat, mu, cov, rf=cfg.risk_free_rate)
        eq_m = optimise.portfolio_metrics(w_eq, r_mat, mu, cov, rf=cfg.risk_free_rate)
        div_opt = optimise.diversification_analysis(w_opt, cov, categories=cats)
        costs = optimise.turnover_and_cost_analysis(w_opt, current_weights=w_eq, expense_ratios=ters, exit_loads=loads)

        bm_comp = None
        if not bm.empty and "NIFTY 500" in bm.columns:
            b_s = bm["NIFTY 500"].dropna()
            b_me = b_s.groupby(b_s.index.to_period("M")).tail(1).pct_change().dropna()
            b_me.index = b_me.index.to_period("M")
            p_ser = pd.Series(r_mat @ w_opt, index=r_df.index.to_period("M"))
            bm_comp = optimise.benchmark_comparison(b_me, p_ser, rf=cfg.risk_free_rate)

        cov_notes = optimise.covariance_assumptions_note(len(r_df), len(ordered_ids), "ledoit_wolf")
        exp_p = explain.explain_portfolio(
            w_opt,
            names=names,
            categories=cats,
            opt_result={
                "monthly_returns": r_mat,
                "opt_metrics": opt_m,
                "eq_metrics": eq_m,
                "diversification": div_opt,
                "cost_analysis": costs,
                "benchmark_comp": bm_comp,
                "benchmark_label": "NIFTY 500",
                "cov_notes": cov_notes,
            },
        )

        # Underwater historical drawdown path vs NIFTY 500
        port_series = pd.Series(r_mat @ w_opt, index=r_df.index)
        p_wealth = (1.0 + port_series).cumprod()
        p_dd = p_wealth / p_wealth.cummax() - 1.0
        underwater = [{"date": idx.strftime("%Y-%m"), "portfolio_dd": float(v)} for idx, v in p_dd.items()]

        # Monte Carlo fan + scenario matrix (2,500 paths keeps interactive API sub-50ms)
        paths, used_method, warn_msg = simulate.simulate_with_fallback(
            r_mat,
            w_opt,
            v0=req.v0,
            sip=req.sip,
            months=req.months,
            n_paths=2500,
            seed=42,
            step_up=req.step_up,
            scenario=req.scenario,
        )
        sim_sum = simulate.summarise(
            paths, goal=req.goal, v0=req.v0, sip=req.sip, step_up=req.step_up, inflation=req.inflation
        )
        scenarios = simulate.simulate_scenarios(
            r_mat,
            w_opt,
            v0=req.v0,
            sip=req.sip,
            months=req.months,
            n_paths=1500,
            seed=42,
            step_up=req.step_up,
            inflation=req.inflation,
            goal=req.goal,
        )

        allocations = [
            {
                "fund_id": fid,
                "scheme_name": nm,
                "plan": pl,
                "category": cat,
                "weight": float(wt),
                "equal_weight": float(we),
                "risk_share": float(rc),
            }
            for fid, nm, pl, cat, wt, we, rc in zip(
                ordered_ids, names, plans, cats, w_opt, w_eq, div_opt["risk_contributions"]
            )
        ]

        curve_step = 3 if req.months > 36 else 1
        curve_idx = list(range(0, req.months + 1, curve_step))
        if curve_idx[-1] != req.months:
            curve_idx.append(req.months)

        return _clean_json_val(
            {
                "solved": bool(opt_info.get("solved", True)),
                "n_obs_months": len(r_df),
                "allocations": allocations,
                "metrics": {"suggested": opt_m, "risk_parity": rp_m, "equal_weight": eq_m, "benchmark": bm_comp},
                "diversification": div_opt,
                "cost_analysis": costs,
                "explanation": exp_p,
                "underwater": underwater,
                "simulation": {
                    "used_method": used_method,
                    "warning": warn_msg,
                    "months": req.months,
                    "curve_months": curve_idx,
                    "invested_total": sim_sum["invested_total"],
                    "terminal_median": sim_sum["terminal_median"],
                    "real_terminal_median": sim_sum["real_terminal_median"],
                    "prob_goal": sim_sum.get("prob_goal"),
                    "prob_real_goal": sim_sum.get("prob_real_goal"),
                    "prob_loss": sim_sum["prob_loss"],
                    "var95": sim_sum["var95"],
                    "cvar95": sim_sum["cvar95"],
                    "max_dd_median": sim_sum["max_dd_median"],
                    "max_dd_p95": sim_sum["max_dd_p95"],
                    "p5": [sim_sum["p5"][i] for i in curve_idx],
                    "p25": [sim_sum["p25"][i] for i in curve_idx],
                    "p50": [sim_sum["p50"][i] for i in curve_idx],
                    "p75": [sim_sum["p75"][i] for i in curve_idx],
                    "p95": [sim_sum["p95"][i] for i in curve_idx],
                    "invested_curve": [sim_sum["invested_curve"][i] for i in curve_idx],
                    "scenarios": scenarios,
                },
            }
        )

    @api.post("/api/sip/plan")
    def plan_sip(req: SipPlanRequest) -> dict[str, Any]:
        req_step = sip.required_sip(
            req.goal,
            req.annual_return,
            req.years,
            step_up=req.step_up,
            v0=req.v0,
            inflation=req.inflation,
            goal_in_today_money=req.goal_in_today_money,
        )
        req_flat = sip.required_sip(
            req.goal,
            req.annual_return,
            req.years,
            step_up=0.0,
            v0=req.v0,
            inflation=req.inflation,
            goal_in_today_money=req.goal_in_today_money,
        )
        sched = sip.sip_yearly_schedule(
            req_step,
            req.annual_return,
            req.years,
            step_up=req.step_up,
            v0=req.v0,
            inflation=req.inflation,
        )
        return _clean_json_val(
            {
                "required_monthly_sip": req_step,
                "required_flat_sip": req_flat,
                "target_nominal": req.goal * ((1.0 + req.inflation) ** req.years) if req.goal_in_today_money else req.goal,
                "schedule": sched.to_dict("records"),
            }
        )

    @api.get("/api/compare")
    def compare_funds(
        ids: str = Query(..., description="Comma-separated 2 to 4 fund IDs"),
        horizon: int = Query(default=36, ge=12, le=60),
        months: int = Query(default=36, ge=0, le=360),
    ) -> dict[str, Any]:
        parsed = []
        for tok in ids.split(","):
            tok = tok.strip()
            if tok.isdigit() and int(tok) not in parsed:
                parsed.append(int(tok))
        if len(parsed) < 2 or len(parsed) > 4:
            raise HTTPException(status_code=422, detail="Provide between 2 and 4 unique fund IDs.")

        cfg = load_config_safe()
        bundle = _get_market_bundle(cfg.db_path, horizon=horizon)
        scr = bundle["screener"]
        nav = bundle["nav"]
        bm = bundle["bm"]
        scr_idx = scr.set_index("fund_id") if not scr.empty else pd.DataFrame()

        valid_ids = [fid for fid in parsed if fid in scr_idx.index and fid in nav.columns]
        if len(valid_ids) < 2:
            raise HTTPException(status_code=404, detail="Fewer than 2 requested funds have aligned NAV data.")

        rows_out = []
        series_map: dict[int, pd.Series] = {}
        for fid in valid_ids:
            r = scr_idx.loc[fid]
            s = nav[fid].dropna()
            bname = str(r.get("benchmark") or "NIFTY 500")
            b_ser = bm[bname].dropna() if not bm.empty and bname in bm.columns else None
            rs = metrics.fund_risk_summary(s, b_ser, rf=cfg.risk_free_rate)
            series_map[fid] = s
            rows_out.append(
                {
                    "fund_id": fid,
                    "scheme_name": r["scheme_name"],
                    "plan": r.get("plan") or "Direct",
                    "category": r.get("category") or "Uncategorised",
                    "rank": int(r["rank"]) if pd.notna(r.get("rank")) else None,
                    "prob_outperform": r.get("prob_outperform"),
                    "expense_ratio": r.get("expense_ratio"),
                    "ret_1y": rs.get("ret_1y"),
                    "ret_3y": rs.get("ret_3y"),
                    "ret_5y": rs.get("ret_5y"),
                    "sharpe_1y": rs.get("sharpe_1y"),
                    "sortino_1y": rs.get("sortino_1y"),
                    "calmar_3y": rs.get("calmar_3y"),
                    "alpha_1y": rs.get("alpha_1y"),
                    "max_dd_5y": rs.get("max_dd_5y"),
                }
            )

        # Common overlapping curve window rebased to 100 (months=0 -> MAX overlap)
        aligned = pd.concat(
            {
                fid: (s.dropna() if int(months) <= 0 else metrics.slice_calendar_window(s, months=months))
                for fid, s in series_map.items()
            },
            axis=1,
        ).dropna()
        curves: dict[str, list[dict[str, Any]]] = {}
        if len(aligned) >= 2:
            step = max(1, len(aligned) // 220)
            pts = aligned.iloc[::step]
            if pts.index[-1] != aligned.index[-1]:
                pts = pd.concat([pts, aligned.iloc[[-1]]])
            for fid in valid_ids:
                base = float(pts[fid].iloc[0]) or 1.0
                curves[str(fid)] = [
                    {"date": idx.strftime("%Y-%m-%d"), "value": round(float(val) / base * 100.0, 2)}
                    for idx, val in pts[fid].items()
                ]
        else:
            for fid in valid_ids:
                curves[str(fid)] = _downsample_rebased(series_map[fid], months=months, max_points=220)

        m_ret = data.monthly_returns(nav, valid_ids).tail(60).dropna()
        corr_matrix: list[list[float]] = []
        if len(m_ret) >= 6:
            cm = np.corrcoef(m_ret.values, rowvar=False)
            corr_matrix = [[round(float(cm[i, j]), 3) for j in range(len(valid_ids))] for i in range(len(valid_ids))]

        return _clean_json_val({"funds": rows_out, "curves": curves, "correlation": corr_matrix, "horizon": int(horizon)})

    @api.post("/api/ai/ask")
    def ai_ask(req: AiAskRequest) -> dict[str, Any]:
        ov = overview(horizon=req.horizon)
        lst = list_funds(horizon=req.horizon, category="All", search="", limit=250)
        funds_list = lst.get("funds", [])
        sel_fund = None
        sel_detail = None
        if req.selected_fund_id is not None:
            sel_fund = next((f for f in funds_list if int(f["fund_id"]) == int(req.selected_fund_id)), None)
            if sel_fund is not None:
                try:
                    sel_detail = fund_detail(fund_id=int(req.selected_fund_id), horizon=req.horizon, months=36)
                except HTTPException:
                    sel_detail = None

        port_res = req.portfolio_result
        ql = req.question.lower()
        if port_res is None and len(ov.get("default_portfolio_ids", [])) >= 2 and any(
            w in ql for w in ("portfolio", "crash", "stress", "diversif", "risk parity", "allocation", "weight", "basket")
        ):
            try:
                port_res = optimize_portfolio(
                    PortfolioOptimizeRequest(
                        fund_ids=ov["default_portfolio_ids"],
                        objective="risk_parity" if "parity" in ql else "max_sharpe",
                        scenario="crash" if "crash" in ql else ("bear" if "bear" in ql else "base"),
                        lookback_y=3,
                    )
                )
            except HTTPException:
                port_res = None

        return _clean_json_val(
            copilot.answer_question(
                question=req.question,
                horizon=req.horizon,
                overview=ov,
                funds=funds_list,
                selected_fund=sel_fund,
                selected_detail=sel_detail,
                portfolio_result=port_res,
            )
        )

    # Optionally serve built Vite bundle when `frontend/dist` exists in production deployments
    dist_dir = Path(__file__).resolve().parent.parent / "frontend" / "dist"
    if dist_dir.is_dir():
        assets_dir = dist_dir / "assets"
        if assets_dir.is_dir():
            api.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")
        demo_dir = dist_dir / "demo"
        if demo_dir.is_dir():
            api.mount("/demo", StaticFiles(directory=str(demo_dir)), name="frontend-demo")

        @api.get("/demo.html")
        def demo_page():
            target = dist_dir / "demo.html"
            if not target.is_file():
                raise HTTPException(status_code=404, detail="Demo video page not built")
            return FileResponse(str(target))

        @api.get("/")
        def spa_index():
            return FileResponse(
                str(dist_dir / "index.html"),
                headers={"Cache-Control": "no-store, no-cache, must-revalidate", "Pragma": "no-cache"},
            )

    return api


def load_config_safe():
    """Load config with fallback to project-root config.yaml."""
    return config.load_config("config.yaml")


app = create_app()
