"""CLI tool to ingest custom CSV or AMFI files into SQLite with quality checks Q1-Q11."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from bluestock import db, ingest
from bluestock.config import load_config


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest fund master, NAV, benchmark, or SIP CSV files")
    parser.add_argument("--db", default=None, help="SQLite DB path (defaults to config.yaml)")
    parser.add_argument("--fund-master", default=None, help="Path to fund master CSV")
    parser.add_argument("--nav-csv", default=None, help="Path to daily NAV CSV")
    parser.add_argument("--nav-amfi", default=None, help="Path to AMFI semicolon-delimited file")
    parser.add_argument("--benchmarks", default=None, help="Path to benchmark index CSV")
    parser.add_argument("--sip-csv", default=None, help="Path to SIP transaction CSV")
    parser.add_argument("--macro-sip", default=None, help="Path to monthly industry SIP inflow CSV")
    parser.add_argument("--require-master", action="store_true", help="Enforce Q8 master-list rejection")
    parser.add_argument("--synthetic", action="store_true", help="Tag ingested data as synthetic")
    args = parser.parse_args()

    cfg = load_config()
    con = db.connect(args.db or cfg.db_path)
    report: dict[str, object] = {}
    try:
        db.init_db(con)

        if args.fund_master:
            fm = pd.read_csv(args.fund_master)
            report["fund_master"] = ingest.load_fund_master(con, fm, data_source="synthetic" if args.synthetic else "csv")

        if args.nav_amfi:
            nav_df = ingest.read_amfi(args.nav_amfi)
            report["nav_amfi"] = ingest.load_nav(con, nav_df, source=Path(args.nav_amfi).name, require_master=args.require_master)

        if args.nav_csv:
            raw = pd.read_csv(args.nav_csv)
            raw = raw.rename(columns={"amfi_code": "scheme_code", "date": "nav_date"})
            if "scheme_name" not in raw.columns:
                names = dict(con.execute("SELECT scheme_code, scheme_name FROM funds").fetchall())
                raw["scheme_name"] = raw["scheme_code"].astype(str).map(names).fillna(raw["scheme_code"].astype(str))
            raw["nav"] = pd.to_numeric(raw["nav"], errors="coerce")
            raw["nav_date"] = pd.to_datetime(raw["nav_date"], errors="coerce")
            report["nav_csv"] = ingest.load_nav(
                con, raw.dropna(subset=["scheme_code", "nav", "nav_date"]),
                source=Path(args.nav_csv).name, require_master=args.require_master,
            )

        if args.benchmarks:
            bm = pd.read_csv(args.benchmarks)
            report["benchmarks"] = ingest.load_benchmarks(con, bm, source=Path(args.benchmarks).name)

        if args.sip_csv:
            sip_df = ingest.read_sip(args.sip_csv)
            report["sip"] = ingest.load_sip(con, sip_df, source=Path(args.sip_csv).name, is_synthetic=args.synthetic)

        if args.macro_sip:
            macro_df = pd.read_csv(args.macro_sip)
            report["macro_sip_months"] = ingest.load_macro_sip_inflows(con, macro_df)

        print(json.dumps(report, indent=2))
    finally:
        con.close()


if __name__ == "__main__":
    main()
