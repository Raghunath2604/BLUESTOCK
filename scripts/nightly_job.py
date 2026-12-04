"""CLI entrypoint for Bluestock nightly AMFI ingestion, benchmark sync, and champion scoring."""

from __future__ import annotations

import argparse
import json

from bluestock.pipeline import run_nightly_refresh

# Backward-compatible symbol preserved for scripts/tests importing `scripts.nightly_job.run_nightly`
run_nightly = run_nightly_refresh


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
            run_nightly_refresh(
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
