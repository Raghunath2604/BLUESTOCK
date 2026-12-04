import numpy as np
import pandas as pd
from scipy.optimize import brentq

from bluestock import features, metrics, train
from bluestock.config import load_config


def _synth_nav_and_bm(n=1400, k=6, seed=7):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2016-01-01", periods=n)
    bm_ret = rng.normal(4e-4, 0.01, n)
    bm = pd.DataFrame({"NIFTY 500": 1000.0 * np.cumprod(1 + bm_ret)}, index=idx)
    nav_cols = {}
    for i in range(1, k + 1):
        beta = 0.7 + 0.1 * i
        r = beta * bm_ret + rng.normal(1e-4, 0.004, n)
        nav_cols[i] = 100.0 * np.cumprod(1 + r)
    nav = pd.DataFrame(nav_cols, index=idx)
    funds = pd.DataFrame(
        {
            "fund_id": range(1, k + 1),
            "category": ["Flexi cap"] * 3 + ["Large cap"] * (k - 3),
            "expense_ratio": [0.5 + 0.2 * i for i in range(k)],
            "aum_cr": 1500.0,
            "launch_date": "2012-01-01",
            "benchmark": "NIFTY 500",
        }
    )
    return nav, funds, bm


def test_extended_features_no_lookahead_and_sip_xirr():
    nav, funds, bm = _synth_nav_and_bm()
    full = features.build_features(nav, funds, benchmarks=bm)
    t = full["asof_date"].iloc[-80]
    cut = features.build_features(nav.loc[:t], funds, benchmarks=bm.loc[:t])
    a = full[full.asof_date == t].set_index("fund_id").drop(columns="asof_date").sort_index()
    b = cut[cut.asof_date == t].set_index("fund_id").drop(columns="asof_date").sort_index()
    pd.testing.assert_frame_equal(a, b)

    for col in ("beta_12m", "alpha_12m", "consistency_36m", "sip_xirr_3y"):
        assert col in full.columns
        assert full[full.asof_date == full["asof_date"].max()][col].notna().all()

    # Cross-check sip_xirr_3y on the last date against exact SciPy brentq
    me_nav = nav.loc[features.month_end_index(nav)]
    end_price = me_nav.iloc[-1, 0]
    buys = me_nav.iloc[-37:-1, 0].values[::-1]  # lags 1..36
    fv_target = np.sum(end_price / buys)
    r_m = brentq(lambda r: np.sum((1.0 + r) ** np.arange(1, 37)) - fv_target, -0.5, 2.0)
    expected_xirr = (1.0 + r_m) ** 12 - 1.0
    got_xirr = full[(full.asof_date == me_nav.index[-1]) & (full.fund_id == 1)]["sip_xirr_3y"].iloc[0]
    assert np.isclose(got_xirr, expected_xirr, atol=1e-6)


def test_metrics_ece_and_top_decile():
    y_true = np.array([1, 1, 1, 1, 1, 0, 0, 0, 0, 0])
    y_prob = np.array([0.95, 0.9, 0.8, 0.7, 0.6, 0.4, 0.3, 0.2, 0.1, 0.05])
    assert metrics.precision_at_top_decile(y_true, y_prob) == 1.0
    ece = metrics.expected_calibration_error(y_true, y_prob, n_bins=5)
    assert 0.0 <= ece < 0.3


def test_champion_promotion_gate():
    folds = np.array([0.60, 0.62, 0.64, 0.66, 0.68])  # mean = 0.64, SE = 0.0316 / sqrt(5) ~= 0.01414
    promote_first, _, _ = train.should_promote(folds, None)
    assert promote_first is True
    promote_margin, _, _ = train.should_promote(folds, 0.63)  # 0.64 <= 0.63 + 0.01414
    assert promote_margin is False
    promote_clear, _, _ = train.should_promote(folds, 0.60)  # 0.64 > 0.60 + 0.01414
    assert promote_clear is True


