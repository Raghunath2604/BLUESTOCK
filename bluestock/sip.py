from __future__ import annotations

import numpy as np
import pandas as pd


def monthly_rate(annual: float) -> float:
    return (1 + annual) ** (1 / 12) - 1


def future_value(c, annual, years, step_up=0.0, v0=0.0):
    """Monthly SIP c at the start of each month; raised by `step_up` each year."""
    i, total = monthly_rate(annual), v0 * (1 + monthly_rate(annual)) ** (12 * years)
    for y in range(years):
        total += c * (1 + step_up) ** y * ((1 + i) ** 12 - 1) / i * (1 + i) * (1 + i) ** (12 * (years - 1 - y))
    return total


def required_sip(goal, annual, years, step_up=0.0, v0=0.0):
    """FV is linear in c, so the answer is exact."""
    rest = goal - v0 * (1 + monthly_rate(annual)) ** (12 * years)
    return max(rest, 0.0) / future_value(1.0, annual, years, step_up)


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
