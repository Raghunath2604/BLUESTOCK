"""End-to-end headless Streamlit multi-page tests (T-12, T-13) and PDF report test (T-14)."""

import base64
import re
import zlib
from pathlib import Path

import numpy as np
import pandas as pd
from streamlit.testing.v1 import AppTest

from bluestock import report

APP_PATH = Path(__file__).resolve().parent.parent / "app" / "streamlit_app.py"

ALL_PAGES = [
    "Executive Dashboard",
    "Market Overview",
    "Mutual Fund Explorer",
    "Fund Comparison",
    "Fund Risk Analysis",
    "ML Prediction Center",
    "Explainable AI",
    "Portfolio Builder",
    "Portfolio Optimizer",
    "SIP Planner",
    "Monte Carlo Simulator",
    "Portfolio Stress Testing",
    "Model Performance",
    "Data Quality Monitor",
    "Reports and Exports",
    "Application Settings",
]


def _extract_pdf_text(pdf_bytes: bytes) -> str:
    """Decompress ReportLab PDF streams (Flate and ASCII85+Flate) and extract text literals."""
    chunks = [pdf_bytes.decode("latin1", errors="ignore")]
    for match in re.finditer(rb"stream\r?\n(.*?)endstream", pdf_bytes, re.DOTALL):
        raw = match.group(1).strip()
        decoded = None
        if raw.endswith(b"~>"):
            try:
                decoded = zlib.decompress(base64.a85decode(b"<~" + raw, adobe=True))
            except (ValueError, zlib.error):
                decoded = None
        else:
            try:
                decoded = zlib.decompress(raw)
            except zlib.error:
                decoded = None
        if decoded is not None:
            chunks.append(decoded.decode("latin1", errors="ignore"))
    joined = "\n".join(chunks)
    literals = re.findall(r"\(([^()]*)\)", joined)
    return joined + "\n" + "".join(literals)


def test_t12_t13_all_16_screens_render_without_exceptions_and_show_disclosure():
    db_file = Path(__file__).resolve().parent.parent / "data" / "bluestock.db"
    if not db_file.exists():
        from scripts.make_demo_db import main as make_demo

        make_demo(path=str(db_file), n_funds=8, years=6, seed=1)

    assert len(ALL_PAGES) == 16
    for page in ALL_PAGES:
        at = AppTest.from_file(str(APP_PATH))
        at.session_state["active_page"] = page
        at.run(timeout=60)
        assert not at.exception, f"Page {page} raised exception: {at.exception}"
        all_markdown = "\n".join(m.value for m in at.markdown)
        assert report.DISCLOSURE_TEXT in all_markdown, f"Disclosure missing on page {page}"
        if page == "Fund Risk Analysis" and (Path(__file__).resolve().parent.parent / "models" / "champion_h36.json").exists():
            assert "Score breakdown unavailable" not in all_markdown, "Fund Risk Analysis failed to compute score drivers"

    # Legacy alias routes must still resolve cleanly without errors
    at_legacy = AppTest.from_file(str(APP_PATH))
    at_legacy.session_state["active_page"] = "Optimiser"
    at_legacy.run(timeout=60)
    assert not at_legacy.exception
    assert at_legacy.session_state["active_page"] == "Portfolio Optimizer"