def test_evaluate_baselines_and_mlflow(tmp_path):
    nav, funds, bm = _synth_nav_and_bm(n=3200, k=8, seed=11)
    feat = features.build_features(nav, funds, benchmarks=bm)
    from bluestock import labels

    lbl = labels.build_labels(nav, funds, 12)
    df = feat.merge(lbl[["asof_date", "fund_id", "label"]], on=["asof_date", "fund_id"]).dropna(subset=["ret_36m"])
    cfg = load_config()
    small_cfg = type(cfg)(
        db_path=":memory:",
        risk_free_rate=cfg.risk_free_rate,
        horizons_months=[12],
        min_history_months=36,
        walk_forward={"n_folds": 3, "test_months": 12},
        rf={"n_estimators": 20, "max_depth": 5, "min_samples_leaf": 2, "max_features": "sqrt"},
        optimiser=cfg.optimiser,
        simulation=cfg.simulation,
        rf_search={"n_iter": 2, "n_estimators": [20, 40], "max_depth": [4, 6], "min_samples_leaf": [1, 3], "max_features": ["sqrt"]},
        gb={"learning_rate": 0.08, "max_iter": 25, "max_depth": 3, "min_samples_leaf": 5, "l2_regularization": 1.0},
        gb_search={"n_iter": 2, "learning_rate": [0.05, 0.1], "max_iter": [20, 35], "max_depth": [3, 4], "min_samples_leaf": [5, 10], "l2_regularization": [0.5, 1.5]},
        mlflow={"tracking_uri": f"sqlite:///{tmp_path / 'mlflow.db'}", "experiment_name": "test_exp", "registered_model_name": "test_rf"},
    )
    res, _ = train.evaluate(df, 12, small_cfg, use_mlflow=True, tune=True, model_version="v_test", store_dir=tmp_path)
    assert len(res) == 3
    for col in (
        "balanced_acc",
        "auc",
        "pr_auc",
        "precision",
        "recall",
        "f1",
        "brier",
        "precision_top_decile",
        "ece",
        "gb_balanced_acc",
        "gb_auc",
        "lr_balanced_acc",
        "ret12m_balanced_acc",
        "exp_balanced_acc",
    ):
        assert col in res.columns
    assert (tmp_path / "champion_h12.json").exists()
    assert (tmp_path / "comparison_h12_v_test.csv").exists()
    assert (tmp_path / "importances_h12_v_test.csv").exists()

    import json

    champ_meta = json.loads((tmp_path / "champion_h12.json").read_text(encoding="utf-8"))
    drift = train.compute_drift_from_stats(champ_meta["feature_stats"], df.tail(16))
    assert {d["feature"] for d in drift} == {"ret_12m", "vol_12m", "expense_ratio", "aum_log"}
    assert "rf_params" in champ_meta and "n_estimators" in champ_meta["rf_params"]
    assert champ_meta["model_family"] in {"random_forest", "hist_gradient_boosting"}
    assert "gb_params" in champ_meta and "learning_rate" in champ_meta["gb_params"]
    assert len(champ_meta["model_comparison"]) == 6
    assert len(champ_meta["feature_importances"]) > 0
    assert len(champ_meta["calibration_bins"]) > 0
    assert champ_meta["holdout_metrics"]["fold"] == 2
    assert "verdict" in champ_meta["usefulness_assessment"] and len(champ_meta["usefulness_assessment"]["limitations"]) >= 1

    # Score, save idempotently with uncertainty bounds, explain drivers, and test persistent drift flag
    import joblib

    from bluestock import data, db, predict

    model = joblib.load(champ_meta["model_path"])
    scored = predict.score_funds(
        model,
        df.tail(8),
        12,
        "v_test",
        validation_brier=champ_meta["metrics"]["brier"],
    )
    assert set(scored["rank"]) == set(range(1, len(scored) + 1))
    assert (scored["prob_low"] <= scored["prob_outperform"]).all()
    assert (scored["prob_outperform"] <= scored["prob_high"]).all()
    assert (scored["prob_std"] >= 0.0).all()
    assert set(scored["confidence_label"]).issubset({"High", "Moderate", "Low (toss-up)"})

    con = db.connect(tmp_path / "pred_test.db")
    try:
        db.init_db(con)
        for fid in scored["fund_id"].unique():
            con.execute("INSERT INTO funds (fund_id, scheme_code, scheme_name, category) VALUES (?,?,?,?)", (int(fid), f"C{fid}", f"Fund {fid}", "Flexi cap"))
        con.commit()
        assert predict.save_predictions(con, scored) == len(scored)
        loaded_preds = data.load_latest_predictions(con, horizon_m=12)
        assert {"prob_std", "prob_low", "prob_high", "confidence_label"}.issubset(loaded_preds.columns)
    finally:
        con.close()

    # Verify uncertainty quantification explicitly on HistGradientBoostingPipeline too
    feat_cols = [c for c in train.FEATURES if c in df.columns]
    gb_model = train.make_gb_pipeline({"max_iter": 20, "max_depth": 3, "min_samples_leaf": 5}).fit(
        df[feat_cols].iloc[:200],
        df["label"].iloc[:200],
    )
    gb_scored = predict.score_funds(gb_model, df.tail(8), 12, "v_gb", validation_brier=0.22)
    assert (gb_scored["prob_low"] <= gb_scored["prob_outperform"]).all()
    assert (gb_scored["prob_outperform"] <= gb_scored["prob_high"]).all()

    drivers = predict.explain_fund_drivers(model, df.tail(1), champ_meta["feature_stats"])
    assert len(drivers) > 0 and "impact_pts" in drivers[0]

    shifted_df = df.tail(16).copy()
    shifted_df["vol_12m"] = champ_meta["feature_stats"]["vol_12m"]["mean"] + 5.0 * champ_meta["feature_stats"]["vol_12m"]["std"]
    flagged, which = train.check_persistent_retrain_trigger(champ_meta["feature_stats"], shifted_df, shifted_df)
    assert flagged is True and "vol_12m" in which


def test_usefulness_assessment_and_calibration_curve():
    probs = np.array([0.1, 0.15, 0.45, 0.55, 0.85, 0.9])
    y = np.array([0, 0, 0, 1, 1, 1])
    bins = train.calibration_curve_table(y, probs, n_bins=3)
    assert len(bins) >= 2 and all(0.0 <= b["empirical_rate"] <= 1.0 for b in bins)

    fold_df = pd.DataFrame({"balanced_acc": [0.54, 0.57, 0.56]})
    assess = train.assess_model_usefulness(
        champion_metrics={"balanced_acc": 0.56, "auc": 0.58, "precision_top_decile": 0.65, "ece": 0.05, "brier": 0.23, "baseline_acc": 0.50},
        baselines_summary={
            "majority_class": {"precision_top_decile": 0.50, "balanced_acc": 0.50, "auc": 0.50},
            "rank_ret_12m": {"precision_top_decile": 0.55, "balanced_acc": 0.53, "auc": 0.54},
            "rank_expense_ratio": {"precision_top_decile": 0.53, "balanced_acc": 0.62, "auc": 0.61},
            "logistic_regression": {"precision_top_decile": 0.58, "balanced_acc": 0.55, "auc": 0.56},
        },
        fold_df=fold_df,
        model_family="hist_gradient_boosting",
        horizon=36,
    )
    assert assess["verdict"] == "Useful ranking & directional signal"
    assert assess["top_decile_lift"] == 1.3
    assert any("expense ranking" in lim.lower() for lim in assess["limitations"])

