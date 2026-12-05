import io
import urllib.error

import pandas as pd
import pytest

from bluestock import data, db, ingest


def _seed_master(con, code="1001", name="Test Fund", category="Flexi cap"):
    fm = pd.DataFrame(
        [
            {
                "scheme_code": code,
                "scheme_name": name,
                "amc": "Test AMC",
                "category": category,
                "plan": "Direct",
                "launch_date": "2015-01-01",
                "expense_ratio": 0.75,
                "aum_cr": 1500.0,
                "benchmark": "NIFTY 500",
            }
        ]
    )
    ingest.load_fund_master(con, fm, data_source="test")


def test_read_amfi_supports_6_and_8_columns(tmp_path):
    p6 = tmp_path / "amfi6.txt"
    p6.write_text(
        "Scheme Code;ISIN1;ISIN2;Scheme Name;Net Asset Value;Date\n"
        "1001;INF1;-;Alpha Flexi Cap Fund - Direct - Growth;55.12;25-Nov-2026\n",
        encoding="utf-8",
    )
    df6 = ingest.read_amfi(p6)
    assert len(df6) == 1 and df6.loc[0, "scheme_code"] == "1001"

    p8 = tmp_path / "amfi8.txt"
    p8.write_text(
        "Scheme Code;ISIN1;ISIN2;Scheme Name;Plan;Option;Net Asset Value;Date\n"
        "Open Ended Schemes(Equity Scheme - Flexi Cap Fund)\n"
        "Alpha Mutual Fund\n"
        "1002;INF2;-;Alpha Flexi Cap Fund;Direct Plan;Growth Option;62.50;26-Nov-2026\n",
        encoding="utf-8",
    )
    df8 = ingest.read_amfi(p8)
    assert len(df8) == 1
    assert df8.loc[0, "category"] == "Equity Scheme - Flexi Cap Fund"
    assert df8.loc[0, "amc"] == "Alpha Mutual Fund"
    assert df8.loc[0, "plan"] == "Direct Plan"


def test_quality_rules_q1_to_q9_nav_and_master():
    con = db.connect(":memory:")
    db.init_db(con)
    _seed_master(con, "1001", "Fund A", "Flexi cap")
    _seed_master(con, "1002", "Fund NoCat", None)

    # Record a corporate action for Q4 on 2026-01-05
    ca = pd.DataFrame([{"scheme_code": "1001", "action_date": "2026-01-05", "action_type": "split", "ratio": 2.0}])
    ca_res = ingest.load_corporate_actions(con, ca, today="2026-12-01")
    assert ca_res["added"] == 1

    # Invalid future corporate action triggers Q9 flag
    bad_ca = pd.DataFrame([{"scheme_code": "1001", "action_date": "2099-01-01", "action_type": "split", "ratio": 2.0}])
    assert ingest.load_corporate_actions(con, bad_ca, today="2026-12-01")["flagged"] == 1

    df = pd.DataFrame(
        [
            # Out of order dates -> Q6; >7d gap between 2026-01-05 and 2026-01-20 -> Q6
            {"scheme_code": "1001", "scheme_name": "Fund A", "nav": 100.0, "nav_date": pd.Timestamp("2026-01-04")},
            {"scheme_code": "1001", "scheme_name": "Fund A", "nav": 130.0, "nav_date": pd.Timestamp("2026-01-05")},  # +30% with CA (Q4 info)
            {"scheme_code": "1001", "scheme_name": "Fund A", "nav": 130.0, "nav_date": pd.Timestamp("2026-01-05")},  # Q3 duplicate
            {"scheme_code": "1001", "scheme_name": "Fund A", "nav": 200.0, "nav_date": pd.Timestamp("2026-01-20")},  # +53% no CA (Q4) + >7d gap (Q6)
            {"scheme_code": "1001", "scheme_name": "Fund A", "nav": -5.0, "nav_date": pd.Timestamp("2026-01-21")},   # Q1
            {"scheme_code": "1001", "scheme_name": "Fund A", "nav": 201.0, "nav_date": pd.Timestamp("2099-01-01")},  # Q2
            {"scheme_code": "9999", "scheme_name": "Unknown", "nav": 10.0, "nav_date": pd.Timestamp("2026-01-04")},  # Q8 unknown master
            {"scheme_code": "1002", "scheme_name": "Fund NoCat", "nav": 20.0, "nav_date": pd.Timestamp("2026-01-04")},  # Q5 missing category hold-out
        ]
    )
    r1 = ingest.load_nav(con, df, source="test_nav", today="2026-12-01", require_master=True)
    assert r1["rejected"] == 4  # Q3, Q1, Q2, Q8
    rej_rules = {row[0] for row in con.execute("SELECT rule FROM rejects").fetchall()}
    assert rej_rules == {"Q1", "Q2", "Q3", "Q8"}

    flag_rules = {row[0] for row in con.execute("SELECT rule FROM quality_flags").fetchall()}
    assert {"Q4", "Q5", "Q6", "Q9"}.issubset(flag_rules)
    assert con.execute("SELECT hold_out FROM funds WHERE scheme_code='1002'").fetchone()[0] == 1

    # Q7: second load with >5% row count change triggers Q7 warning and continues
    small_df = pd.DataFrame([{"scheme_code": "1001", "scheme_name": "Fund A", "nav": 202.0, "nav_date": pd.Timestamp("2026-01-22")}])
    r2 = ingest.load_nav(con, small_df, source="test_nav", today="2026-12-01", require_master=True)
    assert r2["added"] == 1
    assert con.execute("SELECT COUNT(*) FROM quality_flags WHERE rule='Q7'").fetchone()[0] == 1


