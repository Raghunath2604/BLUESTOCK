"""Fund scoring, prediction uncertainty quantification, idempotent storage, and feature attribution."""

from __future__ import annotations

import sqlite3

import numpy as np
import pandas as pd

from .train import FEATURES


def _estimate_probability_uncertainty(
    model,
    x_df: pd.DataFrame,
    probs: np.ndarray,
    validation_brier: float | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[str]]:
    """Estimate per-prediction spread (std), 90% probability band, and confidence label."""
    est = model.steps[-1][1] if hasattr(model, "steps") and model.steps else model
    if hasattr(est, "estimators_") and len(getattr(est, "estimators_", [])) > 0:
        x_trans = model[:-1].transform(x_df) if hasattr(model, "steps") and len(model.steps) > 1 else x_df.to_numpy(dtype=float)
        tree_probs = np.vstack([np.asarray(t.predict_proba(x_trans)[:, 1], dtype=float) for t in est.estimators_])
        prob_std = np.std(tree_probs, axis=0)
    else:
        brier_scale = float(validation_brier) if validation_brier is not None else 0.22
        prob_std = np.sqrt(np.clip(probs * (1.0 - probs) * (brier_scale / 0.25), 0.005, 0.25))

    prob_low = np.clip(probs - 1.645 * prob_std, 0.0, 1.0)
    prob_high = np.clip(probs + 1.645 * prob_std, 0.0, 1.0)

    labels: list[str] = []
    for p, sd in zip(probs, prob_std):
        margin = abs(float(p) - 0.5)
        if margin >= 0.14 and float(sd) <= 0.18:
            labels.append("High")
        elif margin >= 0.06 and float(sd) <= 0.25:
            labels.append("Moderate")
        else:
            labels.append("Low (toss-up)")
    return prob_std, prob_low, prob_high, labels


def score_funds(
    model,
    df: pd.DataFrame,
    horizon: int,
    version: str,
    validation_brier: float | None = None,
) -> pd.DataFrame:
    """Score eligible funds using the fitted pipeline, quantify uncertainty, and rank by probability."""
    feat_cols = list(getattr(model, "feature_names_in_", [c for c in FEATURES if c in df.columns]))
    out = df[["fund_id", "asof_date"]].copy()
    out["horizon_m"], out["model_version"] = horizon, version
    probs = np.asarray(model.predict_proba(df[feat_cols])[:, 1], dtype=float)
    prob_std, prob_low, prob_high, conf_labels = _estimate_probability_uncertainty(
        model,
        df[feat_cols],
        probs,
        validation_brier=validation_brier,
    )
    out["prob_outperform"] = probs
    out["prob_std"] = prob_std
    out["prob_low"] = prob_low
    out["prob_high"] = prob_high
    out["confidence_label"] = conf_labels
    out["rank"] = out.groupby("asof_date")["prob_outperform"].rank(ascending=False, method="first").astype(int)
    return out


def save_predictions(con: sqlite3.Connection, scores: pd.DataFrame) -> int:
    """Idempotently upsert predictions and confidence bounds into SQLite."""
    work = scores.copy()
    work["asof_date"] = pd.to_datetime(work["asof_date"]).dt.strftime("%Y-%m-%d")
    for col, default in (("prob_std", None), ("prob_low", None), ("prob_high", None), ("confidence_label", None)):
        if col not in work.columns:
            work[col] = default

    rows = [
        (
            int(r.fund_id),
            str(r.asof_date),
            int(r.horizon_m),
            str(r.model_version),
            float(r.prob_outperform),
            int(r.rank),
            None if pd.isna(r.prob_std) else float(r.prob_std),
            None if pd.isna(r.prob_low) else float(r.prob_low),
            None if pd.isna(r.prob_high) else float(r.prob_high),
            None if pd.isna(r.confidence_label) else str(r.confidence_label),
        )
        for r in work[
            ["fund_id", "asof_date", "horizon_m", "model_version", "prob_outperform", "rank", "prob_std", "prob_low", "prob_high", "confidence_label"]
        ].itertuples(index=False)
    ]
    with con:
        con.executemany(
            """
            INSERT INTO predictions (
                fund_id, asof_date, horizon_m, model_version,
                prob_outperform, rank, prob_std, prob_low, prob_high, confidence_label
            )
            VALUES (?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(fund_id, asof_date, horizon_m, model_version) DO UPDATE SET
                prob_outperform = excluded.prob_outperform,
                rank = excluded.rank,
                prob_std = excluded.prob_std,
                prob_low = excluded.prob_low,
                prob_high = excluded.prob_high,
                confidence_label = excluded.confidence_label
            """,
            rows,
        )
    return len(rows)


def _force_single_job(est) -> None:
    """Force single-threaded prediction inside estimators so small inference batches avoid loky pool overhead."""
    if hasattr(est, "n_jobs"):
        est.n_jobs = 1
    if hasattr(est, "named_steps"):
        for sub in est.named_steps.values():
            _force_single_job(sub)
    if hasattr(est, "calibrated_classifiers_"):
        for cc in est.calibrated_classifiers_:
            _force_single_job(getattr(cc, "estimator", cc))
    if hasattr(est, "estimator"):
        _force_single_job(est.estimator)


def explain_fund_drivers(model, row_df: pd.DataFrame, feature_stats: dict[str, dict[str, float]] | None = None) -> list[dict[str, float | str]]:
    """Compute per-feature perturbation impact (in percentage points) relative to training medians."""
    _force_single_job(model)
    feat_cols = list(getattr(model, "feature_names_in_", [c for c in FEATURES if c in row_df.columns]))
    base_df = row_df[feat_cols].iloc[[0]]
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

    rows_to_score = [base_df]
    for col in feat_cols:
        alt = base_df.copy()
        alt[col] = medians[col]
        rows_to_score.append(alt)
    batch = pd.concat(rows_to_score, ignore_index=True)
    probs = model.predict_proba(batch)[:, 1]
    base_prob = float(probs[0])

    drivers = [
        {
            "feature": col,
            "label": labels_map.get(col, col),
            "impact_pts": round((base_prob - float(probs[idx + 1])) * 100.0, 1),
        }
        for idx, col in enumerate(feat_cols)
    ]

    drivers.sort(key=lambda d: abs(float(d["impact_pts"])), reverse=True)
    return drivers
