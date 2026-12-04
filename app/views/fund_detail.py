"""Screen 3: Fund detail — NAV vs benchmark, headline metrics, model drivers, and recent SIPs."""

from __future__ import annotations

import datetime as dt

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
    plot_rebased_comparison,
    render_disclosure_footer,
    render_page_header,
)
from bluestock import metrics, sip


def render(cfg, status: dict) -> None:
    """Render Screen 3: Fund detail."""
    ss = st.session_state
    ver = state.get_market_version(cfg.db_path)
    sip_ver = state.get_sip_version(cfg.db_path)
    h_m = int(ss.get("picks_horizon", 36))
    screener = state.get_screener_df(cfg.db_path, ver, h_m)
    if screener.empty:
        st.warning("No funds available yet.")
        render_disclosure_footer(status.get("is_synthetic_funds", False), status.get("has_synthetic_sips", True))
        return

    fid = ss.get("selected_fund_id") or int(screener.iloc[0]["fund_id"])
    scheme_map = {
        f"{r['scheme_name']} ({r['category'] or '-'} · {r['plan'] or '-'})": int(r["fund_id"])
        for _, r in screener.iterrows()
    }
    rev_scheme_map = {v: k for k, v in scheme_map.items()}
    if int(fid) not in rev_scheme_map:
        fid = int(screener.iloc[0]["fund_id"])

    sel_lbl = st.selectbox(
        "Inspect scheme",
        list(scheme_map.keys()),
        index=list(scheme_map.keys()).index(rev_scheme_map[int(fid)]),
        label_visibility="collapsed",
        key="fd_scheme_sel",
    )
    fid = scheme_map[sel_lbl]
    ss["selected_fund_id"] = fid

    match = screener[screener["fund_id"] == int(fid)]
    row = match.iloc[0] if not match.empty else screener.iloc[0]
    fid = int(row["fund_id"])

    launch_yr = str(row.get("launch_date") or "")[:4] or "Unknown"
    bm_name = str(row.get("benchmark") or "NIFTY 500")
    sub = f"Fund Risk Analysis · {row['category'] or 'Uncategorised'}, {row['plan'] or 'Growth'} plan, launched {launch_yr}. Benchmark: {bm_name}"

    h_l, h_b1, h_b2 = st.columns([3.8, 1.0, 1.1])
    with h_l:
        render_page_header(str(row["scheme_name"]), sub)
    with h_b1:
        if st.button("Back to Explorer", key="fd_back", width="stretch"):
            state.go_to("Mutual Fund Explorer")
    with h_b2:
        if st.button("Add to Portfolio", type="primary", key="fd_add", width="stretch"):
            cur = list(ss.get("portfolio_fund_ids", []))
            if fid not in cur:
                if len(cur) >= 8:
                    st.warning("Portfolio holds at most 8 funds. Remove one in Portfolio Builder first.")
                else:
                    cur.append(fid)
                    ss["portfolio_fund_ids"] = cur
            state.go_to("Portfolio Builder")

    nav = state.get_nav_matrix(cfg.db_path, ver)
    bm = state.get_benchmark_matrix(cfg.db_path, ver)
    sips = state.get_sip_records(cfg.db_path, sip_ver, fund_id=fid)

    left_col, right_col = st.columns([1.65, 1.0], gap="medium")

    with left_col:
        with st.container(border=True):
            period = st.segmented_control(
                "Period",
                ["1 month", "6 months", "1 year", "3 years", "5 years", "Since launch"],
                default="3 years",
                label_visibility="collapsed",
                key="fd_period",
            ) or "3 years"
            months_map = {"1 month": 1, "6 months": 6, "1 year": 12, "3 years": 36, "5 years": 60, "Since launch": None}
            full_f_ser = nav[fid].dropna() if fid in nav.columns else pd.Series(dtype=float)
            f_ser = metrics.slice_calendar_window(full_f_ser, months=months_map[period])
            b_ser = bm[bm_name].dropna() if not bm.empty and bm_name in bm.columns else None
            st.plotly_chart(plot_rebased_comparison(f_ser, b_ser, str(row["scheme_name"]), bm_name, height=240), width="stretch", config={"displayModeBar": False}, key="fd_nav_chart")

            rf_val = float(ss.get("risk_free_rate", cfg.risk_free_rate))
            risk_sum = metrics.fund_risk_summary(full_f_ser, b_ser, rf=rf_val)
            bm_ret_3y = risk_sum.get("bm_ret_3y")
            k1, k2, k3, k4 = st.columns(4)
            r3 = risk_sum.get("ret_3y") if risk_sum.get("ret_3y") is not None else row.get("ret_3y_ann")
            r3_col = TOKENS["gain"] if pd.notna(r3) and r3 >= 0 else TOKENS["loss"]
            with k1:
                st.markdown(f"<div class='bs-kpi-label'>3-year CAGR</div><div class='bs-kpi-value' style='font-size:24px;color:{r3_col};'>{format_pct(r3, 1)}</div>", unsafe_allow_html=True)
            with k2:
                st.markdown(f"<div class='bs-kpi-label'>Benchmark CAGR</div><div class='bs-kpi-value' style='font-size:24px;color:{TOKENS['ink']};'>{format_pct(bm_ret_3y, 1)}</div>", unsafe_allow_html=True)
            with k3:
                wf5 = risk_sum.get("max_dd_5y") if risk_sum.get("max_dd_5y") is not None else row.get("worst_fall_5y")
                st.markdown(f"<div class='bs-kpi-label'>Worst fall (5y)</div><div class='bs-kpi-value' style='font-size:24px;color:{TOKENS['loss']};'>{format_pct(wf5, 1, signed=True)}</div>", unsafe_allow_html=True)
            with k4:
                sh_val = risk_sum.get("sharpe_1y") if risk_sum.get("sharpe_1y") is not None else row.get("sharpe_12m")
                sh = f"{sh_val:.2f}" if pd.notna(sh_val) else "-"
                st.markdown(f"<div class='bs-kpi-label'>Sharpe (1y)</div><div class='bs-kpi-value' style='font-size:24px;'>{sh}</div>", unsafe_allow_html=True)

            if risk_sum:
                with st.expander("Risk-adjusted metrics & rolling benchmark comparison"):
                    def _fmt_ratio(v) -> str:
                        return f"{v:.2f}" if v is not None and pd.notna(v) else "-"

                    rtbl = (
                        "<table class='bs-table'><thead><tr><th>Metric</th><th style='text-align:right;'>Value</th>"
                        "<th>Benchmark / Relative</th><th style='text-align:right;'>Value</th></tr></thead><tbody>"
                        f"<tr><td>1y volatility</td><td style='text-align:right;'>{format_pct(risk_sum.get('vol_1y'), 1)}</td>"
                        f"<td>CAPM Beta (1y)</td><td style='text-align:right;'>{_fmt_ratio(risk_sum.get('beta_1y'))}</td></tr>"
                        f"<tr><td>Sortino ratio (1y)</td><td style='text-align:right;'>{_fmt_ratio(risk_sum.get('sortino_1y'))}</td>"
                        f"<td>Jensen's Alpha (1y)</td><td style='text-align:right;'>{format_pct(risk_sum.get('alpha_1y'), 1, signed=True)}</td></tr>"
                        f"<tr><td>Calmar ratio (3y)</td><td style='text-align:right;'>{_fmt_ratio(risk_sum.get('calmar_3y'))}</td>"
                        f"<td>Tracking error (1y)</td><td style='text-align:right;'>{format_pct(risk_sum.get('tracking_error_1y'), 1)}</td></tr>"
                        f"<tr><td>Since-launch CAGR</td><td style='text-align:right;'>{format_pct(risk_sum.get('ret_since_launch'), 1)}</td>"
                        f"<td>Information ratio (1y)</td><td style='text-align:right;'>{_fmt_ratio(risk_sum.get('information_ratio_1y'))}</td></tr>"
                        "</tbody></table>"
                    )
                    st.markdown(rtbl, unsafe_allow_html=True)
                    roll_df = metrics.rolling_risk_return(full_f_ser, b_ser, window_months=12, rf=rf_val)
                    if not roll_df.empty:
                        fig_roll = go.Figure()
                        fig_roll.add_trace(
                            go.Scatter(
                                x=roll_df["asof_date"], y=roll_df["fund_roll_ret"] * 100.0,
                                mode="lines", line={"color": TOKENS["cobalt"], "width": 2.0}, name="Fund rolling 1y",
                            )
                        )
                        if "bm_roll_ret" in roll_df.columns:
                            fig_roll.add_trace(
                                go.Scatter(
                                    x=roll_df["asof_date"], y=roll_df["bm_roll_ret"] * 100.0,
                                    mode="lines", line={"color": TOKENS["muted"], "width": 1.3, "dash": "dot"}, name=bm_name,
                                )
                            )
                        fig_roll.update_layout(
                            height=180,
                            margin={"l": 40, "r": 12, "t": 10, "b": 24},
                            paper_bgcolor="#FFFFFF",
                            plot_bgcolor="#FFFFFF",
                            showlegend=False,
                            font={"family": "Source Sans Pro, sans-serif", "size": 11, "color": TOKENS["muted"]},
                            yaxis={"ticksuffix": "%", "gridcolor": "#EDF1F7", "zeroline": True, "zerolinecolor": TOKENS["rule"], "fixedrange": True},
                            xaxis={"showgrid": False, "linecolor": TOKENS["rule"], "fixedrange": True},
                        )
                        st.plotly_chart(fig_roll, width="stretch", config={"displayModeBar": False}, key="fd_roll_chart")

        with st.container(border=True):
            sip_amt_ref = float(ss.get("sim_sip", 15000.0))
            cur_style = ss.get("currency_style", "lakh_crore")
            st.markdown("<div class='bs-panel-title'>Real-NAV systematic SIP track</div>", unsafe_allow_html=True)
            bt_summary, bt_sched = sip.historical_sip_backtest(full_f_ser, monthly_amount=sip_amt_ref)
            if bt_summary.empty:
                st.markdown(
                    f"<div style='font-size:12.5px;color:{TOKENS['muted']};padding:8px 0;'>"
                    "Under 12 months of historical NAVs — systematic multi-year SIP track is not yet defined.</div>",
                    unsafe_allow_html=True,
                )
            else:
                st.markdown(
                    f"<div class='bs-panel-sub'>Computed strictly from historical AMFI daily NAVs at {format_currency(sip_amt_ref, cur_style, short=False)} a month (valued at latest closing NAV).</div>",
                    unsafe_allow_html=True,
                )
                btbl = [
                    ("<table class='bs-table'><thead><tr>"
                    "<th>Horizon</th><th style='text-align:right;'>Invested</th>"
                    "<th style='text-align:right;'>Market value</th><th style='text-align:right;'>Gain</th>"
                    "<th style='text-align:right;'>Real XIRR</th>"
                    "</tr></thead><tbody>")
                ]
                for _, br in bt_summary.iterrows():
                    g_val = float(br["gain"])
                    g_col = TOKENS["gain"] if g_val >= 0 else TOKENS["loss"]
                    x_txt = format_pct(br["xirr"], 1, signed=True) if pd.notna(br["xirr"]) else "-"
                    btbl.append(
                        f"<tr><td style='font-weight:600;'>{int(br['horizon_y'])} year{'s' if int(br['horizon_y']) > 1 else ''} ({int(br['months'])}m)</td>"
                        f"<td style='text-align:right;'>{format_currency(br['invested'], cur_style, short=True)}</td>"
                        f"<td style='text-align:right;font-weight:600;'>{format_currency(br['current_value'], cur_style, short=True)}</td>"
                        f"<td style='text-align:right;color:{g_col};'>{format_currency(g_val, cur_style, short=True)}</td>"
                        f"<td style='text-align:right;font-weight:600;color:{g_col};'>{x_txt}</td></tr>"
                    )
                btbl.append("</tbody></table>")
                st.markdown("".join(btbl), unsafe_allow_html=True)
                if not bt_sched.empty:
                    with st.expander("Recent monthly AMFI NAV purchase checkpoints"):
                        stbl = ["<table class='bs-table'><thead><tr><th>AMFI NAV date</th><th style='text-align:right;'>Amount</th><th style='text-align:right;'>Actual NAV</th><th style='text-align:right;'>Units</th></tr></thead><tbody>"]
                        for _, sr in bt_sched.tail(5).iloc[::-1].iterrows():
                            dt_lbl = pd.Timestamp(sr["buy_date"]).strftime("%d %b %Y")
                            stbl.append(
                                f"<tr><td>{dt_lbl}</td>"
                                f"<td style='text-align:right;'>{format_currency(sr['amount'], cur_style, short=False)}</td>"
                                f"<td style='text-align:right;'>₹{sr['nav']:.2f}</td>"
                                f"<td style='text-align:right;'>{sr['units']:.3f}</td></tr>"
                            )
                        stbl.append("</tbody></table>")
                        st.markdown("".join(stbl), unsafe_allow_html=True)

            if not sips.empty:
                lbl_note = "Sample illustration rows" if bool(sips["is_synthetic"].any()) else "Imported investor ledger"
                st.markdown(f"<div style='font-size:12px;font-weight:600;margin:12px 0 4px 0;'>{lbl_note}</div>", unsafe_allow_html=True)
                tbl = ["<table class='bs-table'><thead><tr><th>Date</th><th style='text-align:right;'>Amount</th><th style='text-align:right;'>NAV</th><th style='text-align:right;'>Units</th></tr></thead><tbody>"]
                for _, sr in sips.head(5).iterrows():
                    dt_lbl = dt.date.fromisoformat(str(sr["sip_date"])[:10]).strftime("%d %b %Y")
                    tbl.append(
                        f"<tr><td>{dt_lbl}</td>"
                        f"<td style='text-align:right;'>{format_currency(sr['amount'], cur_style, short=False)}</td>"
                        f"<td style='text-align:right;'>₹{sr['nav_at_buy']:.2f}</td>"
                        f"<td style='text-align:right;'>{sr['units']:.3f}</td></tr>"
                    )
                tbl.append("</tbody></table>")
                st.markdown("".join(tbl), unsafe_allow_html=True)

    with right_col:
        h_yr_lbl = {12: "1 year", 24: "2 years", 36: "3 years", 60: "5 years"}.get(h_m, f"{h_m} months")
        with st.container(border=True):
            st.markdown(f"<div class='bs-kpi-label'>Chance of beating its category over {h_yr_lbl}</div>", unsafe_allow_html=True)
            if bool(row.get("short_history", False)) or pd.isna(row.get("prob_outperform")):
                st.markdown(f"<div style='margin:8px 0;'>{chip_html('Under 3 years of history · Not scored', 'amber')}</div>", unsafe_allow_html=True)
                st.markdown(
                    f"<div style='font-size:12.5px;color:{TOKENS['muted']};'>This scheme needs at least 36 months of history before features and predictions are defined.</div>",
                    unsafe_allow_html=True,
                )
            else:
                prob = float(row["prob_outperform"]) * 100.0
                st.markdown(f"<div class='bs-kpi-hero'>{prob:.0f}%</div>", unsafe_allow_html=True)
                st.markdown(
                    f"<div style='font-size:12.5px;color:{TOKENS['muted']};margin-top:6px;'>"
                    f"Model estimate based on trailing returns, volatility, drawdown, costs, and consistency. "
                    f"Walk-forward out-of-sample tests show modest edge over category medians; not a guarantee.</div>",
                    unsafe_allow_html=True,
                )

        with st.container(border=True):
            st.markdown("<div class='bs-panel-title'>What moves this score</div>", unsafe_allow_html=True)
            drivers = state.compute_fund_drivers_for_row(fid, h_m, cfg.db_path, ver)
            if not drivers:
                st.markdown(f"<div style='font-size:12.5px;color:{TOKENS['muted']};'>Score breakdown unavailable (scheme not scored or model missing).</div>", unsafe_allow_html=True)
            else:
                top_drv = drivers[:6]
                max_abs = max([abs(float(d["impact_pts"])) for d in top_drv] + [1.0])
                drv_html = ["<table class='bs-table'>"]
                for d in top_drv:
                    pts = float(d["impact_pts"])
                    w_pct = min(48.0, abs(pts) / max_abs * 48.0)
                    bar_col = TOKENS["cobalt"] if pts >= 0 else TOKENS["amber"]
                    left_pos = 50.0 if pts >= 0 else 50.0 - w_pct
                    sign_str = f"+{pts:.1f}" if pts >= 0 else f"{pts:.1f}"
                    drv_html.append(
                        f"<tr><td style='width:46%;'>{esc(d['label'])}</td>"
                        f"<td style='width:38%;'><div style='position:relative;height:10px;background:#EEF1F7;border-radius:2px;'>"
                        f"<div style='position:absolute;left:{left_pos:.1f}%;width:{w_pct:.1f}%;height:100%;background:{bar_col};'></div>"
                        f"</div></td>"
                        f"<td style='text-align:right;font-weight:600;'>{sign_str}</td></tr>"
                    )
                drv_html.append("</table>")
                st.markdown("".join(drv_html), unsafe_allow_html=True)
                st.markdown(
                    f"<div style='font-size:11.5px;color:{TOKENS['muted']};margin-top:8px;'>"
                    "Bars show how much each factor shifted the score up or down (in percentage points) compared with the training median fund.</div>",
                    unsafe_allow_html=True,
                )

        exp_bundle = state.build_fund_explanation_for_ui(row, risk_sum, h_m, cfg.db_path, ver)
        with st.container(border=True):
            st.markdown("<div class='bs-panel-title'>Explainable intelligence</div>", unsafe_allow_html=True)
            ms = exp_bundle["model_signals"]
            bc = exp_bundle["benchmark_comparison"]
            st.markdown(
                f"<div style='font-size:12px;margin-top:4px;'><b>Model signal (Prediction):</b> {esc(ms['narrative'])}</div>"
                f"<div style='font-size:11px;color:{TOKENS['muted']};margin-top:2px;'>{esc(ms['disclaimer'])}</div>"
                f"<div style='font-size:12px;margin-top:8px;'><b>Benchmark context (Historical fact):</b> {esc(bc['narrative'])}</div>",
                unsafe_allow_html=True,
            )
            rf_items = []
            for rfi in exp_bundle["risk_factors"]:
                sev = rfi["severity"]
                tone = "loss" if sev == "High" else ("amber" if sev == "Moderate" else ("tint" if sev == "Info" else "gain"))
                rf_items.append(
                    f"<div style='margin-top:6px;font-size:12px;'>{chip_html(sev, tone)} "
                    f"<b>{esc(rfi['factor'])}:</b> <span style='color:{TOKENS['muted']};'>{esc(rfi['detail'])}</span></div>"
                )
            st.markdown("".join(rf_items), unsafe_allow_html=True)
            with st.expander("Assumptions behind these numbers"):
                assump_li = "".join(f"<li>{esc(a)}</li>" for a in exp_bundle["assumptions"])
                st.markdown(f"<ul style='font-size:11.5px;color:{TOKENS['muted']};margin:0 0 0 16px;padding:0;'>{assump_li}</ul>", unsafe_allow_html=True)

    render_disclosure_footer(status.get("is_synthetic_funds", False), status.get("has_synthetic_sips", True))
