"""Monte Carlo SIP wealth projection (bootstrap, parametric, scenarios, step-up, and risk summaries)."""

from __future__ import annotations

from typing import Any

import numpy as np

from .metrics import max_drawdown, var_cvar

SCENARIO_SPECS: dict[str, dict[str, Any]] = {
    "base": {
        "label": "Base (historical distribution)",
        "annual_drift_shift": 0.0,
        "vol_mult": 1.0,
        "crash_months": 0,
        "crash_monthly_shock": 0.0,
    },
    "bull": {
        "label": "Bull (+3%/yr drift, 0.85x vol)",
        "annual_drift_shift": 0.03,
        "vol_mult": 0.85,
        "crash_months": 0,
        "crash_monthly_shock": 0.0,
    },
    "bear": {
        "label": "Bear (-4%/yr drift, 1.35x vol)",
        "annual_drift_shift": -0.04,
        "vol_mult": 1.35,
        "crash_months": 0,
        "crash_monthly_shock": 0.0,
    },
    "crash": {
        "label": "Year-1 Crash (-25% stress + recovery)",
        "annual_drift_shift": 0.0,
        "vol_mult": 1.25,
        "crash_months": 6,
        "crash_monthly_shock": -0.045,
    },
}


def sip_contribution_schedule(months: int, sip: float, step_up: float = 0.0) -> np.ndarray:
    """Return start-of-month contribution array across `months` with annual step-up."""
    if months < 1:
        raise ValueError("months must be >= 1")
    if sip < 0 or step_up < 0:
        raise ValueError("sip and step_up must be non-negative")
    year_idx = np.arange(months, dtype=int) // 12
    return float(sip) * ((1.0 + float(step_up)) ** year_idx)


def _apply_scenario(pr: np.ndarray, scenario: str) -> np.ndarray:
    """Transform sampled monthly portfolio returns according to a named market scenario."""
    spec = SCENARIO_SPECS.get(scenario)
    if spec is None:
        raise ValueError(f"Unknown scenario '{scenario}'. Choose from {list(SCENARIO_SPECS)}")
    if scenario == "base":
        return pr
    mu_m = float(pr.mean())
    drift_m = float(spec["annual_drift_shift"]) / 12.0
    out = mu_m + drift_m + float(spec["vol_mult"]) * (pr - mu_m)
    crash_m = int(spec["crash_months"])
    if crash_m > 0:
        horizon = min(crash_m, out.shape[1])
        out[:, :horizon] = out[:, :horizon] + float(spec["crash_monthly_shock"])
    return np.maximum(out, -0.95)


def simulate_paths(
    R,
    w,
    v0: float,
    sip: float,
    months: int = 60,
    n_paths: int = 10000,
    seed: int = 42,
    method: str = "bootstrap",
    step_up: float = 0.0,
    scenario: str = "base",
) -> np.ndarray:
    """Simulate wealth paths under start-of-month SIP (with annual step-up) and market scenario.

    Conventions:
    - Contributions `c_t` occur at the start of each month (`v_{t+1} = (v_t + c_t) * (1 + r_t)`).
    - `bootstrap` resamples joint monthly historical vectors across funds, preserving cross-fund dependence.
    - `parametric` draws from a multivariate normal distribution parameterized by historical mean and covariance.
    """
    R_arr, w_arr = np.asarray(R, dtype=float), np.asarray(w, dtype=float)
    if R_arr.ndim != 2 or R_arr.shape[0] < 1:
        raise ValueError("R must be a non-empty 2D array")
    if len(w_arr) != R_arr.shape[1]:
        raise ValueError("weights length must match columns in R")
    if months < 1 or n_paths < 1:
        raise ValueError("months and n_paths must be >= 1")
    if v0 < 0 or sip < 0 or step_up < 0:
        raise ValueError("v0, sip, and step_up must be non-negative")

    rng = np.random.default_rng(seed)
    if method == "bootstrap":
        pr = R_arr[rng.integers(0, len(R_arr), size=(n_paths, months))] @ w_arr
    else:
        cov = np.cov(R_arr.T) if R_arr.shape[1] > 1 else np.array([[float(np.var(R_arr))]])
        cov = np.atleast_2d(cov) + 1e-8 * np.eye(R_arr.shape[1])
        pr = rng.multivariate_normal(R_arr.mean(axis=0), cov, size=(n_paths, months)) @ w_arr

    pr = _apply_scenario(pr, scenario=scenario)
    contribs = sip_contribution_schedule(months, sip, step_up=step_up)

    v = np.empty((n_paths, months + 1), dtype=float)
    v[:, 0] = float(v0)
    for t in range(months):
        v[:, t + 1] = np.maximum(0.0, (v[:, t] + contribs[t]) * (1.0 + pr[:, t]))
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
    step_up: float = 0.0,
    scenario: str = "base",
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
    paths = simulate_paths(
        R_arr,
        w,
        v0,
        sip,
        months=months,
        n_paths=n_paths,
        seed=seed,
        method=used_method,
        step_up=step_up,
        scenario=scenario,
    )
    return paths, used_method, warning_msg


