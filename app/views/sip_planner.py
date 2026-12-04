"""Screen 8: SIP planner — reverse goal-to-SIP calculation with step-up, corpus headstart, and inflation."""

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
    render_page_header("SIP planner", "Target-based step-up SIP calculation with inflation & starting-corpus support", right_text=date_label)

    left_col, right_col = st.columns([1.0, 2.0], gap="medium")

    with left_col, st.container(border=True):
            st.markdown("<div class='bs-panel-title'>Your goal</div>", unsafe_allow_html=True)
            ss.setdefault("sp_goal", 20000000)
            ss.setdefault("sp_years", 15)
            ss.setdefault("sp_v0", 0)
            goal = float(st.number_input("Target amount (₹)", min_value=100000, max_value=500000000, step=100000, key="sp_goal"))
            st.caption(f"₹{format_indian_int(goal)}")
            v0_cur = float(st.number_input("Existing starting corpus (₹)", min_value=0, max_value=100000000, step=50000, key="sp_v0"))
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
            infl_pct = int(st.slider("Annual inflation rate", 0, 12, 6, format="%d%%", key="sp_infl"))
            infl_rate = infl_pct / 100.0
            goal_in_real = st.toggle("Target is in today's purchasing power", value=False, key="sp_real_goal")

            req_step = sip.required_sip(
                goal,
                ann_rate,
                years,
                step_up=step_up,
                v0=v0_cur,
                inflation=infl_rate,
                goal_in_today_money=goal_in_real,
            )
            req_flat = sip.required_sip(
                goal,
                ann_rate,
                years,
                step_up=0.0,
                v0=v0_cur,
                inflation=infl_rate,
                goal_in_today_money=goal_in_real,
            )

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
        sched = sip.sip_yearly_schedule(req_step, ann_rate, years, step_up=step_up, v0=v0_cur, inflation=infl_rate)
        yrs_list = sched["year"].tolist()
        invested_yr = sched["invested"].tolist()
        earnings_yr = sched["earnings"].tolist()
        total_yr = sched["nominal_value"].tolist()
        real_yr = sched["real_value"].tolist()

        with st.container(border=True):
            hl, hr = st.columns([1.2, 1.8])
            with hl:
                st.markdown("<div class='bs-panel-title'>How the money builds up</div>", unsafe_allow_html=True)
            with hr:
                st.markdown(f"<div style='text-align:right;font-size:12px;color:{TOKENS['muted']};'>Light blue: principal contributed. Dark blue: compounded earnings.</div>", unsafe_allow_html=True)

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

            rows_html = [
                ("<table class='bs-table'><thead><tr><th>After</th>"
                "<th style='text-align:right;'>Put in</th><th style='text-align:right;'>Earnings</th>"
                "<th style='text-align:right;'>Nominal value</th>"
                f"<th style='text-align:right;'>Today's ₹ ({infl_pct}% CPI)</th>"
                "</tr></thead><tbody>")
            ]
            for m in milestones:
                idx = m - 1
                rows_html.append(
                    f"<tr><td style='font-weight:500;'>{m} years</td>"
                    f"<td style='text-align:right;'>{format_currency(invested_yr[idx], cur_style)}</td>"
                    f"<td style='text-align:right;color:{TOKENS['gain']};font-weight:600;'>{format_currency(earnings_yr[idx], cur_style)}</td>"
                    f"<td style='text-align:right;font-weight:600;'>{format_currency(total_yr[idx], cur_style)}</td>"
                    f"<td style='text-align:right;color:{TOKENS['muted']};'>{format_currency(real_yr[idx], cur_style)}</td></tr>"
                )
            rows_html.append("</tbody></table>")
            st.markdown("".join(rows_html), unsafe_allow_html=True)

            f_l, f_r = st.columns([3, 1.2])
            with f_l:
                st.markdown(
                    f"<div style='font-size:12px;color:{TOKENS['muted']};margin-top:8px;'>"
                    "Assumes start-of-month contributions compounded at effective monthly rate (1+r)^(1/12)-1. Real returns fluctuate year to year and are not guaranteed.</div>",
                    unsafe_allow_html=True,
                )
            with f_r:
                if st.button("Open Simulator", key="sp_to_sim", width="stretch"):
                    nom_goal = goal * ((1.0 + infl_rate) ** years) if goal_in_real else goal
                    ss["sim_v0"] = float(v0_cur)
                    ss["sim_sip"] = max(500.0, float(round(req_step, -2)))
                    ss["sim_goal"] = float(nom_goal)
                    ss["sim_months"] = int(years) * 12
                    ss["sim_step_up"] = float(step_up)
                    ss["sim_inflation"] = float(infl_rate)
                    state.go_to("Simulator")

    render_disclosure_footer(status.get("is_synthetic_funds", False), status.get("has_synthetic_sips", True))
