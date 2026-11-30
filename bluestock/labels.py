"""Forward category-excess return label construction."""

import sqlite3

import pandas as pd

from .features import month_end_index


def build_labels(nav: pd.DataFrame, funds: pd.DataFrame, horizon: int) -> pd.DataFrame:
    """Label = 1 if the forward return beats the category median over `horizon` months."""
    me = nav.sort_index().loc[month_end_index(nav)]
    fwd = me.shift(-horizon) / me - 1  # uses data after t: labels only
    long = fwd.stack(future_stack=True).rename("fwd_return").rename_axis(["asof_date", "fund_id"]).reset_index()
    long = long.dropna(subset=["fwd_return"])  # no label where the horizon is not yet complete
    long = long.merge(funds[["fund_id", "category"]], on="fund_id")
    long = long.dropna(subset=["category"])
    med = long.groupby(["asof_date", "category"])["fwd_return"].transform("median")
    long["fwd_excess"] = long["fwd_return"] - med
    long["label"] = (long["fwd_excess"] > 0).astype(int)
    long["horizon_m"] = horizon
    return long.drop(columns=["category"])


def save_labels(con: sqlite3.Connection, df: pd.DataFrame) -> int:
    """Persist labels idempotently into SQLite."""
    work = df.copy()
    work["asof_date"] = pd.to_datetime(work["asof_date"]).dt.strftime("%Y-%m-%d")
    rows = [
        (int(r.fund_id), str(r.asof_date), int(r.horizon_m), float(r.fwd_excess), int(r.label))
        for r in work[["fund_id", "asof_date", "horizon_m", "fwd_excess", "label"]].itertuples(index=False)
    ]
    with con:
        con.executemany(
            """
            INSERT INTO labels (fund_id, asof_date, horizon_m, fwd_excess, label)
            VALUES (?,?,?,?,?)
            ON CONFLICT(fund_id, asof_date, horizon_m) DO UPDATE SET
                fwd_excess = excluded.fwd_excess,
                label = excluded.label
            """,
            rows,
        )
    return len(rows)
