"""Screen 12: Settings and disclosures — calculation defaults, data sources, and compliance text."""

from __future__ import annotations

import datetime as dt

import streamlit as st

from app.ui_theme import (
    DISCLOSURE_TEXT,
    TOKENS,
    render_disclosure_footer,
    render_page_header,
)


def render(cfg, status: dict) -> None:
    """Render Screen 12: Settings."""
    ss = st.session_state
    asof_str = status.get("max_nav_date") or ""
    date_label = f"Data as of {dt.date.fromisoformat(asof_str[:10]).strftime('%d %b %Y')}" if asof_str else ""
    render_page_header("Application Settings", "Defaults for calculations, data provenance, and compliance disclosures", right_text=date_label)

    left_col, right_col = st.columns([1.05, 1.0], gap="medium")

    with left_col, st.container(border=True):
            st.markdown("<div class='bs-panel-title'>Calculation defaults</div>", unsafe_allow_html=True)
            rf_val = st.number_input("Risk-free rate (% a year)", 2.0, 12.0, float(ss["risk_free_rate"]) * 100.0, step=0.25, key="set_rf")
            ss["risk_free_rate"] = rf_val / 100.0

            lb_lbl = st.segmented_control(
                "Default look-back",
                ["3 years", "5 years", "10 years"],
                default=f"{ss.get('builder_lookback_y', 5)} years",
                key="set_lb",
            ) or "5 years"
            ss["builder_lookback_y"] = int(lb_lbl.split()[0])

            paths_opt = st.selectbox("Simulated paths", [5000, 10000, 20000], index=[5000, 10000, 20000].index(int(ss.get("sim_n_paths", 10000))) if int(ss.get("sim_n_paths", 10000)) in [5000, 10000, 20000] else 1, format_func=lambda x: f"{x:,}", key="set_paths")
            ss["sim_n_paths"] = int(paths_opt)

            cur_lbl = st.segmented_control(
                "Currency and number style",
                ["₹ lakh and crore", "₹ millions"],
                default="₹ lakh and crore" if ss.get("currency_style", "lakh_crore") == "lakh_crore" else "₹ millions",
                key="set_cur",
            ) or "₹ lakh and crore"
            ss["currency_style"] = "lakh_crore" if "lakh" in cur_lbl else "millions"

            ss["direct_first"] = st.toggle("Show direct plans first (Direct plans have lower costs.)", value=bool(ss.get("direct_first", True)), key="set_dir")
            ss["warn_short_history"] = st.toggle("Warn when a fund has under 3 years of history", value=bool(ss.get("warn_short_history", True)), key="set_short")

    with right_col:
        with st.container(border=True):
            st.markdown("<div class='bs-panel-title'>Data sources</div>", unsafe_allow_html=True)
            nav_src = "Synthetic demo series" if status.get("is_synthetic_funds") else "AMFI NAVAll.txt + MFAPI historical"
            if status.get("has_synthetic_sips"):
                sip_src = "Sample ledger on historical NAVs (synthetic)"
            elif status.get("counts", {}).get("SIP records", 0) > 0:
                sip_src = "Imported real investor SIP ledger (CSV)"
            else:
                sip_src = "Official AMFI industry SIP series · Investor CSV optional"
            dt_fmt = dt.date.fromisoformat(asof_str[:10]).strftime("%d %b %Y") if asof_str else "-"
            st.markdown(
                f"<table class='bs-table' style='margin-top:4px;'>"
                f"<tr><td style='color:{TOKENS['muted']};'>Daily NAV</td><td style='text-align:right;font-weight:500;'>{nav_src}</td></tr>"
                f"<tr><td style='color:{TOKENS['muted']};'>Fund details</td><td style='text-align:right;font-weight:500;'>AMFI Scheme Master, AAUM & SEBI TER</td></tr>"
                f"<tr><td style='color:{TOKENS['muted']};'>SIP records</td><td style='text-align:right;font-weight:500;'>{sip_src}</td></tr>"
                f"<tr><td style='color:{TOKENS['muted']};'>Last full refresh</td><td style='text-align:right;font-weight:600;'>{dt_fmt}</td></tr>"
                f"</table>",
                unsafe_allow_html=True,
            )

        with st.container(border=True):
            st.markdown("<div class='bs-panel-title'>What this app is, and is not</div>", unsafe_allow_html=True)
            st.markdown(
                f"<p style='font-size:13px;color:{TOKENS['ink']};line-height:1.5;margin-top:6px;'>"
                "Bluestock is a research and learning tool. It scores funds using past data and shows ranges, not promises. "
                "It does not place orders, integrate with brokers, or give personalised investment advice, and is not a substitute for a SEBI-registered adviser.</p>"
                f"<p style='font-size:13px;color:{TOKENS['ink']};line-height:1.5;'>{DISCLOSURE_TEXT}</p>",
                unsafe_allow_html=True,
            )
            with st.expander("View full disclosures and methodological limits"):
                st.markdown(
                    "- **Validation & empirical accuracy:** Walk-forward out-of-sample metrics on **Model Performance** and **ML Prediction Center** show measured accuracy on held-out time blocks with horizon-matched embargoes (`h12` through `h60`), rather than synthetic benchmarks.\n"
                    "- **Known modelling limits:** Ongoing scheme TER is already deducted in daily AMFI NAVs and exit-load turnover impact is estimated diagnostically; capital gains taxes and distributor stamp duties are not modelled. Historical covariance estimates tighten during equity sell-offs, and Monte Carlo bootstrap resamples observed historical regimes.\n"
                    "- **Privacy:** No API keys, broker credentials, or personal investor identity are stored in tracked code or seeded databases."
                )

    render_disclosure_footer(status.get("is_synthetic_funds", False), status.get("has_synthetic_sips", True))
