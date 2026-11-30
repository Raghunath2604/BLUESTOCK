"""Shrinkage portfolio input estimation, Markowitz optimisation, efficient frontier, and persistence."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from sklearn.covariance import LedoitWolf

from .metrics import max_drawdown


def estimate_inputs(
    monthly_returns,
    shrink_mu: float = 0.5,
    cov_method: str = "ledoit_wolf",
) -> tuple[np.ndarray, np.ndarray]:
    """Annualised expected returns (shrunk toward cross-sectional mean) and covariance matrix."""
    R = np.asarray(monthly_returns, dtype=float)
    mu_hist = R.mean(axis=0) * 12.0
    mu = (1.0 - shrink_mu) * mu_hist + shrink_mu * mu_hist.mean()
    if cov_method == "sample" and len(R) > R.shape[1] + 1:
        cov = np.cov(R, rowvar=False) * 12.0
    else:
        cov = LedoitWolf().fit(R).covariance_ * 12.0
    # Guarantee positive definiteness numerically
    cov = 0.5 * (cov + cov.T) + 1e-8 * np.eye(cov.shape[0])
    return mu, cov


def equal_weight_stats(mu: np.ndarray, cov: np.ndarray, rf: float = 0.065) -> tuple[np.ndarray, dict[str, float]]:
    """Compute 1/N benchmark portfolio weights and risk-return summary."""
    k = len(mu)
    w = np.ones(k, dtype=float) / k
    vol = float(np.sqrt(w @ cov @ w))
    ret = float(w @ mu)
    return w, {"ret": ret, "vol": vol, "sharpe": float((ret - rf) / vol) if vol > 0 else 0.0}


def portfolio_metrics(
    weights: np.ndarray,
    monthly_returns: np.ndarray,
    mu: np.ndarray,
    cov: np.ndarray,
    rf: float = 0.065,
) -> dict[str, float]:
    """Return annualised return, volatility, Sharpe ratio, and historical max drawdown."""
    w = np.asarray(weights, dtype=float)
    ret = float(w @ mu)
    vol = float(np.sqrt(w @ cov @ w))
    sharpe_val = float((ret - rf) / vol) if vol > 0 else 0.0
    R = np.asarray(monthly_returns, dtype=float)
    port_r = R @ w
    cum_vals = np.concatenate([[1.0], np.cumprod(1.0 + port_r)])
    return {
        "ret": ret,
        "vol": vol,
        "sharpe": sharpe_val,
        "max_dd": max_drawdown(cum_vals),
    }


def optimise(
    mu,
    cov,
    objective: str = "max_sharpe",
    rf: float = 0.065,
    w_min: float = 0.05,
    w_max: float = 0.45,
    target: float | None = None,
    n_starts: int = 6,
    seed: int = 0,
    x0_hint: np.ndarray | None = None,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Solve long-only box-constrained Markowitz optimisation using multi-start SLSQP."""
    mu_arr = np.asarray(mu, dtype=float)
    cov_arr = np.asarray(cov, dtype=float)
    k = len(mu_arr)
    if k == 0:
        raise ValueError("at least one fund is required")
    if k * w_max < 1.0 - 1e-9 or k * w_min > 1.0 + 1e-9:
        raise ValueError("limits are infeasible for this number of funds")

    cons = [{"type": "eq", "fun": lambda w: w.sum() - 1.0}]
    if objective == "target_return":
        if target is None:
            raise ValueError("target return must be provided for objective='target_return'")
        cons.append({"type": "ineq", "fun": lambda w: w @ mu_arr - float(target)})

    def fun(w: np.ndarray) -> float:
        if objective == "max_return":
            return -float(w @ mu_arr)
        var = float(w @ cov_arr @ w)
        if objective == "max_sharpe":
            return -(float(w @ mu_arr) - rf) / max(np.sqrt(var), 1e-12)
        return var

    rng, best = np.random.default_rng(seed), None
    bounds = [(w_min, w_max)] * k
    for s in range(n_starts):
        if s == 0 and x0_hint is not None and len(x0_hint) == k:
            w0 = np.asarray(x0_hint, dtype=float)
        else:
            w0 = np.ones(k) / k if s == 0 else rng.dirichlet(np.ones(k))
        w0 = np.clip(w0, w_min, w_max)
        w0 = w0 / w0.sum()
        res = minimize(
            fun,
            w0,
            method="SLSQP",
            bounds=bounds,
            constraints=cons,
            options={"ftol": 1e-12, "maxiter": 500},
        )
        if res.success and (best is None or res.fun < best.fun):
            # Verify constraints within tolerance
            x = res.x
            if (
                abs(x.sum() - 1.0) <= 1e-5
                and np.all(x >= w_min - 1e-5)
                and np.all(x <= w_max + 1e-5)
                and (objective != "target_return" or float(x @ mu_arr) >= float(target) - 1e-5)
            ):
                best = res

    solved = best is not None
    w = best.x / best.x.sum() if solved else np.ones(k) / k
    vol = float(np.sqrt(w @ cov_arr @ w))
    ret = float(w @ mu_arr)
    _, eq_info = equal_weight_stats(mu_arr, cov_arr, rf=rf)
    return w, {
        "ret": ret,
        "vol": vol,
        "sharpe": float((ret - rf) / vol) if vol > 0 else 0.0,
        "solved": solved,
        "equal_weight": eq_info,
    }


