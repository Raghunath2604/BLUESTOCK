"""CLI entrypoint for Bluestock feature, label, walk-forward CV, and scoring pipeline."""

import argparse

from bluestock.pipeline import run_training_pipeline


def main(
    horizon: int = 36,
    use_mlflow: bool = False,
    tune: bool = False,
    version: str | None = None,
    all_horizons: bool = False,
) -> None:
    """Run training and scoring workflow via the core pipeline orchestrator."""
    run_training_pipeline(
        horizon=horizon,
        use_mlflow=use_mlflow,
        tune=tune,
        version=version,
        all_horizons=all_horizons,
        verbose=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run Bluestock training and scoring pipeline")
    parser.add_argument("horizon", nargs="?", type=int, default=36, help="Forecast horizon in months")
    parser.add_argument("--mlflow", action="store_true", help="Log experiments and register champion in MLflow")
    parser.add_argument("--tune", action="store_true", help="Run random search hyperparameter tuning")
    parser.add_argument("--version", default=None, help="Explicit model version tag")
    parser.add_argument("--all-horizons", action="store_true", help="Train and score all configured horizons")
    args = parser.parse_args()
    main(args.horizon, args.mlflow, args.tune, args.version, args.all_horizons)
