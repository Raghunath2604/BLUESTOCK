"""Screen 8: SIP planner — reverse goal-to-SIP calculation with step-up and wealth breakdown."""

from __future__ import annotations

import datetime as dt

import numpy as np
import plotly.graph_objects as go
import streamlit as st

from app import state
from app.ui_theme import (
    TOKENS,
    format_currency,
    format_indian_int,
    render_disclosure_footer,
    render_page_header,
)
from bluestock import sip


def render(cfg, status: dict) -> None:
    """Render Screen 8: SIP planner."""
    ss = st.session_state
    cur_style = ss.get("currency_style", "lakh_crore")
    asof_str = status.get("max_nav_date") or ""
    date_label = f"Data as of {dt.date.fromisoformat(asof_str[:10]).strftime('%d %b %Y')}" if asof_str else ""
    render_page_header("SIP planner", "Work backwards from a goal to a monthly amount", right_text=date_label)

    left_col, right_col = st.columns([1.0, 2.0], gap="medium")

    with left_col, st.container(border=True):
            st.markdown("<div class='bs-panel-title'>Your goal</div>", unsafe_allow_html=True)
            ss.setdefault("sp_goal", 20000000)
            ss.setdefault("sp_years", 15)
            goal = float(st.number_input("Target amount (₹)", min_value=100000, max_value=500000000, step=100000, key="sp_goal"))
            st.caption(f"₹{format_indian_int(goal)}")
            years = int(st.slider("Years to invest", min_value=1, max_value=30, format="%d years", key="sp_years"))
            ret_opt = st.segmented_control(
                "Expected return a year",
                ["Cautious 9%", "Model 12%", "Bold 14%"],
                default="Model 12%",
                key="sp_ret_ctrl",
            ) or "Model 12%"
            ann_rate = {"Cautious 9%": 0.09, "Model 12%": 0.12, "Bold 14%": 0.14}[ret_opt]
            step_pct = int(st.slider("Raise the SIP every year by", 0, 20, 5, format="%d%%", key="sp_step"))
            step_up = step_pct / 100.0

            req_step = sip.required_sip(goal, ann_rate, years, step_up=step_up, v0=0.0)
            req_flat = sip.required_sip(goal, ann_rate, years, step_up=0.0, v0=0.0)

            st.markdown("<div style='border-top:1px solid #DCE1EB;margin:14px 0 12px 0;'></div>", unsafe_allow_html=True)
            st.markdown("<div class='bs-kpi-label'>Monthly SIP needed</div>", unsafe_allow_html=True)
            st.markdown(f"<div class='bs-kpi-hero'>₹{format_indian_int(round(req_step, -2))}</div>", unsafe_allow_html=True)
            if step_pct > 0:
                st.markdown(
                    f"<div style='font-size:12.5px;color:{TOKENS['muted']};margin-top:6px;'>"
                    f"Without yearly increases you would need about ₹{format_indian_int(round(req_flat, -2))} a month.</div>",
                    unsafe_allow_html=True,
                )

    with right_col:
        # Compute yearly principal vs earnings breakdown
        yrs_list = list(range(1, years + 1))
        invested_yr = []
        earnings_yr = []
        total_yr = []
        cum_put = 0.0
        for y in yrs_list:
            cum_put += 12.0 * req_step * ((1.0 + step_up) ** (y - 1))
            fv_y = sip.future_value(req_step, ann_rate, y, step_up=step_up, v0=0.0)
            invested_yr.append(cum_put)
            total_yr.append(fv_y)
            earnings_yr.append(max(0.0, fv_y - cum_put))

        with st.container(border=True):
            hl, hr = st.columns([1.2, 1.8])
            with hl:
                st.markdown("<div class='bs-panel-title'>How the money builds up</div>", unsafe_allow_html=True)
            with hr:
                st.markdown(f"<div style='text-align:right;font-size:12px;color:{TOKENS['muted']};'>Light blue: what you put in. Dark blue: what it earns.</div>", unsafe_allow_html=True)

            max_tot = max(total_yr) if total_yr else 1.0
            y_ticks = np.linspace(0.0, max_tot * 1.05, 5)
            y_labels = [format_currency(v, style=cur_style, short=True) for v in y_ticks]
            fig = go.Figure(
                data=[
                    go.Bar(name="What you put in", x=yrs_list, y=invested_yr, marker_color="#B8C9EE"),
                    go.Bar(name="What it earns", x=yrs_list, y=earnings_yr, marker_color=TOKENS["cobalt"]),
                ]
            )
            fig.update_layout(
                barmode="stack",
                height=255,
                margin={"l": 56, "r": 14, "t": 12, "b": 28},
                paper_bgcolor="#FFFFFF",
                plot_bgcolor="#FFFFFF",
                showlegend=False,
                font={"family": "Source Sans Pro, sans-serif", "size": 11.5, "color": TOKENS["muted"]},
                xaxis={"showgrid": False, "linecolor": TOKENS["rule"], "fixedrange": True},
                yaxis={
                    "gridcolor": "#EDF1F7",
                    "zeroline": False,
                    "tickmode": "array",
                    "tickvals": y_ticks,
                    "ticktext": y_labels,
                    "fixedrange": True,
                },
            )
            st.plotly_chart(fig, width="stretch", config={"displayModeBar": False}, key="sp_bar_chart")

        with st.container(border=True):
            milestones = [y for y in (5, 10, 15, 20, 25, 30) if y <= years]
            if years not in milestones:
                milestones.append(years)
            milestones = milestones[:4]

            rows_html = ["<table class='bs-table'><thead><tr><th>After</th><th style='text-align:right;'>You have put in</th><th style='text-align:right;'>Earnings</th><th style='text-align:right;'>Total value</th></tr></thead><tbody>"]
            for m in milestones:
                idx = m - 1
                rows_html.append(
                    f"<tr><td style='font-weight:500;'>{m} years</td>"
                    f"<td style='text-align:right;'>{format_currency(invested_yr[idx], cur_style)}</td>"
                    f"<td style='text-align:right;color:{TOKENS['gain']};font-weight:600;'>{format_currency(earnings_yr[idx], cur_style)}</td>"
                    f"<td style='text-align:right;font-weight:600;'>{format_currency(total_yr[idx], cur_style)}</td></tr>"
                )
            rows_html.append("</tbody></table>")
            st.markdown("".join(rows_html), unsafe_allow_html=True)

            f_l, f_r = st.columns([3, 1.2])
            with f_l:
                st.markdown(
                    f"<div style='font-size:12px;color:{TOKENS['muted']};margin-top:8px;'>"
                    "Projection assumes a steady return. Real returns vary year to year; see the Simulator for a range.</div>",
                    unsafe_allow_html=True,
                )
            with f_r:
                if st.button("Open Simulator", key="sp_to_sim", width="stretch"):
                    ss["sim_sip"] = float(round(req_step, -2))
                    ss["sim_goal"] = float(goal)
                    ss["sim_months"] = int(years) * 12
                    state.go_to("Simulator")

    render_disclosure_footer(status.get("is_synthetic_funds", False), status.get("has_synthetic_sips", True))
