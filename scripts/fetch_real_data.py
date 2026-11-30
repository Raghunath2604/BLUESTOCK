"""Fetch real Indian mutual fund data via CLI from AMFI, MFAPI, AAUM, TER, and NSE/Yahoo feeds."""

from __future__ import annotations

import argparse
import json
import re
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd

from bluestock import db, ingest
from bluestock.config import load_config
from bluestock.logging_utils import get_logger

RAW_DIR = Path("data/raw")
MFAPI_DIR = RAW_DIR / "mfapi"
_HEADERS = {"User-Agent": "Mozilla/5.0"}
_logger = get_logger("bluestock.fetch_real_data")

AMFI_NAV_URL = "https://www.amfiindia.com/spages/NAVAll.txt"
AMFI_MASTER_URL = "https://portal.amfiindia.com/DownloadSchemeData_Po.aspx?mf=0"
AAUM_URL = "https://raw.githubusercontent.com/InertExpert2911/Mutual-Fund-Data/main/mutual_fund_data.csv"
TER_URL = "https://raw.githubusercontent.com/captn3m0/india-mutual-fund-ter-tracker/main/data.csv"

BENCHMARK_SYMBOLS = {
    "NIFTY 50": "%5ENSEI",
    "NIFTY 100": "%5ECNX100",
    "NIFTY 500": "%5ECRSLDX",
    "NIFTY NEXT 50": "%5ENSMIDCP",
    "NIFTY MIDCAP 150": "NIFTYMIDCAP150.NS",
}

DEFAULT_MACRO_SIP_CSV = RAW_DIR / "monthly_sip_inflows.csv"


def _download_file(url: str, dest: Path, force: bool = False, timeout: int = 30) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and not force:
        return dest
    req = urllib.request.Request(url, headers=_HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        dest.write_bytes(resp.read())
    return dest


def _norm_name(name: str) -> str:
    s = str(name).lower()
    s = re.sub(r"\s*-\s*(direct|regular|growth|idcw|plan|option).*", "", s)
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _canon_category(raw_cat: str) -> str | None:
    s = str(raw_cat).lower()
    if any(tok in s for tok in ("debt", "liquid", "gilt", "fof", "overnight", "money market", "credit", "floater")):
        return None
    if "large & mid" in s:
        return "Large & Mid cap"
    if "large cap" in s:
        return "Large cap"
    if "flexi cap" in s or "multi cap" in s:
        return "Flexi cap"
    if "mid cap" in s:
        return "Mid cap"
    if "small cap" in s:
        return "Small cap"
    if "elss" in s:
        return "ELSS"
    if "value" in s or "contra" in s:
        return "Value"
    if "index" in s:
        return "Index"
    if "balanced advantage" in s or "dynamic asset allocation" in s:
        return "Balanced advantage"
    if "aggressive hybrid" in s:
        return "Hybrid"
    return None


def _default_benchmark(cat: str) -> str:
    return {
        "Large cap": "NIFTY 100",
        "Index": "NIFTY 50",
        "Mid cap": "NIFTY MIDCAP 150",
        "Small cap": "NIFTY 500",
        "Large & Mid cap": "NIFTY 500",
        "Flexi cap": "NIFTY 500",
        "ELSS": "NIFTY 500",
        "Value": "NIFTY 500",
        "Balanced advantage": "NIFTY 500",
        "Hybrid": "NIFTY 500",
    }.get(cat, "NIFTY 500")


def _fetch_mfapi_scheme(code: str, force: bool = False) -> pd.DataFrame:
    cache_path = MFAPI_DIR / f"{code}.json"
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    if cache_path.exists() and not force:
        payload = json.loads(cache_path.read_text(encoding="utf-8"))
    else:
        url = f"https://api.mfapi.in/mf/{code}"
        req = urllib.request.Request(url, headers=_HEADERS)
        with urllib.request.urlopen(req, timeout=25) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
        payload = json.loads(raw)
        if payload.get("status") == "SUCCESS" and payload.get("data"):
            cache_path.write_text(raw, encoding="utf-8")

    rows = payload.get("data") or []
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    df["scheme_code"] = str(code)
    df["scheme_name"] = payload.get("meta", {}).get("scheme_name", f"Scheme {code}")
    df["nav"] = pd.to_numeric(df["nav"], errors="coerce")
    df["nav_date"] = pd.to_datetime(df["date"], format="%d-%m-%Y", errors="coerce")
    return df[["scheme_code", "scheme_name", "nav", "nav_date"]].dropna().sort_values("nav_date")


def _fetch_benchmarks(force: bool = False) -> pd.DataFrame:
    cache_csv = RAW_DIR / "benchmarks_real.csv"
    if cache_csv.exists() and not force:
        return pd.read_csv(cache_csv)

    frames = []
    for name, sym in BENCHMARK_SYMBOLS.items():
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=15y&interval=1d"
        try:
            req = urllib.request.Request(url, headers=_HEADERS)
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))["chart"]["result"][0]
            ts = data["timestamp"]
            closes = data["indicators"]["quote"][0]["close"]
            sub = pd.DataFrame(
                {
                    "benchmark_name": name,
                    "nav_date": pd.to_datetime(ts, unit="s", utc=True).tz_localize(None).strftime("%Y-%m-%d"),
                    "close_value": closes,
                }
            ).dropna()
            sub = sub.drop_duplicates(["benchmark_name", "nav_date"], keep="last")
            frames.append(sub)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, KeyError, IndexError, ValueError) as exc:
            _logger.warning("Benchmark fetch failed for %s: %s", name, exc)

    out = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=["benchmark_name", "nav_date", "close_value"])
    out.to_csv(cache_csv, index=False)
    return out


