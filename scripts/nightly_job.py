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
    all_horizons: bool = False,
    fetch_benchmarks: bool = False,
) -> dict:
    """Ingest daily NAVs (and optional live benchmarks) with Q1-Q11 checks, and score with champion(s)."""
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

        bm_report = {"read": 0, "added": 0}
        macro_months = 0
        if fetch_benchmarks:
            bm_df = ingest.fetch_yahoo_benchmarks(range_period="1mo")
            if not bm_df.empty:
                bm_report = ingest.load_benchmarks(con, bm_df, source="yahoo_nse")
                _logger.info("Benchmark incremental refresh: %s", bm_report)
        if fetch_live or fetch_benchmarks:
            try:
                macro_df = ingest.fetch_amfi_macro_sip(timeout=15)
                if not macro_df.empty:
                    macro_months = ingest.load_macro_sip_inflows(con, macro_df)
                    _logger.info("AMFI macro SIP refresh: %d months", macro_months)
            except Exception as exc:  # noqa: BLE001
                _logger.warning("AMFI macro SIP refresh skipped: %s", exc)

        target_horizons = list(cfg.horizons_months) if all_horizons else [horizon]
        targets: list[tuple[int, str, str]] = []
        if model_path and Path(model_path).exists():
            targets.append((horizon, str(model_path), Path(model_path).stem))
        elif auto_score:
            for h in target_horizons:
                champ = data.load_champion_meta(h)
                if champ and champ.get("model_path") and Path(champ["model_path"]).exists():
                    targets.append((int(h), str(champ["model_path"]), str(champ.get("version") or Path(champ["model_path"]).stem)))

        scored = 0
        if targets:
            import joblib

            funds = data.load_funds(con, include_held_out=False)
            nav = data.nav_wide(con, funds["fund_id"].tolist())
            benchmarks = data.benchmark_wide(con)
            feats = features.build_features(nav, funds, cfg.risk_free_rate, benchmarks=benchmarks)
            features.save_features(con, feats)
            latest = feats[feats["asof_date"] == feats["asof_date"].max()].dropna(subset=["ret_36m"])
            if not latest.empty:
                for h, m_path, ver in targets:
                    model = joblib.load(m_path)
                    scores = predict.score_funds(model, latest, h, ver)
                    scored += predict.save_predictions(con, scores)

        return {"status": "ok", "ingest": ingest_report, "benchmarks": bm_report, "macro_sip_months": macro_months, "scored": scored}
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
    parser.add_argument("--all-horizons", action="store_true", help="Score all configured horizons with promoted champions")
    parser.add_argument("--fetch-benchmarks", action="store_true", help="Refresh recent benchmark index closes alongside NAVs")
    args = parser.parse_args()
    print(
        json.dumps(
            run_nightly(
                args.db,
                args.nav_file,
                args.fetch_live,
                args.horizon,
                args.model_path,
                args.auto_score,
                args.all_horizons,
                args.fetch_benchmarks,
            ),
            indent=2,
        )
    )