def test_sip_ingestion_and_q10_q11_rules():
    con = db.connect(":memory:")
    db.init_db(con)
    _seed_master(con, "1001", "Fund A", "Flexi cap")

    sip_df = pd.DataFrame(
        [
            {"scheme_code": "1001", "sip_date": "2026-01-05", "amount": 10000.0, "nav_at_buy": 100.0, "units": 100.0},     # valid
            {"scheme_code": "1001", "sip_date": "2026-02-05", "amount": 10000.0, "nav_at_buy": 100.0, "units": 105.0},     # Q11 5% mismatch (>0.5%)
            {"scheme_code": "1001", "sip_date": "2026-03-05", "amount": -500.0, "nav_at_buy": 100.0, "units": 5.0},        # Q10 negative amount
            {"scheme_code": "9999", "sip_date": "2026-03-05", "amount": 5000.0, "nav_at_buy": 100.0, "units": 50.0},       # Q8 unknown fund
        ]
    )
    res = ingest.load_sip(con, sip_df, source="sip_test", today="2026-12-01")
    assert res["added"] == 2 and res["rejected"] == 2 and res["flagged"] == 1
    assert con.execute("SELECT flagged FROM sip_records WHERE sip_date='2026-02-05'").fetchone()[0] == 1
    assert con.execute("SELECT COUNT(*) FROM rejects WHERE rule IN ('Q10', 'Q8')").fetchone()[0] == 2
    assert con.execute("SELECT COUNT(*) FROM quality_flags WHERE rule='Q11'").fetchone()[0] == 1


