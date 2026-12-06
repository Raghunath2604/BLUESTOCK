"""Leakage-safe monthly feature engineering for mutual fund NAV series."""

import sqlite3

import numpy as np
import pandas as pd

WINDOWS = {"ret_1m": 21, "ret_3m": 63, "ret_6m": 126, "ret_12m": 252, "ret_36m": 756}
FEATURE_COLUMNS = [
    "ret_1m",
    "ret_3m",
    "ret_6m",
    "ret_12m",
    "ret_36m",
    "vol_12m",
    "mdd_12m",
    "sharpe_12m",
    "sortino_12m",
    "rank_12m_cat",
    "expense_ratio",
    "aum_log",
    "fund_age_years",
    "beta_12m",
    "alpha_12m",
    "consistency_36m",
    "sip_xirr_3y",
]


def month_end_index(nav: pd.DataFrame) -> pd.DatetimeIndex:
    """Last available trading day of each month."""
    return nav.groupby(nav.index.to_period("M")).tail(1).index


def _solve_sip_xirr_matrix(me_nav: pd.DataFrame, months: int = 36) -> pd.DataFrame:
    """Solve annualised 3-year monthly SIP XIRR at every month-end strictly from prior NAVs."""
    arr = me_nav.to_numpy(dtype=float)
    t_len, n_funds = arr.shape
    out = np.full((t_len, n_funds), np.nan, dtype=float)
    if t_len <= months:
        return pd.DataFrame(out, index=me_nav.index, columns=me_nav.columns)

    j = np.arange(1, months + 1, dtype=float)[:, None]  # (36, 1)
    for t in range(months, t_len):
        cur = arr[t, :]
        hist = arr[t - months : t, :]  # j = 36 down to 1
        # Match lag j with index t - j -> reverse hist along axis 0
        hist_rev = hist[::-1, :]
        valid = np.isfinite(cur) & (cur > 0) & np.all(np.isfinite(hist_rev) & (hist_rev > 0), axis=0)
        if not valid.any():
            continue
        fv_ratio = np.sum(cur[valid][None, :] / hist_rev[:, valid], axis=0)
        # Solve sum_{j=1..M} (1+r)^j = fv_ratio via damped Newton-Raphson on r in (-0.95, 2.0)
        r = np.zeros_like(fv_ratio)
        for _ in range(15):
            base = np.clip(1.0 + r[None, :], 1e-4, 5.0)
            pows = base ** j
            f_val = np.sum(pows, axis=0) - fv_ratio
            df_val = np.sum(j * (base ** (j - 1.0)), axis=0)
            step = np.where(df_val > 1e-12, f_val / df_val, 0.0)
            r = np.clip(r - step, -0.5, 2.0)
            if np.max(np.abs(step)) < 1e-9:
                break
        out[t, valid] = (1.0 + r) ** 12 - 1.0

    return pd.DataFrame(out, index=me_nav.index, columns=me_nav.columns)


