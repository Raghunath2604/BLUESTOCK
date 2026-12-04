"""Screen 12: Portfolio stress testing — macro shocks, underwater drawdowns, and crisis regimes."""

from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app import state
from app.ui_theme import (
    TOKENS,
    chip_html,
    esc,
    format_currency,
    format_pct,
    format_scheme_name,
    render_disclosure_footer,
    render_page_header,
)
from bluestock import data


def render(cfg, status: dict) -> None:
    """Render Screen 12: Portfolio Stress Testing."""
    ss = st.session_state
    ver = state.get_market_version(cfg.db_path)
    cur_style = ss.get("currency_style", "lakh_crore")
    asof_str = status.get("max_nav_date") or ""
    date_label = f"Data as of {dt.date.fromisoformat(asof_str[:10]).strftime('%d %b %Y')}" if asof_str else ""
    render_page_header("Portfolio Stress Testing", "How the portfolio behaves in market sell-offs, historical drawdowns, and tail regimes", right_text=date_label)

    fids = list(ss.get("portfolio_fund_ids", []))
    if len(fids) < 2:
        st.info("Build or select at least two funds in Portfolio Builder to run stress tests.")
        if st.button("Open Portfolio Builder", type="primary", key="st_to_pb"):
            state.go_to("Portfolio Builder")
        render_disclosure_footer(status.get("is_synthetic_funds", False), status.get("has_synthetic_sips", True))
        return

    try:
        opt = state.get_or_run_optimisation(cfg, cfg.db_path, ver, fids)
    except ValueError as exc:
        st.error(str(exc))
        render_disclosure_footer(status.get("is_synthetic_funds", False), status.get("has_synthetic_sips", True))
        return

    ordered_fids = opt.get("fund_ids", fids)
    screener = state.get_screener_df(cfg.db_path, ver, 36)
    id_to_name = screener.set_index("fund_id")["scheme_name"].to_dict() if not screener.empty else {}
    names = [id_to_name.get(i, f"Fund {i}") for i in ordered_fids]
    nav = state.get_nav_matrix(cfg.db_path, ver)
    bm = state.get_benchmark_matrix(cfg.db_path, ver)

    w_opt = np.asarray(opt["weights"], dtype=float)
    r_df = None
    if not nav.empty:
        r_df = data.monthly_returns(nav, ordered_fids).tail(int(ss.get("builder_lookback_y", 5)) * 12).dropna()
        data_ret = r_df.values
    else:
        data_ret = opt["monthly_returns"]

    bm_comp = opt.get("benchmark_comp")
    beta_val = float(bm_comp["beta"]) if bm_comp and bm_comp.get("beta") is not None else 1.0
    v0 = float(ss.get("sim_v0", 840000.0))

    with st.container(border=True):
        s_l, s_r = st.columns([1.4, 2.2])
        with s_l:
            shock_pct = st.slider("Hypothetical market shock (%)", -40, 25, -20, step=5, format="%d%%", key="st_custom_shock")
        est_port_shock = max(-0.95, (shock_pct / 100.0) * beta_val)
        rupee_delta = v0 * est_port_shock
        with s_r:
            k1, k2, k3 = st.columns(3)
            with k1:
                col_s = TOKENS["gain"] if est_port_shock >= 0 else TOKENS["loss"]
                st.markdown(
                    f"<div class='bs-kpi-label'>Estimated portfolio move</div>"
                    f"<div class='bs-kpi-value' style='font-size:24px;color:{col_s};'>{format_pct(est_port_shock, 1, signed=True)}</div>",
                    unsafe_allow_html=True,
                )
            with k2:
                st.markdown(
                    f"<div class='bs-kpi-label'>Impact on {format_currency(v0, cur_style)}</div>"
                    f"<div class='bs-kpi-value' style='font-size:24px;color:{col_s};'>{format_currency(rupee_delta, cur_style, signed=True)}</div>",
                    unsafe_allow_html=True,
                )
            with k3:
                st.markdown(
                    f"<div class='bs-kpi-label'>Portfolio beta</div>"
                    f"<div class='bs-kpi-value' style='font-size:24px;'>{beta_val:.2f}</div>",
                    unsafe_allow_html=True,
                )

    col_l, col_r = st.columns([1.45, 1.0], gap="medium")

    with col_l:
        with st.container(border=True):
            st.markdown("<div class='bs-panel-title'>Historical underwater drawdown path</div>", unsafe_allow_html=True)
            if r_df is not None and not r_df.empty:
                port_r = pd.Series(data_ret @ w_opt, index=r_df.index)
                wealth = (1.0 + port_r).cumprod()
                dd_p = (wealth / wealth.cummax() - 1.0) * 100.0
                fig_dd = go.Figure()
                fig_dd.add_trace(
                    go.Scatter(
                        x=dd_p.index,
                        y=dd_p.to_numpy(dtype=float),
                        mode="lines",
                        fill="tozeroy",
                        fillcolor="rgba(181, 69, 58, 0.14)",
                        line={"color": TOKENS["loss"], "width": 2.0},
                        name="Suggested portfolio",
                    )
                )
                if not bm.empty and "NIFTY 500" in bm.columns:
                    b_s = bm["NIFTY 500"].dropna()
                    b_me = b_s.groupby(b_s.index.to_period("M")).tail(1).pct_change().dropna()
                    b_aligned = b_me.reindex(r_df.index).dropna()
                    if len(b_aligned) >= 6:
                        bw = (1.0 + b_aligned).cumprod()
                        dd_b = (bw / bw.cummax() - 1.0) * 100.0
                        fig_dd.add_trace(
                            go.Scatter(
                                x=dd_b.index,
                                y=dd_b.to_numpy(dtype=float),
                                mode="lines",
                                line={"color": TOKENS["muted"], "width": 1.3, "dash": "dot"},
                                name="NIFTY 500",
                            )
                        )
                fig_dd.update_layout(
                    height=245,
                    margin={"l": 44, "r": 14, "t": 10, "b": 28},
                    paper_bgcolor="#FFFFFF",
                    plot_bgcolor="#FFFFFF",
                    legend={"orientation": "h", "y": -0.18, "x": 0},
                    yaxis={"ticksuffix": "%", "gridcolor": "#EDF1F7", "fixedrange": True},
                    xaxis={"showgrid": False, "linecolor": TOKENS["rule"], "fixedrange": True},
                    font={"family": "Source Sans Pro, sans-serif", "size": 11, "color": TOKENS["muted"]},
                )
                st.plotly_chart(fig_dd, width="stretch", config={"displayModeBar": False}, key="st_underwater_chart")

        with st.container(border=True):
            st.markdown("<div class='bs-panel-title'>Macro shock & historical crisis sensitivity</div>", unsafe_allow_html=True)
            exp_p = state.build_portfolio_explanation_for_ui(w_opt, names, opt.get("categories"), opt)
            stress = exp_p.get("stress_tests") or []
            stbl = ["<table class='bs-table'><thead><tr><th>Regime / Episode</th><th>Basis</th><th style='text-align:right;'>Return</th></tr></thead><tbody>"]
            for sr in stress:
                ev = float(sr["estimated_return"])
                col_r2 = TOKENS["gain"] if ev >= 0 else TOKENS["loss"]
                stbl.append(
                    f"<tr><td style='font-weight:500;'>{esc(sr['regime'])}</td>"
                    f"<td style='color:{TOKENS['muted']};font-size:11.5px;'>{esc(sr['note'])}</td>"
                    f"<td style='text-align:right;font-weight:600;color:{col_r2};'>{format_pct(ev, 1, signed=True)}</td></tr>"
                )
            stbl.append("</tbody></table>")
            st.markdown("".join(stbl), unsafe_allow_html=True)

    with col_r:
        with st.container(border=True):
            st.markdown("<div class='bs-panel-title'>Monte Carlo tail & crash stress</div>", unsafe_allow_html=True)
            scen_rows = state.get_cached_scenario_comparison(
                opt["monthly_returns"].tobytes(),
                opt["monthly_returns"].shape,
                tuple(float(x) for x in w_opt),
                v0,
                float(ss.get("sim_sip", 15000.0)),
                float(ss.get("sim_goal", 2000000.0)),
                int(ss.get("sim_months", 60)),
                int(ss.get("sim_seed", 42)),
                str(ss.get("sim_method", "bootstrap")),
                step_up=float(ss.get("sim_step_up", 0.0)),
                inflation=float(ss.get("sim_inflation", 0.06)),
            )
            mtbl = ["<table class='bs-table'><thead><tr><th>Regime</th><th style='text-align:right;'>Median</th><th style='text-align:right;'>5th pct</th><th style='text-align:right;'>95% DD</th></tr></thead><tbody>"]
            for sr in scen_rows:
                mtbl.append(
                    f"<tr><td style='font-weight:500;'>{esc(sr['scenario'].title())}</td>"
                    f"<td style='text-align:right;'>{format_currency(sr['median'], cur_style)}</td>"
                    f"<td style='text-align:right;'>{format_currency(sr['p5'], cur_style)}</td>"
                    f"<td style='text-align:right;color:{TOKENS['loss']};'>{format_pct(sr['max_dd_p95'], 1)}</td></tr>"
                )
            mtbl.append("</tbody></table>")
            st.markdown("".join(mtbl), unsafe_allow_html=True)

        with st.container(border=True):
            st.markdown("<div class='bs-panel-title'>Holdings risk contribution & stress caveats</div>", unsafe_allow_html=True)
            rc = (opt.get("diversification") or {}).get("risk_contributions") or list(w_opt)
            for nm, w_i, r_i in sorted(zip(names, w_opt, rc), key=lambda x: -x[2]):
                st.markdown(
                    f"<div style='font-size:12px;margin-top:6px;'>{chip_html(f'{float(r_i) * 100:.0f}% risk', 'tint')} "
                    f"<b>{esc(format_scheme_name(nm, max_len=30))}</b> "
                    f"<span style='color:{TOKENS['muted']};'>({float(w_i) * 100:.0f}% weight)</span></div>",
                    unsafe_allow_html=True,
                )
            st.markdown(
                f"<div style='font-size:11.5px;color:{TOKENS['muted']};margin-top:10px;'>"
                "Linear beta shocks approximate first-order equity moves; correlations can converge toward 1.0 during liquidity crunches.</div>",
                unsafe_allow_html=True,
            )

    render_disclosure_footer(status.get("is_synthetic_funds", False), status.get("has_synthetic_sips", True))