def build_real_universe(per_cat_limit: int = 16, include_young: int = 6, force: bool = False) -> pd.DataFrame:
    """Assemble real fund master dataframe joining AMFI NAVAll, Scheme Master, AAUM, and TER."""
    nav_p = _download_file(AMFI_NAV_URL, RAW_DIR / "NAVAll.txt", force=force)
    master_p = _download_file(AMFI_MASTER_URL, RAW_DIR / "amfi_scheme_master.csv", force=force)
    aum_p = _download_file(AAUM_URL, RAW_DIR / "mutual_fund_aum.csv", force=force)
    ter_p = _download_file(TER_URL, RAW_DIR / "mutual_fund_ter.csv", force=force)

    nav_latest = ingest.read_amfi(nav_p)
    master = pd.read_csv(master_p, dtype=str)
    aum = pd.read_csv(aum_p, dtype=str)
    ter = pd.read_csv(ter_p)

    master["scheme_code"] = master["Code"].str.strip()
    master["launch_dt"] = pd.to_datetime(master["Launch Date"].str.strip(), format="%d-%b-%Y", errors="coerce")
    master["closure_dt"] = pd.to_datetime(master[" Closure Date"].str.strip(), format="%d-%b-%Y", errors="coerce")
    aum["scheme_code"] = aum["Scheme_Code"].str.strip()
    aum["aum_cr"] = pd.to_numeric(aum["Average_AUM_Cr"], errors="coerce")

    ter["key"] = ter["Scheme Name"].map(_norm_name)
    ter_clean = ter[["key", "Regular Plan - Total TER (%)", "Direct Plan - Total TER (%)"]].drop_duplicates("key")

    growth = nav_latest[nav_latest["option"].fillna("").str.contains("growth", case=False)].copy()
    growth["scheme_code"] = growth["scheme_code"].str.strip()

    merged = (
        growth[["scheme_code", "scheme_name", "plan", "amc"]]
        .merge(
            master[["scheme_code", "AMC", "Scheme Name", "Scheme Category", "launch_dt", "closure_dt"]],
            on="scheme_code",
            how="inner",
        )
        .merge(aum[["scheme_code", "aum_cr"]], on="scheme_code", how="left")
    )
    merged["amc"] = merged["AMC"].fillna(merged["amc"])
    merged["cat_clean"] = merged["Scheme Category"].map(_canon_category)
    merged = merged[merged["cat_clean"].notna()].copy()

    merged["plan_clean"] = merged["plan"].fillna("").map(
        lambda x: "Direct" if "direct" in x.lower() else "Regular"
    )
    merged["key"] = merged["Scheme Name"].map(_norm_name)
    merged = merged.merge(ter_clean, on="key", how="left")
    merged["expense_ratio"] = np.where(
        merged["plan_clean"] == "Direct",
        merged["Direct Plan - Total TER (%)"],
        merged["Regular Plan - Total TER (%)"],
    )
    merged["expense_ratio"] = pd.to_numeric(merged["expense_ratio"], errors="coerce")

    # Select mature funds (launched <= 2016-06-01 so 10+ years exist) sorted by AUM per category
    mature = merged[(merged["launch_dt"] <= "2016-06-01") & merged["aum_cr"].notna() & merged["expense_ratio"].notna()].copy()
    mature = mature.sort_values("aum_cr", ascending=False)
    selected_mature = mature.groupby("cat_clean", group_keys=False).head(per_cat_limit)

    # Also include a few young schemes (< 36 months) to exercise short-history display in the UI
    young = merged[(merged["launch_dt"] >= "2024-06-01") & merged["aum_cr"].notna() & merged["expense_ratio"].notna()].copy()
    selected_young = young.sort_values("aum_cr", ascending=False).head(include_young)

    selected = pd.concat([selected_mature, selected_young], ignore_index=True).drop_duplicates("scheme_code")
    selected["benchmark"] = selected["cat_clean"].map(_default_benchmark)
    selected["launch_date"] = selected["launch_dt"].dt.strftime("%Y-%m-%d")
    selected["closure_date"] = np.where(
        selected["closure_dt"].notna() & (selected["closure_dt"] != selected["launch_dt"]),
        selected["closure_dt"].dt.strftime("%Y-%m-%d"),
        None,
    )
    selected["is_active"] = selected["closure_date"].isna().astype(int)
    return selected[
        [
            "scheme_code",
            "scheme_name",
            "amc",
            "cat_clean",
            "plan_clean",
            "launch_date",
            "expense_ratio",
            "aum_cr",
            "benchmark",
            "closure_date",
            "is_active",
        ]
    ].rename(columns={"cat_clean": "category", "plan_clean": "plan"})