def test_t14_pdf_export_respects_selected_sections_and_always_includes_disclosure():
    funds_df = pd.DataFrame(
        [
            {"scheme_name": "Alpha Flexi Cap Direct", "category": "Flexi cap", "prob_outperform": 0.78, "expense_ratio": 0.65},
            {"scheme_name": "Beta Large Cap Direct", "category": "Large cap", "prob_outperform": 0.72, "expense_ratio": 0.55},
        ]
    )
    opt_info = {"ret": 0.135, "vol": 0.142, "sharpe": 0.49, "equal_weight": {"ret": 0.125, "vol": 0.148, "sharpe": 0.41}}
    sim_summary = {
        "p5": np.linspace(8e5, 17e5, 61),
        "p25": np.linspace(8e5, 22e5, 61),
        "p50": np.linspace(8e5, 26e5, 61),
        "p75": np.linspace(8e5, 31e5, 61),
        "p95": np.linspace(8e5, 39e5, 61),
        "invested_curve": np.linspace(8e5, 17e5, 61),
        "terminal_median": 26e5,
        "var95": 100000.0,
        "cvar95": 150000.0,
        "max_dd_median": -0.14,
    }
    model_summary = {"horizon": 36, "metrics": {"balanced_acc": 0.55, "baseline_acc": 0.50, "auc": 0.57}}

    pdf1 = report.generate_portfolio_pdf(
        "Sample Mix",
        funds_df,
        [0.6, 0.4],
        opt_info,
        sim_summary,
        model_summary=model_summary,
        sections={"summary": True, "risk_return": False, "outlook": True, "fund_details": False, "model_method": False, "disclosures": False},
    )
    assert pdf1.startswith(b"%PDF")
    txt1 = _extract_pdf_text(pdf1)
    assert "Suggested allocation mix" in txt1
    assert "simulated wealth outlook" in txt1
    assert "Alpha Flexi Cap Direct" not in txt1
    assert "How the model was tested" not in txt1
    assert "subject to market risks" in txt1

    pdf2 = report.generate_portfolio_pdf(
        "Sample Mix",
        funds_df,
        [0.6, 0.4],
        opt_info,
        sim_summary,
        model_summary=model_summary,
        sections={"summary": True, "risk_return": True, "outlook": True, "fund_details": True, "model_method": True},
    )
    txt2 = _extract_pdf_text(pdf2)
    assert "Alpha Flexi Cap Direct" in txt2
    assert "How the model was tested" in txt2
    assert "subject to market risks" in txt2

    # Ensure XML special characters (&, <) in portfolio or scheme names never break ReportLab Paragraphs
    xml_df = pd.DataFrame(
        [{"scheme_name": "Alpha S&P 500 & Value <Direct>", "category": "Flexi & Index", "prob_outperform": 0.71, "expense_ratio": 0.45}]
    )
    pdf_xml = report.generate_portfolio_pdf("Core & Satellite <2026>", xml_df, [1.0], opt_info, sim_summary)
    assert pdf_xml.startswith(b"%PDF")


def test_predictions_horizon_strict_and_settings_persist(tmp_path):
    from bluestock import data, db, ingest, optimise

    db_file = tmp_path / "strict_h.db"
    con = db.connect(db_file)
    try:
        db.init_db(con)
        assert data.load_latest_predictions(con, horizon_m=12).empty
        mv_before = data.market_data_version(con)
        pv_before = data.portfolio_version(con)
        ingest.load_fund_master(
            con,
            pd.DataFrame(
                [
                    {"scheme_code": "101", "scheme_name": "Fund 1", "category": "Flexi cap"},
                    {"scheme_code": "102", "scheme_name": "Fund 2", "category": "Large cap"},
                ]
            ),
        )
        fids = [int(r[0]) for r in con.execute("SELECT fund_id FROM funds ORDER BY fund_id").fetchall()]
        optimise.save_portfolio(con, "My Portfolio", fids, [0.5, 0.5], {"lookback_y": 5})
        assert data.market_data_version(con) == mv_before
        assert data.portfolio_version(con) != pv_before
    finally:
        con.close()


