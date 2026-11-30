"""Nightly ingestion, quality auditing, feature refresh, and champion scoring job."""

from __future__ import annotations

import argparse
import json
import urllib.request
from pathlib import Path

from bluestock import data, db, features, ingest, predict
from bluestock.config import load_config
from bluestock.logging_utils import get_logger

AMFI_NAV_URL = "https://www.amfiindia.com/spages/NAVAll.txt"
_logger = get_logger("bluestock.nightly_job")


def run_nightly(
    db_path: str | None = None,
    nav_file: str | None = None,
    fetch_live: bool = False,
    horizon: int = 36,
    model_path: str | None = None,
    auto_score: bool = False,
) -> dict:
    """Ingest daily NAV file with Q1-Q11 rules, record audit run, and optionally score with champion."""
    cfg = load_config()
    con = db.connect(db_path or cfg.db_path)
    db.init_db(con)

    source_path = Path(nav_file) if nav_file else Path("data/raw/NAVAll.txt")
    try:
        if fetch_live or not source_path.exists():
            source_path.parent.mkdir(parents=True, exist_ok=True)
            req = urllib.request.Request(AMFI_NAV_URL, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                source_path.write_bytes(resp.read())

        raw_df = ingest.read_amfi(source_path)
        master_codes = {r[0] for r in con.execute("SELECT scheme_code FROM funds").fetchall()}
        if master_codes:
            raw_df = raw_df[raw_df["scheme_code"].isin(master_codes)].copy()

        ingest_report = ingest.load_nav(con, raw_df, source=source_path.name, require_master=bool(master_codes))
        _logger.info("Nightly ingestion completed: %s", ingest_report)

        resolved_model = model_path
        resolved_ver = Path(model_path).stem if model_path else None
        if not resolved_model and auto_score:
            champ = data.load_champion_meta(horizon)
            if champ and champ.get("model_path") and Path(champ["model_path"]).exists():
                resolved_model = champ["model_path"]
                resolved_ver = champ.get("version") or Path(resolved_model).stem

        scored = 0
        if resolved_model and Path(resolved_model).exists():
            import joblib

            model = joblib.load(resolved_model)
            funds = data.load_funds(con, include_held_out=False)
            nav = data.nav_wide(con, funds["fund_id"].tolist())
            benchmarks = data.benchmark_wide(con)
            feats = features.build_features(nav, funds, cfg.risk_free_rate, benchmarks=benchmarks)
            features.save_features(con, feats)
            latest = feats[feats["asof_date"] == feats["asof_date"].max()].dropna(subset=["ret_36m"])
            if not latest.empty:
                scores = predict.score_funds(model, latest, horizon, resolved_ver or Path(resolved_model).stem)
                scored = predict.save_predictions(con, scores)

        return {"status": "ok", "ingest": ingest_report, "scored": scored}
    except Exception as exc:
        _logger.exception("Nightly job failed")
        with con:
            con.execute(
                "INSERT INTO ingestion_runs(source, rows_read, rows_added, rows_rejected, status) VALUES (?,?,?,?,?)",
                (source_path.name, 0, 0, 0, f"failed: {exc}"),
            )
        raise
    finally:
        con.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run Bluestock nightly AMFI ingestion and scoring")
    parser.add_argument("--db", default=None, help="SQLite DB path")
    parser.add_argument("--nav-file", default=None, help="Path to AMFI NAV file")
    parser.add_argument("--fetch-live", action="store_true", help="Download fresh NAVAll.txt from AMFI")
    parser.add_argument("--horizon", type=int, default=36, help="Scoring horizon in months")
    parser.add_argument("--model-path", default=None, help="Optional champion model path")
    parser.add_argument("--auto-score", action="store_true", help="Use registered local champion model automatically")
    args = parser.parse_args()
    print(json.dumps(run_nightly(args.db, args.nav_file, args.fetch_live, args.horizon, args.model_path, args.auto_score), indent=2))
