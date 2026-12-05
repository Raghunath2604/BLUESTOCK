"""Walk-forward validation with embargo, multi-model comparison, anti-leakage tuning, and champion promotion."""

from __future__ import annotations

import datetime as dt
import json
import subprocess
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    balanced_accuracy_score,
    brier_score_loss,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from .features import FEATURE_COLUMNS
from .logging_utils import get_logger
from .metrics import expected_calibration_error, precision_at_top_decile

FEATURES = list(FEATURE_COLUMNS)
MODEL_STORE_DIR = Path("models")
_logger = get_logger("bluestock.train")


def walk_forward_splits(
    dates,
    n_folds: int = 5,
    test_months: int = 12,
    embargo_months: int = 12,
    min_train: int = 36,
):
    """Expanding window. Train dates end `embargo_months` before the test block starts."""
    d = pd.DatetimeIndex(sorted(set(dates)))
    n = len(d)
    for k in range(n_folds):
        test_end = n - (n_folds - 1 - k) * test_months
        test_start = test_end - test_months
        train_end = test_start - embargo_months
        if train_end >= min_train and test_start < test_end:
            yield d[:train_end], d[test_start:test_end]


def make_pipeline(rf_cfg: dict[str, Any], seed: int = 42) -> Pipeline:
    """Create the scikit-learn median-imputer + scaler + balanced Random Forest pipeline."""
    params = dict(rf_cfg or {})
    n_jobs = int(params.pop("n_jobs", 1))
    return Pipeline(
        [
            ("impute", SimpleImputer(strategy="median")),
            ("scale", StandardScaler()),
            (
                "rf",
                RandomForestClassifier(
                    class_weight="balanced_subsample",
                    n_jobs=n_jobs,
                    random_state=seed,
                    **params,
                ),
            ),
        ]
    )


def make_gb_pipeline(gb_cfg: dict[str, Any] | None = None, seed: int = 42) -> Pipeline:
    """Create a Histogram Gradient Boosting classifier pipeline (LightGBM-style binning in scikit-learn)."""
    params = {
        "learning_rate": 0.05,
        "max_iter": 250,
        "max_depth": 5,
        "min_samples_leaf": 20,
        "l2_regularization": 1.0,
    }
    if gb_cfg:
        params.update(gb_cfg)
    return Pipeline(
        [
            ("impute", SimpleImputer(strategy="median")),
            (
                "gb",
                HistGradientBoostingClassifier(
                    class_weight="balanced",
                    early_stopping=False,
                    random_state=seed,
                    **params,
                ),
            ),
        ]
    )


def make_logistic_pipeline(seed: int = 42) -> Pipeline:
    """Create a Logistic Regression baseline pipeline on the same features."""
    return Pipeline(
        [
            ("impute", SimpleImputer(strategy="median")),
            ("scale", StandardScaler()),
            ("lr", LogisticRegression(class_weight="balanced", max_iter=1000, random_state=seed)),
        ]
    )


def _score_predictions(y_true, y_prob) -> dict[str, float]:
    yt = np.asarray(y_true, dtype=int)
    yp = np.clip(np.asarray(y_prob, dtype=float), 0.0, 1.0)
    pred = (yp >= 0.5).astype(int)
    has_two = len(np.unique(yt)) > 1
    auc = float(roc_auc_score(yt, yp)) if has_two else 0.5
    pr_auc = float(average_precision_score(yt, yp)) if has_two else float(yt.mean())
    return {
        "balanced_acc": float(balanced_accuracy_score(yt, pred)),
        "auc": auc,
        "pr_auc": pr_auc,
        "precision": float(precision_score(yt, pred, zero_division=0)),
        "recall": float(recall_score(yt, pred, zero_division=0)),
        "f1": float(f1_score(yt, pred, zero_division=0)),
        "brier": float(brier_score_loss(yt, yp)) if len(yt) else 0.25,
        "precision_top_decile": precision_at_top_decile(yt, yp),
        "ece": expected_calibration_error(yt, yp),
    }


def calibration_curve_table(y_true, y_prob, n_bins: int = 5) -> list[dict[str, float]]:
    """Compute binned calibration reliability stats across out-of-sample predictions."""
    yt = np.asarray(y_true, dtype=float)
    yp = np.clip(np.asarray(y_prob, dtype=float), 0.0, 1.0)
    if len(yt) == 0:
        return []
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    out: list[dict[str, float]] = []
    for b in range(n_bins):
        mask = (yp >= bins[b]) & (yp <= bins[b + 1] if b == n_bins - 1 else yp < bins[b + 1])
        cnt = int(mask.sum())
        if cnt > 0:
            out.append(
                {
                    "bin_low": round(float(bins[b]), 2),
                    "bin_high": round(float(bins[b + 1]), 2),
                    "count": cnt,
                    "mean_pred": round(float(yp[mask].mean()), 4),
                    "empirical_rate": round(float(yt[mask].mean()), 4),
                }
            )
    return out


