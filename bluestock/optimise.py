"""Shrinkage portfolio estimation, Markowitz/risk-parity optimisation, diversification, and persistence."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from sklearn.covariance import LedoitWolf

from .metrics import max_drawdown


def _clean_returns_matrix(monthly_returns) -> np.ndarray:
    """Validate and coerce monthly return observations into a finite 2D array."""
    r = np.asarray(monthly_returns, dtype=float)
    if r.ndim != 2 or r.shape[0] < 2 or r.shape[1] < 1:
        raise ValueError("monthly_returns must be a 2D array with at least 2 periods and 1 fund")
    valid_rows = np.all(np.isfinite(r), axis=1)
    r = r[valid_rows]
    if r.shape[0] < 2:
        raise ValueError("monthly_returns has fewer than 2 finite overlapping periods")
    return r


def estimate_inputs(
    monthly_returns,
    shrink_mu: float = 0.5,
    cov_method: str = "ledoit_wolf",
) -> tuple[np.ndarray, np.ndarray]:
    """Annualised expected returns (shrunk toward cross-sectional mean) and covariance matrix."""
    r = _clean_returns_matrix(monthly_returns)
    mu_hist = r.mean(axis=0) * 12.0
    mu = (1.0 - shrink_mu) * mu_hist + shrink_mu * mu_hist.mean()
    if cov_method == "sample" and len(r) > r.shape[1] + 1:
        cov = np.cov(r, rowvar=False) * 12.0
    else:
        cov = LedoitWolf().fit(r).covariance_ * 12.0
    cov = np.atleast_2d(np.asarray(cov, dtype=float))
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
    r = _clean_returns_matrix(monthly_returns)
    port_r = r @ w
    cum_vals = np.concatenate([[1.0], np.cumprod(1.0 + port_r)])
    return {
        "ret": ret,
        "vol": vol,
        "sharpe": sharpe_val,
        "max_dd": max_drawdown(cum_vals),
    }


def _project_box_simplex(weights: np.ndarray, w_min: float, w_max: float) -> np.ndarray:
    """Project positive preference weights onto the box-constrained unit simplex via water-filling."""
    w_raw = np.maximum(np.asarray(weights, dtype=float), 0.0)
    if float(w_raw.sum()) <= 0.0:
        w_raw = np.ones_like(w_raw)
    w_raw = w_raw / w_raw.sum()

    def _excess_sum(tau: float) -> float:
        return float(np.clip(tau * w_raw, w_min, w_max).sum()) - 1.0

    lo, hi = 0.0, 1000.0
    while _excess_sum(hi) < 0.0 and hi < 1e9:
        hi *= 2.0
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if _excess_sum(mid) < 0.0:
            lo = mid
        else:
            hi = mid
    proj = np.clip(0.5 * (lo + hi) * w_raw, w_min, w_max)
    return proj / proj.sum()


def inverse_volatility_weights(cov, w_min: float = 0.0, w_max: float = 1.0) -> np.ndarray:
    """Compute inverse-volatility weights projected onto [w_min, w_max] simplex."""
    cov_arr = np.asarray(cov, dtype=float)
    k = cov_arr.shape[0]
    if k * w_max < 1.0 - 1e-9 or k * w_min > 1.0 + 1e-9:
        raise ValueError("limits are infeasible for this number of funds")
    vols = np.sqrt(np.maximum(np.diag(cov_arr), 1e-12))
    return _project_box_simplex(1.0 / vols, w_min, w_max)


def _category_index_groups(
    categories: list[str] | None,
    k: int,
    w_min: float,
    max_category_weight: float | None,
) -> list[tuple[str, list[int]]]:
    """Validate category cap feasibility and return index groups per category."""
    if categories is None or max_category_weight is None or float(max_category_weight) >= 1.0 - 1e-9:
        return []
    if len(categories) != k:
        raise ValueError("categories length must match number of funds")
    cap = float(max_category_weight)
    if cap <= 0.0:
        raise ValueError("max_category_weight must be positive")
    groups: dict[str, list[int]] = {}
    for idx, cat in enumerate(categories):
        key = str(cat or "Uncategorised").strip()
        groups.setdefault(key, []).append(idx)
    if len(groups) * cap < 1.0 - 1e-9:
        raise ValueError(
            f"Category cap {cap * 100:.0f}% across {len(groups)} categories cannot reach 100%. "
            f"Raise cap to at least {np.ceil(100.0 / len(groups)):.0f}%."
        )
    for cat_name, idxs in groups.items():
        if len(idxs) * w_min > cap + 1e-9:
            raise ValueError(
                f"Category '{cat_name}' has {len(idxs)} funds with min {w_min * 100:.0f}% each, exceeding {cap * 100:.0f}% cap."
            )
    return list(groups.items())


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
    categories: list[str] | None = None,
    max_category_weight: float | None = None,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Solve long-only box- and category-constrained Markowitz / risk-parity optimisation."""
    mu_arr = np.asarray(mu, dtype=float)
    cov_arr = np.asarray(cov, dtype=float)
    k = len(mu_arr)
    if k == 0:
        raise ValueError("at least one fund is required")
    if cov_arr.shape != (k, k):
        raise ValueError("cov must be square matching length of mu")
    if w_min > w_max + 1e-9:
        raise ValueError("w_min cannot exceed w_max")
    if k * w_max < 1.0 - 1e-9 or k * w_min > 1.0 + 1e-9:
        raise ValueError("limits are infeasible for this number of funds")

    cat_groups = _category_index_groups(categories, k, w_min, max_category_weight)
    inv_vol_w = inverse_volatility_weights(cov_arr, w_min=w_min, w_max=w_max)

    if objective == "inverse_volatility" and not cat_groups:
        w = inv_vol_w
        vol = float(np.sqrt(w @ cov_arr @ w))
        ret = float(w @ mu_arr)
        _, eq_info = equal_weight_stats(mu_arr, cov_arr, rf=rf)
        return w, {
            "ret": ret,
            "vol": vol,
            "sharpe": float((ret - rf) / vol) if vol > 0 else 0.0,
            "solved": True,
            "equal_weight": eq_info,
        }

    cons: list[dict[str, Any]] = [{"type": "eq", "fun": lambda w: w.sum() - 1.0}]
    for _cname, idxs in cat_groups:
        cap_val = float(max_category_weight)
        cons.append({"type": "ineq", "fun": lambda w, i=idxs, c=cap_val: c - float(w[i].sum())})
    if objective == "target_return":
        if target is None:
            raise ValueError("target return must be provided for objective='target_return'")
        cons.append({"type": "ineq", "fun": lambda w: w @ mu_arr - float(target)})

    def fun(w: np.ndarray) -> float:
        if objective == "max_return":
            return -float(w @ mu_arr)
        if objective == "inverse_volatility":
            return float(np.sum((w - inv_vol_w) ** 2))
        var = max(float(w @ cov_arr @ w), 1e-12)
        if objective == "risk_parity":
            rc_frac = (w * (cov_arr @ w)) / var
            return float(np.sum((rc_frac - (1.0 / k)) ** 2))
        if objective == "max_sharpe":
            return -(float(w @ mu_arr) - rf) / max(np.sqrt(var), 1e-12)
        return var

    rng, best = np.random.default_rng(seed), None
    bounds = [(w_min, w_max)] * k
    starts = max(8, n_starts) if objective == "risk_parity" else n_starts
    for s in range(starts):
        if s == 0 and x0_hint is not None and len(x0_hint) == k:
            w0 = np.asarray(x0_hint, dtype=float)
        elif s == 0 and objective in ("risk_parity", "inverse_volatility"):
            w0 = inv_vol_w.copy()
        else:
            w0 = np.ones(k) / k if s == 0 else rng.dirichlet(np.ones(k))
        import warnings

        w0 = _project_box_simplex(w0, w_min, w_max)
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message="Values in x were outside bounds.*", category=RuntimeWarning)
            res = minimize(
                fun,
                w0,
                method="SLSQP",
                bounds=bounds,
                constraints=cons,
                options={"ftol": 1e-12, "maxiter": 600},
            )
        if res.success and (best is None or res.fun < best.fun):
            x = res.x
            cat_ok = all(float(x[idxs].sum()) <= float(max_category_weight) + 1e-5 for _, idxs in cat_groups)
            if (
                abs(x.sum() - 1.0) <= 1e-5
                and np.all(x >= w_min - 1e-5)
                and np.all(x <= w_max + 1e-5)
                and cat_ok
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


def diversification_analysis(
    weights,
    cov,
    categories: list[str] | None = None,
) -> dict[str, Any]:
    """Compute Herfindahl concentration, Effective N, Diversification Ratio, and risk contributions."""
    w = np.asarray(weights, dtype=float)
    cov_arr = np.asarray(cov, dtype=float)
    k = len(w)
    hhi = float(np.sum(w**2))
    eff_n = float(1.0 / hhi) if hhi > 1e-12 else float(k)

    vols = np.sqrt(np.maximum(np.diag(cov_arr), 1e-12))
    port_var = float(w @ cov_arr @ w)
    port_vol = float(np.sqrt(max(port_var, 1e-12)))
    div_ratio = float((w @ vols) / port_vol) if port_vol > 0 else 1.0

    mrc = (cov_arr @ w) / port_vol if port_vol > 0 else np.zeros(k)
    rc_pct = (w * mrc) / port_vol if port_vol > 0 else np.ones(k) / k

    avg_corr = 1.0
    if k >= 2:
        denom = np.outer(vols, vols)
        corr = np.divide(cov_arr, denom, out=np.eye(k), where=denom > 1e-12)
        off_diag = corr[~np.eye(k, dtype=bool)]
        avg_corr = float(off_diag.mean()) if len(off_diag) else 1.0

    cat_weights: dict[str, float] = {}
    if categories is not None and len(categories) == k:
        for cat, wt in zip(categories, w):
            c_key = str(cat or "Uncategorised")
            cat_weights[c_key] = cat_weights.get(c_key, 0.0) + float(wt)

    return {
        "hhi": round(hhi, 4),
        "effective_n": round(eff_n, 2),
        "diversification_ratio": round(div_ratio, 3),
        "avg_pairwise_corr": round(avg_corr, 3),
        "risk_contributions": rc_pct.tolist(),
        "category_weights": cat_weights,
    }


def turnover_and_cost_analysis(
    target_weights,
    current_weights=None,
    expense_ratios: list[float] | np.ndarray | None = None,
    exit_loads: list[float] | np.ndarray | None = None,
) -> dict[str, float | None]:
    """Compute rebalancing turnover, weighted TER comparison (informational), and exit-load drag."""
    w_tgt = np.asarray(target_weights, dtype=float)
    k = len(w_tgt)
    w_cur = np.ones(k, dtype=float) / k if current_weights is None else np.asarray(current_weights, dtype=float)
    one_way_turnover = float(0.5 * np.sum(np.abs(w_tgt - w_cur)))

    tgt_ter = cur_ter = ter_delta = None
    if expense_ratios is not None and len(expense_ratios) == k:
        ter = np.nan_to_num(np.asarray(expense_ratios, dtype=float), nan=0.0)
        tgt_ter = float(w_tgt @ ter)
        cur_ter = float(w_cur @ ter)
        ter_delta = float(tgt_ter - cur_ter)

    exit_drag = None
    if exit_loads is not None and len(exit_loads) == k:
        loads = np.nan_to_num(np.asarray(exit_loads, dtype=float), nan=0.0)
        sold = np.maximum(0.0, w_cur - w_tgt)
        exit_drag = float(sold @ loads)

    return {
        "one_way_turnover": round(one_way_turnover, 4),
        "target_ter_pct": None if tgt_ter is None else round(tgt_ter, 3),
        "current_ter_pct": None if cur_ter is None else round(cur_ter, 3),
        "ter_delta_pct": None if ter_delta is None else round(ter_delta, 3),
        "estimated_exit_load_pct": None if exit_drag is None else round(exit_drag, 3),
    }


def benchmark_comparison(
    bm_monthly_returns: pd.Series | np.ndarray | None,
    port_monthly_returns: pd.Series | np.ndarray,
    rf: float = 0.065,
) -> dict[str, float] | None:
    """Compute benchmark risk-return metrics and portfolio beta/correlation/tracking error over matched months."""
    if bm_monthly_returns is None:
        return None
    if isinstance(bm_monthly_returns, pd.Series) and isinstance(port_monthly_returns, pd.Series):
        joined = pd.concat([port_monthly_returns.rename("p"), bm_monthly_returns.rename("b")], axis=1).dropna()
        if len(joined) < 6:
            return None
        p_arr = joined["p"].to_numpy(dtype=float)
        b_arr = joined["b"].to_numpy(dtype=float)
    else:
        p_arr = np.asarray(port_monthly_returns, dtype=float)
        b_arr = np.asarray(bm_monthly_returns, dtype=float)
        if len(p_arr) != len(b_arr) or len(p_arr) < 6:
            return None

    b_ret = float(b_arr.mean() * 12.0)
    b_vol = float(b_arr.std(ddof=1) * np.sqrt(12.0))
    b_sharpe = float((b_ret - rf) / b_vol) if b_vol > 0 else 0.0
    b_mdd = max_drawdown(np.concatenate([[1.0], np.cumprod(1.0 + b_arr)]))
    b_var = float(np.var(b_arr, ddof=1))
    beta = float(np.cov(p_arr, b_arr, ddof=1)[0, 1] / b_var) if b_var > 1e-12 else 0.0
    corr = float(np.corrcoef(p_arr, b_arr)[0, 1]) if float(p_arr.std(ddof=1)) > 1e-12 and float(b_arr.std(ddof=1)) > 1e-12 else 0.0
    te = float((p_arr - b_arr).std(ddof=1) * np.sqrt(12.0))
    return {
        "bm_ret": b_ret,
        "bm_vol": b_vol,
        "bm_sharpe": b_sharpe,
        "bm_max_dd": b_mdd,
        "corr": round(corr, 3),
        "beta": round(beta, 3),
        "tracking_error": te,
    }


def covariance_assumptions_note(n_obs: int, n_funds: int, cov_method: str) -> dict[str, Any]:
    """Document covariance estimation assumptions, T/K sample ratio, and key model limitations."""
    ratio = round(n_obs / max(n_funds, 1), 1)
    method_desc = (
        "Ledoit-Wolf linear shrinkage pulls noisy sample off-diagonals toward a constant-correlation target for numerical stability."
        if cov_method != "sample"
        else "Unregularized sample covariance relies purely on historical monthly cross-products."
    )
    limitations = [
        "Past return shrinkage reduces extreme allocations, yet expected returns remain backward-looking proxies.",
        "Historical correlation matrices tighten toward 1.0 during broad equity drawdowns, reducing crisis diversification.",
        "Ongoing Total Expense Ratios (TER) are already deducted in AMFI NAVs and are not double-subtracted.",
    ]
    if n_obs < 36:
        limitations.insert(0, f"Short overlapping look-back ({n_obs} months, T/K={ratio:.1f}): parameter uncertainty is elevated.")
    return {"n_obs": int(n_obs), "n_funds": int(n_funds), "obs_per_fund": ratio, "method_summary": method_desc, "limitations": limitations}


def efficient_frontier(
    mu,
    cov,
    rf: float = 0.065,
    w_min: float = 0.05,
    w_max: float = 0.45,
    n_points: int = 25,
    seed: int = 0,
    categories: list[str] | None = None,
    max_category_weight: float | None = None,
) -> pd.DataFrame:
    """Trace the constrained efficient frontier from minimum-variance to maximum feasible return."""
    mu_arr = np.asarray(mu, dtype=float)
    cov_arr = np.asarray(cov, dtype=float)
    w_prev, min_info = optimise(
        mu_arr,
        cov_arr,
        objective="min_variance",
        rf=rf,
        w_min=w_min,
        w_max=w_max,
        seed=seed,
        categories=categories,
        max_category_weight=max_category_weight,
    )
    _, max_info = optimise(
        mu_arr,
        cov_arr,
        objective="max_return",
        rf=rf,
        w_min=w_min,
        w_max=w_max,
        seed=seed,
        categories=categories,
        max_category_weight=max_category_weight,
    )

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
            categories=categories,
            max_category_weight=max_category_weight,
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
    categories: list[str] | None = None,
    max_category_weight: float | None = None,
) -> pd.DataFrame:
    """Sample feasible long-only portfolios inside box and optional category constraints."""
    mu_arr = np.asarray(mu, dtype=float)
    cov_arr = np.asarray(cov, dtype=float)
    k = len(mu_arr)
    if k * w_max < 1.0 - 1e-9 or k * w_min > 1.0 + 1e-9:
        raise ValueError("limits are infeasible for this number of funds")
    cat_groups = _category_index_groups(categories, k, w_min, max_category_weight)

    rng = np.random.default_rng(seed)
    rem = 1.0 - k * w_min
    cap = w_max - w_min
    records = []
    attempts = 0
    while len(records) < n_samples and attempts < n_samples * 50:
        attempts += 1
        draw = rng.dirichlet(np.ones(k)) * rem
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
        cat_ok = all(float(w[idxs].sum()) <= float(max_category_weight) + 1e-5 for _, idxs in cat_groups)
        if cat_ok and abs(w.sum() - 1.0) <= 1e-5 and np.all(w >= w_min - 1e-5) and np.all(w <= w_max + 1e-5):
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
