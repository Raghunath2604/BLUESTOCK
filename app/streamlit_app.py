"""Bluestock 16-screen Streamlit application entrypoint and institutional FinTech navigation shell."""

from __future__ import annotations

import streamlit as st

from app import state
from app.ui_theme import TOKENS, inject_theme_css, render_stale_banner
from app.views import (
    data_pipeline,
    explainable_ai,
    fund_comparison,
    fund_detail,
    fund_explorer,
    market_overview,
    model_health,
    model_picks,
    optimiser,
    overview,
    portfolio_builder,
    reports,
    settings,
    simulator,
    sip_planner,
    stress_testing,
)
from bluestock.config import load_config

st.set_page_config(page_title="Bluestock", layout="wide", initial_sidebar_state="expanded")

NAV_GROUPS: list[tuple[str | None, list[str]]] = [
    ("Markets & Funds", ["Executive Dashboard", "Market Overview", "Mutual Fund Explorer", "Fund Comparison", "Fund Risk Analysis"]),
    ("AI & Intelligence", ["ML Prediction Center", "Explainable AI", "Model Performance"]),
    ("Portfolio & Simulation", ["Portfolio Builder", "Portfolio Optimizer", "SIP Planner", "Monte Carlo Simulator", "Portfolio Stress Testing"]),
    ("Governance & Reports", ["Data Quality Monitor", "Reports and Exports", "Application Settings"]),
]

VIEW_REGISTRY = {
    "Executive Dashboard": overview.render,
    "Market Overview": market_overview.render,
    "Mutual Fund Explorer": fund_explorer.render,
    "Fund Comparison": fund_comparison.render,
    "Fund Risk Analysis": fund_detail.render,
    "ML Prediction Center": model_picks.render,
    "Explainable AI": explainable_ai.render,
    "Model Performance": model_health.render,
    "Portfolio Builder": portfolio_builder.render,
    "Portfolio Optimizer": optimiser.render,
    "SIP Planner": sip_planner.render,
    "Monte Carlo Simulator": simulator.render,
    "Portfolio Stress Testing": stress_testing.render,
    "Data Quality Monitor": data_pipeline.render,
    "Reports and Exports": reports.render,
    "Application Settings": settings.render,
}


def _render_sidebar(active_page: str, status: dict) -> None:
    with st.sidebar:
        st.markdown(
            f"""
            <div style='display:flex;align-items:center;gap:9px;padding:0 6px 6px 6px;'>
              <svg width='20' height='20' viewBox='0 0 20 20' xmlns='http://www.w3.org/2000/svg'>
                <rect width='20' height='20' rx='3' fill='{TOKENS['cobalt']}'/>
                <path d='M5 13L9 9L12 11.5L15.5 6.5' stroke='#FFFFFF' stroke-width='1.8' fill='none' stroke-linecap='round' stroke-linejoin='round'/>
              </svg>
              <span style='font-family:Hanken Grotesk,sans-serif;font-weight:600;font-size:15.5px;color:{TOKENS['ink']};'>Bluestock</span>
            </div>
            """,
            unsafe_allow_html=True,
        )

        for group_label, items in NAV_GROUPS:
            if group_label:
                st.markdown(
                    f"<div style='font-size:10.5px;font-weight:600;text-transform:uppercase;letter-spacing:0.04em;color:{TOKENS['muted']};padding:6px 0 2px 8px;'>{group_label}</div>",
                    unsafe_allow_html=True,
                )
            for item in items:
                slug = item.lower().replace(" ", "_")
                key_name = f"bs_nav_active_{slug}" if item == active_page else f"bs_nav_btn_{slug}"
                with st.container(key=key_name):
                    if st.button(item, key=f"nav_{item}", width="stretch"):
                        st.session_state["active_page"] = item
                        st.rerun()

        if status.get("is_synthetic_funds"):
            src_note = "Synthetic demo data active."
        elif status.get("has_synthetic_sips"):
            src_note = "Real AMFI NAV data. Sample SIP rows are illustrative."
        else:
            src_note = "Real AMFI NAVs, NSE benchmarks & AMFI SIP series."
        st.markdown(
            f"""
            <div style='margin-top:6px;padding:6px 6px 0 6px;border-top:1px solid {TOKENS['rule']};font-size:10.5px;line-height:1.32;color:{TOKENS['muted']};'>
              {src_note}<br/><br/>
              Mutual fund investments are subject to market risks. Read all scheme-related documents carefully.
            </div>
            """,
            unsafe_allow_html=True,
        )


def _on_mobile_nav() -> None:
    st.session_state["active_page"] = st.session_state["bs_mobile_nav_sel"]


def main() -> None:
    """Run the 16-screen Bluestock Streamlit application."""
    inject_theme_css()
    cfg = load_config()
    ver = state.get_data_version(cfg.db_path)
    mver = state.get_market_version(cfg.db_path)
    state.init_session_state(cfg, cfg.db_path, mver)
    status = state.get_pipeline_status(cfg.db_path, ver)

    qp_page = st.query_params.get("page")
    if isinstance(qp_page, list):
        qp_page = qp_page[0] if qp_page else None
    if qp_page and st.session_state.get("_last_qp_page") != qp_page:
        st.session_state["_last_qp_page"] = qp_page
        st.session_state["active_page"] = qp_page

    raw_page = st.session_state.get("active_page", "Executive Dashboard")
    active_page = state.PAGE_ALIASES.get(raw_page, raw_page)
    if active_page not in VIEW_REGISTRY:
        active_page = "Executive Dashboard"
    st.session_state["active_page"] = active_page

    _render_sidebar(active_page, status)
    with st.container(key="bs_mobile_topbar"):
        if st.session_state.get("bs_mobile_nav_sel") != active_page:
            st.session_state["bs_mobile_nav_sel"] = active_page
        st.selectbox(
            "Navigate screen",
            list(VIEW_REGISTRY.keys()),
            key="bs_mobile_nav_sel",
            on_change=_on_mobile_nav,
            label_visibility="collapsed",
        )
    render_stale_banner(status.get("days_stale"), status.get("max_nav_date"))
    VIEW_REGISTRY[active_page](cfg, status)


main()