def _evaluate_fold_baselines(a: pd.DataFrame, b: pd.DataFrame, feat_cols: list[str], seed: int = 42) -> dict[str, dict[str, float]]:
    """Score the four baselines (majority class, 12m return rank, expense ratio rank, logistic regression)."""
    y_train = a["label"].to_numpy(dtype=int)
    y_test = b["label"].to_numpy(dtype=int)
    maj_prob = float(y_train.mean())
    maj_pred_prob = np.full(len(y_test), 1.0 if maj_prob >= 0.5 else 0.0, dtype=float)
    maj_metrics = _score_predictions(y_test, maj_pred_prob)
    maj_metrics["acc"] = max(float(y_test.mean()), float(1.0 - y_test.mean()))

    if "ret_12m" in b.columns and b["ret_12m"].notna().any():
        ret_rank = b.groupby("asof_date")["ret_12m"].rank(pct=True).fillna(0.5).to_numpy(dtype=float)
    else:
        ret_rank = np.full(len(y_test), 0.5)
    ret_metrics = _score_predictions(y_test, ret_rank)

    if "expense_ratio" in b.columns and b["expense_ratio"].notna().any():
        exp_rank = b.groupby("asof_date")["expense_ratio"].rank(ascending=False, pct=True).fillna(0.5).to_numpy(dtype=float)
    else:
        exp_rank = np.full(len(y_test), 0.5)
    exp_metrics = _score_predictions(y_test, exp_rank)

    lr_pipe = make_logistic_pipeline(seed=seed).fit(a[feat_cols], y_train)
    lr_prob = lr_pipe.predict_proba(b[feat_cols])[:, 1]
    lr_metrics = _score_predictions(y_test, lr_prob)

    return {
        "majority_class": maj_metrics,
        "rank_ret_12m": ret_metrics,
        "rank_expense_ratio": exp_metrics,
        "logistic_regression": lr_metrics,
    }


def random_search_rf(
    df: pd.DataFrame,
    horizon: int,
    cfg,
    n_iter: int | None = None,
    seed: int = 42,
    eval_splits: list[tuple[pd.DatetimeIndex, pd.DatetimeIndex]] | None = None,
) -> tuple[dict[str, Any], pd.DataFrame]:
    """Random search over RF hyperparameters strictly on development walk-forward folds."""
    search_cfg = getattr(cfg, "rf_search", None) or {}
    iters = n_iter or int(search_cfg.get("n_iter", 10))
    n_est_rng = search_cfg.get("n_estimators", [200, 800])
    depth_rng = search_cfg.get("max_depth", [6, 20])
    leaf_rng = search_cfg.get("min_samples_leaf", [1, 20])
    feat_choices = search_cfg.get("max_features", ["sqrt", "log2", 0.3])

    rng = np.random.default_rng(seed)
    candidates = [dict(cfg.rf)]
    for _ in range(max(0, iters - 1)):
        candidates.append(
            {
                "n_estimators": int(rng.integers(int(n_est_rng[0]), int(n_est_rng[1]) + 1)),
                "max_depth": int(rng.integers(int(depth_rng[0]), int(depth_rng[1]) + 1)),
                "min_samples_leaf": int(rng.integers(int(leaf_rng[0]), int(leaf_rng[1]) + 1)),
                "max_features": feat_choices[int(rng.integers(0, len(feat_choices)))],
            }
        )

    feat_cols = [c for c in FEATURES if c in df.columns]
    splits = eval_splits or list(
        walk_forward_splits(
            df["asof_date"],
            cfg.walk_forward["n_folds"],
            cfg.walk_forward["test_months"],
            horizon,
        )
    )
    if not splits:
        raise ValueError("not enough history for the requested folds, horizon and embargo")

    results = []
    with threadpool_limits(limits=1):
        for idx, params in enumerate(candidates):
            fold_bal, fold_auc = [], []
            for tr, te in splits:
                a, b = df[df["asof_date"].isin(tr)], df[df["asof_date"].isin(te)]
                pipe = make_pipeline(params, seed=seed).fit(a[feat_cols], a["label"])
                p = pipe.predict_proba(b[feat_cols])[:, 1]
                m = _score_predictions(b["label"], p)
                fold_bal.append(m["balanced_acc"])
                fold_auc.append(m["auc"])
            results.append(
                {
                    "candidate": idx,
                    "model_family": "random_forest",
                    **params,
                    "mean_balanced_acc": float(np.mean(fold_bal)),
                    "se_balanced_acc": float(np.std(fold_bal, ddof=1) / np.sqrt(len(fold_bal))) if len(fold_bal) > 1 else 0.0,
                    "mean_auc": float(np.mean(fold_auc)),
                }
            )
            _logger.info(
                "Tune RF h=%d cand=%d/%d bal_acc=%.4f auc=%.4f",
                horizon,
                idx + 1,
                len(candidates),
                results[-1]["mean_balanced_acc"],
                results[-1]["mean_auc"],
            )

    search_df = pd.DataFrame(results).sort_values(["mean_balanced_acc", "mean_auc"], ascending=False).reset_index(drop=True)
    best_row = search_df.iloc[0]
    best_params = {
        "n_estimators": int(best_row["n_estimators"]),
        "max_depth": int(best_row["max_depth"]),
        "min_samples_leaf": int(best_row["min_samples_leaf"]),
        "max_features": best_row["max_features"],
    }
    return best_params, search_df


