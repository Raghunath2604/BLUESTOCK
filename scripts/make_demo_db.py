"""Create a synthetic database so tests and offline runs work without external data."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from bluestock import db, ingest


def main(
    path: str = "data/bluestock.db",
    n_funds: int = 24,
    years: int = 18,
    seed: int = 1,
    force: bool = False,
) -> None:
    """Populate a synthetic SQLite database clearly tagged as synthetic."""
    if not force and Path(path).exists():
        check_con = db.connect(path)
        try:
            has_tbl = check_con.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='funds'"
            ).fetchone()
            if has_tbl:
                real_cnt = int(
                    check_con.execute(
                        "SELECT COUNT(*) FROM funds WHERE COALESCE(data_source, 'amfi') != 'synthetic'"
                    ).fetchone()[0]
                )
                if real_cnt > 0:
                    raise SystemExit(
                        f"Refusing to overwrite {real_cnt} non-synthetic schemes in {path}; pass --force to replace it."
                    )
        finally:
            check_con.close()

    rng = np.random.default_rng(seed)
    con = db.connect(path)
    try:
        db.init_db(con)
        dates = pd.bdate_range(end="2026-11-10", periods=252 * years)
        cats = ["Flexi cap", "Large cap", "Mid cap", "Small cap"]
        bm_map = {"Flexi cap": "NIFTY 500", "Large cap": "NIFTY 100", "Mid cap": "NIFTY MIDCAP 150", "Small cap": "NIFTY 500"}

        # Synthetic benchmarks
        bm_rows = []
        for bm_name in ("NIFTY 50", "NIFTY 100", "NIFTY 500", "NIFTY MIDCAP 150"):
            vals = 1000.0 * np.cumprod(1 + rng.normal(4.5e-4, 0.011, len(dates)))
            for d, v in zip(dates, vals):
                bm_rows.append({"benchmark_name": bm_name, "nav_date": d.strftime("%Y-%m-%d"), "close_value": float(v)})
        ingest.load_benchmarks(con, pd.DataFrame(bm_rows), source="synthetic_benchmark")

        funds_rows = []
        nav_rows = []
        sip_rows = []
        for k in range(n_funds):
            cat = cats[k % 4]
            code = f"D{k:03d}"
            name = f"Demo Fund {k:02d}"
            funds_rows.append(
                {
                    "scheme_code": code,
                    "scheme_name": name,
                    "amc": f"Demo AMC {(k % 5) + 1}",
                    "category": cat,
                    "plan": "Direct" if k % 2 == 0 else "Regular",
                    "launch_date": "2012-04-01" if k < n_funds - 2 else "2025-01-01",
                    "expense_ratio": float(rng.uniform(0.3, 2.0)),
                    "aum_cr": float(rng.uniform(300, 20000)),
                    "benchmark": bm_map[cat],
                }
            )
            drift, vol = rng.normal(5e-4, 1.5e-4), rng.uniform(0.008, 0.016)
            nav = 10 * np.cumprod(1 + rng.normal(drift, vol, len(dates)))
            sub_dates = dates if k < n_funds - 2 else dates[-260:]
            sub_nav = nav if k < n_funds - 2 else nav[-260:]
            for d, v in zip(sub_dates, sub_nav):
                nav_rows.append({"scheme_code": code, "scheme_name": name, "nav": float(v), "nav_date": d})
            if k < 8:
                for idx in range(-480, -20, 21):
                    amt = 15000.0
                    p = float(sub_nav[idx])
                    sip_rows.append(
                        {
                            "scheme_code": code,
                            "sip_date": sub_dates[idx].strftime("%Y-%m-%d"),
                            "amount": amt,
                            "nav_at_buy": p,
                            "units": round(amt / p, 4),
                        }
                    )

        ingest.load_fund_master(con, pd.DataFrame(funds_rows), data_source="synthetic")
        ingest.load_nav(con, pd.DataFrame(nav_rows), source="synthetic_demo", require_master=True)
        ingest.load_sip(con, pd.DataFrame(sip_rows), source="synthetic_sip", is_synthetic=True)
        print("demo database written to", path)
    finally:
        con.close()


def cli() -> None:
    """Parse CLI arguments for synthetic demo DB creation."""
    p = argparse.ArgumentParser(description="Create a synthetic Bluestock demo SQLite database")
    p.add_argument("--db", default="data/bluestock.db", help="Target SQLite DB path")
    p.add_argument("--n-funds", type=int, default=24, help="Number of synthetic funds")
    p.add_argument("--years", type=int, default=18, help="Years of daily business dates")
    p.add_argument("--seed", type=int, default=1, help="Random seed")
    p.add_argument("--force", action="store_true", help="Allow overwriting a database containing real AMFI funds")
    a = p.parse_args()
    main(path=a.db, n_funds=a.n_funds, years=a.years, seed=a.seed, force=a.force)


if __name__ == "__main__":
    cli()