def summarise(
    v: np.ndarray,
    goal: float | None = None,
    v0: float = 0.0,
    sip: float = 0.0,
    step_up: float = 0.0,
    inflation: float = 0.0,
) -> dict[str, Any]:
    """Compute percentile fan curves, invested trajectory, VaR/CVaR, drawdowns, and real/nominal goal odds."""
    months = v.shape[1] - 1
    term = v[:, -1]
    contribs = sip_contribution_schedule(months, sip, step_up=step_up) if months > 0 else np.array([], dtype=float)
    invested_curve = np.concatenate([[float(v0)], float(v0) + np.cumsum(contribs)])
    invested = float(invested_curve[-1])

    out: dict[str, Any] = {f"p{q}": np.percentile(v, q, axis=0) for q in (5, 10, 25, 50, 75, 90, 95)}
    loss = invested - term
    var95, cvar95 = var_cvar(loss, alpha=0.95)

    if len(v) <= 2000:
        dd_paths = np.array([max_drawdown(row) for row in v], dtype=float)
    else:
        peaks = np.maximum.accumulate(v, axis=1)
        rel = np.where(peaks > 0.0, v / np.where(peaks > 0.0, peaks, 1.0) - 1.0, np.nan)
        has_pos = np.any(peaks > 0.0, axis=1)
        dd_paths = np.zeros(len(v), dtype=float)
        if has_pos.any():
            dd_paths[has_pos] = np.nanmin(rel[has_pos], axis=1)

    years = months / 12.0
    deflator = (1.0 + max(float(inflation), 0.0)) ** years if years > 0 else 1.0
    real_term = term / deflator

    out.update(
        invested_total=invested,
        invested_curve=invested_curve,
        terminal_values=term,
        terminal_median=float(np.median(term)),
        real_terminal_median=float(np.median(real_term)),
        real_p5=float(np.percentile(real_term, 5)),
        real_p95=float(np.percentile(real_term, 95)),
        var95=var95,
        cvar95=cvar95,
        max_dd_median=float(np.median(dd_paths)),
        max_dd_p95=float(np.percentile(dd_paths, 5)),
        prob_loss=float((term < invested).mean()),
        prob_dd_20=float((dd_paths <= -0.20).mean()),
    )
    if goal is not None:
        out["prob_goal"] = float((term >= goal).mean())
        out["prob_real_goal"] = float((real_term >= goal).mean())
    return out


def simulate_scenarios(
    R,
    w,
    v0: float,
    sip: float,
    months: int = 60,
    n_paths: int = 4000,
    seed: int = 42,
    method: str = "bootstrap",
    step_up: float = 0.0,
    inflation: float = 0.0,
    goal: float | None = None,
) -> list[dict[str, Any]]:
    """Run all defined market scenarios under matched portfolio weights and contributions."""
    rows: list[dict[str, Any]] = []
    for key, spec in SCENARIO_SPECS.items():
        paths, used_method, _ = simulate_with_fallback(
            R,
            w,
            v0,
            sip,
            months=months,
            n_paths=n_paths,
            seed=seed,
            method=method,
            step_up=step_up,
            scenario=key,
        )
        s = summarise(paths, goal=goal, v0=v0, sip=sip, step_up=step_up, inflation=inflation)
        rows.append(
            {
                "scenario": key,
                "label": spec["label"],
                "used_method": used_method,
                "p5": float(s["p5"][-1]),
                "median": float(s["terminal_median"]),
                "real_median": float(s["real_terminal_median"]),
                "p95": float(s["p95"][-1]),
                "prob_goal": s.get("prob_goal"),
                "prob_real_goal": s.get("prob_real_goal"),
                "prob_loss": float(s["prob_loss"]),
                "max_dd_median": float(s["max_dd_median"]),
                "max_dd_p95": float(s["max_dd_p95"]),
                "var95": float(s["var95"]),
                "cvar95": float(s["cvar95"]),
            }
        )
    return rows