def random_search_gb(
    df: pd.DataFrame,
    horizon: int,
    cfg,
    n_iter: int | None = None,
    seed: int = 42,
    eval_splits: list[tuple[pd.DatetimeIndex, pd.DatetimeIndex]] | None = None,
) -> tuple[dict[str, Any], pd.DataFrame]:
    """Random search over HistGradientBoosting hyperparameters on development walk-forward folds."""
    base_gb = dict(getattr(cfg, "gb", None) or {"learning_rate": 0.05, "max_iter": 250, "max_depth": 5, "min_samples_leaf": 20, "l2_regularization": 1.0})
    search_cfg = getattr(cfg, "gb_search", None) or {}
    iters = n_iter or int(search_cfg.get("n_iter", 4))
    lr_rng = search_cfg.get("learning_rate", [0.02, 0.12])
    iter_rng = search_cfg.get("max_iter", [120, 350])
    depth_rng = search_cfg.get("max_depth", [3, 8])
    leaf_rng = search_cfg.get("min_samples_leaf", [10, 40])
    l2_rng = search_cfg.get("l2_regularization", [0.1, 5.0])

    rng = np.random.default_rng(seed + 17)
    candidates = [base_gb]
    for _ in range(max(0, iters - 1)):
        candidates.append(
            {
                "learning_rate": round(float(rng.uniform(float(lr_rng[0]), float(lr_rng[1]))), 4),
                "max_iter": int(rng.integers(int(iter_rng[0]), int(iter_rng[1]) + 1)),
                "max_depth": int(rng.integers(int(depth_rng[0]), int(depth_rng[1]) + 1)),
                "min_samples_leaf": int(rng.integers(int(leaf_rng[0]), int(leaf_rng[1]) + 1)),
                "l2_regularization": round(float(rng.uniform(float(l2_rng[0]), float(l2_rng[1]))), 3),
            }
        )

    feat_cols = [c for c in FEATURES if c in df.columns]
    splits = eval_splits or list(
        walk_forward_splits(
            df["asof_date"],
            cfg.walk_forward["n_folds"],
            cfg.walk_forward["test_months"],
            horizon,
        )
    )
    if not splits:
        raise ValueError("not enough history for the requested folds, horizon and embargo")

    results = []
    with threadpool_limits(limits=1):
        for idx, params in enumerate(candidates):
            fold_bal, fold_auc = [], []
            for tr, te in splits:
                a, b = df[df["asof_date"].isin(tr)], df[df["asof_date"].isin(te)]
                pipe = make_gb_pipeline(params, seed=seed).fit(a[feat_cols], a["label"])
                p = pipe.predict_proba(b[feat_cols])[:, 1]
                m = _score_predictions(b["label"], p)
                fold_bal.append(m["balanced_acc"])
                fold_auc.append(m["auc"])
            results.append(
                {
                    "candidate": idx,
                    "model_family": "hist_gradient_boosting",
                    **params,
                    "mean_balanced_acc": float(np.mean(fold_bal)),
                    "se_balanced_acc": float(np.std(fold_bal, ddof=1) / np.sqrt(len(fold_bal))) if len(fold_bal) > 1 else 0.0,
                    "mean_auc": float(np.mean(fold_auc)),
                }
            )
            _logger.info(
                "Tune GB h=%d cand=%d/%d bal_acc=%.4f auc=%.4f",
                horizon,
                idx + 1,
                len(candidates),
                results[-1]["mean_balanced_acc"],
                results[-1]["mean_auc"],
            )

    search_df = pd.DataFrame(results).sort_values(["mean_balanced_acc", "mean_auc"], ascending=False).reset_index(drop=True)
    best_row = search_df.iloc[0]
    best_params = {
        "learning_rate": float(best_row["learning_rate"]),
        "max_iter": int(best_row["max_iter"]),
        "max_depth": int(best_row["max_depth"]),
        "min_samples_leaf": int(best_row["min_samples_leaf"]),
        "l2_regularization": float(best_row["l2_regularization"]),
    }
    return best_params, search_df


def compute_permutation_importances(
    pipe: Pipeline,
    X_val: pd.DataFrame,
    y_val: pd.Series | np.ndarray,
    feat_cols: list[str],
    seed: int = 42,
    n_repeats: int = 5,
) -> list[dict[str, Any]]:
    """Compute validation-fold permutation importance (ROC-AUC drop) without Gini bias."""
    if len(X_val) < 10:
        return []
    scoring = "roc_auc" if len(np.unique(y_val)) > 1 else "balanced_accuracy"
    pi = permutation_importance(
        pipe,
        X_val[feat_cols],
        y_val,
        scoring=scoring,
        n_repeats=n_repeats,
        random_state=seed,
        n_jobs=1,
    )
    items = [
        {
            "feature": col,
            "importance": round(float(pi.importances_mean[i]), 5),
            "std": round(float(pi.importances_std[i]), 5),
        }
        for i, col in enumerate(feat_cols)
    ]
    items.sort(key=lambda d: d["importance"], reverse=True)
    return items


