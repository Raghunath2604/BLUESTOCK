"""Performance, risk-adjusted analytics, rolling diagnostics, and classification metrics."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

TRADING_DAYS_PER_YEAR = 252
CALENDAR_DAYS_PER_YEAR = 365.25


def _clean_nav_series(nav_series: pd.Series) -> pd.Series:
    """Return strictly positive, chronologically sorted NAV series indexed by Timestamp."""
    if nav_series is None or len(nav_series) == 0:
        return pd.Series(dtype=float)
    s = pd.to_numeric(nav_series, errors="coerce").dropna()
    s = s[s > 0]
    if s.empty:
        return pd.Series(dtype=float)
    s = s.copy()
    s.index = pd.to_datetime(s.index)
    return s.sort_index()


def slice_calendar_window(nav_series: pd.Series, months: int | None = None) -> pd.Series:
    """Slice a NAV series over a trailing calendar-month window ending at the latest observation."""
    s = _clean_nav_series(nav_series)
    if s.empty or months is None:
        return s
    start_target = s.index[-1] - pd.DateOffset(months=int(months))
    if s.index[0] >= start_target:
        return s
    pos = max(0, int(s.index.searchsorted(start_target, side="right")) - 1)
    return s.iloc[pos:]


def cagr(nav_series: pd.Series, years: float | None = None, months: int | None = None) -> float | None:
    """Compute calendar-exact Compound Annual Growth Rate from daily NAV levels.

    Formula: (NAV_end / NAV_start) ** (365.25 / delta_days) - 1
    Assumptions: daily NAV growth option series; uses nearest prior observed date at or before
    (end_date - horizon) when `years` or `months` is requested.
    """
    s = _clean_nav_series(nav_series)
    if len(s) < 2:
        return None
    end_dt = s.index[-1]
    if years is not None or months is not None:
        offset = pd.DateOffset(years=int(years)) if years is not None else pd.DateOffset(months=int(months or 0))
        if years is not None and float(years) != int(years):
            offset = pd.DateOffset(days=round(float(years) * CALENDAR_DAYS_PER_YEAR))
        target_dt = end_dt - offset
        if s.index[0] > target_dt:
            return None
        pos = max(0, int(s.index.searchsorted(target_dt, side="right")) - 1)
        start_dt = s.index[pos]
        start_val = float(s.iloc[pos])
    else:
        start_dt = s.index[0]
        start_val = float(s.iloc[0])

    end_val = float(s.iloc[-1])
    delta_days = (end_dt - start_dt).days
    if delta_days < 1 or start_val <= 0 or end_val <= 0:
        return None
    return float((end_val / start_val) ** (CALENDAR_DAYS_PER_YEAR / delta_days) - 1.0)


def annualized_volatility(returns, periods: int = TRADING_DAYS_PER_YEAR) -> float:
    """Annualised sample standard deviation sigma * sqrt(periods). Assumes i.i.d. variance scaling."""
    arr = np.asarray(returns, dtype=float)
    arr = arr[np.isfinite(arr)]
    if len(arr) < 2:
        return 0.0
    return float(arr.std(ddof=1) * np.sqrt(periods))


def sharpe(returns, rf: float = 0.065, periods: int = 12) -> float:
    """Annualised Sharpe ratio = (mean(r - rf/p) / std(r - rf/p)) * sqrt(periods)."""
    arr = np.asarray(returns, dtype=float)
    arr = arr[np.isfinite(arr)]
    if len(arr) < 2:
        return 0.0
    ex = arr - rf / periods
    sd = float(ex.std(ddof=1))
    if sd <= 1e-12:
        return 0.0
    return float(ex.mean() / sd * np.sqrt(periods))


def sortino(returns, rf: float = 0.065, periods: int = 12) -> float:
    """Annualised Sortino ratio using downside target deviation against rf / periods.

    Limitations: returns 0.0 when no observations fall below the target hurdle (zero downside variance).
    """
    arr = np.asarray(returns, dtype=float)
    arr = arr[np.isfinite(arr)]
    if len(arr) < 2:
        return 0.0
    ex = arr - rf / periods
    downside = np.minimum(ex, 0.0)
    dd_var = float(np.mean(downside**2))
    dd_ann = np.sqrt(dd_var * periods)
    if dd_ann <= 1e-12:
        return 0.0
    return float((ex.mean() * periods) / dd_ann)


def max_drawdown(values) -> float:
    """Maximum peak-to-trough fractional drawdown min(V_t / max_{u<=t} V_u - 1)."""
    v = np.asarray(values, dtype=float)
    v = v[np.isfinite(v)]
    if len(v) == 0:
        return 0.0
    peaks = np.maximum.accumulate(v)
    peaks = np.where(peaks > 0, peaks, np.nan)
    dd = v / peaks - 1.0
    dd = dd[np.isfinite(dd)]
    return float(dd.min()) if len(dd) else 0.0


def calmar(nav_series: pd.Series, years: float | None = None) -> float | None:
    """Calmar ratio = CAGR / |Max Drawdown| over matching calendar window.

    Returns 0.0 if drawdown is zero across the window so division never produces Inf/NaN.
    """
    cagr_val = cagr(nav_series, years=years)
    if cagr_val is None:
        return None
    sub = slice_calendar_window(nav_series, months=round(years * 12) if years is not None else None)
    mdd = abs(max_drawdown(sub.to_numpy(dtype=float)))
    if mdd <= 1e-12:
        return 0.0
    return float(cagr_val / mdd)


def tracking_error_and_info_ratio(
    fund_returns: pd.Series,
    bm_returns: pd.Series,
    periods: int = TRADING_DAYS_PER_YEAR,
    min_obs: int = 20,
) -> tuple[float | None, float | None]:
    """Annualised Tracking Error std(r_f - r_b)*sqrt(p) and Information Ratio mean(active)*p / TE."""
    if fund_returns is None or bm_returns is None:
        return None, None
    joined = pd.concat([fund_returns.rename("f"), bm_returns.rename("b")], axis=1).dropna()
    if len(joined) < min_obs:
        return None, None
    active = joined["f"] - joined["b"]
    te_period = float(active.std(ddof=1))
    te_ann = float(te_period * np.sqrt(periods))
    if te_ann <= 1e-12:
        return 0.0, None
    ir = float((active.mean() * periods) / te_ann)
    return te_ann, ir


def capm_beta_alpha(
    fund_returns: pd.Series,
    bm_returns: pd.Series,
    rf: float = 0.065,
    periods: int = TRADING_DAYS_PER_YEAR,
    min_obs: int = 20,
) -> tuple[float | None, float | None]:
    """Single-index CAPM Beta and annualised Jensen's Alpha vs benchmark return series."""
    if fund_returns is None or bm_returns is None:
        return None, None
    joined = pd.concat([fund_returns.rename("f"), bm_returns.rename("b")], axis=1).dropna()
    if len(joined) < min_obs:
        return None, None
    f_arr = joined["f"].to_numpy(dtype=float)
    b_arr = joined["b"].to_numpy(dtype=float)
    b_var = float(np.var(b_arr, ddof=1))
    if b_var <= 1e-12:
        return None, None
    cov = float(np.cov(f_arr, b_arr, ddof=1)[0, 1])
    beta = cov / b_var
    alpha = float(f_arr.mean() * periods - (rf + beta * (b_arr.mean() * periods - rf)))
    return float(beta), alpha