def test_unordered_dates_and_nightly_rollback(tmp_path):
    from scripts.nightly_job import run_nightly

    con = db.connect(":memory:")
    db.init_db(con)
    _seed_master(con, "1001", "Fund A", "Flexi cap")
    unordered = pd.DataFrame(
        [
            {"scheme_code": "1001", "scheme_name": "Fund A", "nav": 102.0, "nav_date": pd.Timestamp("2026-01-05")},
            {"scheme_code": "1001", "scheme_name": "Fund A", "nav": 100.0, "nav_date": pd.Timestamp("2026-01-04")},
        ]
    )
    res = ingest.load_nav(con, unordered, source="order_test", today="2026-12-01", require_master=True)
    assert res["added"] == 2
    assert con.execute("SELECT COUNT(*) FROM quality_flags WHERE rule='Q6'").fetchone()[0] == 1

    db_file = tmp_path / "nightly.db"
    c2 = db.connect(db_file)
    db.init_db(c2)
    _seed_master(c2, "1001", "Fund A", "Flexi cap")
    amfi_file = tmp_path / "daily.txt"
    amfi_file.write_text(
        "Scheme Code;ISIN1;ISIN2;Scheme Name;Plan;Option;Net Asset Value;Date\n"
        "1001;INF1;-;Fund A;Direct Plan;Growth;105.5;25-Nov-2026\n",
        encoding="utf-8",
    )
    out = run_nightly(db_path=str(db_file), nav_file=str(amfi_file))
    assert out["status"] == "ok" and out["ingest"]["added"] == 1

    # In-memory SIP CSV byte ingestion shares schema normalization & Q11 reconciliation
    c3 = db.connect(db_file)
    try:
        csv_bytes = (
            b"scheme_code,date,amount,nav,units\n"
            b"1001,2026-11-25,10000,105.5,94.7867\n"
            b"1001,2026-11-26,10000,100.0,110.0000\n"
        )
        sip_df = ingest.read_sip_bytes(csv_bytes)
        sip_res = ingest.load_sip(c3, sip_df, source="upload_test", today="2026-12-01")
        assert sip_res["added"] == 2 and sip_res["flagged"] == 1

        nav_csv = b"scheme_code,scheme_name,nav,nav_date\n1001,Fund A,106.25,2026-11-26\n"
        nav_up = ingest.read_nav_bytes(nav_csv, filename="nav_upload.csv")
        nav_up_res = ingest.load_nav(c3, nav_up, source="nav_upload.csv", today="2026-12-01", require_master=True)
        assert nav_up_res["added"] == 1
    finally:
        c3.close()


def test_parse_amfi_macro_sip_html_extracts_fy_and_accounts():
    sample_html = """
    <html><body>
      <table>
        <thead><tr><th>Month</th><th>SIP Contribution</th></tr></thead>
        <tbody>
          <tr><td>Total</td><td>FY 2026-27</td><td>FY 2025-26</td></tr>
          <tr><td>January</td><td></td><td>31,002</td></tr>
          <tr><td>October</td><td>32,160</td><td>29,529</td></tr>
          <tr><td>Jun</td><td>31,781</td><td>27,269</td></tr>
        </tbody>
      </table>
      <table>
        <thead><tr>
          <th>Month</th><th>Total No. of outstanding SIP Accounts</th>
          <th>No. of New SIPs registered</th><th>No. of SIPs discontinued</th>
          <th>No. of Contributing SIP accounts</th><th>SIP Contribution</th><th>SIP AUM</th>
        </tr></thead>
        <tbody>
          <tr><td>Apr 26- Oct 26</td><td>1,080.46</td><td>402.16</td><td>366.55</td><td>999.87</td><td>2,22,758</td><td>17,68,217</td></tr>
          <tr><td>Oct-26</td><td>1,080.46</td><td>50.68</td><td>59.12</td><td>999.87</td><td>32,160</td><td>17,68,217</td></tr>
        </tbody>
      </table>
    </body></html>
    """
    df = ingest.parse_amfi_macro_sip_html(sample_html)
    assert set(df["month"]) == {"2025-06", "2025-10", "2026-01", "2026-06", "2026-10"}
    oct26 = df[df["month"] == "2026-10"].iloc[0]
    assert oct26["sip_inflow_crore"] == 32160.0
    assert abs(float(oct26["active_sip_accounts_crore"]) - 10.8046) < 1e-4
    assert float(oct26["new_sip_accounts_lakh"]) == 50.68
    assert abs(float(oct26["sip_aum_lakh_crore"]) - 17.6822) < 1e-4
    assert abs(float(oct26["yoy_growth_pct"]) - 8.91) < 1e-2