def assess_model_usefulness(
    champion_metrics: dict[str, Any],
    baselines_summary: dict[str, dict[str, Any]],
    fold_df: pd.DataFrame,
    model_family: str,
    horizon: int,
) -> dict[str, Any]:
    """Produce an honest financial usefulness assessment beyond headline accuracy."""
    bal = float(champion_metrics.get("balanced_acc", 0.5))
    auc = float(champion_metrics.get("auc", 0.5))
    top10 = float(champion_metrics.get("precision_top_decile", 0.5))
    ece = float(champion_metrics.get("ece", 0.1))
    brier = float(champion_metrics.get("brier", 0.25))

    maj = baselines_summary.get("majority_class", {})
    ret12 = baselines_summary.get("rank_ret_12m", {})
    exp = baselines_summary.get("rank_expense_ratio", {})
    lr = baselines_summary.get("logistic_regression", {})

    base_rate = float(maj.get("precision_top_decile") or champion_metrics.get("baseline_acc", 0.5))
    lift = top10 / max(base_rate, 0.05)
    beats_ret10 = top10 > float(ret12.get("precision_top_decile", 0.0))
    beats_exp_all = bal > float(exp.get("balanced_acc", 1.0))
    beats_lr_auc = auc > float(lr.get("auc", 0.5))
    folds_gt_half = int((fold_df["balanced_acc"] > 0.50).sum()) if not fold_df.empty else 0
    total_folds = len(fold_df)

    cal_status = "Well-calibrated" if ece <= 0.06 else ("Moderate calibration gap" if ece <= 0.12 else "Recalibration advisable")

    if auc >= 0.56 and bal >= 0.55 and beats_ret10:
        verdict = "Useful ranking & directional signal"
    elif top10 >= 0.55 and lift >= 1.10:
        verdict = "Useful for top-decile shortlist; modest in noisy middle"
    elif auc > 0.52 or bal > 0.51:
        verdict = "Modest incremental signal — screening aid only"
    else:
        verdict = "Weak / near-random — do not rely on predictions alone"

    summary = (
        f"At the {horizon}m horizon, {model_family.replace('_', ' ')} achieves {bal * 100:.1f}% balanced accuracy "
        f"(ROC-AUC {auc:.3f}, Brier {brier:.3f}) across {total_folds} embargoed folds ({folds_gt_half}/{total_folds} > 50%). "
        f"Top-decile shortlist precision is {top10 * 100:.1f}% ({lift:.2f}x lift vs naive base rate"
        + (", beating 12m return ranking" if beats_ret10 else ", trailing simple 12m return ranking")
        + ")."
    )

    limitations = [
        "Past category-median outperformance is noisy because active fund rankings rotate across market regimes.",
        "Model ignores unrecorded future fund-manager changes, style drift, and tax impact.",
    ]
    if not beats_exp_all and exp:
        limitations.insert(
            0,
            f"Simple lower-expense ranking reaches {exp['balanced_acc'] * 100:.1f}% balanced accuracy overall because Direct-vs-Regular fee drag compounds mechanically over {horizon}m.",
        )
    if ece > 0.08:
        limitations.append(
            f"Validation ECE is {ece:.3f}: treat scores as cross-sectional conviction ranks rather than literal calibrated win odds."
        )

    return {
        "verdict": verdict,
        "summary": summary,
        "top_decile_lift": round(float(lift), 3),
        "beats_ret12m_top10": bool(beats_ret10),
        "beats_expense_ratio_overall": bool(beats_exp_all),
        "beats_logistic_auc": bool(beats_lr_auc),
        "folds_above_chance": folds_gt_half,
        "total_folds": total_folds,
        "calibration_status": cal_status,
        "limitations": limitations,
    }


def should_promote(challenger_folds: pd.Series | np.ndarray, champion_mean_bal_acc: float | None) -> tuple[bool, float, float]:
    """Promote only if challenger mean balanced accuracy exceeds champion by > 1 standard error."""
    arr = np.asarray(challenger_folds, dtype=float)
    mean_val = float(arr.mean())
    se_val = float(arr.std(ddof=1) / np.sqrt(len(arr))) if len(arr) > 1 else 0.0
    if champion_mean_bal_acc is None:
        return True, mean_val, se_val
    return bool(mean_val > float(champion_mean_bal_acc) + se_val), mean_val, se_val


def compute_feature_drift(
    train_df: pd.DataFrame,
    current_df: pd.DataFrame,
    monitor_cols: tuple[str, ...] = ("ret_12m", "vol_12m", "expense_ratio", "aum_log"),
) -> list[dict[str, Any]]:
    """Compare current feature distribution against training window using standardized mean shift."""
    ref_stats: dict[str, dict[str, float]] = {}
    for col in monitor_cols:
        if col in train_df.columns:
            tr_s = pd.to_numeric(train_df[col], errors="coerce").dropna()
            if not tr_s.empty:
                ref_stats[col] = {"mean": float(tr_s.mean()), "std": float(tr_s.std(ddof=1)) or 1e-6}
    return compute_drift_from_stats(ref_stats, current_df, monitor_cols=monitor_cols)


