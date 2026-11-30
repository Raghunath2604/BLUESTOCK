"""Monte Carlo SIP wealth projection (bootstrap and parametric normal) and risk summaries."""

from __future__ import annotations

from typing import Any

import numpy as np

from .metrics import max_drawdown, var_cvar


def simulate_paths(
    R,
    w,
    v0: float,
    sip: float,
    months: int = 60,
    n_paths: int = 10000,
    seed: int = 42,
    method: str = "bootstrap",
) -> np.ndarray:
    """R: (T, K) historical monthly returns. SIP is added at the start of each month."""
    R_arr, w_arr = np.asarray(R, dtype=float), np.asarray(w, dtype=float)
    rng = np.random.default_rng(seed)
    if method == "bootstrap":  # resample joint monthly vectors: keeps cross-fund dependence
        pr = R_arr[rng.integers(0, len(R_arr), size=(n_paths, months))] @ w_arr
    else:  # parametric multivariate normal
        cov = np.cov(R_arr.T) if R_arr.shape[1] > 1 else np.array([[float(np.var(R_arr))]])
        cov = np.atleast_2d(cov) + 1e-8 * np.eye(R_arr.shape[1])
        pr = rng.multivariate_normal(R_arr.mean(axis=0), cov, size=(n_paths, months)) @ w_arr

    v = np.empty((n_paths, months + 1), dtype=float)
    v[:, 0] = v0
    for t in range(months):
        v[:, t + 1] = np.maximum(0.0, (v[:, t] + sip) * (1.0 + pr[:, t]))
    return v


def simulate_with_fallback(
    R,
    w,
    v0: float,
    sip: float,
    months: int = 60,
    n_paths: int = 10000,
    seed: int = 42,
    method: str = "bootstrap",
    min_months: int = 12,
) -> tuple[np.ndarray, str, str | None]:
    """Run Monte Carlo simulation, falling back to parametric normal if history is too short."""
    R_arr = np.asarray(R, dtype=float)
    used_method = method
    warning_msg: str | None = None
    if method == "bootstrap" and len(R_arr) < min_months:
        used_method = "parametric"
        warning_msg = (
            f"Only {len(R_arr)} monthly return periods available (< {min_months}); "
            "switched to parametric multivariate normal simulation."
        )
    paths = simulate_paths(R_arr, w, v0, sip, months=months, n_paths=n_paths, seed=seed, method=used_method)
    return paths, used_method, warning_msg


def summarise(v: np.ndarray, goal: float | None = None, v0: float = 0.0, sip: float = 0.0) -> dict[str, Any]:
    """Compute percentile fan curves, invested trajectory, terminal VaR/CVaR, drawdown, and goal odds."""
    months = v.shape[1] - 1
    term = v[:, -1]
    invested = float(v0 + sip * months)
    invested_curve = v0 + sip * np.arange(months + 1, dtype=float)

    out: dict[str, Any] = {f"p{q}": np.percentile(v, q, axis=0) for q in (5, 10, 25, 50, 75, 90, 95)}
    loss = invested - term
    var95, cvar95 = var_cvar(loss, alpha=0.95)
    dd_paths = np.array([max_drawdown(row) for row in v]) if len(v) <= 2000 else (v / np.maximum.accumulate(v, axis=1) - 1).min(axis=1)

    out.update(
        invested_total=invested,
        invested_curve=invested_curve,
        terminal_values=term,
        terminal_median=float(np.median(term)),
        var95=var95,
        cvar95=cvar95,
        max_dd_median=float(np.median(dd_paths)),
    )
    if goal is not None:
        out["prob_goal"] = float((term >= goal).mean())
    return out
