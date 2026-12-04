"""Screen 7: Simulator — Monte Carlo scenarios, step-up SIP, inflation adjustment, VaR/CVaR, and drawdowns."""

from __future__ import annotations

import datetime as dt

import numpy as np
import plotly.graph_objects as go
import streamlit as st

from app import state
from app.ui_theme import (
    TOKENS,
    chip_html,
    esc,
    format_currency,
    format_pct,
    plot_fan_chart,
    render_disclosure_footer,
    render_page_header,
)
from bluestock import simulate


def render(cfg, status: dict) -> None:
    """Render Screen 7: Simulator."""
    ss = st.session_state
    ver = state.get_market_version(cfg.db_path)
    cur_style = ss.get("currency_style", "lakh_crore")
    asof_str = status.get("max_nav_date") or ""
    date_label = f"Data as of {dt.date.fromisoformat(asof_str[:10]).strftime('%d %b %Y')}" if asof_str else ""

    h_l, h_r = st.columns([4, 1.3])
    with h_l:
        render_page_header("Simulator", "Monte Carlo wealth scenarios with step-up SIPs, inflation adjustment, and drawdown risk", right_text=date_label)
    with h_r:
        change_open = st.toggle("Change assumptions", value=False, key="sim_toggle_assump")

    fids = list(ss.get("portfolio_fund_ids", []))
    if len(fids) < 2:
        st.info("Build or select a portfolio first so the simulator has fund weights and return history.")
        if st.button("Go to Portfolio builder", type="primary"):
            state.go_to("Portfolio builder")
        render_disclosure_footer(status.get("is_synthetic_funds", False), status.get("has_synthetic_sips", True))
        return

    try:
        opt = state.get_or_run_optimisation(cfg, cfg.db_path, ver, fids)
    except ValueError as exc:
        st.error(str(exc))
        if st.button("Adjust funds in Portfolio builder", key="sim_bad_funds"):
            state.go_to("Portfolio builder")
        render_disclosure_footer(status.get("is_synthetic_funds", False), status.get("has_synthetic_sips", True))
        return

    if change_open:
        with st.container(border=True):
            c1, c2, c3, c4, c5, c6 = st.columns([1.2, 1.2, 1.2, 0.9, 1.3, 0.9])
            with c1:
                v0_def = max(0, min(100_000_000, round(float(ss["sim_v0"]))))
                ss["sim_v0"] = float(st.number_input("Starting value (₹)", 0, 100_000_000, v0_def, step=25000, key="sim_in_v0"))
            with c2:
                sip_def = max(500, min(5_000_000, round(float(ss["sim_sip"]))))
                ss["sim_sip"] = float(st.number_input("Monthly SIP (₹)", 500, 5_000_000, sip_def, step=1000, key="sim_in_sip"))
            with c3:
                goal_def = max(50_000, min(1_000_000_000, round(float(ss["sim_goal"]))))
                ss["sim_goal"] = float(st.number_input("Goal amount (₹)", 50_000, 1_000_000_000, goal_def, step=100_000, key="sim_in_goal"))
            with c4:
                cur_y = max(1, int(ss["sim_months"]) // 12)
                yr_opts = sorted({3, 5, 10, 15, cur_y})
                yrs = st.selectbox("Years", yr_opts, index=yr_opts.index(cur_y), key="sim_in_yrs")
                ss["sim_months"] = yrs * 12
            with c5:
                m_lbl = st.selectbox("Return model", ["Bootstrap (past months)", "Parametric (normal)"], index=0 if ss["sim_method"] == "bootstrap" else 1, key="sim_in_method")
                ss["sim_method"] = "bootstrap" if m_lbl.startswith("Bootstrap") else "parametric"
            with c6:
                st.write("")
                if st.button("New draw", key="sim_new_seed", width="stretch"):
                    ss["sim_seed"] = int(ss["sim_seed"]) + 1

            s1, s2, s3 = st.columns([1.2, 1.2, 1.8])
            with s1:
                step_pct = st.slider("Annual SIP step-up (%)", 0, 20, round(float(ss.get("sim_step_up", 0.0)) * 100), step=1, key="sim_in_step")
                ss["sim_step_up"] = step_pct / 100.0
            with s2:
                infl_pct = st.slider("Inflation assumption (%)", 0, 12, round(float(ss.get("sim_inflation", 0.06)) * 100), step=1, key="sim_in_infl")
                ss["sim_inflation"] = infl_pct / 100.0
            with s3:
                scen_keys = list(simulate.SCENARIO_SPECS.keys())
                cur_scen = ss.get("sim_scenario", "base")
                scen_sel = st.selectbox(
                    "Active market scenario",
                    scen_keys,
                    index=scen_keys.index(cur_scen) if cur_scen in scen_keys else 0,
                    format_func=lambda k: simulate.SCENARIO_SPECS[k]["label"],
                    key="sim_in_scen",
                )
                ss["sim_scenario"] = scen_sel

    v0 = float(ss["sim_v0"])
    sip_amt = float(ss["sim_sip"])
    goal = float(ss["sim_goal"])
    months = int(ss["sim_months"])
    n_paths = int(ss["sim_n_paths"])
    step_up = float(ss.get("sim_step_up", 0.0))
    inflation = float(ss.get("sim_inflation", 0.06))
    scenario = str(ss.get("sim_scenario", "base"))
    yrs = months // 12

    r_mat = opt["monthly_returns"]
    w_tup = tuple(float(x) for x in opt["weights"])
    sim_sum, used_method, warn_msg = state.get_cached_simulation(
        r_mat.tobytes(),
        r_mat.shape,
        w_tup,
        v0,
        sip_amt,
        goal,
        months,
        n_paths,
        int(ss["sim_seed"]),
        ss["sim_method"],
        step_up=step_up,
        scenario=scenario,
        inflation=inflation,
    )
    scen_rows = state.get_cached_scenario_comparison(
        r_mat.tobytes(),
        r_mat.shape,
        w_tup,
        v0,
        sip_amt,
        goal,
        months,
        int(ss["sim_seed"]),
        ss["sim_method"],
        step_up=step_up,
        inflation=inflation,
    )
    ss["last_simulation"] = {"summary": sim_sum, "used_method": used_method, "months": months}

    if warn_msg:
        st.warning(warn_msg)

    left_col, right_col = st.columns([1.65, 1.0], gap="medium")

    with left_col:
        with st.container(border=True):
            th_l, th_r = st.columns([1.2, 1.6])
            with th_l:
                st.markdown("<div class='bs-panel-title'>Portfolio value, month by month</div>", unsafe_allow_html=True)
            with th_r:
                scen_lbl = simulate.SCENARIO_SPECS.get(scenario, {}).get("label", scenario)
                st.markdown(f"<div style='text-align:right;font-size:12px;color:{TOKENS['muted']};'>{esc(scen_lbl)}</div>", unsafe_allow_html=True)
            st.plotly_chart(plot_fan_chart(sim_sum, currency_style=cur_style, height=270), width="stretch", config={"displayModeBar": False}, key="sim_fan_chart")

        with st.container(border=True):
            hl, hr = st.columns([2, 1])
            with hl:
                st.markdown("<div class='bs-panel-title'>Where you could end up</div>", unsafe_allow_html=True)
            with hr:
                st.markdown(f"<div style='text-align:right;font-size:12px;color:{TOKENS['muted']};'>After {yrs} years</div>", unsafe_allow_html=True)

            term = sim_sum["terminal_values"]
            p5_v, p50_v, p95_v = float(sim_sum["p5"][-1]), float(sim_sum["p50"][-1]), float(sim_sum["p95"][-1])
            clipped = term[(term >= np.quantile(term, 0.01)) & (term <= np.quantile(term, 0.99))]
            fig_h = go.Figure(
                data=[
                    go.Histogram(
                        x=clipped,
                        nbinsx=28,
                        marker_color=TOKENS["cobalt_3"],
                        marker_line_color="#FFFFFF",
                        marker_line_width=1,
                    )
                ]
            )
            for xv, lbl in [(p5_v, f"5th {format_currency(p5_v, cur_style).replace('₹', '')}"),
                            (p50_v, f"Median {format_currency(p50_v, cur_style).replace('₹', '')}"),
                            (p95_v, f"95th {format_currency(p95_v, cur_style).replace('₹', '')}")]:
                fig_h.add_vline(x=xv, line_dash="dot", line_color=TOKENS["ink"], line_width=1.4)
                fig_h.add_annotation(x=xv, y=1.02, yref="paper", text=lbl, showarrow=False, font={"size": 11, "color": TOKENS["ink"]}, xanchor="left", xshift=4)
            x_min = float(min(clipped.min(), p5_v)) if len(clipped) else 0.0
            x_max = float(max(clipped.max(), p95_v * 1.05)) if len(clipped) else 1.0
            x_ticks = np.linspace(x_min, x_max, 5)
            x_labels = [format_currency(t, style=cur_style, short=True) for t in x_ticks]
            fig_h.update_layout(
                height=195,
                margin={"l": 24, "r": 24, "t": 28, "b": 30},
                paper_bgcolor="#FFFFFF",
                plot_bgcolor="#FFFFFF",
                showlegend=False,
                yaxis={"visible": False, "fixedrange": True},
                xaxis={
                    "showgrid": False,
                    "linecolor": TOKENS["rule"],
                    "tickmode": "array",
                    "tickvals": x_ticks,
                    "ticktext": x_labels,
                    "fixedrange": True,
                },
            )
            st.plotly_chart(fig_h, width="stretch", config={"displayModeBar": False}, key="sim_hist_chart")

        with st.container(border=True):
            st.markdown("<div class='bs-panel-title'>Market scenario comparison</div>", unsafe_allow_html=True)
            st.markdown(
                f"<div class='bs-panel-sub'>Stress-tested across regimes with identical contributions ({format_currency(sim_sum['invested_total'], cur_style)} total invested). Simulated outcomes are not guarantees.</div>",
                unsafe_allow_html=True,
            )
            stbl = [
                ("<table class='bs-table'><thead><tr>"
                "<th>Scenario</th><th style='text-align:right;'>5th pct</th>"
                "<th style='text-align:right;'>Median (nominal)</th>"
                "<th style='text-align:right;'>Median (today's ₹)</th>"
                "<th style='text-align:right;'>Goal odds</th>"
                "<th style='text-align:right;'>Loss odds</th>"
                "<th style='text-align:right;'>95% worst DD</th>"
                "</tr></thead><tbody>")
            ]
            for sr in scen_rows:
                is_act = sr["scenario"] == scenario
                st_b = f"font-weight:600;color:{TOKENS['cobalt']};" if is_act else ""
                pg_txt = f"{sr['prob_goal'] * 100:.0f}%" if sr.get("prob_goal") is not None else "-"
                stbl.append(
                    f"<tr><td style='{st_b}'>{esc(sr['label'])}</td>"
                    f"<td style='text-align:right;'>{format_currency(sr['p5'], cur_style)}</td>"
                    f"<td style='text-align:right;{st_b}'>{format_currency(sr['median'], cur_style)}</td>"
                    f"<td style='text-align:right;'>{format_currency(sr['real_median'], cur_style)}</td>"
                    f"<td style='text-align:right;'>{pg_txt}</td>"
                    f"<td style='text-align:right;'>{sr['prob_loss'] * 100:.0f}%</td>"
                    f"<td style='text-align:right;color:{TOKENS['loss']};'>{format_pct(sr['max_dd_p95'], 1)}</td></tr>"
                )
            stbl.append("</tbody></table>")
            st.markdown("".join(stbl), unsafe_allow_html=True)

    with right_col:
        with st.container(border=True):
            gl, gr = st.columns([2, 1])
            with gl:
                st.markdown(f"<div class='bs-kpi-label'>Chance of reaching {format_currency(goal, cur_style)}</div>", unsafe_allow_html=True)
            with gr:
                st.markdown(f"<div style='text-align:right;'>{chip_html(scenario.title(), 'tint')}</div>", unsafe_allow_html=True)
            st.markdown(f"<div class='bs-kpi-hero'>{sim_sum['prob_goal'] * 100:.0f}%</div>", unsafe_allow_html=True)
            real_odds = sim_sum.get("prob_real_goal", sim_sum["prob_goal"])
            real_med = sim_sum.get("real_terminal_median", sim_sum["terminal_median"])
            st.markdown(
                f"<div style='font-size:12px;color:{TOKENS['muted']};margin-top:4px;'>"
                f"Real purchasing-power odds ({inflation * 100:.0f}% CPI): <b>{real_odds * 100:.0f}%</b> · Real median: <b>{format_currency(real_med, cur_style)}</b>.</div>",
                unsafe_allow_html=True,
            )

        with st.container(border=True):
            st.markdown(f"<div class='bs-panel-title'>Outcomes & downside after {yrs} years</div>", unsafe_allow_html=True)
            var_val = float(sim_sum["var95"])
            cvar_val = float(sim_sum["cvar95"])
            if var_val <= 0 and cvar_val <= 0:
                risk_label = "95% VaR / CVaR (vs invested)"
                risk_txt = f"+{format_currency(abs(var_val), cur_style)} · +{format_currency(abs(cvar_val), cur_style)} surplus"
                risk_col = TOKENS["gain"]
            else:
                risk_label = "95% VaR / CVaR (shortfall)"
                risk_txt = f"{format_currency(var_val, cur_style)} · {format_currency(cvar_val, cur_style)}"
                risk_col = TOKENS["ink"]
            out_html = f"""
            <table class='bs-table' style='margin-top:4px;'>
              <tr><td style='color:{TOKENS['muted']};'>Good market (95th)</td><td style='text-align:right;font-weight:600;'>{format_currency(float(sim_sum['p95'][-1]), cur_style)}</td></tr>
              <tr><td style='color:{TOKENS['muted']};'>Typical (median)</td><td style='text-align:right;font-weight:600;'>{format_currency(float(sim_sum['p50'][-1]), cur_style)}</td></tr>
              <tr><td style='color:{TOKENS['muted']};'>Poor market (5th)</td><td style='text-align:right;font-weight:600;'>{format_currency(float(sim_sum['p5'][-1]), cur_style)}</td></tr>
              <tr><td style='color:{TOKENS['muted']};'>{risk_label}</td><td style='text-align:right;font-weight:600;color:{risk_col};'>{risk_txt}</td></tr>
              <tr><td style='color:{TOKENS['muted']};'>Median / 95% worst drawdown</td><td style='text-align:right;font-weight:600;color:{TOKENS['loss']};'>{format_pct(sim_sum['max_dd_median'], 1)} / {format_pct(sim_sum.get('max_dd_p95', sim_sum['max_dd_median']), 1)}</td></tr>
              <tr><td style='color:{TOKENS['muted']};'>Finish below invested · 20%+ fall</td><td style='text-align:right;font-weight:600;'>{sim_sum.get('prob_loss', 0) * 100:.1f}% · {sim_sum.get('prob_dd_20', 0) * 100:.0f}%</td></tr>
            </table>
            """
            st.markdown(out_html, unsafe_allow_html=True)

        with st.container(border=True):
            st.markdown("<div class='bs-panel-title'>Conventions & assumptions</div>", unsafe_allow_html=True)
            model_txt = "Past monthly returns, resampled" if used_method == "bootstrap" else "Parametric multivariate normal"
            st.markdown(
                f"<table class='bs-table' style='margin-top:4px;'>"
                f"<tr><td style='color:{TOKENS['muted']};'>Starting / SIP / Step-up</td><td style='text-align:right;font-weight:600;'>{format_currency(v0, cur_style)} · {format_currency(sip_amt, short=False)} · +{step_up * 100:.0f}%/yr</td></tr>"
                f"<tr><td style='color:{TOKENS['muted']};'>Total contributed</td><td style='text-align:right;font-weight:600;'>{format_currency(sim_sum['invested_total'], cur_style)}</td></tr>"
                f"<tr><td style='color:{TOKENS['muted']};'>Paths / Return model</td><td style='text-align:right;font-weight:600;'>{n_paths:,} · {model_txt}</td></tr>"
                f"</table>"
                f"<div style='font-size:11.5px;color:{TOKENS['muted']};margin-top:8px;'>"
                "Timing: SIP added at start of each month (`(V_t + SIP_t) * (1 + r_t)`). Real values deflate nominal wealth by CPI annually. "
                "Simulations project historical volatility distributions and are not guaranteed future returns.</div>",
                unsafe_allow_html=True,
            )
            if st.button("Adjust goal in SIP planner", key="sim_to_sip", width="stretch"):
                ss["sp_goal"] = max(100_000, min(500_000_000, int(round(goal / 100_000) * 100_000)))
                ss["sp_years"] = max(1, min(30, int(yrs)))
                state.go_to("SIP planner")

    render_disclosure_footer(status.get("is_synthetic_funds", False), status.get("has_synthetic_sips", True))