def test_interactive_cross_screen_workflows_and_saved_mix_roundtrip(tmp_path):
    """Exercise interactive Builder -> Optimiser -> Simulator -> SIP planner navigation and saved-mix reload."""
    from app import state
    from bluestock import data, db, ingest

    # 1. Verify UI save/load portfolio state helpers against an isolated DB without mutating live data
    iso_db = tmp_path / "ui_workflow.db"
    con = db.connect(iso_db)
    try:
        db.init_db(con)
        ingest.load_fund_master(
            con,
            pd.DataFrame(
                [
                    {"scheme_code": "201", "scheme_name": "Alpha Growth Direct", "category": "Flexi cap"},
                    {"scheme_code": "202", "scheme_name": "Beta Mid Cap Direct", "category": "Mid cap"},
                ]
            ),
        )
        fids = [int(r[0]) for r in con.execute("SELECT fund_id FROM funds ORDER BY fund_id").fetchall()]
        dates = pd.date_range("2023-01-31", periods=18, freq="ME")
        nav_rows = []
        for idx, fid in enumerate(fids):
            vals = 100.0 * np.cumprod(1.0 + 0.01 + 0.002 * idx + np.sin(np.arange(18)) * 0.015)
            for dt, nav in zip(dates, vals):
                nav_rows.append({"scheme_code": str(201 + idx), "nav_date": dt.strftime("%Y-%m-%d"), "nav": float(nav)})
        ingest.load_nav(con, pd.DataFrame(nav_rows), source="test_nav")
        pid = state.save_portfolio_for_ui(str(iso_db), "UI Saved Mix", fids, [0.55, 0.45], {"lookback_y": 3})
        saved = state.get_saved_portfolios(str(iso_db), data.portfolio_version(con))
        assert int(saved.iloc[0]["portfolio_id"]) == pid
        loaded = state.load_portfolio_for_ui(str(iso_db), pid)
        assert loaded["name"] == "UI Saved Mix"
        assert sorted(loaded["weights_df"]["fund_id"].astype(int).tolist()) == sorted(fids)
        assert np.isclose(float(loaded["weights_df"]["weight"].sum()), 1.0)
        res_bare = ingest.load_nav(
            con,
            pd.DataFrame([{"scheme_code": "299", "nav_date": "2024-01-31", "nav": 12.34}]),
            source="csv",
        )
        assert res_bare["added"] == 1
    finally:
        con.close()

    # 2. Verify live AppTest button navigation across Portfolio builder -> Optimiser -> Simulator -> SIP planner
    db_file = Path(__file__).resolve().parent.parent / "data" / "bluestock.db"
    if not db_file.exists():
        from scripts.make_demo_db import main as make_demo

        make_demo(path=str(db_file), n_funds=8, years=6, seed=1)

    con = db.connect(db_file)
    try:
        demo_fids = data.load_funds(con)["fund_id"].astype(int).tolist()[:3]
    finally:
        con.close()

    at = AppTest.from_file(str(APP_PATH))
    at.session_state["active_page"] = "Portfolio Builder"
    at.session_state["portfolio_fund_ids"] = demo_fids
    at.run(timeout=60)
    assert not at.exception
    at.button(key="pb_build").click().run(timeout=60)
    assert not at.exception
    assert at.session_state["active_page"] == "Portfolio Optimizer"
    assert any(b.key == "opt_sim" for b in at.button)

    at.button(key="opt_sim").click().run(timeout=60)
    assert not at.exception
    assert at.session_state["active_page"] == "Monte Carlo Simulator"
    assert any(b.key == "sim_to_sip" for b in at.button)

    at.button(key="sim_to_sip").click().run(timeout=60)
    assert not at.exception
    assert at.session_state["active_page"] == "SIP Planner"
    assert float(at.session_state["sp_goal"]) == float(at.session_state["sim_goal"])

    at.session_state["active_page"] = "Mutual Fund Explorer"
    at.run(timeout=60)
    assert not at.exception
    at.button(key="fe_reset_filters").click().run(timeout=60)
    assert not at.exception

    at.session_state["active_page"] = "ML Prediction Center"
    at.run(timeout=60)
    assert not at.exception
    if any(b.key == "mp_open_detail" for b in at.button):
        at.button(key="mp_open_detail").click().run(timeout=60)
        assert not at.exception
        assert at.session_state["active_page"] == "Fund Risk Analysis"
        at.session_state["active_page"] = "ML Prediction Center"
        at.run(timeout=60)
    at.button(key="mp_to_health").click().run(timeout=60)
    assert not at.exception
    assert at.session_state["active_page"] == "Model Performance"


def test_clean_install_empty_db_all_16_screens(tmp_path, monkeypatch):
    """Verify clean-install behavior across all 16 views when SQLite database starts completely empty."""
    empty_db = tmp_path / "clean_install_empty.db"
    monkeypatch.setenv("BLUESTOCK_DB_PATH", str(empty_db))
    for page in ALL_PAGES:
        at = AppTest.from_file(str(APP_PATH))
        at.session_state["active_page"] = page
        at.run(timeout=60)
        assert not at.exception, f"Empty-DB render raised exception on {page}: {at.exception}"
        all_markdown = "\n".join(m.value for m in at.markdown)
        assert report.DISCLOSURE_TEXT in all_markdown, f"Disclosure missing on empty-DB {page}"

