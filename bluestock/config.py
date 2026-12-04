from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class Settings:
    """Immutable application settings loaded from config.yaml and optional environment overrides."""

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
    gb: dict[str, Any] = field(
        default_factory=lambda: {
            "learning_rate": 0.05,
            "max_iter": 250,
            "max_depth": 5,
            "min_samples_leaf": 20,
            "l2_regularization": 1.0,
        }
    )
    gb_search: dict[str, Any] = field(
        default_factory=lambda: {
            "n_iter": 4,
            "learning_rate": [0.02, 0.12],
            "max_iter": [120, 350],
            "max_depth": [3, 8],
            "min_samples_leaf": [10, 40],
            "l2_regularization": [0.1, 5.0],
        }
    )
    mlflow: dict[str, str] = field(
        default_factory=lambda: {
            "tracking_uri": "sqlite:///data/mlflow.db",
            "experiment_name": "bluestock",
            "registered_model_name": "bluestock_rf",
        }
    )
    model_dir: str = "models"
    log_level: str = "INFO"
    log_path: str = "logs/bluestock.log"


def _load_dotenv_file(env_path: str | Path = ".env") -> None:
    """Populate os.environ defaults from a local .env file without overriding exported variables."""
    p = Path(env_path)
    if not p.is_file():
        return
    for raw_line in p.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, val)


def load_config(path: str | Path = "config.yaml", env_file: str | Path = ".env") -> Settings:
    """Load configuration YAML and apply BLUESTOCK_* environment variable overrides."""
    _load_dotenv_file(env_file)
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}

    if os.getenv("BLUESTOCK_DB_PATH"):
        raw["db_path"] = os.environ["BLUESTOCK_DB_PATH"].strip()
    if os.getenv("BLUESTOCK_RISK_FREE_RATE"):
        rf_val = float(os.environ["BLUESTOCK_RISK_FREE_RATE"])
        if not 0.0 <= rf_val <= 0.30:
            raise ValueError("BLUESTOCK_RISK_FREE_RATE must be between 0.0 and 0.30")
        raw["risk_free_rate"] = rf_val

    mlflow_cfg = dict(raw.get("mlflow") or {})
    if os.getenv("BLUESTOCK_MLFLOW_URI"):
        mlflow_cfg["tracking_uri"] = os.environ["BLUESTOCK_MLFLOW_URI"].strip()
    if os.getenv("BLUESTOCK_MLFLOW_EXPERIMENT"):
        mlflow_cfg["experiment_name"] = os.environ["BLUESTOCK_MLFLOW_EXPERIMENT"].strip()
    if mlflow_cfg:
        raw["mlflow"] = mlflow_cfg

    if os.getenv("BLUESTOCK_MODEL_DIR"):
        raw["model_dir"] = os.environ["BLUESTOCK_MODEL_DIR"].strip()
    if os.getenv("BLUESTOCK_LOG_LEVEL"):
        raw["log_level"] = os.environ["BLUESTOCK_LOG_LEVEL"].strip().upper()
    if os.getenv("BLUESTOCK_LOG_PATH"):
        raw["log_path"] = os.environ["BLUESTOCK_LOG_PATH"].strip()

    return Settings(**raw)
