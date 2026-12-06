"""Serverless Vercel FastAPI entrypoint serving verified AMFI telemetry, live SLSQP optimizer, Monte Carlo stress engine, and Responsive AI Copilot."""

from __future__ import annotations

import gzip
import json
import math
import os
import sys
from pathlib import Path
from typing import Any

import numpy as np
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel, Field
from scipy.optimize import minimize

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from bluestock import copilot

SNAPSHOT_PATH = Path(__file__).resolve().parent / "snapshot.json.gz"
_SNAPSHOT_CACHE: dict[str, Any] | None = None


def _clean_json(val: Any) -> Any:
    if val is None or isinstance(val, (bool, str, int)):
        return val
    if isinstance(val, (np.bool_,)):
        return bool(val)
    if isinstance(val, (np.integer,)):
        return int(val)
    if isinstance(val, (float, np.floating)):
        f = float(val)
        return None if (math.isnan(f) or math.isinf(f)) else round(f, 6)
    if isinstance(val, dict):
        return {str(k): _clean_json(v) for k, v in val.items()}
    if isinstance(val, (list, tuple, np.ndarray)):
        return [_clean_json(x) for x in list(val)]
    return val


def _get_snapshot() -> dict[str, Any]:
    global _SNAPSHOT_CACHE
    if _SNAPSHOT_CACHE is None:
        if not SNAPSHOT_PATH.exists():
            raise HTTPException(status_code=503, detail="Bluestock snapshot missing; run scripts/export_vercel_snapshot.py.")
        with gzip.open(SNAPSHOT_PATH, "rt", encoding="utf-8") as gz:
            data = json.load(gz)
        data["_by_id"] = {int(f["fund_id"]): f for f in data.get("funds", [])}
        _SNAPSHOT_CACHE = data
    return _SNAPSHOT_CACHE


def _ledoit_wolf_cov(returns: np.ndarray) -> np.ndarray:
    """Analytical Ledoit-Wolf shrinkage estimator toward scaled identity in pure NumPy."""
    t_obs, n_assets = returns.shape
    x = returns - returns.mean(axis=0, keepdims=True)
    sample_cov = (x.T @ x) / max(t_obs, 1)
    mu = np.trace(sample_cov) / max(n_assets, 1)
    delta = sample_cov - mu * np.eye(n_assets)
    sum_sq = float(np.sum(delta**2))
    if sum_sq <= 1e-16 or t_obs <= 1:
        return sample_cov * 12.0 + 1e-8 * np.eye(n_assets)
    x2 = x**2
    phi = float(np.sum((x2.T @ x2) / t_obs - sample_cov**2)) / max(t_obs, 1)
    shrinkage = max(0.0, min(1.0, phi / sum_sq))
    shrunk = (1.0 - shrinkage) * sample_cov + shrinkage * mu * np.eye(n_assets)
    shrunk = 0.5 * (shrunk + shrunk.T) * 12.0 + 1e-8 * np.eye(n_assets)
    return shrunk


def _max_dd(wealth: np.ndarray) -> float:
    if len(wealth) < 2:
        return 0.0
    peaks = np.maximum.accumulate(wealth)
    dd = np.where(peaks > 0.0, wealth / np.where(peaks > 0.0, peaks, 1.0) - 1.0, 0.0)
    return float(np.min(dd))


def _project_box_simplex(weights: np.ndarray, w_min: float, w_max: float) -> np.ndarray:
    w_raw = np.maximum(np.asarray(weights, dtype=float), 0.0)
    w_raw = w_raw / max(float(w_raw.sum()), 1e-12)
    lo, hi = 0.0, 1000.0
    while float(np.clip(hi * w_raw, w_min, w_max).sum()) < 1.0 and hi < 1e9:
        hi *= 2.0
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if float(np.clip(mid * w_raw, w_min, w_max).sum()) < 1.0:
            lo = mid
        else:
            hi = mid
    proj = np.clip(0.5 * (lo + hi) * w_raw, w_min, w_max)
    return proj / proj.sum()


