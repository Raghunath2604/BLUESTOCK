from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class Settings:
    """Immutable application settings loaded from config.yaml."""

    db_path: str
    risk_free_rate: float
    horizons_months: list[int]
    min_history_months: int
    walk_forward: dict[str, int]
    rf: dict[str, Any]
    optimiser: dict[str, float]
    simulation: dict[str, Any]
    rf_search: dict[str, Any] = field(
        default_factory=lambda: {
            "n_iter": 12,
            "n_estimators": [200, 800],
            "max_depth": [6, 20],
            "min_samples_leaf": [1, 20],
            "max_features": ["sqrt", "log2", 0.3],
        }
    )
    mlflow: dict[str, str] = field(
        default_factory=lambda: {
            "tracking_uri": "sqlite:///data/mlflow.db",
            "experiment_name": "bluestock",
            "registered_model_name": "bluestock_rf",
        }
    )


def load_config(path: str | Path = "config.yaml") -> Settings:
    """Load configuration YAML into an immutable Settings instance."""
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return Settings(**raw)
