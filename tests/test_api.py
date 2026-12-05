"""Tests for Bluestock FastAPI analytics bridge connecting real data to the React app."""

from __future__ import annotations

import json
from typing import Any

import anyio
import numpy as np
import pandas as pd
import pytest

from bluestock import api, db, features, ingest, labels, predict, train


def _asgi_request(app, method: str, path: str, query: str = "", payload: dict[str, Any] | None = None) -> tuple[int, dict[str, Any]]:
    """Invoke a FastAPI ASGI app synchronously without external httpx dependency."""
    body_bytes = json.dumps(payload).encode("utf-8") if payload is not None else b""
    headers = [(b"content-type", b"application/json")] if payload is not None else []
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method.upper(),
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": query.encode("ascii"),
        "headers": headers,
        "client": ("127.0.0.1", 12345),
        "server": ("testserver", 80),
        "scheme": "http",
    }
    sent_body = False
    status_code = 500
    resp_chunks: list[bytes] = []

    async def receive():
        nonlocal sent_body
        if not sent_body:
            sent_body = True
            return {"type": "http.request", "body": body_bytes, "more_body": False}
        return {"type": "http.disconnect"}

    async def send(msg):
        nonlocal status_code
        if msg["type"] == "http.response.start":
            status_code = int(msg["status"])
        elif msg["type"] == "http.response.body":
            resp_chunks.append(msg.get("body", b""))

    anyio.run(app, scope, receive, send)
    raw = b"".join(resp_chunks).decode("utf-8")
    return status_code, json.loads(raw) if raw else {}


