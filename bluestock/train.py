"""Walk-forward validation with embargo, baselines, random search, and champion promotion."""

from __future__ import annotations

import datetime as dt
import json
import subprocess
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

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
    return Pipeline(
        [
            ("impute", SimpleImputer(strategy="median")),
            ("scale", StandardScaler()),
            (
                "rf",
                RandomForestClassifier(
                    class_weight="balanced_subsample",
                    n_jobs=-1,
                    random_state=seed,
                    **rf_cfg,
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
    yp = np.asarray(y_prob, dtype=float)
    auc = float(roc_auc_score(yt, yp)) if len(np.unique(yt)) > 1 else 0.5
    return {
        "balanced_acc": float(balanced_accuracy_score(yt, yp >= 0.5)),
        "auc": auc,
        "precision_top_decile": precision_at_top_decile(yt, yp),
        "ece": expected_calibration_error(yt, yp),
    }


def _evaluate_fold_baselines(a: pd.DataFrame, b: pd.DataFrame, feat_cols: list[str], seed: int = 42) -> dict[str, dict[str, float]]:
    """Score the four baselines (majority class, 12m return rank, expense ratio rank, logistic regression)."""
    y_train = a["label"].to_numpy(dtype=int)
    y_test = b["label"].to_numpy(dtype=int)
    maj_prob = float(y_train.mean())
    maj_pred_prob = np.full(len(y_test), 1.0 if maj_prob >= 0.5 else 0.0, dtype=float)
    maj_metrics = _score_predictions(y_test, maj_pred_prob)
    maj_metrics["acc"] = max(float(y_test.mean()), float(1.0 - y_test.mean()))

    # Rank by 12-month trailing return (within date or fold)
    if "ret_12m" in b.columns and b["ret_12m"].notna().any():
        ret_rank = b.groupby("asof_date")["ret_12m"].rank(pct=True).fillna(0.5).to_numpy(dtype=float)
    else:
        ret_rank = np.full(len(y_test), 0.5)
    ret_metrics = _score_predictions(y_test, ret_rank)

    # Rank by lower expense ratio
    if "expense_ratio" in b.columns and b["expense_ratio"].notna().any():
        exp_rank = b.groupby("asof_date")["expense_ratio"].rank(ascending=False, pct=True).fillna(0.5).to_numpy(dtype=float)
    else:
        exp_rank = np.full(len(y_test), 0.5)
    exp_metrics = _score_predictions(y_test, exp_rank)

    # Logistic regression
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
) -> tuple[dict[str, Any], pd.DataFrame]:
    """Random search over PDF Table XI hyperparameter ranges scored by walk-forward folds."""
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

    results = []
    for idx, params in enumerate(candidates):
        fold_bal = []
        fold_auc = []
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
                **params,
                "mean_balanced_acc": float(np.mean(fold_bal)),
                "se_balanced_acc": float(np.std(fold_bal, ddof=1) / np.sqrt(len(fold_bal))) if len(fold_bal) > 1 else 0.0,
                "mean_auc": float(np.mean(fold_auc)),
            }
        )
        _logger.info(
            "Tune h=%d cand=%d/%d params=%s bal_acc=%.4f auc=%.4f",
            horizon,
            idx + 1,
            len(candidates),
            params,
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
) -> Path:
    store_dir.mkdir(parents=True, exist_ok=True)
    model_path = store_dir / f"rf_h{horizon}_{version}.joblib"
    joblib.dump(model, model_path)
    meta = {
        "horizon": horizon,
        "version": version,
        "created_at": dt.datetime.now(dt.UTC).isoformat(),
        "model_path": str(model_path),
        "rf_params": dict(rf_params or {}),
        "metrics": metrics,
        "baselines": baselines,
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


def evaluate(
    df: pd.DataFrame,
    horizon: int,
    cfg,
    use_mlflow: bool = False,
    tune: bool = False,
    model_version: str | None = None,
    store_dir: Path = MODEL_STORE_DIR,
):
    """Evaluate RF and four baselines across walk-forward folds, optionally tune, promote, and log to MLflow."""
    feat_cols = [c for c in FEATURES if c in df.columns]
    rf_params = dict(cfg.rf)
    search_df = pd.DataFrame()
    if tune:
        rf_params, search_df = random_search_rf(df, horizon, cfg)

    rows = []
    baseline_rows: list[dict[str, Any]] = []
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

    for k, (tr, te) in enumerate(splits):
        a, b = df[df["asof_date"].isin(tr)], df[df["asof_date"].isin(te)]
        pipe = make_pipeline(rf_params).fit(a[feat_cols], a["label"])
        p = pipe.predict_proba(b[feat_cols])[:, 1]
        rf_m = _score_predictions(b["label"], p)
        base_m = _evaluate_fold_baselines(a, b, feat_cols)

        rows.append(
            {
                "fold": k,
                "train_n": len(a),
                "test_n": len(b),
                "balanced_acc": rf_m["balanced_acc"],
                "auc": rf_m["auc"],
                "precision_top_decile": rf_m["precision_top_decile"],
                "ece": rf_m["ece"],
                "baseline_acc": base_m["majority_class"]["acc"],
                "lr_balanced_acc": base_m["logistic_regression"]["balanced_acc"],
                "lr_auc": base_m["logistic_regression"]["auc"],
                "ret12m_balanced_acc": base_m["rank_ret_12m"]["balanced_acc"],
                "exp_balanced_acc": base_m["rank_expense_ratio"]["balanced_acc"],
            }
        )
        for b_name, b_vals in base_m.items():
            baseline_rows.append({"fold": k, "model": b_name, **b_vals})

    res = pd.DataFrame(rows)
    final = make_pipeline(rf_params).fit(df[feat_cols], df["label"])

    # Compute feature summary stats for drift & driver explanations
    feat_stats: dict[str, dict[str, float]] = {}
    for col in feat_cols:
        s = pd.to_numeric(df[col], errors="coerce").dropna()
        if not s.empty:
            feat_stats[col] = {
                "mean": float(s.mean()),
                "std": float(s.std(ddof=1)) or 1.0,
                "median": float(s.median()),
            }

    # Check champion gate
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
        "precision_top_decile": float(res["precision_top_decile"].mean()),
        "ece": float(res["ece"].mean()),
        "baseline_acc": float(res["baseline_acc"].mean()),
    }
    base_df = pd.DataFrame(baseline_rows)
    baselines_summary = {
        name: {
            "balanced_acc": float(grp["balanced_acc"].mean()),
            "auc": float(grp["auc"].mean()),
            "precision_top_decile": float(grp["precision_top_decile"].mean()),
            "ece": float(grp["ece"].mean()),
        }
        for name, grp in base_df.groupby("model")
    }

    _save_local_model_bundle(horizon, version, final, agg_metrics, promoted, baselines_summary, feat_stats, store_dir, rf_params=rf_params)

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
        with mlflow.start_run(run_name=f"rf_h{horizon}_{version}") as run:
            mlflow.log_params(
                {
                    **rf_params,
                    "horizon": horizon,
                    "embargo": horizon,
                    "n_features": len(feat_cols),
                    "version": version,
                    "tuned": tune,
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
                    "precision_top_decile": agg_metrics["precision_top_decile"],
                    "ece": agg_metrics["ece"],
                    "baseline_acc": agg_metrics["baseline_acc"],
                    "promoted": float(promoted),
                    **{f"base_{k}_bal_acc": v["balanced_acc"] for k, v in baselines_summary.items()},
                    **{f"base_{k}_auc": v["auc"] for k, v in baselines_summary.items()},
                }
            )
            res.to_csv(store_dir / f"folds_h{horizon}_{version}.csv", index=False)
            mlflow.log_artifact(str(store_dir / f"folds_h{horizon}_{version}.csv"))
            if not search_df.empty:
                search_path = store_dir / f"search_h{horizon}_{version}.csv"
                search_df.to_csv(search_path, index=False)
                mlflow.log_artifact(str(search_path))
            mlflow.sklearn.log_model(final, name="model", serialization_format="cloudpickle")
            model_uri = f"runs:/{run.info.run_id}/model"
            try:
                mv = mlflow.register_model(model_uri, reg_name)
                if promoted:
                    MlflowClient().set_registered_model_alias(reg_name, "champion", mv.version)
            except Exception as exc:  # noqa: BLE001
                _logger.warning("MLflow model registry alias update skipped: %s", exc)

    _logger.info(
        "Evaluated h=%d version=%s bal_acc=%.4f (SE=%.4f) auc=%.4f promoted=%s",
        horizon,
        version,
        agg_metrics["balanced_acc"],
        agg_metrics["balanced_acc_se"],
        agg_metrics["auc"],
        promoted,
    )
    return res, final