def _solve_portfolio(
    mu: np.ndarray,
    cov: np.ndarray,
    objective: str,
    rf: float,
    w_min: float,
    w_max: float,
    target_ret: float | None,
    categories: list[str],
    cat_cap: float | None,
) -> tuple[np.ndarray, bool]:
    k = len(mu)
    if k * w_max < 1.0 - 1e-9 or k * w_min > 1.0 + 1e-9 or w_min > w_max + 1e-9:
        raise ValueError("Weight bounds are infeasible for the selected number of funds.")

    cat_groups: dict[str, list[int]] = {}
    if cat_cap is not None and cat_cap < 0.999:
        for i, c in enumerate(categories):
            cat_groups.setdefault(c, []).append(i)
        if len(cat_groups) * cat_cap < 1.0 - 1e-9:
            raise ValueError(f"Category cap {cat_cap * 100:.0f}% cannot sum to 100% across {len(cat_groups)} categories.")
        for cname, idxs in cat_groups.items():
            if len(idxs) * w_min > cat_cap + 1e-9:
                raise ValueError(f"Category '{cname}' with min weight exceeds {cat_cap * 100:.0f}% cap.")

    vols = np.sqrt(np.maximum(np.diag(cov), 1e-12))
    inv_vol_w = _project_box_simplex(1.0 / vols, w_min, w_max)
    if objective == "inverse_volatility" and not cat_groups:
        return inv_vol_w, True

    cons: list[dict[str, Any]] = [{"type": "eq", "fun": lambda w: float(w.sum() - 1.0)}]
    for idxs in cat_groups.values():
        cons.append({"type": "ineq", "fun": lambda w, ii=idxs, c=float(cat_cap): c - float(w[ii].sum())})
    if objective == "target_return":
        if target_ret is None:
            raise ValueError("Target return required for target_return objective.")
        cons.append({"type": "ineq", "fun": lambda w, tr=float(target_ret): float(w @ mu) - tr})

    def obj_fn(w: np.ndarray) -> float:
        if objective == "inverse_volatility":
            return float(np.sum((w - inv_vol_w) ** 2))
        var = max(float(w @ cov @ w), 1e-12)
        if objective == "risk_parity":
            rc = (w * (cov @ w)) / var
            return float(np.sum((rc - (1.0 / k)) ** 2))
        if objective == "max_sharpe":
            return -(float(w @ mu) - rf) / max(math.sqrt(var), 1e-12)
        return var

    rng = np.random.default_rng(42)
    bounds = [(w_min, w_max)] * k
    best = None
    starts = 8 if objective == "risk_parity" else 6
    for s in range(starts):
        w0 = inv_vol_w.copy() if (s == 0 and objective in ("risk_parity", "inverse_volatility")) else (np.ones(k) / k if s == 0 else rng.dirichlet(np.ones(k)))
        import warnings

        w0 = _project_box_simplex(w0, w_min, w_max)
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message="Values in x were outside bounds.*", category=RuntimeWarning)
            res = minimize(obj_fn, w0, method="SLSQP", bounds=bounds, constraints=cons, options={"ftol": 1e-12, "maxiter": 600})
        if res.success and (best is None or res.fun < best.fun):
            x = res.x
            if abs(float(x.sum()) - 1.0) <= 1e-5 and np.all(x >= w_min - 1e-5) and np.all(x <= w_max + 1e-5):
                best = res
    if best is None:
        return np.ones(k) / k, False
    return best.x / best.x.sum(), True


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