def compute_drift_from_stats(
    feature_stats: dict[str, dict[str, float]] | None,
    current_df: pd.DataFrame,
    monitor_cols: tuple[str, ...] = ("ret_12m", "vol_12m", "expense_ratio", "aum_log"),
) -> list[dict[str, Any]]:
    """Compare current features against saved training mean/std stats via standardized mean shift."""
    stats = feature_stats or {}
    out = []
    for col in monitor_cols:
        if col not in stats or col not in current_df.columns:
            continue
        cur_s = pd.to_numeric(current_df[col], errors="coerce").dropna()
        if cur_s.empty:
            out.append({"feature": col, "z_shift": 0.0, "status": "Steady"})
            continue
        std = float(stats[col].get("std", 0.0)) or 1e-6
        z_shift = abs(float(cur_s.mean()) - float(stats[col]["mean"])) / std
        status = "Shifted" if z_shift >= 0.75 else ("Watch" if z_shift >= 0.40 else "Steady")
        out.append({"feature": col, "z_shift": round(z_shift, 3), "status": status})
    return out


def check_persistent_retrain_trigger(
    feature_stats: dict[str, dict[str, float]] | None,
    current_df: pd.DataFrame,
    prior_df: pd.DataFrame | None = None,
    monitor_cols: tuple[str, ...] = ("ret_12m", "vol_12m", "expense_ratio", "aum_log"),
) -> tuple[bool, list[str]]:
    """Flag model for retraining when any monitored feature shifts (z >= 0.75) in two consecutive snapshots."""
    cur = {d["feature"]: d["status"] for d in compute_drift_from_stats(feature_stats, current_df, monitor_cols)}
    if prior_df is None or prior_df.empty:
        return False, []
    prev = {d["feature"]: d["status"] for d in compute_drift_from_stats(feature_stats, prior_df, monitor_cols)}
    flagged = [f for f, st in cur.items() if st == "Shifted" and prev.get(f) == "Shifted"]
    return bool(flagged), flagged


def _git_commit() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], text=True, stderr=subprocess.DEVNULL).strip()
    except (subprocess.SubprocessError, FileNotFoundError):
        return "untracked"


def _save_local_model_bundle(
    horizon: int,
    version: str,
    model: Pipeline,
    metrics: dict[str, Any],
    promoted: bool,
    baselines: dict[str, Any],
    feat_stats: dict[str, dict[str, float]],
    store_dir: Path = MODEL_STORE_DIR,
    rf_params: dict[str, Any] | None = None,
    model_family: str = "random_forest",
    gb_params: dict[str, Any] | None = None,
    model_comparison: list[dict[str, Any]] | None = None,
    feature_importances: list[dict[str, Any]] | None = None,
    calibration_bins: list[dict[str, float]] | None = None,
    holdout_metrics: dict[str, Any] | None = None,
    usefulness: dict[str, Any] | None = None,
) -> Path:
    store_dir.mkdir(parents=True, exist_ok=True)
    prefix = "hgb" if model_family == "hist_gradient_boosting" else "rf"
    model_path = store_dir / f"{prefix}_h{horizon}_{version}.joblib"
    joblib.dump(model, model_path)
    meta = {
        "horizon": horizon,
        "version": version,
        "model_family": model_family,
        "created_at": dt.datetime.now(dt.UTC).isoformat(),
        "model_path": str(model_path),
        "rf_params": dict(rf_params or {}),
        "gb_params": dict(gb_params or {}),
        "metrics": metrics,
        "holdout_metrics": dict(holdout_metrics or {}),
        "baselines": baselines,
        "model_comparison": list(model_comparison or []),
        "feature_importances": list(feature_importances or []),
        "calibration_bins": list(calibration_bins or []),
        "usefulness_assessment": dict(usefulness or {}),
        "promoted": promoted,
        "feature_stats": feat_stats,
        "git_commit": _git_commit(),
    }
    history_path = store_dir / f"runs_h{horizon}.jsonl"
    with history_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(meta) + "\n")
    if promoted:
        champ_path = store_dir / f"champion_h{horizon}.json"
        champ_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return model_path


def _agg_model_metrics(rows: list[dict[str, float]], name: str) -> dict[str, Any]:
    df = pd.DataFrame(rows)
    bal = df["balanced_acc"].to_numpy(dtype=float)
    se = float(bal.std(ddof=1) / np.sqrt(len(bal))) if len(bal) > 1 else 0.0
    return {
        "model": name,
        "balanced_acc": float(bal.mean()),
        "balanced_acc_se": se,
        "auc": float(df["auc"].mean()),
        "pr_auc": float(df["pr_auc"].mean()),
        "precision": float(df["precision"].mean()),
        "recall": float(df["recall"].mean()),
        "f1": float(df["f1"].mean()),
        "brier": float(df["brier"].mean()),
        "precision_top_decile": float(df["precision_top_decile"].mean()),
        "ece": float(df["ece"].mean()),
    }


