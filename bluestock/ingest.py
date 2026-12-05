"""Data ingestion, schema mapping, and data quality rules Q1 to Q11."""

import datetime as dt
import io
import json
import re
import sqlite3
import tempfile
import time
import urllib.error
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pandas as pd

from .logging_utils import get_logger

COLS_6 = ["scheme_code", "isin_a", "isin_b", "scheme_name", "nav", "nav_date"]
COLS_8 = ["scheme_code", "isin_a", "isin_b", "scheme_name", "plan", "option", "nav", "nav_date"]
ALL_RULES = [f"Q{i}" for i in range(1, 12)]
RULE_DESCRIPTIONS = {
    "Q1": "No NAV is zero or negative",
    "Q2": "No date is in the future",
    "Q3": "No fund repeats on the same date",
    "Q4": "Daily change is under 20%",
    "Q5": "Every fund has a category",
    "Q6": "Loaded dates are in order (gaps <= 7 days)",
    "Q7": "Row count within 5% of yesterday",
    "Q8": "Fund codes match the master list",
    "Q9": "Dividend/split dates are valid",
    "Q10": "SIP amounts are positive",
    "Q11": "Units match amount divided by NAV",
}

_CAT_RE = re.compile(r"^(?:Open|Close|Interval)\s+Ended\s+Schemes?\((.+)\)$", re.IGNORECASE)
_logger = get_logger("bluestock.ingest")