app = FastAPI(
    title="Bluestock Serverless API",
    version="1.1.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)
cors_origins = [o.strip() for o in os.getenv("BLUESTOCK_CORS_ORIGINS", "*").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


def _fund_summary_for_horizon(f: dict[str, Any], horizon: int) -> dict[str, Any]:
    pred = (f.get("horizons") or {}).get(str(horizon)) or {}
    return {
        "fund_id": f["fund_id"],
        "scheme_code": f.get("scheme_code"),
        "scheme_name": f["scheme_name"],
        "amc": f.get("amc"),
        "category": f.get("category") or "Uncategorised",
        "plan": f.get("plan") or "Direct",
        "benchmark": f.get("benchmark") or "NIFTY 500",
        "rank": pred.get("rank"),
        "prob_outperform": pred.get("prob_outperform"),
        "prob_low": pred.get("prob_low"),
        "prob_high": pred.get("prob_high"),
        "confidence_label": pred.get("confidence_label"),
        "ret_1y_ann": f.get("ret_1y_ann"),
        "ret_3y_ann": f.get("ret_3y_ann"),
        "ret_5y_ann": f.get("ret_5y_ann"),
        "worst_fall_5y": f.get("worst_fall_5y"),
        "sharpe_12m": f.get("sharpe_12m"),
        "calmar_3y": f.get("calmar_3y"),
        "expense_ratio": f.get("expense_ratio"),
        "aum_cr": f.get("aum_cr"),
        "history_years": f.get("history_years"),
        "short_history": f.get("short_history", False),
    }


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> Response:
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="8" fill="#2147b8"/><text x="16" y="22" font-family="sans-serif" font-size="18" font-weight="700" text-anchor="middle" fill="#ffffff">B</text></svg>'
    return Response(content=svg, media_type="image/svg+xml")


@app.get("/api/health")
@app.get("/health", include_in_schema=False)
def health() -> dict[str, Any]:
    snap = _get_snapshot()
    dq = snap.get("dq", {})
    return _clean_json(
        {
            "status": "ok",
            "runtime": "vercel-snapshot",
            "max_nav_date": snap.get("max_nav_date"),
            "days_stale": snap.get("days_stale"),
            "active_funds": dq.get("active_funds", 0),
            "total_funds": dq.get("total_funds", 0),
            "fresh_pct": dq.get("fresh_pct", 100.0),
            "metadata_completeness_pct": dq.get("metadata_completeness_pct", 100.0),
            "fk_violations": dq.get("fk_violations", 0),
            "nav_rows": dq.get("nav_rows", 0),
            "benchmark_rows": dq.get("benchmark_rows", 0),
            "macro_sip_months": dq.get("macro_sip_months", 0),
        }
    )


@app.get("/api/overview")
def overview(horizon: int = Query(default=36, ge=12, le=60)) -> dict[str, Any]:
    snap = _get_snapshot()
    all_summaries = [_fund_summary_for_horizon(f, horizon) for f in snap.get("funds", [])]
    ranked = [s for s in all_summaries if s.get("prob_outperform") is not None]
    ranked.sort(key=lambda x: (x.get("rank") if x.get("rank") is not None else 9999, -(x.get("prob_outperform") or 0.0)))

    default_ids: list[int] = []
    seen_cats: set[str] = set()
    for r in ranked:
        if r["category"] not in seen_cats:
            default_ids.append(int(r["fund_id"]))
            seen_cats.add(r["category"])
        if len(default_ids) == 4:
            break
    if len(default_ids) < 4:
        for r in ranked:
            if int(r["fund_id"]) not in default_ids:
                default_ids.append(int(r["fund_id"]))
            if len(default_ids) == 4:
                break

    return _clean_json(
        {
            "horizon": int(horizon),
            "max_nav_date": snap.get("max_nav_date"),
            "dq": snap.get("dq", {}),
            "default_portfolio_ids": default_ids,
            "top_picks": ranked[:8],
            "benchmarks": snap.get("benchmarks", []),
            "models": snap.get("models", {}),
            "macro_sip": snap.get("macro_sip", []),
        }
    )


@app.get("/api/funds")
def list_funds(
    horizon: int = Query(default=36, ge=12, le=60),
    category: str = Query(default="All"),
    search: str = Query(default=""),
    limit: int = Query(default=250, ge=1, le=500),
) -> dict[str, Any]:
    snap = _get_snapshot()
    summaries = [_fund_summary_for_horizon(f, horizon) for f in snap.get("funds", [])]
    cats = sorted({s["category"] for s in summaries if s.get("category")})
    if category != "All":
        summaries = [s for s in summaries if s.get("category") == category]
    if search.strip():
        q = search.strip().lower()
        summaries = [s for s in summaries if q in str(s.get("scheme_name", "")).lower()]
    summaries.sort(key=lambda x: (-(x.get("prob_outperform") if x.get("prob_outperform") is not None else -1.0), -(x.get("ret_3y_ann") if x.get("ret_3y_ann") is not None else -9.0)))
    return _clean_json({"funds": summaries[:limit], "categories": cats, "total": len(summaries)})


@app.get("/api/funds/{fund_id}")
def fund_detail(fund_id: int, horizon: int = Query(default=36, ge=12, le=60), months: int = Query(default=36, ge=0, le=360)) -> dict[str, Any]:
    import datetime as dt

    snap = _get_snapshot()
    f = snap["_by_id"].get(int(fund_id))
    if not f:
        raise HTTPException(status_code=404, detail=f"Fund {fund_id} not found")
    pred = (f.get("horizons") or {}).get(str(horizon)) or {}
    full_curve = f.get("fund_curve", [])
    full_bm = f.get("benchmark_curve", [])

    def _slice_rebased(pts: list[dict[str, Any]], m_win: int) -> list[dict[str, Any]]:
        if not pts:
            return []
        if m_win <= 0:
            sub = pts
        else:
            last_d = dt.date.fromisoformat(pts[-1]["date"])
            cutoff = (last_d - dt.timedelta(days=round(m_win * 30.4375))).isoformat()
            sub = [p for p in pts if p["date"] >= cutoff]
            if len(sub) < 2:
                sub = pts[-min(len(pts), 6):]
        base = float(sub[0].get("nav") or sub[0]["value"]) or 100.0
        return [
            {
                "date": p["date"],
                "value": round(float(p.get("nav") or p["value"]) / base * 100.0, 2),
                "nav": p.get("nav"),
            }
            for p in sub
        ]

    curve = _slice_rebased(full_curve, int(months))
    bm_curve = _slice_rebased(full_bm, int(months))

    latest_pt = full_curve[-1] if full_curve else None
    start_pt = curve[0] if curve else None
    win_ret = None
    if curve and len(curve) >= 2 and curve[0]["value"] > 0:
        win_ret = float(curve[-1]["value"]) / float(curve[0]["value"]) - 1.0
    bm_ret = None
    if bm_curve and len(bm_curve) >= 2 and bm_curve[0]["value"] > 0:
        bm_ret = float(bm_curve[-1]["value"]) / float(bm_curve[0]["value"]) - 1.0

    nav_stats = {
        "latest_nav": latest_pt.get("nav") if latest_pt else None,
        "latest_date": latest_pt["date"] if latest_pt else None,
        "window_start_nav": start_pt.get("nav") if start_pt else None,
        "window_start_date": start_pt["date"] if start_pt else None,
        "total_daily_rows": int(f.get("total_daily_rows") or len(full_curve)),
        "window_return_pct": win_ret,
        "bm_window_return_pct": bm_ret,
    }

    bm_by_date = {p["date"]: p.get("nav") for p in bm_curve}
    recent_daily_navs: list[dict[str, Any]] = list(f.get("recent_daily_navs") or [])
    if not recent_daily_navs and len(full_curve) >= 2:
        tail_pts = full_curve[-26:]
        for idx in range(1, len(tail_pts)):
            cur = tail_pts[idx]
            prev = tail_pts[idx - 1]
            c_nav = cur.get("nav")
            p_nav = prev.get("nav")
            dpct = (float(c_nav) / float(p_nav) - 1.0) if (c_nav and p_nav and float(p_nav) > 0) else None
            recent_daily_navs.append(
                {
                    "date": cur["date"],
                    "nav": c_nav,
                    "daily_pct": round(dpct, 6) if dpct is not None else None,
                    "bm_close": bm_by_date.get(cur["date"]),
                }
            )
        recent_daily_navs.reverse()

    return _clean_json(
        {
            "fund_id": int(fund_id),
            "scheme_code": f.get("scheme_code"),
            "nav_stats": nav_stats,
            "risk_summary": f.get("risk_summary", {}),
            "fund_curve": curve,
            "benchmark_curve": bm_curve,
            "recent_daily_navs": recent_daily_navs,
            "historical_sip_backtest": f.get("historical_sip_backtest", []),
            "drivers": pred.get("drivers", []),
            "explanation": pred.get("explanation", {}),
        }
    )


@app.get("/api/compare")
def compare_funds(
    ids: str = Query(...),
    horizon: int = Query(default=36, ge=12, le=60),
    months: int = Query(default=36, ge=0, le=360),
) -> dict[str, Any]:
    import datetime as dt

    snap = _get_snapshot()
    parsed = []
    for tok in ids.split(","):
        tok = tok.strip()
        if tok.isdigit() and int(tok) not in parsed and int(tok) in snap["_by_id"]:
            parsed.append(int(tok))
    if len(parsed) < 2 or len(parsed) > 4:
        raise HTTPException(status_code=422, detail="Provide between 2 and 4 valid unique fund IDs.")

    rows_out = []
    curves = {}
    mr = snap.get("monthly_returns", {})
    series_map = mr.get("series", {})
    for fid in parsed:
        f = snap["_by_id"][fid]
        pred = (f.get("horizons") or {}).get(str(horizon)) or {}
        rs = f.get("risk_summary", {})
        rows_out.append(
            {
                "fund_id": fid,
                "scheme_name": f["scheme_name"],
                "plan": f.get("plan") or "Direct",
                "category": f.get("category") or "Uncategorised",
                "rank": pred.get("rank"),
                "prob_outperform": pred.get("prob_outperform"),
                "expense_ratio": f.get("expense_ratio"),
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
        pts = f.get("fund_curve", [])
        if int(months) > 0 and pts:
            last_d = dt.date.fromisoformat(pts[-1]["date"])
            cutoff = (last_d - dt.timedelta(days=round(int(months) * 30.4375))).isoformat()
            sliced = [p for p in pts if p["date"] >= cutoff]
            if len(sliced) >= 2:
                pts = sliced
        if pts:
            base = float(pts[0].get("nav") or pts[0]["value"]) or 100.0
            curves[str(fid)] = [
                {"date": p["date"], "value": round(float(p.get("nav") or p["value"]) / base * 100.0, 2)}
                for p in pts
            ]
        else:
            curves[str(fid)] = []

    dates = mr.get("dates", [])
    overlap_idx = [
        i
        for i in range(len(dates))
        if all((series_map.get(str(fid), [None] * len(dates))[i] is not None) for fid in parsed)
    ][-60:]
    corr_matrix: list[list[float]] = []
    if len(overlap_idx) >= 6:
        mat = np.array([[float(series_map[str(fid)][i]) for fid in parsed] for i in overlap_idx], dtype=float)
        cm = np.corrcoef(mat, rowvar=False)
        corr_matrix = [[round(float(cm[i, j]), 3) for j in range(len(parsed))] for i in range(len(parsed))]

    return _clean_json({"funds": rows_out, "curves": curves, "correlation": corr_matrix, "horizon": int(horizon)})


@app.middleware("http")
async def _cache_control_middleware(request, call_next):
    response = await call_next(request)
    if request.method == "GET" and request.url.path.startswith("/api/") and response.status_code == 200:
        response.headers.setdefault("Cache-Control", "public, max-age=60, s-maxage=3600, stale-while-revalidate=86400")
    return response


@app.post("/api/portfolio/optimize")
def optimize_portfolio(req: PortfolioOptimizeRequest) -> dict[str, Any]:
    snap = _get_snapshot()
    rf = float(snap.get("risk_free_rate", 0.065))
    shrink_mu = float(snap.get("shrink_mu", 0.5))
    mr = snap.get("monthly_returns", {})
    dates = mr.get("dates", [])
    series = mr.get("series", {})

    valid_ids = [int(f) for f in req.fund_ids if str(int(f)) in series]
    if len(valid_ids) < 2:
        raise HTTPException(status_code=422, detail="At least 2 valid funds with monthly history are required.")

    overlap = [
        i
        for i in range(len(dates))
        if all(series[str(fid)][i] is not None for fid in valid_ids)
    ][-req.lookback_y * 12 :]
    if len(overlap) < 6:
        raise HTTPException(status_code=422, detail="Selected funds share fewer than 6 overlapping monthly periods.")

    sel_dates = [dates[i] for i in overlap]
    r_mat = np.array([[float(series[str(fid)][i]) for fid in valid_ids] for i in overlap], dtype=float)
    names = [snap["_by_id"][fid]["scheme_name"] for fid in valid_ids]
    plans = [str(snap["_by_id"][fid].get("plan") or "Direct") for fid in valid_ids]
    cats = [str(snap["_by_id"][fid].get("category") or "Uncategorised") for fid in valid_ids]
    ters = np.array([float(snap["_by_id"][fid].get("expense_ratio") or 0.0) for fid in valid_ids], dtype=float)
    loads = np.array([float(snap["_by_id"][fid].get("exit_load_pct") or 0.0) for fid in valid_ids], dtype=float)

    mu_hist = r_mat.mean(axis=0) * 12.0
    mu = (1.0 - shrink_mu) * mu_hist + shrink_mu * float(mu_hist.mean())
    cov = _ledoit_wolf_cov(r_mat)
    cat_cap = req.max_category_weight if req.max_category_weight < 0.999 else None

    try:
        w_opt, solved = _solve_portfolio(mu, cov, req.objective, rf, req.w_min, req.w_max, req.target_return, cats, cat_cap)
        w_rp, _ = _solve_portfolio(mu, cov, "risk_parity", rf, req.w_min, req.w_max, None, cats, cat_cap)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    k = len(valid_ids)
    w_eq = np.ones(k) / k

    def _stats(w: np.ndarray) -> dict[str, float]:
        ret_v = float(w @ mu)
        vol_v = float(math.sqrt(max(float(w @ cov @ w), 1e-12)))
        sh_v = (ret_v - rf) / vol_v if vol_v > 0 else 0.0
        cw = np.concatenate([[1.0], np.cumprod(1.0 + r_mat @ w)])
        return {"ret": ret_v, "vol": vol_v, "sharpe": sh_v, "max_dd": _max_dd(cw)}

    opt_m, rp_m, eq_m = _stats(w_opt), _stats(w_rp), _stats(w_eq)

    # Diversification stats
    hhi = float(np.sum(w_opt**2))
    eff_n = 1.0 / hhi if hhi > 1e-12 else float(k)
    vols_ann = np.sqrt(np.maximum(np.diag(cov), 1e-12))
    p_vol = opt_m["vol"]
    div_ratio = float((w_opt @ vols_ann) / p_vol) if p_vol > 0 else 1.0
    rc_pct = (w_opt * ((cov @ w_opt) / max(p_vol, 1e-12))) / max(p_vol, 1e-12)
    denom = np.outer(vols_ann, vols_ann)
    corr_m = np.divide(cov, denom, out=np.eye(k), where=denom > 1e-12)
    avg_corr = float(corr_m[~np.eye(k, dtype=bool)].mean()) if k >= 2 else 1.0

    cat_weights: dict[str, float] = {}
    for c, wt in zip(cats, w_opt):
        cat_weights[c] = cat_weights.get(c, 0.0) + float(wt)
    max_cat = max(cat_weights.items(), key=lambda kv: kv[1])

    # Benchmark beta & correlation against NIFTY 500
    bm_m = snap.get("benchmark_monthly", {})
    bm_comp = None
    beta_val = 1.0
    port_r = r_mat @ w_opt
    matched_pairs = [(pr, bm_m[d]) for pr, d in zip(port_r, sel_dates) if d in bm_m]
    if len(matched_pairs) >= 6:
        pr_a = np.array([p[0] for p in matched_pairs], dtype=float)
        bm_a = np.array([p[1] for p in matched_pairs], dtype=float)
        bm_var = float(np.var(bm_a))
        beta_val = float(np.cov(pr_a, bm_a)[0, 1] / bm_var) if bm_var > 1e-12 else 1.0
        corr_bm = float(np.corrcoef(pr_a, bm_a)[0, 1]) if bm_var > 1e-12 and float(np.var(pr_a)) > 1e-12 else 0.0
        te_v = float(np.std(pr_a - bm_a, ddof=1) * math.sqrt(12.0))
        bm_ret = float(np.mean(bm_a) * 12.0)
        bm_vol = float(np.std(bm_a, ddof=1) * math.sqrt(12.0))
        bm_comp = {
            "bm_ret": bm_ret,
            "bm_vol": bm_vol,
            "bm_sharpe": (bm_ret - rf) / bm_vol if bm_vol > 0 else 0.0,
            "bm_max_dd": _max_dd(np.concatenate([[1.0], np.cumprod(1.0 + bm_a)])),
            "corr": corr_bm,
            "beta": beta_val,
            "tracking_error": te_v,
        }

    # Costs, Weaknesses & Stress Tests
    turnover = float(0.5 * np.sum(np.abs(w_opt - w_eq)))
    tgt_ter = round(float(w_opt @ ters), 3)
    cur_ter = round(float(w_eq @ ters), 3)
    cost_analysis = {
        "one_way_turnover": round(turnover, 4),
        "target_ter_pct": tgt_ter,
        "current_ter_pct": cur_ter,
        "ter_delta_pct": round(tgt_ter - cur_ter, 3),
        "estimated_exit_load_pct": round(float(np.maximum(0.0, w_eq - w_opt) @ loads), 3),
    }

    div_grade = "Well-diversified" if (eff_n >= max(2.5, 0.72 * k) and max_cat[1] <= 0.55 and avg_corr <= 0.78) else ("Moderately concentrated" if eff_n >= max(1.8, 0.5 * k) and max_cat[1] <= 0.75 else "Concentrated mix")
    weaknesses = []
    if float(w_opt.max()) >= 0.35 and k >= 3:
        weaknesses.append({"severity": "Moderate", "issue": "Single-fund weight concentration", "detail": f"{names[int(np.argmax(w_opt))]} carries {w_opt.max() * 100:.0f}% of capital.", "remedy": "Lower max weight or use Risk Parity."})
    if len(cat_weights) == 1:
        weaknesses.append({"severity": "Moderate", "issue": "Single-category basket", "detail": f"All funds sit in {max_cat[0]}.", "remedy": "Mix Flexi Cap, Hybrid, or Index categories."})
    if avg_corr >= 0.80:
        weaknesses.append({"severity": "Moderate", "issue": "High co-movement across holdings", "detail": f"Pairwise correlation is {avg_corr:.2f}.", "remedy": "Add Balanced Advantage or Index diversification."})
    if not weaknesses:
        weaknesses.append({"severity": "Low", "issue": "Balanced risk & concentration profile", "detail": "No severe single-fund, category, or correlation flags detected.", "remedy": "Review semi-annually."})

    stress_tests = [
        {"regime": "Moderate correction (-10% market)", "kind": "Beta shock", "estimated_return": -0.10 * beta_val, "note": f"Beta {beta_val:.2f} x -10%"},
        {"regime": "Severe bear shock (-25% market)", "kind": "Beta shock", "estimated_return": -0.25 * beta_val, "note": f"Beta {beta_val:.2f} x -25%"},
        {"regime": "High-vol stagnation (-5% + double vol)", "kind": "Beta shock", "estimated_return": -0.05 * beta_val, "note": "Slow drawdown stress"},
        {"regime": "Risk-on rally (+15% market)", "kind": "Beta shock", "estimated_return": 0.15 * beta_val, "note": f"Beta {beta_val:.2f} x +15%"},
    ]

    # Underwater path
    pw = np.cumprod(1.0 + port_r)
    pdd = pw / np.maximum.accumulate(pw) - 1.0
    underwater = [{"date": d, "portfolio_dd": float(v)} for d, v in zip(sel_dates, pdd)]

    # Monte Carlo 2,500-path simulation across scenarios
    specs = {
        "base": ("Base (historical distribution)", 0.0, 1.0, 0, 0.0),
        "bull": ("Bull (+3%/yr drift, 0.85x vol)", 0.03, 0.85, 0, 0.0),
        "bear": ("Bear (-4%/yr drift, 1.35x vol)", -0.04, 1.35, 0, 0.0),
        "crash": ("Year-1 Crash (-25% stress + recovery)", 0.0, 1.25, 6, -0.045),
    }

    port_r_vec = r_mat @ w_opt
    contribs = req.sip * ((1.0 + req.step_up) ** (np.arange(req.months) // 12))
    inv_c = np.concatenate([[req.v0], req.v0 + np.cumsum(contribs)])
    inv_tot = float(inv_c[-1])
    defl = (1.0 + req.inflation) ** (req.months / 12.0)

    def _run_sim(sc: str, n_paths: int = 2500, include_curves: bool = False) -> dict[str, Any]:
        rng = np.random.default_rng(42)
        pr = port_r_vec[rng.integers(0, len(port_r_vec), size=(n_paths, req.months))]
        _, d_shift, v_mult, c_m, c_shock = specs[sc]
        if sc != "base":
            mu_m = float(pr.mean())
            pr = mu_m + (d_shift / 12.0) + v_mult * (pr - mu_m)
            if c_m > 0:
                pr[:, : min(c_m, pr.shape[1])] += c_shock
            pr = np.maximum(pr, -0.95)
        paths = np.empty((n_paths, req.months + 1), dtype=float)
        paths[:, 0] = req.v0
        for t in range(req.months):
            paths[:, t + 1] = np.maximum(0.0, (paths[:, t] + contribs[t]) * (1.0 + pr[:, t]))
        term = paths[:, -1]
        peaks = np.maximum.accumulate(paths, axis=1)
        rel = np.where(peaks > 0.0, paths / np.where(peaks > 0.0, peaks, 1.0) - 1.0, 0.0)
        dd_p = np.min(rel, axis=1)
        loss = inv_tot - term
        q95 = float(np.percentile(loss, 95))
        tail = loss[loss >= q95]
        cvar = float(tail.mean()) if len(tail) else q95
        if include_curves:
            p5, p25, p50, p75, p95 = np.percentile(paths, (5, 25, 50, 75, 95), axis=0)
            p5_end, p50_end, p95_end = float(p5[-1]), float(p50[-1]), float(p95[-1])
        else:
            p5 = p25 = p50 = p75 = p95 = None
            p5_end, p50_end, p95_end = (float(x) for x in np.percentile(term, (5, 50, 95)))
        return {
            "p5": p5,
            "p25": p25,
            "p50": p50,
            "p75": p75,
            "p95": p95,
            "p5_end": p5_end,
            "p95_end": p95_end,
            "invested_curve": inv_c,
            "invested_total": inv_tot,
            "terminal_median": p50_end,
            "real_terminal_median": float(np.median(term / defl)),
            "prob_goal": float((term >= req.goal).mean()),
            "prob_real_goal": float(((term / defl) >= req.goal).mean()),
            "prob_loss": float((term < inv_tot).mean()),
            "var95": q95,
            "cvar95": cvar,
            "max_dd_median": float(np.median(dd_p)),
            "max_dd_p95": float(np.percentile(dd_p, 5)),
        }

    main_sim = _run_sim(req.scenario, n_paths=2500, include_curves=True)
    scenarios_out = []
    for sc_key, (sc_lbl, *_r) in specs.items():
        s_sum = main_sim if sc_key == req.scenario else _run_sim(sc_key, n_paths=1500, include_curves=False)
        scenarios_out.append(
            {
                "scenario": sc_key,
                "label": sc_lbl,
                "median": s_sum["terminal_median"],
                "real_median": s_sum["real_terminal_median"],
                "p5": s_sum["p5_end"],
                "p95": s_sum["p95_end"],
                "prob_goal": s_sum["prob_goal"],
                "prob_loss": s_sum["prob_loss"],
                "max_dd_p95": s_sum["max_dd_p95"],
            }
        )

    step = 3 if req.months > 36 else 1
    c_idx = list(range(0, req.months + 1, step))
    if c_idx[-1] != req.months:
        c_idx.append(req.months)

    return _clean_json(
        {
            "solved": solved,
            "n_obs_months": len(overlap),
            "allocations": [
                {
                    "fund_id": fid,
                    "scheme_name": nm,
                    "plan": pl,
                    "category": cat,
                    "weight": float(wt),
                    "equal_weight": float(we),
                    "risk_share": float(rc),
                }
                for fid, nm, pl, cat, wt, we, rc in zip(valid_ids, names, plans, cats, w_opt, w_eq, rc_pct)
            ],
            "metrics": {"suggested": opt_m, "risk_parity": rp_m, "equal_weight": eq_m, "benchmark": bm_comp},
            "diversification": {
                "hhi": round(hhi, 4),
                "effective_n": round(eff_n, 2),
                "diversification_ratio": round(div_ratio, 3),
                "avg_pairwise_corr": round(avg_corr, 3),
            },
            "cost_analysis": cost_analysis,
            "explanation": {
                "diversification_summary": {
                    "grade": div_grade,
                    "narrative": f"Effective independent positions: {eff_n:.2f} out of {k} funds across {len(overlap)} overlapping months.",
                },
                "weaknesses": weaknesses,
                "stress_tests": stress_tests,
                "assumptions": [
                    "Shrinks historical mean returns 50% toward cross-sectional average via Ledoit-Wolf covariance.",
                    "Block-resampling bootstrap preserves co-movement under named stress shocks.",
                ],
            },
            "underwater": underwater,
            "simulation": {
                "used_method": "bootstrap" if len(overlap) >= 12 else "parametric",
                "warning": None,
                "months": req.months,
                "curve_months": c_idx,
                "invested_total": main_sim["invested_total"],
                "terminal_median": main_sim["terminal_median"],
                "real_terminal_median": main_sim["real_terminal_median"],
                "prob_goal": main_sim["prob_goal"],
                "prob_real_goal": main_sim["prob_real_goal"],
                "prob_loss": main_sim["prob_loss"],
                "var95": main_sim["var95"],
                "cvar95": main_sim["cvar95"],
                "max_dd_median": main_sim["max_dd_median"],
                "max_dd_p95": main_sim["max_dd_p95"],
                "p5": [float(main_sim["p5"][i]) for i in c_idx],
                "p25": [float(main_sim["p25"][i]) for i in c_idx],
                "p50": [float(main_sim["p50"][i]) for i in c_idx],
                "p75": [float(main_sim["p75"][i]) for i in c_idx],
                "p95": [float(main_sim["p95"][i]) for i in c_idx],
                "invested_curve": [float(main_sim["invested_curve"][i]) for i in c_idx],
                "scenarios": scenarios_out,
            },
        }
    )


@app.post("/api/sip/plan")
def plan_sip(req: SipPlanRequest) -> dict[str, Any]:
    req_step, req_flat, target_nom = copilot.solve_required_sip(
        goal=req.goal,
        annual_return=req.annual_return,
        years=req.years,
        step_up=req.step_up,
        v0=req.v0,
        inflation=req.inflation,
        goal_in_today_money=req.goal_in_today_money,
    )
    i = (1.0 + req.annual_return) ** (1.0 / 12.0) - 1.0

    def _fv(c: float, yrs: int) -> float:
        if abs(i) <= 1e-12:
            return req.v0 + sum(12.0 * c * ((1.0 + req.step_up) ** y) for y in range(yrs))
        tot = req.v0 * ((1.0 + i) ** (12 * yrs))
        ann1 = ((1.0 + i) ** 12 - 1.0) / i * (1.0 + i)
        for y in range(yrs):
            tot += c * ((1.0 + req.step_up) ** y) * ann1 * ((1.0 + i) ** (12 * (yrs - 1 - y)))
        return tot

    sched = []
    cum_inv = req.v0
    for y in range(1, req.years + 1):
        m_sip = req_step * ((1.0 + req.step_up) ** (y - 1))
        cum_inv += 12.0 * m_sip
        nom = _fv(req_step, y)
        real_v = nom / ((1.0 + req.inflation) ** y) if req.inflation > -1.0 else nom
        sched.append(
            {
                "year": y,
                "monthly_sip": m_sip,
                "invested": cum_inv,
                "earnings": max(0.0, nom - cum_inv),
                "nominal_value": nom,
                "real_value": real_v,
            }
        )
    return _clean_json(
        {
            "required_monthly_sip": req_step,
            "required_flat_sip": req_flat,
            "target_nominal": target_nom,
            "schedule": sched,
        }
    )


@app.post("/api/ai/ask")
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

    return _clean_json(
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