def efficient_frontier(
    mu,
    cov,
    rf: float = 0.065,
    w_min: float = 0.05,
    w_max: float = 0.45,
    n_points: int = 25,
    seed: int = 0,
) -> pd.DataFrame:
    """Trace the constrained efficient frontier from minimum-variance to maximum feasible return."""
    mu_arr = np.asarray(mu, dtype=float)
    cov_arr = np.asarray(cov, dtype=float)
    w_prev, min_info = optimise(mu_arr, cov_arr, objective="min_variance", rf=rf, w_min=w_min, w_max=w_max, seed=seed)
    _, max_info = optimise(mu_arr, cov_arr, objective="max_return", rf=rf, w_min=w_min, w_max=w_max, seed=seed)

    r_low = min_info["ret"]
    r_high = max(r_low + 1e-6, max_info["ret"])
    targets = np.linspace(r_low, r_high, n_points)

    rows = []
    for tgt in targets:
        w, info = optimise(
            mu_arr,
            cov_arr,
            objective="target_return",
            rf=rf,
            w_min=w_min,
            w_max=w_max,
            target=float(tgt),
            n_starts=2,
            seed=seed,
            x0_hint=w_prev,
        )
        if info["solved"]:
            w_prev = w
            rows.append(
                {
                    "target_ret": float(tgt),
                    "ret": info["ret"],
                    "vol": info["vol"],
                    "sharpe": info["sharpe"],
                    "weights": w.tolist(),
                }
            )

    df = pd.DataFrame(rows)
    if df.empty:
        return df
    # Enforce strictly upper efficient envelope (non-decreasing ret and vol)
    df = df.sort_values(["ret", "vol"]).reset_index(drop=True)
    kept = []
    max_ret_seen = -np.inf
    for _, row in df.iterrows():
        if row["ret"] >= max_ret_seen - 1e-7:
            kept.append(row)
            max_ret_seen = max(max_ret_seen, float(row["ret"]))
    return pd.DataFrame(kept).reset_index(drop=True)