def rolling_risk_return(
    nav_series: pd.Series,
    bm_series: pd.Series | None = None,
    window_months: int = 12,
    rf: float = 0.065,
) -> pd.DataFrame:
    """Compute causal month-end rolling annualised return, volatility, Sharpe, and benchmark excess."""
    s = _clean_nav_series(nav_series)
    if s.empty:
        return pd.DataFrame()
    me = s.groupby(s.index.to_period("M")).tail(1)
    if len(me) <= window_months:
        return pd.DataFrame()

    m_ret = me.pct_change()
    roll_cagr = (me / me.shift(window_months)) ** (12.0 / window_months) - 1.0
    roll_vol = m_ret.rolling(window_months, min_periods=max(6, window_months // 2)).std(ddof=1) * np.sqrt(12.0)
    roll_sharpe = ((m_ret.rolling(window_months, min_periods=max(6, window_months // 2)).mean() * 12.0 - rf) / roll_vol).replace(
        [np.inf, -np.inf], np.nan
    )
    roll_dd = me.rolling(window_months + 1, min_periods=2).apply(max_drawdown, raw=True)

    out = pd.DataFrame(
        {
            "asof_date": me.index,
            "fund_roll_ret": roll_cagr.to_numpy(dtype=float),
            "fund_roll_vol": roll_vol.to_numpy(dtype=float),
            "fund_roll_sharpe": roll_sharpe.to_numpy(dtype=float),
            "fund_roll_mdd": roll_dd.to_numpy(dtype=float),
        }
    )

    bm_clean = _clean_nav_series(bm_series) if bm_series is not None else pd.Series(dtype=float)
    if not bm_clean.empty:
        bm_me = bm_clean.reindex(me.index, method="ffill")
        bm_roll = (bm_me / bm_me.shift(window_months)) ** (12.0 / window_months) - 1.0
        out["bm_roll_ret"] = bm_roll.to_numpy(dtype=float)
        out["excess_roll_ret"] = out["fund_roll_ret"] - out["bm_roll_ret"]

    return out.dropna(subset=["fund_roll_ret"]).reset_index(drop=True)


def fund_risk_summary(
    nav_series: pd.Series,
    bm_series: pd.Series | None = None,
    rf: float = 0.065,
) -> dict[str, Any]:
    """Compute a unified calendar-accurate performance and risk scorecard for one fund."""
    s = _clean_nav_series(nav_series)
    if len(s) < 2:
        return {}
    s_1y = slice_calendar_window(s, months=12)
    s_3y = slice_calendar_window(s, months=36)
    s_5y = slice_calendar_window(s, months=60)
    r_1y = s_1y.pct_change().dropna()
    r_3y = s_3y.pct_change().dropna()

    bm_clean = _clean_nav_series(bm_series) if bm_series is not None else pd.Series(dtype=float)
    beta_1y, alpha_1y, te_1y, ir_1y, bm_3y = None, None, None, None, None
    if not bm_clean.empty:
        bm_1y = bm_clean.reindex(s_1y.index, method="ffill").pct_change().dropna()
        beta_1y, alpha_1y = capm_beta_alpha(r_1y, bm_1y, rf=rf, periods=TRADING_DAYS_PER_YEAR)
        te_1y, ir_1y = tracking_error_and_info_ratio(r_1y, bm_1y, periods=TRADING_DAYS_PER_YEAR)
        bm_3y = cagr(bm_clean, years=3)

    return {
        "ret_1y": cagr(s, years=1),
        "ret_3y": cagr(s, years=3),
        "ret_5y": cagr(s, years=5),
        "ret_since_launch": cagr(s),
        "bm_ret_3y": bm_3y,
        "vol_1y": annualized_volatility(r_1y, periods=TRADING_DAYS_PER_YEAR) if len(r_1y) >= 20 else None,
        "vol_3y": annualized_volatility(r_3y, periods=TRADING_DAYS_PER_YEAR) if len(r_3y) >= 20 else None,
        "max_dd_1y": max_drawdown(s_1y.to_numpy(dtype=float)) if len(s_1y) >= 2 else None,
        "max_dd_5y": max_drawdown(s_5y.to_numpy(dtype=float)) if len(s_5y) >= 2 else None,
        "sharpe_1y": sharpe(r_1y, rf=rf, periods=TRADING_DAYS_PER_YEAR) if len(r_1y) >= 20 else None,
        "sortino_1y": sortino(r_1y, rf=rf, periods=TRADING_DAYS_PER_YEAR) if len(r_1y) >= 20 else None,
        "calmar_3y": calmar(s, years=3),
        "calmar_5y": calmar(s, years=5),
        "beta_1y": beta_1y,
        "alpha_1y": alpha_1y,
        "tracking_error_1y": te_1y,
        "information_ratio_1y": ir_1y,
    }


def var_cvar(losses, alpha: float = 0.95) -> tuple[float, float]:
    """Value-at-Risk and Conditional Value-at-Risk at confidence level alpha."""
    arr = np.asarray(losses, dtype=float)
    var = float(np.quantile(arr, alpha))
    tail = arr[arr >= var]
    cvar = float(tail.mean()) if len(tail) else var
    return var, cvar


def expected_calibration_error(y_true, y_prob, n_bins: int = 10) -> float:
    """Compute Expected Calibration Error across n_bins equal-width probability bins."""
    yt = np.asarray(y_true, dtype=float)
    yp = np.clip(np.asarray(y_prob, dtype=float), 0.0, 1.0)
    n = len(yt)
    if n == 0:
        return 0.0
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    for b in range(n_bins):
        if b == n_bins - 1:
            mask = (yp >= bins[b]) & (yp <= bins[b + 1])
        else:
            mask = (yp >= bins[b]) & (yp < bins[b + 1])
        cnt = int(mask.sum())
        if cnt > 0:
            ece += (cnt / n) * abs(float(yt[mask].mean()) - float(yp[mask].mean()))
    return float(ece)


def precision_at_top_decile(y_true, y_prob) -> float:
    """Fraction of true positives in the top 10% highest-scored predictions."""
    yt = np.asarray(y_true, dtype=float)
    yp = np.asarray(y_prob, dtype=float)
    n = len(yt)
    if n == 0:
        return 0.0
    k = max(1, int(np.ceil(0.10 * n)))
    top_idx = np.argsort(yp)[-k:]
    return float(yt[top_idx].mean())