def test_api_end_to_end_endpoints_and_validation(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    db_file = tmp_path / "api_test.db"
    monkeypatch.setenv("BLUESTOCK_DB_PATH", str(db_file))
    monkeypatch.setenv("BLUESTOCK_MODEL_DIR", str(tmp_path / "models"))

    con = db.connect(db_file)
    try:
        db.init_db(con)
        fm = pd.DataFrame(
            [
                {"scheme_code": "101", "scheme_name": "Alpha Flexi Cap Direct", "amc": "Alpha AMC", "category": "Flexi cap", "plan": "Direct", "launch_date": "2018-01-01", "expense_ratio": 0.55, "aum_cr": 2500.0, "benchmark": "NIFTY 500"},
                {"scheme_code": "102", "scheme_name": "Beta Mid Cap Direct", "amc": "Beta AMC", "category": "Mid cap", "plan": "Direct", "launch_date": "2018-01-01", "expense_ratio": 0.72, "aum_cr": 1800.0, "benchmark": "NIFTY 500"},
                {"scheme_code": "103", "scheme_name": "Gamma Large Cap Direct", "amc": "Gamma AMC", "category": "Large cap", "plan": "Direct", "launch_date": "2018-01-01", "expense_ratio": 0.48, "aum_cr": 4200.0, "benchmark": "NIFTY 500"},
            ]
        )
        ingest.load_fund_master(con, fm)
        idx = pd.bdate_range("2020-01-01", periods=1100)
        rng = np.random.default_rng(15)
        bm_vals = 10000.0 * np.cumprod(1.0 + rng.normal(0.0004, 0.009, len(idx)))
        ingest.load_benchmarks(con, pd.DataFrame({"benchmark_name": "NIFTY 500", "nav_date": idx, "close_value": bm_vals}))
        nav_rows = pd.concat(
            [
                pd.DataFrame(
                    {
                        "scheme_code": sc,
                        "scheme_name": nm,
                        "nav": 100.0 * np.cumprod(1.0 + rng.normal(0.0005 + 0.0001 * i, 0.011, len(idx))),
                        "nav_date": idx,
                    }
                )
                for i, (sc, nm) in enumerate([("101", "Alpha Flexi Cap Direct"), ("102", "Beta Mid Cap Direct"), ("103", "Gamma Large Cap Direct")])
            ],
            ignore_index=True,
        )
        ingest.load_nav(con, nav_rows, source="unit_test", today="2027-01-01", require_master=True)

        from bluestock import data as _data

        funds_tbl = _data.load_funds(con)
        nav_mat = _data.nav_wide(con, funds_tbl["fund_id"].tolist())
        bm_mat = _data.benchmark_wide(con)
        feats = features.build_features(nav_mat, funds_tbl, benchmarks=bm_mat)
        features.save_features(con, feats)
        latest = feats[feats["asof_date"] == feats["asof_date"].max()].copy()
        lbl = labels.build_labels(nav_mat, funds_tbl, 12)
        labels.save_labels(con, lbl)

        # Quick RF prediction fixture on latest snapshot
        m = train.make_pipeline({"n_estimators": 10, "max_depth": 4, "min_samples_leaf": 1, "max_features": "sqrt"}).fit(
            latest[[c for c in train.FEATURES if c in latest.columns]].fillna(0.0),
            [1, 0, 1],
        )
        scores = predict.score_funds(m, latest, horizon=36, version="v_api_test")
        predict.save_predictions(con, scores)
        ingest.load_macro_sip_inflows(
            con,
            pd.DataFrame([{"month": "2026-10", "sip_inflow_crore": 29500.0, "active_sip_accounts_crore": 9.8, "new_sip_accounts_lakh": 62.0, "sip_aum_lakh_crore": 15.2, "yoy_growth_pct": 18.0}]),
        )
    finally:
        con.close()

    fast = api.create_app()

    st_h, body_h = _asgi_request(fast, "GET", "/api/health")
    assert st_h == 200 and body_h["status"] == "ok" and body_h["active_funds"] == 3
    st_h2, body_h2 = _asgi_request(fast, "GET", "/health")
    assert st_h2 == 200 and body_h2["status"] == "ok"

    st_o, body_o = _asgi_request(fast, "GET", "/api/overview", "horizon=36")
    assert st_o == 200
    assert len(body_o["top_picks"]) == 3
    assert body_o["top_picks"][0]["scheme_code"] in {"101", "102", "103"}
    assert len(body_o["benchmarks"]) == 1
    assert len(body_o["macro_sip"]) == 1

    st_f, body_f = _asgi_request(fast, "GET", "/api/funds", "horizon=36&search=Alpha")
    assert st_f == 200 and body_f["total"] == 1
    fid = body_f["funds"][0]["fund_id"]

    st_d, body_d = _asgi_request(fast, "GET", f"/api/funds/{fid}", "horizon=36&months=0")
    assert st_d == 200
    assert body_d["fund_id"] == fid
    assert body_d["scheme_code"] == "101"
    assert len(body_d["fund_curve"]) >= 10 and body_d["fund_curve"][-1]["nav"] > 0
    assert len(body_d["recent_daily_navs"]) >= 30 and body_d["recent_daily_navs"][0]["nav"] > 0
    assert body_d["nav_stats"]["latest_nav"] > 0 and body_d["nav_stats"]["total_daily_rows"] >= 1000
    assert "model_signals" in body_d["explanation"] and "historical_facts" in body_d["explanation"]

    st_404, _ = _asgi_request(fast, "GET", "/api/funds/999999")
    assert st_404 == 404

    all_ids = [r["fund_id"] for r in body_o["top_picks"]]
    st_opt, body_opt = _asgi_request(
        fast,
        "POST",
        "/api/portfolio/optimize",
        payload={"fund_ids": all_ids, "objective": "risk_parity", "w_min": 0.05, "w_max": 0.60, "step_up": 0.10, "scenario": "crash"},
    )
    assert st_opt == 200 and body_opt["solved"] is True
    assert body_opt["allocations"][0]["plan"] == "Direct"
    assert sum(a["weight"] for a in body_opt["allocations"]) == pytest.approx(1.0, abs=1e-4)
    assert len(body_opt["simulation"]["scenarios"]) == 4

    st_bad, _ = _asgi_request(
        fast,
        "POST",
        "/api/portfolio/optimize",
        payload={"fund_ids": all_ids, "objective": "max_sharpe", "w_min": 0.40, "w_max": 0.50},
    )
    assert st_bad == 422

    st_sip, body_sip = _asgi_request(
        fast,
        "POST",
        "/api/sip/plan",
        payload={"goal": 20000000, "annual_return": 0.12, "years": 15, "step_up": 0.05, "inflation": 0.06, "goal_in_today_money": True},
    )
    assert st_sip == 200 and body_sip["required_monthly_sip"] > 0 and len(body_sip["schedule"]) == 15

    st_cmp, body_cmp = _asgi_request(fast, "GET", "/api/compare", f"ids={all_ids[0]},{all_ids[1]}&horizon=36&months=0")
    assert st_cmp == 200 and len(body_cmp["funds"]) == 2 and body_cmp["funds"][0]["plan"] == "Direct" and len(body_cmp["correlation"]) == 2

    st_ai, body_ai = _asgi_request(
        fast,
        "POST",
        "/api/ai/ask",
        payload={"question": "Calculate monthly SIP for ₹1 Cr in 12 years with 8% step-up", "horizon": 36, "selected_fund_id": fid, "portfolio_result": body_opt},
    )
    assert st_ai == 200 and body_ai["intent"] == "sip_plan" and len(body_ai["key_metrics"]) >= 2

    st_ai2, body_ai2 = _asgi_request(
        fast,
        "POST",
        "/api/ai/ask",
        payload={"question": "How does my active portfolio perform in Crash?", "horizon": 36, "selected_fund_id": fid},
    )
    assert st_ai2 == 200 and body_ai2["intent"] == "portfolio_stress"

    st_ai3, body_ai3 = _asgi_request(
        fast,
        "POST",
        "/api/ai/ask",
        payload={"question": "Compare Alpha Flexi Cap vs Beta Mid Cap", "horizon": 36},
    )
    assert st_ai3 == 200 and body_ai3["intent"] == "fund_compare" and "(Direct)" in body_ai3["headline"]

    st_ai4, body_ai4 = _asgi_request(
        fast,
        "POST",
        "/api/ai/ask",
        payload={"question": "Should I invest in Flexi cap or Mid cap?", "horizon": 36},
    )
    assert st_ai4 == 200 and body_ai4["intent"] == "category_compare"


def test_vercel_serverless_api_end_to_end(monkeypatch):
    import importlib
    from pathlib import Path

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    snap_path = Path("api/snapshot.json.gz")
    if not snap_path.exists():
        pytest.skip("Snapshot not exported in minimal test environment")

    vercel_api = importlib.import_module("api.index")
    st_h, h_body = _asgi_request(vercel_api.app, "GET", "/api/health")
    assert st_h == 200 and h_body["status"] == "ok" and h_body["active_funds"] > 0

    st_o, o_body = _asgi_request(vercel_api.app, "GET", "/api/overview", "horizon=36")
    assert st_o == 200 and len(o_body["top_picks"]) >= 4

    ids = o_body["default_portfolio_ids"]
    st_opt, opt_body = _asgi_request(
        vercel_api.app,
        "POST",
        "/api/portfolio/optimize",
        payload={"fund_ids": ids, "objective": "risk_parity", "scenario": "crash", "step_up": 0.1},
    )
    assert st_opt == 200 and sum(a["weight"] for a in opt_body["allocations"]) == pytest.approx(1.0, abs=1e-4)

    st_cmp, cmp_body = _asgi_request(vercel_api.app, "GET", "/api/compare", f"ids={ids[0]},{ids[1]}&months=0")
    assert st_cmp == 200 and len(cmp_body["funds"]) == 2
    st_vd, vd_body = _asgi_request(vercel_api.app, "GET", f"/api/funds/{ids[0]}", "horizon=36&months=0")
    assert st_vd == 200 and len(vd_body["recent_daily_navs"]) >= 10 and vd_body["scheme_code"]

    st_ai, ai_body = _asgi_request(
        vercel_api.app,
        "POST",
        "/api/ai/ask",
        payload={"question": "Is the model overfitting?", "horizon": 36},
    )
    assert st_ai == 200 and ai_body["intent"] == "model_audit" and ai_body["ai_engine"] == "bluestock-quant"


def test_copilot_optional_gemini_synthesis(monkeypatch):
    import io
    import urllib.request

    from bluestock import copilot

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    res_det = copilot.answer_question(
        question="Calculate monthly SIP for 1 Cr in 12 years",
        horizon=36,
        overview={"dq": {}, "models": {}, "benchmarks": [], "macro_sip": []},
        funds=[],
    )
    assert res_det["ai_engine"] == "bluestock-quant"
    assert res_det["intent"] == "sip_plan"

    class _FakeResp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    fake_payload = json.dumps(
        {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "text": json.dumps(
                                    {
                                        "headline": "Gemini Synthesized SIP Plan",
                                        "summary": "Under verified Bluestock SIP assumptions, starting early with step-up reduces initial pressure.",
                                        "bullets": ["Verified step-up schedules smooth monthly cashflows."],
                                        "follow_ups": ["Check Crash stress"],
                                    }
                                )
                            }
                        ]
                    }
                }
            ]
        }
    ).encode("utf-8")

    monkeypatch.setenv("GEMINI_API_KEY", "test-placeholder-only")
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **kw: _FakeResp(fake_payload))

    res_gem = copilot.answer_question(
        question="Calculate monthly SIP for 1 Cr in 12 years",
        horizon=36,
        overview={"dq": {}, "models": {}, "benchmarks": [], "macro_sip": []},
        funds=[],
    )
    assert res_gem["ai_engine"] == "gemini-flash-lite-latest"
    assert res_gem["headline"] == "Gemini Synthesized SIP Plan"
    assert res_gem["key_metrics"] == res_det["key_metrics"]
