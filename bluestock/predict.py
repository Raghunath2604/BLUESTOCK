"""Fund scoring, idempotent prediction storage, and feature-driver attribution."""

import sqlite3

import pandas as pd

from .train import FEATURES


def score_funds(model, df: pd.DataFrame, horizon: int, version: str) -> pd.DataFrame:
    """Score eligible funds using the fitted pipeline and rank by probability."""
    feat_cols = list(getattr(model, "feature_names_in_", [c for c in FEATURES if c in df.columns]))
    out = df[["fund_id", "asof_date"]].copy()
    out["horizon_m"], out["model_version"] = horizon, version
    out["prob_outperform"] = model.predict_proba(df[feat_cols])[:, 1]
    out["rank"] = out.groupby("asof_date")["prob_outperform"].rank(ascending=False, method="first").astype(int)
    return out


def save_predictions(con: sqlite3.Connection, scores: pd.DataFrame) -> int:
    """Idempotently upsert predictions into SQLite."""
    work = scores.copy()
    work["asof_date"] = pd.to_datetime(work["asof_date"]).dt.strftime("%Y-%m-%d")
    rows = [
        (int(r.fund_id), str(r.asof_date), int(r.horizon_m), str(r.model_version), float(r.prob_outperform), int(r.rank))
        for r in work[["fund_id", "asof_date", "horizon_m", "model_version", "prob_outperform", "rank"]].itertuples(index=False)
    ]
    with con:
        con.executemany(
            """
            INSERT INTO predictions (fund_id, asof_date, horizon_m, model_version, prob_outperform, rank)
            VALUES (?,?,?,?,?,?)
            ON CONFLICT(fund_id, asof_date, horizon_m, model_version) DO UPDATE SET
                prob_outperform = excluded.prob_outperform,
                rank = excluded.rank
            """,
            rows,
        )
    return len(rows)


def explain_fund_drivers(model, row_df: pd.DataFrame, feature_stats: dict[str, dict[str, float]] | None = None) -> list[dict[str, float | str]]:
    """Compute per-feature perturbation impact (in percentage points) relative to training medians."""
    feat_cols = list(getattr(model, "feature_names_in_", [c for c in FEATURES if c in row_df.columns]))
    base_prob = float(model.predict_proba(row_df[feat_cols])[:, 1][0])
    medians = {c: (feature_stats[c]["median"] if feature_stats and c in feature_stats else 0.0) for c in feat_cols}

    labels_map = {
        "ret_36m": "3-year return",
        "ret_12m": "1-year return",
        "ret_6m": "6-month return",
        "ret_3m": "3-month return",
        "ret_1m": "1-month return",
        "sharpe_12m": "Sharpe ratio (12m)",
        "sortino_12m": "Sortino ratio (12m)",
        "mdd_12m": "Drawdown control",
        "vol_12m": "Volatility",
        "rank_12m_cat": "Category rank",
        "expense_ratio": "Expense ratio",
        "aum_log": "Fund size (AUM)",
        "fund_age_years": "Track record length",
        "beta_12m": "Market sensitivity (beta)",
        "alpha_12m": "Benchmark alpha",
        "consistency_36m": "3-year consistency",
        "sip_xirr_3y": "3-year SIP XIRR",
    }

    drivers = []
    for col in feat_cols:
        alt = row_df[feat_cols].copy()
        alt[col] = medians[col]
        alt_prob = float(model.predict_proba(alt)[:, 1][0])
        delta_pts = (base_prob - alt_prob) * 100.0
        drivers.append({"feature": col, "label": labels_map.get(col, col), "impact_pts": round(delta_pts, 1)})

    drivers.sort(key=lambda d: abs(float(d["impact_pts"])), reverse=True)
    return drivers