def test_http_retry_empty_upload_guards_and_data_quality_report(monkeypatch):
    # 1. HTTP helper retries transient 503 and returns payload; fails fast on 404
    calls = {"n": 0}

    class _FakeResp:
        def __init__(self, body: bytes):
            self._body = body

        def read(self) -> bytes:
            return self._body

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def _fake_urlopen(req, timeout=20):
        calls["n"] += 1
        if calls["n"] == 1:
            raise urllib.error.HTTPError(req.full_url, 503, "Service Unavailable", {}, io.BytesIO(b""))
        if "missing" in req.full_url:
            raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, io.BytesIO(b""))
        return _FakeResp(b"OK_PAYLOAD")

    monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen)
    assert ingest.http_get_bytes("https://example.com/ok", retries=3, backoff=0.0) == b"OK_PAYLOAD"
    assert calls["n"] == 2
    calls["n"] = 0
    with pytest.raises(urllib.error.HTTPError):
        ingest.http_get_bytes("https://example.com/missing", retries=3, backoff=0.0)
    assert calls["n"] == 2  # failed once on simulated 503 then failed fast on 404 without third attempt

    # 2. Empty CSV uploads raise clear ValueError; blank scheme_code never becomes 'nan'
    with pytest.raises(ValueError, match="empty"):
        ingest.read_sip_bytes(b"   ")
    with pytest.raises(ValueError, match="empty"):
        ingest.read_nav_bytes(b"")

    con = db.connect(":memory:")
    try:
        db.init_db(con)
        ingest.load_fund_master(
            con,
            pd.DataFrame(
                [
                    {"scheme_code": "101", "scheme_name": "Fresh Fund", "amc": "AMC", "category": "Flexi cap", "plan": "Direct", "launch_date": "2018-01-01", "expense_ratio": 0.5, "aum_cr": 1000.0, "benchmark": "NIFTY 500"},
                    {"scheme_code": "102", "scheme_name": "Stale & Incomplete", "amc": "AMC", "category": None, "plan": "Direct", "launch_date": "2018-01-01", "expense_ratio": None, "aum_cr": 500.0, "benchmark": "NIFTY 500"},
                ]
            ),
        )
        res = ingest.load_nav(
            con,
            pd.DataFrame(
                [
                    {"scheme_code": "101", "scheme_name": "Fresh Fund", "nav": 105.0, "nav_date": pd.Timestamp("2026-12-01")},
                    {"scheme_code": "102", "scheme_name": "Stale & Incomplete", "nav": 99.0, "nav_date": pd.Timestamp("2026-11-10")},
                    {"scheme_code": None, "scheme_name": "Bad", "nav": 10.0, "nav_date": pd.Timestamp("2026-12-01")},
                ]
            ),
            source="dq_test",
            today="2026-12-05",
            require_master=True,
        )
        assert res["added"] == 2 and res["rejected"] == 1
        dq = data.load_data_quality_report(con, stale_days=5)
        assert dq["total_funds"] == 2
        assert dq["stale_funds"] == 1
        assert dq["held_out_funds"] == 1
        assert dq["fk_violations"] == 0
        assert dq["fresh_pct"] == 50.0
        assert "expense_ratio" in dq["issues_df"].iloc[0]["missing_fields"]

        # Re-ingesting a scheme as active (is_active=1) clears prior stale closure_date
        ingest.load_fund_master(
            con,
            pd.DataFrame(
                [
                    {"scheme_code": "101", "scheme_name": "Fresh Fund", "category": "Flexi cap", "plan": "Direct", "closure_date": "2018-01-10", "is_active": 0},
                ]
            ),
        )
        assert con.execute("SELECT is_active, closure_date FROM funds WHERE scheme_code='101'").fetchone() == (0, "2018-01-10")
        ingest.load_fund_master(
            con,
            pd.DataFrame(
                [
                    {"scheme_code": "101", "scheme_name": "Fresh Fund", "category": "Flexi cap", "plan": "Direct", "closure_date": None, "is_active": 1},
                ]
            ),
        )
        assert con.execute("SELECT is_active, closure_date FROM funds WHERE scheme_code='101'").fetchone() == (1, None)
    finally:
        con.close()