def main(
    db_path: str | None = None,
    per_cat_limit: int = 16,
    max_workers: int = 8,
    force: bool = False,
    macro_sip_csv: str | None = None,
) -> dict:
    """Download real Indian mutual fund datasets and ingest into SQLite."""
    cfg = load_config()
    target_db = db_path or cfg.db_path
    con = db.connect(target_db)
    try:
        db.init_db(con)

        universe = build_real_universe(per_cat_limit=per_cat_limit, force=force)
        fm_res = ingest.load_fund_master(con, universe, data_source="amfi")
        _logger.info("Loaded fund master: %s", fm_res)

        codes = universe["scheme_code"].tolist()
        nav_frames: list[pd.DataFrame] = []
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futs = {pool.submit(_fetch_mfapi_scheme, code, force): code for code in codes}
            for fut in as_completed(futs):
                code = futs[fut]
                try:
                    df = fut.result()
                    if not df.empty:
                        nav_frames.append(df)
                except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError, ValueError) as exc:
                    _logger.warning("MFAPI fetch failed for %s: %s", code, exc)

        full_nav = pd.concat(nav_frames, ignore_index=True) if nav_frames else pd.DataFrame()
        nav_res = ingest.load_nav(con, full_nav, source="mfapi_amfi_history", require_master=True)
        _logger.info("Loaded historical NAV: %s", nav_res)

        # Also apply latest AMFI NAVAll.txt for tracked schemes so daily load check appears in ingestion_runs
        latest_amfi = ingest.read_amfi(RAW_DIR / "NAVAll.txt")
        tracked = latest_amfi[latest_amfi["scheme_code"].isin(set(codes))].copy()
        daily_res = ingest.load_nav(con, tracked, source="AMFI_NAVAll", require_master=True)

        # Load real benchmark indices
        bm_df = _fetch_benchmarks(force=force)
        bm_res = ingest.load_benchmarks(con, bm_df, source="yahoo_nse")

        # Seed clearly labeled sample SIP transactions on real historical NAVs for top 30 funds
        top_funds = con.execute(
            "SELECT f.fund_id, f.scheme_code FROM funds f ORDER BY COALESCE(f.aum_cr, 0) DESC LIMIT 30"
        ).fetchall()
        sip_rows = []
        for idx, (fid, scode) in enumerate(top_funds):
            rows = con.execute(
                """
                SELECT nav_date, nav FROM nav_history
                WHERE fund_id = ? AND nav_date >= date('now', '-48 months')
                ORDER BY nav_date
                """,
                (fid,),
            ).fetchall()
            if not rows:
                continue
            hist = pd.DataFrame(rows, columns=["nav_date", "nav"])
            hist["ym"] = pd.to_datetime(hist["nav_date"]).dt.to_period("M")
            monthly_picks = hist.groupby("ym").nth(min(3, len(hist) - 1)).dropna()
            amt = 15000.0 if idx % 2 == 0 else 10000.0
            for r in monthly_picks.itertuples():
                sip_rows.append(
                    {
                        "scheme_code": scode,
                        "sip_date": r.nav_date,
                        "amount": amt,
                        "nav_at_buy": float(r.nav),
                        "units": round(amt / float(r.nav), 4),
                    }
                )
        sip_res = ingest.load_sip(con, pd.DataFrame(sip_rows), source="sample_sip_on_real_nav", is_synthetic=True)

        macro_loaded = 0
        macro_path = Path(macro_sip_csv) if macro_sip_csv else DEFAULT_MACRO_SIP_CSV
        if macro_path.exists():
            macro_loaded = ingest.load_macro_sip_inflows(con, pd.read_csv(macro_path))

        summary = {
            "funds": fm_res,
            "nav_history": nav_res,
            "daily_amfi": daily_res,
            "benchmarks": bm_res,
            "sample_sips": sip_res,
            "macro_sip_months": macro_loaded,
        }
        print(json.dumps(summary, indent=2))
        return summary
    finally:
        con.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Fetch real Indian mutual fund datasets via CLI")
    parser.add_argument("--db", default=None, help="Target SQLite database path")
    parser.add_argument("--per-cat", type=int, default=16, help="Max mature schemes per SEBI category")
    parser.add_argument("--workers", type=int, default=8, help="Concurrent download workers")
    parser.add_argument("--force", action="store_true", help="Re-download cached raw files")
    parser.add_argument("--macro-sip-csv", default=None, help="Optional AMFI monthly SIP inflows CSV path")
    args = parser.parse_args()
    main(db_path=args.db, per_cat_limit=args.per_cat, max_workers=args.workers, force=args.force, macro_sip_csv=args.macro_sip_csv)