def http_get_bytes(
    url: str,
    timeout: int = 20,
    retries: int = 3,
    backoff: float = 0.8,
    headers: dict[str, str] | None = None,
) -> bytes:
    """Fetch URL payload with exponential backoff for transient 429/5xx or network errors."""
    req_headers = {"User-Agent": "Mozilla/5.0"}
    if headers:
        req_headers.update(headers)
    last_exc: Exception | None = None
    for attempt in range(max(1, int(retries))):
        try:
            req = urllib.request.Request(url, headers=req_headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                payload = resp.read()
            if not payload:
                raise ValueError(f"Empty response payload from {url}")
            return payload
        except urllib.error.HTTPError as exc:
            last_exc = exc
            if exc.code not in (408, 429, 500, 502, 503, 504) or attempt + 1 >= retries:
                raise
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            last_exc = exc
            if attempt + 1 >= retries:
                raise
        time.sleep(backoff * (2**attempt))
    raise RuntimeError(f"HTTP fetch failed for {url}") from last_exc


def _clean_scheme_codes(series: pd.Series) -> pd.Series:
    """Normalise scheme codes while preserving missing/blank entries as empty strings."""
    cleaned = series.where(series.notna(), "").astype(str).str.strip()
    return cleaned.mask(cleaned.str.lower().isin({"", "nan", "none", "null"}), "")


def _parse_dates(series: pd.Series) -> pd.Series:
    """Parse dates supporting dd-Mon-yyyy (AMFI) and ISO YYYY-MM-DD."""
    s = series.astype(str).str.strip()
    parsed = pd.to_datetime(s, format="%d-%b-%Y", errors="coerce")
    mask = parsed.isna()
    if mask.any():
        parsed = parsed.fillna(pd.to_datetime(s[mask], format="mixed", errors="coerce"))
    return parsed


def read_amfi(path: str | Path) -> pd.DataFrame:
    """Read an AMFI NAV file (6-col legacy or 8-col NAVAll.txt), preserving headers if present."""
    p = Path(path)
    records: list[dict[str, Any]] = []
    cur_cat: str | None = None
    cur_amc: str | None = None

    with p.open("r", encoding="utf-8", errors="ignore") as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith("Scheme Code;"):
                continue
            if ";" not in line:
                m = _CAT_RE.match(line)
                if m:
                    cur_cat = m.group(1).strip()
                else:
                    cur_amc = line
                continue
            parts = [part.strip() for part in line.split(";")]
            if len(parts) == 6:
                code, isin_a, isin_b, name, nav_txt, date_txt = parts
                plan = "Direct" if "direct" in name.lower() else ("Regular" if "regular" in name.lower() else None)
                option = "Growth" if "growth" in name.lower() else None
            elif len(parts) >= 8:
                code, isin_a, isin_b, name, plan, option, nav_txt, date_txt = parts[:8]
            else:
                continue
            records.append(
                {
                    "scheme_code": code,
                    "isin_a": isin_a,
                    "isin_b": isin_b,
                    "scheme_name": name,
                    "plan": plan,
                    "option": option,
                    "category": cur_cat,
                    "amc": cur_amc,
                    "nav": nav_txt,
                    "nav_date": date_txt,
                }
            )

    if not records:
        return pd.DataFrame(columns=COLS_6)

    df = pd.DataFrame(records)
    df["scheme_code"] = df["scheme_code"].astype(str).str.strip()
    df["nav"] = pd.to_numeric(df["nav"], errors="coerce")
    df["nav_date"] = _parse_dates(df["nav_date"])
    return df.dropna(subset=["scheme_code", "nav", "nav_date"]).reset_index(drop=True)


def _normalize_sip_df(df: pd.DataFrame) -> pd.DataFrame:
    """Normalise SIP CSV column aliases and validate required columns."""
    rename_map = {
        "amfi_code": "scheme_code",
        "fund_code": "scheme_code",
        "date": "sip_date",
        "nav": "nav_at_buy",
        "nav_at_purchase": "nav_at_buy",
    }
    work = df.rename(columns={k: v for k, v in rename_map.items() if k in df.columns}).copy()
    required = {"scheme_code", "sip_date", "amount", "nav_at_buy", "units"}
    missing = sorted(required - set(work.columns))
    if missing:
        raise ValueError(f"SIP CSV missing required columns: {', '.join(missing)}")
    work["scheme_code"] = _clean_scheme_codes(work["scheme_code"])
    work["sip_date"] = _parse_dates(work["sip_date"])
    work["amount"] = pd.to_numeric(work["amount"], errors="coerce")
    work["nav_at_buy"] = pd.to_numeric(work["nav_at_buy"], errors="coerce")
    work["units"] = pd.to_numeric(work["units"], errors="coerce")
    return work[(work["scheme_code"] != "") & work["sip_date"].notna()].reset_index(drop=True)


def read_sip(path: str | Path) -> pd.DataFrame:
    """Read a SIP transaction CSV file into canonical column names."""
    p = Path(path)
    if not p.exists() or p.stat().st_size == 0:
        raise ValueError(f"SIP CSV file is empty or missing: {p}")
    try:
        df = pd.read_csv(p, dtype=str)
    except pd.errors.EmptyDataError as exc:
        raise ValueError(f"SIP CSV file contains no rows: {p}") from exc
    return _normalize_sip_df(df)


def read_sip_bytes(raw_bytes: bytes) -> pd.DataFrame:
    """Read raw CSV bytes into canonical SIP transaction column names."""
    if not raw_bytes or not raw_bytes.strip():
        raise ValueError("Uploaded SIP CSV file is empty.")
    try:
        df = pd.read_csv(io.BytesIO(raw_bytes), dtype=str)
    except pd.errors.EmptyDataError as exc:
        raise ValueError("Uploaded SIP CSV file contains no valid rows.") from exc
    return _normalize_sip_df(df)


def validate(
    df: pd.DataFrame,
    today: Any = None,
    master_codes: set[str] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Apply rejection rules Q1, Q2, Q3 (and Q8 when master_codes is set). Returns (clean, rejects)."""
    if df.empty:
        return df.copy(), pd.DataFrame(columns=list(df.columns) + ["rule"])

    work = df.copy()
    work["scheme_code"] = _clean_scheme_codes(work["scheme_code"])
    today_ts = pd.Timestamp(today or dt.date.today())
    bad = pd.Series(False, index=work.index)
    rejects = []

    checks: list[tuple[str, pd.Series]] = [
        ("Q1", work["nav"].isna() | (work["nav"] <= 0)),
        ("Q2", work["nav_date"].isna() | (work["nav_date"] > today_ts)),
        ("Q3", work.duplicated(["scheme_code", "nav_date"], keep="first")),
    ]
    if master_codes is not None:
        checks.append(("Q8", (work["scheme_code"] == "") | ~work["scheme_code"].isin(master_codes)))
    else:
        checks.append(("Q8", work["scheme_code"] == ""))

    for rule, mask in checks:
        new = mask & ~bad
        if new.any():
            rejects.append(work[new].assign(rule=rule))
        bad |= mask

    rej_df = pd.concat(rejects, ignore_index=True) if rejects else pd.DataFrame(columns=list(work.columns) + ["rule"])
    return work[~bad].reset_index(drop=True), rej_df


def _check_nav_flags(
    clean: pd.DataFrame,
    raw_df: pd.DataFrame,
    con: sqlite3.Connection,
    source: str,
    corp_actions: set[tuple[str, str]],
    fund_cats: dict[str, str | None],
) -> tuple[list[dict[str, Any]], set[str], dict[str, str]]:
    """Evaluate Q4, Q5, Q6, Q7 soft-flag / hold-out rules and return check statuses."""
    flags: list[dict[str, Any]] = []
    held_out_codes: set[str] = set()
    check_status: dict[str, str] = {r: "Passed" for r in ALL_RULES}

    if not clean.empty:
        codes = sorted(clean["scheme_code"].unique())
        placeholders = ",".join("?" for _ in codes)
        prev_rows = con.execute(
            f"""
            SELECT f.scheme_code, n.nav_date, n.nav
            FROM nav_history n
            JOIN funds f USING (fund_id)
            WHERE f.scheme_code IN ({placeholders})
              AND n.nav_date = (
                  SELECT MAX(n2.nav_date) FROM nav_history n2 WHERE n2.fund_id = n.fund_id
              )
            """,
            codes,
        ).fetchall()
        db_prev = {str(c): (pd.Timestamp(d), float(v)) for c, d, v in prev_rows}

        for code, grp in clean.groupby("scheme_code", sort=False):
            # Q5: category present
            cat_val = fund_cats.get(code)
            if not cat_val and "category" in grp.columns:
                non_null = grp["category"].dropna().astype(str).str.strip()
                cat_val = non_null.iloc[0] if not non_null.empty and non_null.iloc[0] else None
            if not cat_val:
                held_out_codes.add(code)
                flags.append(
                    {
                        "scheme_code": code,
                        "ref_date": None,
                        "rule": "Q5",
                        "severity": "warning",
                        "action_taken": "hold_out",
                        "detail": "Missing category; held out of scoring",
                    }
                )
                check_status["Q5"] = "Flagged"

            # Q6: date order in incoming batch and max calendar gap <= 7 days
            raw_grp = raw_df[raw_df["scheme_code"].astype(str).str.strip() == code]
            if not raw_grp["nav_date"].is_monotonic_increasing:
                flags.append(
                    {
                        "scheme_code": code,
                        "ref_date": str(raw_grp["nav_date"].iloc[0].strftime("%Y-%m-%d")),
                        "rule": "Q6",
                        "severity": "warning",
                        "action_taken": "flag_fund",
                        "detail": "Dates were not monotonically ordered in input",
                    }
                )
                check_status["Q6"] = "Flagged"

            ordered = grp.sort_values("nav_date").reset_index(drop=True)
            if code in db_prev:
                prev_dt, prev_val = db_prev[code]
                first_dt = ordered.loc[0, "nav_date"]
                if first_dt > prev_dt:
                    gap = (first_dt - prev_dt).days
                    if gap > 7:
                        flags.append(
                            {
                                "scheme_code": code,
                                "ref_date": first_dt.strftime("%Y-%m-%d"),
                                "rule": "Q6",
                                "severity": "warning",
                                "action_taken": "flag_fund",
                                "detail": f"Gap of {gap} days since previous DB NAV",
                            }
                        )
                        check_status["Q6"] = "Flagged"
                    chg = abs(float(ordered.loc[0, "nav"]) / prev_val - 1.0)
                    if chg >= 0.20:
                        d_str = first_dt.strftime("%Y-%m-%d")
                        has_ca = (code, d_str) in corp_actions
                        flags.append(
                            {
                                "scheme_code": code,
                                "ref_date": d_str,
                                "rule": "Q4",
                                "severity": "info" if has_ca else "warning",
                                "action_taken": "kept_corporate_action" if has_ca else "flag_row",
                                "detail": f"Daily NAV change {chg:.1%}; corporate_action={has_ca}",
                            }
                        )
                        if not has_ca:
                            check_status["Q4"] = "Flagged"

            gaps = ordered["nav_date"].diff().dt.days
            for idx in gaps[gaps > 7].index:
                flags.append(
                    {
                        "scheme_code": code,
                        "ref_date": ordered.loc[idx, "nav_date"].strftime("%Y-%m-%d"),
                        "rule": "Q6",
                        "severity": "warning",
                        "action_taken": "flag_fund",
                        "detail": f"Date gap of {int(gaps.loc[idx])} days (>7)",
                    }
                )
                check_status["Q6"] = "Flagged"

            # Q4: intra-batch day-on-day change >= 20%
            pct = ordered["nav"].pct_change().abs()
            for idx in pct[pct >= 0.20].index:
                d_str = ordered.loc[idx, "nav_date"].strftime("%Y-%m-%d")
                has_ca = (code, d_str) in corp_actions
                flags.append(
                    {
                        "scheme_code": code,
                        "ref_date": d_str,
                        "rule": "Q4",
                        "severity": "info" if has_ca else "warning",
                        "action_taken": "kept_corporate_action" if has_ca else "flag_row",
                        "detail": f"Daily NAV change {float(pct.loc[idx]):.1%}; corporate_action={has_ca}",
                    }
                )
                if not has_ca:
                    check_status["Q4"] = "Flagged"

    # Q7: row count within 5% of previous load for the same source
    prev_run = con.execute(
        "SELECT rows_read FROM ingestion_runs WHERE source = ? AND rows_read > 0 ORDER BY run_id DESC LIMIT 1",
        (source,),
    ).fetchone()
    if prev_run and prev_run[0]:
        prev_cnt = int(prev_run[0])
        diff_pct = abs(len(raw_df) - prev_cnt) / prev_cnt
        if diff_pct > 0.05:
            flags.append(
                {
                    "scheme_code": None,
                    "ref_date": None,
                    "rule": "Q7",
                    "severity": "warning",
                    "action_taken": "warn_continue",
                    "detail": f"Row count {len(raw_df)} differs by {diff_pct:.1%} from previous load ({prev_cnt})",
                }
            )
            check_status["Q7"] = "Warning"

    return flags, held_out_codes, check_status


def load_fund_master(con: sqlite3.Connection, df: pd.DataFrame, data_source: str = "amfi") -> dict[str, int]:
    """Upsert fund master metadata into SQLite funds table."""
    work = df.copy()
    rename_map = {
        "amfi_code": "scheme_code",
        "Code": "scheme_code",
        "Scheme_Code": "scheme_code",
        "fund_house": "amc",
        "AMC": "amc",
        "Scheme Name": "scheme_name",
        "Scheme_Name": "scheme_name",
        "expense_ratio_pct": "expense_ratio",
        "Average_AUM_Cr": "aum_cr",
        "Launch Date": "launch_date",
        "Launch_Date": "launch_date",
        "Closure Date": "closure_date",
        "Closure_Date": "closure_date",
        "Scheme Category": "category",
        "Scheme_Category": "category",
    }
    work = work.rename(columns={k: v for k, v in rename_map.items() if k in work.columns})
    work["scheme_code"] = work["scheme_code"].astype(str).str.strip()
    work["scheme_name"] = work["scheme_name"].astype(str).str.strip()

    if "launch_date" in work.columns:
        ld = _parse_dates(work["launch_date"])
        work["launch_date"] = ld.dt.strftime("%Y-%m-%d").where(ld.notna(), None)
    if "closure_date" in work.columns:
        cd = _parse_dates(work["closure_date"])
        work["closure_date"] = cd.dt.strftime("%Y-%m-%d").where(cd.notna(), None)

    rows = []
    for r in work.itertuples(index=False):
        cat = getattr(r, "sub_category", None) or getattr(r, "category", None)
        if pd.isna(cat) or not str(cat).strip():
            cat_val = None
            hold_out = 1
        else:
            cat_val = str(cat).strip()
            hold_out = 0
        launch_val = getattr(r, "launch_date", None)
        closure_val = getattr(r, "closure_date", None)
        is_active = int(getattr(r, "is_active", 1 if not closure_val or closure_val == launch_val else 0))
        amc_val = getattr(r, "amc", None)
        plan_val = getattr(r, "plan", None)
        er_val = getattr(r, "expense_ratio", None)
        aum_val = getattr(r, "aum_cr", None)
        bm_val = getattr(r, "benchmark", None)
        rows.append(
            (
                str(r.scheme_code),
                str(r.scheme_name),
                None if pd.isna(amc_val) else str(amc_val),
                cat_val,
                None if pd.isna(plan_val) else str(plan_val),
                None if pd.isna(launch_val) else launch_val,
                None if pd.isna(er_val) else float(er_val),
                None if pd.isna(aum_val) else float(aum_val),
                None if pd.isna(bm_val) else str(bm_val),
                None if pd.isna(closure_val) else closure_val,
                is_active,
                float(getattr(r, "exit_load_pct", 0.0) or 0.0),
                float(getattr(r, "min_sip_amount", 500.0) or 500.0),
                hold_out,
                data_source,
            )
        )

    with con:
        before = con.execute("SELECT COUNT(*) FROM funds").fetchone()[0]
        con.executemany(
            """
            INSERT INTO funds (
                scheme_code, scheme_name, amc, category, plan, launch_date,
                expense_ratio, aum_cr, benchmark, closure_date, is_active,
                exit_load_pct, min_sip_amount, hold_out, data_source
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(scheme_code) DO UPDATE SET
                scheme_name = excluded.scheme_name,
                amc = COALESCE(excluded.amc, funds.amc),
                category = COALESCE(excluded.category, funds.category),
                plan = COALESCE(excluded.plan, funds.plan),
                launch_date = COALESCE(excluded.launch_date, funds.launch_date),
                expense_ratio = COALESCE(excluded.expense_ratio, funds.expense_ratio),
                aum_cr = COALESCE(excluded.aum_cr, funds.aum_cr),
                benchmark = COALESCE(excluded.benchmark, funds.benchmark),
                closure_date = CASE
                    WHEN excluded.is_active = 1 THEN NULL
                    ELSE COALESCE(excluded.closure_date, funds.closure_date)
                END,
                is_active = excluded.is_active,
                exit_load_pct = COALESCE(excluded.exit_load_pct, funds.exit_load_pct),
                min_sip_amount = COALESCE(excluded.min_sip_amount, funds.min_sip_amount),
                hold_out = CASE WHEN COALESCE(excluded.category, funds.category) IS NULL THEN 1 ELSE 0 END,
                data_source = excluded.data_source
            """,
            rows,
        )
        total = con.execute("SELECT COUNT(*) FROM funds").fetchone()[0]
    return {"processed": len(rows), "added": total - before, "total": total}


def load_corporate_actions(con: sqlite3.Connection, df: pd.DataFrame, today: Any = None) -> dict[str, int]:
    """Validate (Q9) and idempotently load dividend/split corporate actions."""
    today_ts = pd.Timestamp(today or dt.date.today())
    work = df.copy()
    work["scheme_code"] = work["scheme_code"].astype(str).str.strip()
    work["action_date"] = _parse_dates(work["action_date"])
    valid_types = {"dividend", "split", "bonus", "merger"}
    master = {r[0] for r in con.execute("SELECT scheme_code FROM funds").fetchall()}

    flags = []
    valid_rows = []
    for r in work.itertuples(index=False):
        atype = str(getattr(r, "action_type", "")).strip().lower()
        ratio = float(getattr(r, "ratio", 1.0) or 1.0)
        adate = r.action_date
        bad_reason = None
        if pd.isna(adate) or adate > today_ts:
            bad_reason = "Invalid or future corporate action date"
        elif atype not in valid_types:
            bad_reason = f"Unsupported action_type '{atype}'"
        elif ratio <= 0:
            bad_reason = f"Non-positive ratio {ratio}"
        elif master and r.scheme_code not in master:
            bad_reason = "Scheme code not in fund master"

        if bad_reason:
            flags.append((r.scheme_code, None if pd.isna(adate) else adate.strftime("%Y-%m-%d"), "Q9", "warning", "flag_row", bad_reason))
        else:
            valid_rows.append((r.scheme_code, adate.strftime("%Y-%m-%d"), atype, ratio))

    with con:
        before = con.execute("SELECT COUNT(*) FROM corporate_actions").fetchone()[0]
        con.executemany(
            "INSERT OR IGNORE INTO corporate_actions(scheme_code, action_date, action_type, ratio) VALUES (?,?,?,?)",
            valid_rows,
        )
        added = con.execute("SELECT COUNT(*) FROM corporate_actions").fetchone()[0] - before
        if flags:
            con.executemany(
                "INSERT INTO quality_flags(run_id, scheme_code, ref_date, rule, severity, action_taken, detail) VALUES (NULL,?,?,?,?,?,?)",
                flags,
            )
    return {"read": len(work), "added": added, "flagged": len(flags)}


def load_nav(
    con: sqlite3.Connection,
    df: pd.DataFrame,
    source: str = "nav",
    today: Any = None,
    require_master: bool = False,
) -> dict[str, Any]:
    """Validate (Q1-Q9), idempotently load NAV rows in one transaction, and log audit run."""
    t0 = time.perf_counter()
    work = df.copy()
    if "scheme_code" in work.columns:
        work["scheme_code"] = work["scheme_code"].astype(str).str.strip()
    if "nav_date" in work.columns and not pd.api.types.is_datetime64_any_dtype(work["nav_date"]):
        work["nav_date"] = _parse_dates(work["nav_date"])

    master_rows = con.execute("SELECT scheme_code, category FROM funds").fetchall()
    fund_cats = {str(c): cat for c, cat in master_rows}
    master_codes = set(fund_cats.keys()) if require_master else None

    clean, rej = validate(work, today=today, master_codes=master_codes)
    corp_actions = {
        (str(c), str(d))
        for c, d in con.execute("SELECT scheme_code, action_date FROM corporate_actions").fetchall()
    }

    flags, held_out_codes, check_status = _check_nav_flags(clean, work, con, source, corp_actions, fund_cats)
    if not rej.empty:
        for rule in rej["rule"].unique():
            if rule in check_status:
                check_status[rule] = f"Rejected {int((rej['rule'] == rule).sum())}"

    with con:  # single transaction per load; rolls back on error
        cur = con.cursor()
        if not require_master and not clean.empty:
            cur.executemany(
                "INSERT OR IGNORE INTO funds(scheme_code, scheme_name, category, plan, amc, hold_out) VALUES (?, ?, ?, ?, ?, ?)",
                [
                    (
                        row.scheme_code,
                        f"Scheme {row.scheme_code}" if "scheme_name" not in clean.columns or pd.isna(getattr(row, "scheme_name", None)) else row.scheme_name,
                        None if "category" not in clean.columns or pd.isna(getattr(row, "category", None)) else row.category,
                        None if "plan" not in clean.columns or pd.isna(getattr(row, "plan", None)) else row.plan,
                        None if "amc" not in clean.columns or pd.isna(getattr(row, "amc", None)) else row.amc,
                        1 if row.scheme_code in held_out_codes else 0,
                    )
                    for row in clean[
                        [c for c in ["scheme_code", "scheme_name", "category", "plan", "amc"] if c in clean.columns]
                    ].drop_duplicates("scheme_code").itertuples(index=False)
                ],
            )

        if held_out_codes:
            cur.executemany("UPDATE funds SET hold_out = 1 WHERE scheme_code = ?", [(c,) for c in held_out_codes])

        ids = dict(cur.execute("SELECT scheme_code, fund_id FROM funds").fetchall())
        before = cur.execute("SELECT COUNT(*) FROM nav_history").fetchone()[0]
        rows = [
            (ids[c], d.strftime("%Y-%m-%d"), float(n))
            for c, d, n in zip(clean["scheme_code"], clean["nav_date"], clean["nav"])
            if c in ids
        ]
        cur.executemany("INSERT OR IGNORE INTO nav_history(fund_id, nav_date, nav) VALUES (?, ?, ?)", rows)
        added = cur.execute("SELECT COUNT(*) FROM nav_history").fetchone()[0] - before
        duration = round(time.perf_counter() - t0, 3)

        status_str = "ok" if not flags else f"ok ({len(flags)} flags)"
        cur.execute(
            """
            INSERT INTO ingestion_runs(
                source, rows_read, rows_added, rows_rejected, status, duration_s, warnings_count, checks_json
            ) VALUES (?,?,?,?,?,?,?,?)
            """,
            (source, len(work), added, len(rej), status_str, duration, len(flags), json.dumps(check_status)),
        )
        run_id = cur.lastrowid
        if not rej.empty:
            cur.executemany(
                "INSERT INTO rejects(scheme_code, nav_date, nav, rule, run_id) VALUES (?,?,?,?,?)",
                [
                    (
                        str(r.scheme_code),
                        None if pd.isna(r.nav_date) else r.nav_date.strftime("%Y-%m-%d"),
                        None if pd.isna(r.nav) else float(r.nav),
                        str(r.rule),
                        run_id,
                    )
                    for r in rej.itertuples()
                ],
            )
        if flags:
            cur.executemany(
                """
                INSERT INTO quality_flags(run_id, scheme_code, ref_date, rule, severity, action_taken, detail)
                VALUES (?,?,?,?,?,?,?)
                """,
                [
                    (run_id, f["scheme_code"], f["ref_date"], f["rule"], f["severity"], f["action_taken"], f["detail"])
                    for f in flags
                ],
            )

    _logger.info("load_nav source=%s read=%d added=%d rejected=%d flags=%d", source, len(work), added, len(rej), len(flags))
    return {"read": len(work), "added": added, "rejected": len(rej), "flagged": len(flags), "run_id": run_id}


def validate_sip(
    df: pd.DataFrame,
    master_codes: set[str] | None = None,
    today: Any = None,
    tolerance: float = 0.005,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Validate SIP records against Q2, Q3, Q8, Q10 (reject) and Q11 (0.5% units tolerance flag)."""
    if df.empty:
        empty_rej = pd.DataFrame(columns=list(df.columns) + ["rule"])
        return df.copy(), empty_rej, df.copy()

    work = df.copy()
    work["scheme_code"] = work["scheme_code"].astype(str).str.strip()
    if not pd.api.types.is_datetime64_any_dtype(work["sip_date"]):
        work["sip_date"] = _parse_dates(work["sip_date"])

    today_ts = pd.Timestamp(today or dt.date.today())
    bad = pd.Series(False, index=work.index)
    rejects = []
    checks: list[tuple[str, pd.Series]] = [
        ("Q10", work["amount"].isna() | (work["amount"] <= 0)),
        ("Q2", work["sip_date"].isna() | (work["sip_date"] > today_ts)),
        ("Q3", work.duplicated(["scheme_code", "sip_date", "amount"], keep="first")),
    ]
    if master_codes is not None:
        checks.append(("Q8", ~work["scheme_code"].isin(master_codes)))

    for rule, mask in checks:
        new = mask & ~bad
        if new.any():
            rejects.append(work[new].assign(rule=rule))
        bad |= mask

    clean = work[~bad].copy().reset_index(drop=True)
    expected_units = clean["amount"] / clean["nav_at_buy"].replace(0, pd.NA)
    rel_err = (clean["units"] - expected_units).abs() / expected_units
    q11_mask = clean["nav_at_buy"].isna() | (clean["nav_at_buy"] <= 0) | clean["units"].isna() | (rel_err > tolerance)
    clean["flagged"] = q11_mask.astype(int)
    clean["flag_reason"] = clean["flagged"].map(lambda x: "Q11" if x else None)

    flagged_df = clean[q11_mask].copy()
    rej_df = pd.concat(rejects, ignore_index=True) if rejects else pd.DataFrame(columns=list(work.columns) + ["rule"])
    return clean, rej_df, flagged_df


def load_sip(
    con: sqlite3.Connection,
    df: pd.DataFrame,
    source: str = "sip",
    today: Any = None,
    is_synthetic: bool = False,
    tolerance: float = 0.005,
) -> dict[str, Any]:
    """Validate and idempotently ingest SIP records, flagging Q11 units mismatches (>0.5%)."""
    t0 = time.perf_counter()
    master = dict(con.execute("SELECT scheme_code, fund_id FROM funds").fetchall())
    clean, rej, flagged = validate_sip(df, master_codes=set(master.keys()), today=today, tolerance=tolerance)

    check_status = {r: "Passed" for r in ALL_RULES}
    if not rej.empty:
        for rule in rej["rule"].unique():
            if rule in check_status:
                check_status[rule] = f"Rejected {int((rej['rule'] == rule).sum())}"
    if not flagged.empty:
        check_status["Q11"] = f"Flagged {len(flagged)}"

    with con:
        cur = con.cursor()
        before = cur.execute("SELECT COUNT(*) FROM sip_records").fetchone()[0]
        rows = [
            (
                master[r.scheme_code],
                r.sip_date.strftime("%Y-%m-%d"),
                float(r.amount),
                float(r.nav_at_buy),
                float(r.units),
                int(is_synthetic),
                int(r.flagged),
                r.flag_reason,
            )
            for r in clean.itertuples(index=False)
            if r.scheme_code in master
        ]
        cur.executemany(
            """
            INSERT OR IGNORE INTO sip_records(
                fund_id, sip_date, amount, nav_at_buy, units, is_synthetic, flagged, flag_reason
            ) VALUES (?,?,?,?,?,?,?,?)
            """,
            rows,
        )
        added = cur.execute("SELECT COUNT(*) FROM sip_records").fetchone()[0] - before
        duration = round(time.perf_counter() - t0, 3)
        status_str = "ok" if flagged.empty else f"ok ({len(flagged)} Q11 flags)"
        cur.execute(
            """
            INSERT INTO ingestion_runs(
                source, rows_read, rows_added, rows_rejected, status, duration_s, warnings_count, checks_json
            ) VALUES (?,?,?,?,?,?,?,?)
            """,
            (source, len(df), added, len(rej), status_str, duration, len(flagged), json.dumps(check_status)),
        )
        run_id = cur.lastrowid
        if not rej.empty:
            cur.executemany(
                "INSERT INTO rejects(scheme_code, nav_date, nav, rule, run_id) VALUES (?,?,?,?,?)",
                [
                    (
                        str(r.scheme_code),
                        None if pd.isna(r.sip_date) else r.sip_date.strftime("%Y-%m-%d"),
                        None if pd.isna(r.amount) else float(r.amount),
                        str(r.rule),
                        run_id,
                    )
                    for r in rej.itertuples()
                ],
            )
        if not flagged.empty:
            cur.executemany(
                """
                INSERT INTO quality_flags(run_id, scheme_code, ref_date, rule, severity, action_taken, detail)
                VALUES (?,?,?,?,?,?,?)
                """,
                [
                    (
                        run_id,
                        str(r.scheme_code),
                        r.sip_date.strftime("%Y-%m-%d"),
                        "Q11",
                        "warning",
                        "flag_row",
                        f"Units {r.units:.4f} vs expected {r.amount / r.nav_at_buy:.4f} (>0.5% diff)",
                    )
                    for r in flagged.itertuples()
                ],
            )

    _logger.info("load_sip source=%s read=%d added=%d rejected=%d flagged=%d", source, len(df), added, len(rej), len(flagged))
    return {"read": len(df), "added": added, "rejected": len(rej), "flagged": len(flagged), "run_id": run_id}


def load_benchmarks(con: sqlite3.Connection, df: pd.DataFrame, source: str = "market") -> dict[str, int]:
    """Idempotently load daily benchmark index levels."""
    work = df.copy()
    rename_map = {"date": "nav_date", "index_name": "benchmark_name", "close": "close_value", "tri_value": "close_value"}
    work = work.rename(columns={k: v for k, v in rename_map.items() if k in work.columns})
    work["nav_date"] = _parse_dates(work["nav_date"])
    work["close_value"] = pd.to_numeric(work["close_value"], errors="coerce")
    work = work.dropna(subset=["benchmark_name", "nav_date", "close_value"])
    work = work[work["close_value"] > 0]

    with con:
        before = con.execute("SELECT COUNT(*) FROM benchmarks").fetchone()[0]
        con.executemany(
            "INSERT OR IGNORE INTO benchmarks(benchmark_name, nav_date, close_value, source) VALUES (?,?,?,?)",
            [(str(r.benchmark_name), r.nav_date.strftime("%Y-%m-%d"), float(r.close_value), source) for r in work.itertuples(index=False)],
        )
        added = con.execute("SELECT COUNT(*) FROM benchmarks").fetchone()[0] - before
    return {"read": len(work), "added": added}


def load_macro_sip_inflows(con: sqlite3.Connection, df: pd.DataFrame) -> int:
    """Upsert monthly industry-wide AMFI SIP inflow statistics for contextual reference."""
    rows = [
        (
            str(r.month),
            None if pd.isna(r.sip_inflow_crore) else float(r.sip_inflow_crore),
            None if pd.isna(r.active_sip_accounts_crore) else float(r.active_sip_accounts_crore),
            None if pd.isna(r.new_sip_accounts_lakh) else float(r.new_sip_accounts_lakh),
            None if pd.isna(r.sip_aum_lakh_crore) else float(r.sip_aum_lakh_crore),
            None if pd.isna(r.yoy_growth_pct) else float(r.yoy_growth_pct),
        )
        for r in df.itertuples(index=False)
    ]
    with con:
        con.executemany(
            """
            INSERT INTO macro_sip_inflows(
                month, sip_inflow_crore, active_sip_accounts_crore, new_sip_accounts_lakh, sip_aum_lakh_crore, yoy_growth_pct
            ) VALUES (?,?,?,?,?,?)
            ON CONFLICT(month) DO UPDATE SET
                sip_inflow_crore = excluded.sip_inflow_crore,
                active_sip_accounts_crore = excluded.active_sip_accounts_crore,
                new_sip_accounts_lakh = excluded.new_sip_accounts_lakh,
                sip_aum_lakh_crore = excluded.sip_aum_lakh_crore,
                yoy_growth_pct = excluded.yoy_growth_pct
            """,
            rows,
        )
    return len(rows)


BENCHMARK_SYMBOLS = {
    "NIFTY 50": "%5ENSEI",
    "NIFTY 100": "%5ECNX100",
    "NIFTY 500": "%5ECRSLDX",
    "NIFTY NEXT 50": "%5ENSMIDCP",
    "NIFTY MIDCAP 150": "NIFTYMIDCAP150.NS",
}


def fetch_yahoo_benchmarks(range_period: str = "15y", timeout: int = 20) -> pd.DataFrame:
    """Download daily Indian benchmark closes from Yahoo Finance chart API."""
    frames = []
    for name, sym in BENCHMARK_SYMBOLS.items():
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range={range_period}&interval=1d"
        try:
            payload = http_get_bytes(url, timeout=timeout, retries=3)
            data = json.loads(payload.decode("utf-8"))["chart"]["result"][0]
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
    if not frames:
        return pd.DataFrame(columns=["benchmark_name", "nav_date", "close_value"])
    return pd.concat(frames, ignore_index=True)


def read_nav_bytes(raw_bytes: bytes, filename: str = "upload.csv") -> pd.DataFrame:
    """Parse uploaded AMFI semicolon TXT or standard NAV CSV bytes into canonical NAV schema."""
    if not raw_bytes or not raw_bytes.strip():
        raise ValueError("Uploaded NAV file is empty.")
    text_head = raw_bytes[:512].decode("utf-8", errors="ignore")
    if filename.lower().endswith(".txt") or ";" in text_head:
        with tempfile.NamedTemporaryFile(suffix=".txt", delete=False) as tf:
            tf.write(raw_bytes)
            tmp_path = Path(tf.name)
        try:
            return read_amfi(tmp_path)
        finally:
            tmp_path.unlink(missing_ok=True)
    try:
        raw = pd.read_csv(io.BytesIO(raw_bytes), dtype=str)
    except pd.errors.EmptyDataError as exc:
        raise ValueError("Uploaded NAV CSV contains no valid rows.") from exc
    rename_map = {"amfi_code": "scheme_code", "Scheme Code": "scheme_code", "date": "nav_date", "Date": "nav_date", "Net Asset Value": "nav", "Scheme Name": "scheme_name"}
    raw = raw.rename(columns={k: v for k, v in rename_map.items() if k in raw.columns})
    required = {"scheme_code", "nav", "nav_date"}
    missing = sorted(required - set(raw.columns))
    if missing:
        raise ValueError(f"NAV file missing required columns: {', '.join(missing)}")
    if "scheme_name" not in raw.columns:
        raw["scheme_name"] = raw["scheme_code"].astype(str)
    raw["scheme_code"] = _clean_scheme_codes(raw["scheme_code"])
    raw["scheme_name"] = raw["scheme_name"].astype(str).str.strip()
    raw["nav"] = pd.to_numeric(raw["nav"], errors="coerce")
    raw["nav_date"] = _parse_dates(raw["nav_date"])
    return raw[(raw["scheme_code"] != "") & raw["nav"].notna() & raw["nav_date"].notna()].reset_index(drop=True)


AMFI_MACRO_SIP_URL = "https://www.amfiindia.com/mutual-fund"
_MONTH_MAP = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}


class _HtmlTableExtractor(HTMLParser):
    """Lightweight stdlib HTML table extractor avoiding lxml/bs4 dependencies."""

    def __init__(self) -> None:
        super().__init__()
        self.tables: list[list[list[str]]] = []
        self._in_tbl = False
        self._in_row = False
        self._in_cell = False
        self._cur_tbl: list[list[str]] = []
        self._cur_row: list[str] = []
        self._cur_cell: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "table":
            self._in_tbl, self._cur_tbl = True, []
        elif tag == "tr" and self._in_tbl:
            self._in_row, self._cur_row = True, []
        elif tag in ("th", "td") and self._in_row:
            self._in_cell, self._cur_cell = True, []

    def handle_endtag(self, tag: str) -> None:
        if tag in ("th", "td") and self._in_cell:
            self._in_cell = False
            self._cur_row.append("".join(self._cur_cell).strip())
        elif tag == "tr" and self._in_row:
            self._in_row = False
            if self._cur_row:
                self._cur_tbl.append(self._cur_row)
        elif tag == "table" and self._in_tbl:
            self._in_tbl = False
            if self._cur_tbl:
                self.tables.append(self._cur_tbl)

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self._cur_cell.append(data)


def _to_num(val: Any) -> float | None:
    txt = str(val or "").replace(",", "").strip()
    if not txt or txt == "-":
        return None
    try:
        return float(txt)
    except ValueError:
        return None


def parse_amfi_macro_sip_html(html_text: str) -> pd.DataFrame:
    """Parse AMFI's published monthly SIP contribution and account tables into canonical schema."""
    parser = _HtmlTableExtractor()
    parser.feed(html_text)
    records: dict[str, dict[str, Any]] = {}

    for tbl in parser.tables:
        if len(tbl) < 3:
            continue
        fy_row = next((r for r in tbl[:3] if any("FY " in c for c in r)), None)
        if fy_row is not None:
            fy_years = [int(m.group(1)) for cell in fy_row for m in [re.search(r"FY\s*(\d{4})\s*-\s*\d{2,4}", cell)] if m]
            if not fy_years:
                continue
            for row in tbl:
                if len(row) < 2:
                    continue
                mon_tok = row[0].strip().lower()[:3]
                mon_num = _MONTH_MAP.get(mon_tok)
                if mon_num is None:
                    continue
                for fy_start, cell in zip(fy_years, row[1:]):
                    amt = _to_num(cell)
                    if amt is None or amt <= 0:
                        continue
                    cal_yr = fy_start if mon_num >= 4 else fy_start + 1
                    ym = f"{cal_yr:04d}-{mon_num:02d}"
                    rec = records.setdefault(
                        ym,
                        {
                            "month": ym,
                            "sip_inflow_crore": amt,
                            "active_sip_accounts_crore": None,
                            "new_sip_accounts_lakh": None,
                            "sip_aum_lakh_crore": None,
                            "yoy_growth_pct": None,
                        },
                    )
                    rec["sip_inflow_crore"] = amt

        hdr = " ".join(tbl[0]).lower()
        if "outstanding sip accounts" in hdr and "sip aum" in hdr:
            for row in tbl[1:]:
                if len(row) < 7:
                    continue
                m = re.match(r"^\s*([A-Za-z]+)\s*-\s*(\d{2})\s*$", row[0])
                if not m:
                    continue
                mon_num = _MONTH_MAP.get(m.group(1).lower()[:3])
                if mon_num is None:
                    continue
                ym = f"{2000 + int(m.group(2)):04d}-{mon_num:02d}"
                out_lakh = _to_num(row[1])
                new_lakh = _to_num(row[2])
                contrib = _to_num(row[5])
                aum_cr = _to_num(row[6])
                rec = records.setdefault(
                    ym,
                    {
                        "month": ym,
                        "sip_inflow_crore": contrib,
                        "active_sip_accounts_crore": None,
                        "new_sip_accounts_lakh": None,
                        "sip_aum_lakh_crore": None,
                        "yoy_growth_pct": None,
                    },
                )
                if contrib is not None:
                    rec["sip_inflow_crore"] = contrib
                if out_lakh is not None:
                    rec["active_sip_accounts_crore"] = round(out_lakh / 100.0, 4)
                if new_lakh is not None:
                    rec["new_sip_accounts_lakh"] = round(new_lakh, 2)
                if aum_cr is not None:
                    rec["sip_aum_lakh_crore"] = round(aum_cr / 100_000.0, 4)

    if not records:
        return pd.DataFrame(
            columns=["month", "sip_inflow_crore", "active_sip_accounts_crore", "new_sip_accounts_lakh", "sip_aum_lakh_crore", "yoy_growth_pct"]
        )
    df = pd.DataFrame(records.values()).sort_values("month").reset_index(drop=True)
    inflow_by_ym = df.set_index("month")["sip_inflow_crore"].to_dict()
    yoy_vals = []
    for r in df.itertuples(index=False):
        yr_str, mo_str = r.month.split("-")
        prev_ym = f"{int(yr_str) - 1:04d}-{mo_str}"
        prev_val = inflow_by_ym.get(prev_ym)
        if prev_val and r.sip_inflow_crore and pd.notna(prev_val) and prev_val > 0:
            yoy_vals.append(round((float(r.sip_inflow_crore) / float(prev_val) - 1.0) * 100.0, 2))
        else:
            yoy_vals.append(None)
    df["yoy_growth_pct"] = yoy_vals
    return df


def fetch_amfi_macro_sip(timeout: int = 20) -> pd.DataFrame:
    """Fetch official monthly Indian mutual fund industry SIP statistics from amfiindia.com."""
    html_text = http_get_bytes(AMFI_MACRO_SIP_URL, timeout=timeout, retries=3).decode("utf-8", errors="ignore")
    return parse_amfi_macro_sip_html(html_text)