def _compute_beta_alpha(
    r: pd.DataFrame,
    funds: pd.DataFrame,
    benchmarks: pd.DataFrame | None,
    rf: float,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compute causal trailing 252-day CAPM beta and alpha against each fund's benchmark."""
    beta = pd.DataFrame(np.nan, index=r.index, columns=r.columns, dtype=float)
    alpha = pd.DataFrame(np.nan, index=r.index, columns=r.columns, dtype=float)
    if benchmarks is None or benchmarks.empty or "benchmark" not in funds.columns:
        return beta, alpha

    bm_aligned = benchmarks.sort_index().reindex(r.index).ffill()
    bm_ret = bm_aligned.pct_change()
    bm_map = funds.set_index("fund_id")["benchmark"].to_dict()
    fallback_bm = "NIFTY 500" if "NIFTY 500" in bm_ret.columns else bm_ret.columns[0]

    for bm_name in bm_ret.columns:
        bm_s = bm_ret[bm_name]
        bm_var = bm_s.rolling(252, min_periods=200).var()
        bm_ann = bm_s.rolling(252, min_periods=200).mean() * 252.0
        cols = [c for c in r.columns if bm_map.get(c, fallback_bm) == bm_name]
        if bm_name == fallback_bm:
            cols += [c for c in r.columns if bm_map.get(c) not in bm_ret.columns and c not in cols]
        if not cols:
            continue
        sub = r[cols]
        cov_df = sub.rolling(252, min_periods=200).cov(bm_s)
        b_df = cov_df.div(bm_var, axis=0).replace([np.inf, -np.inf], np.nan)
        fund_ann = sub.rolling(252, min_periods=200).mean() * 252.0
        a_df = fund_ann - (rf + b_df.mul(bm_ann - rf, axis=0))
        beta[cols] = b_df
        alpha[cols] = a_df

    return beta, alpha


def build_features(
    nav: pd.DataFrame,
    funds: pd.DataFrame,
    rf: float = 0.065,
    benchmarks: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Compute month-end causal features strictly from data on or before each as-of date.

    Conventions & Assumptions:
    - Trailing return windows (`WINDOWS`) use 21/63/126/252/756 trading-row counts on forward-filled daily NAV.
    - Volatility, Sharpe, Sortino, CAPM beta/alpha use 252 trading-day annualisation with `min_periods=200`.
    - `sip_xirr_3y` solves annualized monthly SIP IRR over trailing 36 month-end NAVs via Newton-Raphson.
    - Limitations: assumes growth-option NAVs and unadjusted expense/AUM snapshots as stored in `funds`.
    """
    nav = nav.sort_index()
    r = nav.pct_change()
    f = {k: nav / nav.shift(d) - 1 for k, d in WINDOWS.items()}
    vol = r.rolling(252, min_periods=200).std() * np.sqrt(252)
    peak = nav.rolling(252, min_periods=200).max()
    excess = r.rolling(252, min_periods=200).mean() * 252 - rf
    downside = np.sqrt((r.clip(upper=0) ** 2).rolling(252, min_periods=200).mean() * 252)
    f.update(
        vol_12m=vol,
        mdd_12m=(nav / peak - 1).rolling(252, min_periods=200).min(),
        sharpe_12m=(excess / vol).replace([np.inf, -np.inf], np.nan),
        sortino_12m=(excess / downside).replace([np.inf, -np.inf], np.nan),
    )

    beta_df, alpha_df = _compute_beta_alpha(r, funds, benchmarks, rf)
    f["beta_12m"] = beta_df
    f["alpha_12m"] = alpha_df

    idx = month_end_index(nav)
    me_nav = nav.loc[idx]
    f["sip_xirr_3y"] = _solve_sip_xirr_matrix(me_nav, months=36)

    wide = pd.concat({k: v.loc[idx] for k, v in f.items()}, axis=1)
    df = wide.stack(level=1, future_stack=True).rename_axis(["asof_date", "fund_id"]).reset_index()
    df = df.merge(funds[["fund_id", "category", "expense_ratio", "aum_cr", "launch_date"]], on="fund_id", how="left")
    df["aum_log"] = np.log(df["aum_cr"].clip(lower=1))
    df["fund_age_years"] = (df["asof_date"] - pd.to_datetime(df["launch_date"])).dt.days / 365.25
    df["rank_12m_cat"] = df.groupby(["asof_date", "category"])["ret_12m"].rank(pct=True)

    # consistency_36m: causal share of trailing 36 month-ends with ret_12m > category median
    df = df.sort_values(["fund_id", "asof_date"]).reset_index(drop=True)
    cat_med = df.groupby(["asof_date", "category"])["ret_12m"].transform("median")
    df["_beat"] = np.where(df["ret_12m"].notna() & cat_med.notna(), (df["ret_12m"] > cat_med).astype(float), np.nan)
    df["consistency_36m"] = (
        df.groupby("fund_id", sort=False)["_beat"]
        .rolling(36, min_periods=24)
        .mean()
        .droplevel(0)
    )
    df = df.drop(columns=["_beat", "aum_cr", "launch_date"])
    return df.sort_values(["asof_date", "fund_id"]).reset_index(drop=True)


def save_features(con: sqlite3.Connection, df: pd.DataFrame) -> int:
    """Persist computed month-end features idempotently into SQLite."""
    cols = ["fund_id", "asof_date"] + FEATURE_COLUMNS
    work = df.copy()
    work["asof_date"] = pd.to_datetime(work["asof_date"]).dt.strftime("%Y-%m-%d")
    for c in FEATURE_COLUMNS:
        if c not in work.columns:
            work[c] = np.nan
    rows = [
        tuple(None if pd.isna(v) else (int(v) if c == "fund_id" else (str(v) if c == "asof_date" else float(v))) for c, v in zip(cols, row))
        for row in work[cols].itertuples(index=False, name=None)
    ]
    placeholders = ",".join("?" for _ in cols)
    updates = ",".join(f"{c}=excluded.{c}" for c in FEATURE_COLUMNS)
    with con:
        con.executemany(
            f"INSERT INTO features ({','.join(cols)}) VALUES ({placeholders}) "
            f"ON CONFLICT(fund_id, asof_date) DO UPDATE SET {updates}",
            rows,
        )
    return len(rows)