def evaluate(
    df: pd.DataFrame,
    horizon: int,
    cfg,
    use_mlflow: bool = False,
    tune: bool = False,
    model_version: str | None = None,
    store_dir: Path = MODEL_STORE_DIR,
    compare_gb: bool = True,
):
    """Compare RF, HistGradientBoosting, and 4 baselines on embargoed folds, prevent tuning leakage, and log."""
    feat_cols = [c for c in FEATURES if c in df.columns]
    splits = list(
        walk_forward_splits(
            df["asof_date"],
            cfg.walk_forward["n_folds"],
            cfg.walk_forward["test_months"],
            horizon,
        )
    )
    if not splits:
        raise ValueError("not enough history for the requested folds, horizon and embargo")

    # Anti-leakage: tune hyperparameters strictly on earlier development folds when >= 3 folds exist
    dev_splits = splits[:-1] if len(splits) >= 3 else splits

    rf_params = dict(cfg.rf)
    gb_params = dict(getattr(cfg, "gb", None) or {"learning_rate": 0.05, "max_iter": 250, "max_depth": 5, "min_samples_leaf": 20, "l2_regularization": 1.0})
    search_frames: list[pd.DataFrame] = []
    if tune:
        rf_params, rf_search_df = random_search_rf(df, horizon, cfg, eval_splits=dev_splits)
        search_frames.append(rf_search_df)
        if compare_gb:
            gb_params, gb_search_df = random_search_gb(df, horizon, cfg, eval_splits=dev_splits)
            search_frames.append(gb_search_df)
    search_df = pd.concat(search_frames, ignore_index=True, sort=False) if search_frames else pd.DataFrame()

    rf_fold_rows: list[dict[str, float]] = []
    gb_fold_rows: list[dict[str, float]] = []
    baseline_rows: list[dict[str, Any]] = []
    oof_y: list[np.ndarray] = []
    oof_rf_p: list[np.ndarray] = []
    oof_gb_p: list[np.ndarray] = []

    with threadpool_limits(limits=1):
        for k, (tr, te) in enumerate(splits):
            a, b = df[df["asof_date"].isin(tr)], df[df["asof_date"].isin(te)]
            rf_pipe = make_pipeline(rf_params).fit(a[feat_cols], a["label"])
            p_rf = rf_pipe.predict_proba(b[feat_cols])[:, 1]
            rf_m = _score_predictions(b["label"], p_rf)
            rf_fold_rows.append({"fold": k, "train_n": len(a), "test_n": len(b), **rf_m})

            oof_y.append(b["label"].to_numpy(dtype=int))
            oof_rf_p.append(p_rf)

            if compare_gb:
                gb_pipe = make_gb_pipeline(gb_params).fit(a[feat_cols], a["label"])
                p_gb = gb_pipe.predict_proba(b[feat_cols])[:, 1]
                gb_m = _score_predictions(b["label"], p_gb)
                gb_fold_rows.append({"fold": k, "train_n": len(a), "test_n": len(b), **gb_m})
                oof_gb_p.append(p_gb)

            base_m = _evaluate_fold_baselines(a, b, feat_cols)
            for b_name, b_vals in base_m.items():
                baseline_rows.append({"fold": k, "model": b_name, **b_vals})

    rf_agg = _agg_model_metrics(rf_fold_rows, "random_forest")
    gb_agg = _agg_model_metrics(gb_fold_rows, "hist_gradient_boosting") if compare_gb and gb_fold_rows else None

    if gb_agg is not None and (gb_agg["balanced_acc"], gb_agg["auc"]) > (rf_agg["balanced_acc"], rf_agg["auc"]):
        selected_family = "hist_gradient_boosting"
        sel_rows = gb_fold_rows
        sel_oof_p = np.concatenate(oof_gb_p)
    else:
        selected_family = "random_forest"
        sel_rows = rf_fold_rows
        sel_oof_p = np.concatenate(oof_rf_p)

    # Assemble per-fold output keeping full backwards compatibility with legacy column expectations
    base_df = pd.DataFrame(baseline_rows)
    fold_out = []
    for idx, row in enumerate(sel_rows):
        b_slice = {r["model"]: r for _, r in base_df[base_df["fold"] == idx].iterrows()}
        gb_r = gb_fold_rows[idx] if gb_fold_rows else row
        rf_r = rf_fold_rows[idx]
        fold_out.append(
            {
                "fold": idx,
                "train_n": int(row["train_n"]),
                "test_n": int(row["test_n"]),
                "model_family": selected_family,
                "balanced_acc": float(row["balanced_acc"]),
                "auc": float(row["auc"]),
                "pr_auc": float(row["pr_auc"]),
                "precision": float(row["precision"]),
                "recall": float(row["recall"]),
                "f1": float(row["f1"]),
                "brier": float(row["brier"]),
                "precision_top_decile": float(row["precision_top_decile"]),
                "ece": float(row["ece"]),
                "rf_balanced_acc": float(rf_r["balanced_acc"]),
                "rf_auc": float(rf_r["auc"]),
                "gb_balanced_acc": float(gb_r["balanced_acc"]),
                "gb_auc": float(gb_r["auc"]),
                "gb_pr_auc": float(gb_r["pr_auc"]),
                "gb_f1": float(gb_r["f1"]),
                "gb_ece": float(gb_r["ece"]),
                "gb_precision_top_decile": float(gb_r["precision_top_decile"]),
                "baseline_acc": float(b_slice["majority_class"]["acc"]),
                "lr_balanced_acc": float(b_slice["logistic_regression"]["balanced_acc"]),
                "lr_auc": float(b_slice["logistic_regression"]["auc"]),
                "ret12m_balanced_acc": float(b_slice["rank_ret_12m"]["balanced_acc"]),
                "exp_balanced_acc": float(b_slice["rank_expense_ratio"]["balanced_acc"]),
            }
        )
    res = pd.DataFrame(fold_out)

    # Validation-fold permutation feature importances on untouched final walk-forward fold
    tr_last, te_last = splits[-1]
    a_last, b_last = df[df["asof_date"].isin(tr_last)], df[df["asof_date"].isin(te_last)]
    with threadpool_limits(limits=1):
        val_pipe = (
            make_gb_pipeline(gb_params) if selected_family == "hist_gradient_boosting" else make_pipeline(rf_params)
        ).fit(a_last[feat_cols], a_last["label"])
        feature_importances = compute_permutation_importances(val_pipe, b_last[feat_cols], b_last["label"], feat_cols)

        final = (
            make_gb_pipeline(gb_params) if selected_family == "hist_gradient_boosting" else make_pipeline(rf_params)
        ).fit(df[feat_cols], df["label"])

    feat_stats: dict[str, dict[str, float]] = {}
    for col in feat_cols:
        s = pd.to_numeric(df[col], errors="coerce").dropna()
        if not s.empty:
            feat_stats[col] = {
                "mean": float(s.mean()),
                "std": float(s.std(ddof=1)) or 1.0,
                "median": float(s.median()),
            }

    champ_path = store_dir / f"champion_h{horizon}.json"
    prev_champ_acc = None
    if champ_path.exists():
        prev_champ_acc = json.loads(champ_path.read_text(encoding="utf-8"))["metrics"]["balanced_acc"]
    promoted, mean_bal, se_bal = should_promote(res["balanced_acc"], prev_champ_acc)

    version = model_version or f"v{dt.datetime.now().strftime('%Y%m%d_%H%M%S')}"
    agg_metrics = {
        "balanced_acc": mean_bal,
        "balanced_acc_se": se_bal,
        "auc": float(res["auc"].mean()),
        "pr_auc": float(res["pr_auc"].mean()),
        "precision": float(res["precision"].mean()),
        "recall": float(res["recall"].mean()),
        "f1": float(res["f1"].mean()),
        "brier": float(res["brier"].mean()),
        "precision_top_decile": float(res["precision_top_decile"].mean()),
        "ece": float(res["ece"].mean()),
        "baseline_acc": float(res["baseline_acc"].mean()),
    }
    holdout_row = res.iloc[-1]
    holdout_metrics = {
        "fold": int(holdout_row["fold"]),
        "test_n": int(holdout_row["test_n"]),
        "balanced_acc": float(holdout_row["balanced_acc"]),
        "auc": float(holdout_row["auc"]),
        "pr_auc": float(holdout_row["pr_auc"]),
        "precision": float(holdout_row["precision"]),
        "recall": float(holdout_row["recall"]),
        "f1": float(holdout_row["f1"]),
        "brier": float(holdout_row["brier"]),
        "precision_top_decile": float(holdout_row["precision_top_decile"]),
        "ece": float(holdout_row["ece"]),
    }

    baselines_summary = {
        name: {
            "balanced_acc": float(grp["balanced_acc"].mean()),
            "auc": float(grp["auc"].mean()),
            "pr_auc": float(grp["pr_auc"].mean()),
            "precision": float(grp["precision"].mean()),
            "recall": float(grp["recall"].mean()),
            "f1": float(grp["f1"].mean()),
            "brier": float(grp["brier"].mean()),
            "precision_top_decile": float(grp["precision_top_decile"].mean()),
            "ece": float(grp["ece"].mean()),
        }
        for name, grp in base_df.groupby("model")
    }

    model_comparison = [rf_agg]
    if gb_agg is not None:
        model_comparison.append(gb_agg)
    for bname, bvals in baselines_summary.items():
        model_comparison.append({"model": bname, **bvals})

    cal_bins = calibration_curve_table(np.concatenate(oof_y), sel_oof_p, n_bins=5)
    usefulness = assess_model_usefulness(agg_metrics, baselines_summary, res, selected_family, horizon)

    _save_local_model_bundle(
        horizon=horizon,
        version=version,
        model=final,
        metrics=agg_metrics,
        promoted=promoted,
        baselines=baselines_summary,
        feat_stats=feat_stats,
        store_dir=store_dir,
        rf_params=rf_params,
        model_family=selected_family,
        gb_params=gb_params,
        model_comparison=model_comparison,
        feature_importances=feature_importances,
        calibration_bins=cal_bins,
        holdout_metrics=holdout_metrics,
        usefulness=usefulness,
    )

    if use_mlflow:
        import mlflow
        import mlflow.sklearn
        from mlflow.tracking import MlflowClient

        mlflow_cfg = getattr(cfg, "mlflow", None) or {}
        tracking_uri = mlflow_cfg.get("tracking_uri", "sqlite:///data/mlflow.db")
        exp_name = mlflow_cfg.get("experiment_name", "bluestock")
        reg_name = f"{mlflow_cfg.get('registered_model_name', 'bluestock_rf')}_h{horizon}"

        mlflow.set_tracking_uri(tracking_uri)
        mlflow.set_experiment(exp_name)
        run_tag = "hgb" if selected_family == "hist_gradient_boosting" else "rf"
        with mlflow.start_run(run_name=f"{run_tag}_h{horizon}_{version}") as run:
            active_params = gb_params if selected_family == "hist_gradient_boosting" else rf_params
            mlflow.log_params(
                {
                    **active_params,
                    "model_family": selected_family,
                    "horizon": horizon,
                    "embargo": horizon,
                    "n_features": len(feat_cols),
                    "version": version,
                    "tuned": tune,
                    "tuning_folds": len(dev_splits),
                    "git_commit": _git_commit(),
                    "max_asof_date": str(pd.to_datetime(df["asof_date"]).max().date()),
                    "train_rows": len(df),
                }
            )
            mlflow.log_metrics(
                {
                    "balanced_acc": agg_metrics["balanced_acc"],
                    "balanced_acc_se": agg_metrics["balanced_acc_se"],
                    "auc": agg_metrics["auc"],
                    "pr_auc": agg_metrics["pr_auc"],
                    "precision": agg_metrics["precision"],
                    "recall": agg_metrics["recall"],
                    "f1": agg_metrics["f1"],
                    "brier": agg_metrics["brier"],
                    "precision_top_decile": agg_metrics["precision_top_decile"],
                    "ece": agg_metrics["ece"],
                    "baseline_acc": agg_metrics["baseline_acc"],
                    "holdout_balanced_acc": holdout_metrics["balanced_acc"],
                    "holdout_auc": holdout_metrics["auc"],
                    "rf_balanced_acc": rf_agg["balanced_acc"],
                    "rf_auc": rf_agg["auc"],
                    **({"gb_balanced_acc": gb_agg["balanced_acc"], "gb_auc": gb_agg["auc"]} if gb_agg else {}),
                    "promoted": float(promoted),
                    **{f"base_{k}_bal_acc": v["balanced_acc"] for k, v in baselines_summary.items()},
                    **{f"base_{k}_auc": v["auc"] for k, v in baselines_summary.items()},
                }
            )
            folds_path = store_dir / f"folds_h{horizon}_{version}.csv"
            res.to_csv(folds_path, index=False)
            mlflow.log_artifact(str(folds_path))

            comp_path = store_dir / f"comparison_h{horizon}_{version}.csv"
            pd.DataFrame(model_comparison).to_csv(comp_path, index=False)
            mlflow.log_artifact(str(comp_path))

            if feature_importances:
                fi_path = store_dir / f"importances_h{horizon}_{version}.csv"
                pd.DataFrame(feature_importances).to_csv(fi_path, index=False)
                mlflow.log_artifact(str(fi_path))

            if not search_df.empty:
                search_path = store_dir / f"search_h{horizon}_{version}.csv"
                search_df.to_csv(search_path, index=False)
                mlflow.log_artifact(str(search_path))

            import sklearn

            mlflow.sklearn.log_model(
                final,
                name="model",
                serialization_format="cloudpickle",
                pip_requirements=[
                    f"scikit-learn=={sklearn.__version__}",
                    f"numpy=={np.__version__}",
                    f"pandas=={pd.__version__}",
                    f"joblib=={joblib.__version__}",
                ],
            )
            model_uri = f"runs:/{run.info.run_id}/model"
            try:
                mv = mlflow.register_model(model_uri, reg_name)
                if promoted:
                    MlflowClient().set_registered_model_alias(reg_name, "champion", mv.version)
            except Exception as exc:  # noqa: BLE001
                _logger.warning("MLflow model registry alias update skipped: %s", exc)

    _logger.info(
        "Evaluated h=%d family=%s version=%s bal_acc=%.4f (SE=%.4f) auc=%.4f f1=%.4f promoted=%s",
        horizon,
        selected_family,
        version,
        agg_metrics["balanced_acc"],
        agg_metrics["balanced_acc_se"],
        agg_metrics["auc"],
        agg_metrics["f1"],
        promoted,
    )
    return res, final