def sample_random_portfolios(
    mu,
    cov,
    rf: float = 0.065,
    w_min: float = 0.05,
    w_max: float = 0.45,
    n_samples: int = 400,
    seed: int = 42,
) -> pd.DataFrame:
    """Sample feasible long-only portfolios inside [w_min, w_max] for the frontier scatter cloud."""
    mu_arr = np.asarray(mu, dtype=float)
    cov_arr = np.asarray(cov, dtype=float)
    k = len(mu_arr)
    if k * w_max < 1.0 - 1e-9 or k * w_min > 1.0 + 1e-9:
        raise ValueError("limits are infeasible for this number of funds")

    rng = np.random.default_rng(seed)
    rem = 1.0 - k * w_min
    cap = w_max - w_min
    records = []
    attempts = 0
    while len(records) < n_samples and attempts < n_samples * 40:
        attempts += 1
        draw = rng.dirichlet(np.ones(k)) * rem
        # Project iterative cap onto [0, cap]
        w = np.full(k, w_min)
        extra = draw.copy()
        for _ in range(k + 2):
            over = extra > cap
            if not over.any():
                break
            excess = float((extra[over] - cap).sum())
            extra[over] = cap
            under = ~over & (extra < cap - 1e-12)
            if not under.any():
                break
            extra[under] += excess * (cap - extra[under]) / max(float((cap - extra[under]).sum()), 1e-12)
        w = w + extra
        if abs(w.sum() - 1.0) <= 1e-5 and np.all(w >= w_min - 1e-5) and np.all(w <= w_max + 1e-5):
            vol = float(np.sqrt(w @ cov_arr @ w))
            ret = float(w @ mu_arr)
            records.append({"ret": ret, "vol": vol, "sharpe": float((ret - rf) / vol) if vol > 0 else 0.0})

    return pd.DataFrame(records)


def save_portfolio(
    con: sqlite3.Connection,
    name: str,
    fund_ids: list[int],
    weights: list[float] | np.ndarray,
    params: dict[str, Any] | None = None,
) -> int:
    """Persist a portfolio and its fund weights in SQLite and return portfolio_id."""
    if len(fund_ids) != len(weights) or not fund_ids:
        raise ValueError("fund_ids and weights must be non-empty and equal length")
    with con:
        cur = con.cursor()
        cur.execute(
            "INSERT INTO portfolios (name, params_json) VALUES (?, ?)",
            (name.strip(), json.dumps(params or {})),
        )
        pid = int(cur.lastrowid)
        cur.executemany(
            "INSERT INTO portfolio_weights (portfolio_id, fund_id, weight) VALUES (?, ?, ?)",
            [(pid, int(fid), float(wt)) for fid, wt in zip(fund_ids, weights)],
        )
    return pid


def load_portfolio(con: sqlite3.Connection, portfolio_id: int) -> dict[str, Any]:
    """Reload a saved portfolio and its fund weights from SQLite."""
    row = con.execute(
        "SELECT portfolio_id, name, created_at, params_json FROM portfolios WHERE portfolio_id = ?",
        (int(portfolio_id),),
    ).fetchone()
    if row is None:
        raise KeyError(f"Portfolio {portfolio_id} not found")
    weights_df = pd.read_sql(
        """
        SELECT pw.fund_id, f.scheme_code, f.scheme_name, f.category, pw.weight
        FROM portfolio_weights pw
        JOIN funds f USING (fund_id)
        WHERE pw.portfolio_id = ?
        ORDER BY pw.weight DESC
        """,
        con,
        params=[int(portfolio_id)],
    )
    return {
        "portfolio_id": int(row[0]),
        "name": row[1],
        "created_at": row[2],
        "params": json.loads(row[3] or "{}"),
        "weights_df": weights_df,
    }


def list_portfolios(con: sqlite3.Connection) -> pd.DataFrame:
    """List saved portfolios ordered by most recent."""
    return pd.read_sql(
        """
        SELECT p.portfolio_id, p.name, p.created_at, p.params_json, COUNT(pw.fund_id) AS n_funds
        FROM portfolios p
        LEFT JOIN portfolio_weights pw USING (portfolio_id)
        GROUP BY p.portfolio_id
        ORDER BY p.portfolio_id DESC
        """,
        con,
    )
