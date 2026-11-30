"""Features -> labels -> walk-forward training -> scoring -> predictions table."""

import argparse
import json

from bluestock import data, db, features, labels, predict, train
from bluestock.config import load_config


def main(
    horizon: int = 36,
    use_mlflow: bool = False,
    tune: bool = False,
    version: str | None = None,
    all_horizons: bool = False,
) -> None:
    """Run feature engineering, label generation, walk-forward CV, MLflow logging, and scoring."""
    cfg = load_config()
    con = db.connect(cfg.db_path)
    db.init_db(con)
    try:
        funds = data.load_funds(con, include_held_out=False)
        nav = data.nav_wide(con, funds["fund_id"].tolist())
        benchmarks = data.benchmark_wide(con)

        feat_df = features.build_features(nav, funds, cfg.risk_free_rate, benchmarks=benchmarks)
        features.save_features(con, feat_df)

        horizons = list(cfg.horizons_months) if all_horizons else [horizon]
        for h in horizons:
            lbl_df = labels.build_labels(nav, funds, h)
            labels.save_labels(con, lbl_df)
            merged = feat_df.merge(
                lbl_df[["asof_date", "fund_id", "label", "fwd_excess"]],
                on=["asof_date", "fund_id"],
                how="left",
            )
            train_df = merged.dropna(subset=["label", "ret_36m"]).copy()
            res, model = train.evaluate(train_df, h, cfg, use_mlflow=use_mlflow, tune=tune, model_version=version)
            print(f"\n=== Horizon {h}m Walk-Forward Results ===")
            print(res.round(3).to_string(index=False))
            print("Mean:", json.dumps(res.mean(numeric_only=True).round(3).to_dict()))

            latest = feat_df[feat_df["asof_date"] == feat_df["asof_date"].max()].dropna(subset=["ret_36m"])
            champ_meta = train.MODEL_STORE_DIR / f"champion_h{h}.json"
            if champ_meta.exists():
                meta = json.loads(champ_meta.read_text(encoding="utf-8"))
                ver_tag = meta["version"]
                import joblib

                champ_model = joblib.load(meta["model_path"])
            else:
                ver_tag = version or "v1"
                champ_model = model
            scores = predict.score_funds(champ_model, latest, h, ver_tag)
            predict.save_predictions(con, scores)
            print(f"Top 5 scored funds (h={h}m, model={ver_tag}):")
            print(scores.sort_values("rank").head(5).to_string(index=False))
    finally:
        con.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run Bluestock training and scoring pipeline")
    parser.add_argument("horizon", nargs="?", type=int, default=36, help="Forecast horizon in months")
    parser.add_argument("--mlflow", action="store_true", help="Log experiments and register champion in MLflow")
    parser.add_argument("--tune", action="store_true", help="Run random search hyperparameter tuning")
    parser.add_argument("--version", default=None, help="Explicit model version tag")
    parser.add_argument("--all-horizons", action="store_true", help="Train and score all configured horizons")
    args = parser.parse_args()
    main(args.horizon, args.mlflow, args.tune, args.version, args.all_horizons)
