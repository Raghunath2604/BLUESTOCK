"""Systematic Investment Plan (SIP) compounding math, inflation adjustment, XIRR, and historical NAV backtest."""

from __future__ import annotations

import numpy as np
import pandas as pd


def monthly_rate(annual: float) -> float:
    """Convert an effective annual return r into the equivalent monthly compounding rate (1+r)**(1/12)-1."""
    if annual <= -1.0:
        raise ValueError("annual return must be greater than -100%")
    return float((1.0 + annual) ** (1.0 / 12.0) - 1.0)


def future_value(c: float, annual: float, years: int, step_up: float = 0.0, v0: float = 0.0) -> float:
    """Exact start-of-month SIP future value with annual step-up and optional starting corpus v0.

    Conventions:
    - Contributions occur at the start of each month (annuity-due).
    - Monthly compounding follows effective annual equivalence: i = (1 + annual)**(1/12) - 1.
    - Step-up raises monthly contribution by `(1 + step_up)**y` in investment year `y` (0-indexed).
    - Safely handles `annual == 0.0` (exact sum without division by zero).
    """
    if years < 0:
        raise ValueError("years must be non-negative")
    if c < 0 or v0 < 0:
        raise ValueError("SIP contribution and initial value must be non-negative")
    if years == 0:
        return float(v0)

    i = monthly_rate(annual)
    if abs(i) <= 1e-12:
        total = float(v0)
        for y in range(years):
            total += 12.0 * float(c) * ((1.0 + step_up) ** y)
        return float(total)

    total = float(v0) * ((1.0 + i) ** (12 * years))
    annuity_factor_1y = ((1.0 + i) ** 12 - 1.0) / i * (1.0 + i)
    for y in range(years):
        yearly_sip = float(c) * ((1.0 + step_up) ** y)
        total += yearly_sip * annuity_factor_1y * ((1.0 + i) ** (12 * (years - 1 - y)))
    return float(total)


def required_sip(
    goal: float,
    annual: float,
    years: int,
    step_up: float = 0.0,
    v0: float = 0.0,
    inflation: float = 0.0,
    goal_in_today_money: bool = False,
) -> float:
    """Solve initial monthly SIP needed to reach `goal` (optionally escalated for `inflation`)."""
    if years <= 0:
        raise ValueError("years must be positive")
    target_nominal = float(goal) * ((1.0 + float(inflation)) ** years) if goal_in_today_money else float(goal)
    fv_v0 = float(v0) * ((1.0 + monthly_rate(annual)) ** (12 * years))
    rest = target_nominal - fv_v0
    denom = future_value(1.0, annual, years, step_up=step_up, v0=0.0)
    return float(max(rest, 0.0) / max(denom, 1e-12))


def inflation_adjusted_value(nominal_value: float, inflation: float, years: float) -> float:
    """Deflate a future nominal rupee corpus into today's constant purchasing power."""
    if years <= 0 or inflation <= -1.0:
        return float(nominal_value)
    return float(nominal_value / ((1.0 + float(inflation)) ** float(years)))


def sip_yearly_schedule(
    c: float,
    annual: float,
    years: int,
    step_up: float = 0.0,
    v0: float = 0.0,
    inflation: float = 0.0,
) -> pd.DataFrame:
    """Compute year-by-year principal contributed, investment gains, nominal corpus, and real value."""
    rows = []
    cum_invested = float(v0)
    for y in range(1, int(years) + 1):
        yearly_contrib = 12.0 * float(c) * ((1.0 + step_up) ** (y - 1))
        cum_invested += yearly_contrib
        nom_val = future_value(c, annual, y, step_up=step_up, v0=v0)
        real_val = inflation_adjusted_value(nom_val, inflation=inflation, years=y)
        rows.append(
            {
                "year": y,
                "monthly_sip": float(c) * ((1.0 + step_up) ** (y - 1)),
                "invested": cum_invested,
                "earnings": max(0.0, nom_val - cum_invested),
                "nominal_value": nom_val,
                "real_value": real_val,
            }
        )
    return pd.DataFrame(rows)


def _solve_xirr(dates: list[pd.Timestamp], amounts: list[float]) -> float | None:
    """Solve annualized internal rate of return for irregular dated cashflows."""
    if len(dates) < 2 or min(amounts) >= 0 or max(amounts) <= 0:
        return None
    t0 = dates[0]
    t_yrs = np.array([(d - t0).days / 365.25 for d in dates], dtype=float)
    cfs = np.asarray(amounts, dtype=float)
    r = 0.12
    for _ in range(30):
        base = max(1.0 + r, 1e-4)
        pows = base ** (-t_yrs)
        f_val = float(np.sum(cfs * pows))
        df_val = float(np.sum(-t_yrs * cfs * (base ** (-t_yrs - 1.0))))
        if abs(df_val) < 1e-12:
            break
        step = f_val / df_val
        r = float(np.clip(r - step, -0.95, 5.0))
        if abs(step) < 1e-7:
            return r
    return r if np.isfinite(r) else None


def historical_sip_backtest(
    nav_series: pd.Series,
    monthly_amount: float = 10000.0,
    horizons_y: tuple[int, ...] = (1, 3, 5),
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Backtest real monthly SIP investments against observed historical daily NAVs.

    Returns (summary_df, latest_schedule_df) with zero synthetic price or transaction data.
    """
    s = pd.to_numeric(nav_series, errors="coerce").dropna()
    s = s[s > 0].sort_index()
    if s.empty:
        return pd.DataFrame(), pd.DataFrame()
    s.index = pd.to_datetime(s.index)

    end_date = s.index[-1]
    end_nav = float(s.iloc[-1])
    monthly_starts = s.groupby(s.index.to_period("M")).head(1)
    # Exclude purchase on exact same date as end valuation so every instalment has >= 1 day elapsed
    monthly_starts = monthly_starts[monthly_starts.index < end_date]
    if monthly_starts.empty:
        return pd.DataFrame(), pd.DataFrame()

    rows = []
    sched_frames: dict[int, pd.DataFrame] = {}
    for yrs in horizons_y:
        n_m = int(yrs) * 12
        if len(monthly_starts) < n_m:
            continue
        sub = monthly_starts.tail(n_m)
        units_arr = monthly_amount / sub.to_numpy(dtype=float)
        tot_units = float(units_arr.sum())
        invested = float(n_m * monthly_amount)
        value = tot_units * end_nav
        xirr = _solve_xirr(
            list(sub.index) + [end_date],
            [-float(monthly_amount)] * len(sub) + [float(value)],
        )
        rows.append(
            {
                "horizon_y": int(yrs),
                "months": n_m,
                "start_date": sub.index[0].strftime("%Y-%m-%d"),
                "end_date": end_date.strftime("%Y-%m-%d"),
                "invested": invested,
                "units": tot_units,
                "current_value": value,
                "gain": value - invested,
                "xirr": xirr,
            }
        )
        sched_frames[int(yrs)] = pd.DataFrame(
            {
                "buy_date": sub.index,
                "nav": sub.to_numpy(dtype=float),
                "amount": float(monthly_amount),
                "units": units_arr,
                "cum_units": np.cumsum(units_arr),
                "cum_invested": np.arange(1, len(sub) + 1, dtype=float) * float(monthly_amount),
                "market_value": np.cumsum(units_arr) * sub.to_numpy(dtype=float),
            }
        )

    summary_df = pd.DataFrame(rows)
    if not sched_frames:
        return summary_df, pd.DataFrame()
    chosen_h = max(sched_frames.keys())
    return summary_df, sched_frames[chosen_h]
