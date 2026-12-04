"""Screen 2: Market overview — Indian equity benchmark trends, risk scorecard, categories, and macro SIPs."""

from __future__ import annotations

import datetime as dt

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app import state
from app.ui_theme import (
    TOKENS,
    esc,
    format_pct,
    render_disclosure_footer,
    render_page_header,
)
from bluestock import metrics


def render(cfg, status: dict) -> None:
    """Render Screen 2: Market Overview."""
    ver = state.get_market_version(cfg.db_path)
    asof_str = status.get("max_nav_date") or ""
    date_label = f"Data as of {dt.date.fromisoformat(asof_str[:10]).strftime('%d %b %Y')}" if asof_str else ""
    render_page_header("Market Overview", "NSE benchmark index performance, category breadth, and AMFI industry SIP flows", right_text=date_label)

    bm = state.get_benchmark_matrix(cfg.db_path, ver)
    screener = state.get_screener_df(cfg.db_path, ver, 36)
    macro_df = state.get_macro_sip_df(cfg.db_path, state.get_data_version(cfg.db_path))
    rf = float(st.session_state.get("risk_free_rate", cfg.risk_free_rate))

    top_l, top_r = st.columns([1.6, 1.0], gap="medium")

    with top_l, st.container(border=True):
        hl, hr = st.columns([1.4, 1.3])
        with hl:
            st.markdown("<div class='bs-panel-title'>NSE benchmark trajectory (rebased to 100)</div>", unsafe_allow_html=True)
        with hr:
            win_lbl = st.segmented_control(
                "Window",
                ["1 year", "3 years", "5 years", "All history"],
                default="3 years",
                label_visibility="collapsed",
                key="mo_bm_win",
            ) or "3 years"
        months_map = {"1 year": 12, "3 years": 36, "5 years": 60, "All history": None}
        m_win = months_map[win_lbl]

        if bm.empty:
            st.info("No benchmark index history stored yet. Run Data Quality Monitor refresh to ingest NSE indices.")
        else:
            palette = [TOKENS["cobalt"], TOKENS["gain"], TOKENS["amber"], TOKENS["ink"], TOKENS["cobalt_3"]]
            fig_bm = go.Figure()
            bm_rows = []
            for idx, col in enumerate(bm.columns):
                full_s = bm[col].dropna()
                sub_s = metrics.slice_calendar_window(full_s, months=m_win)
                if len(sub_s) < 2:
                    continue
                reb = sub_s / float(sub_s.iloc[0]) * 100.0
                fig_bm.add_trace(
                    go.Scatter(
                        x=reb.index,
                        y=reb.to_numpy(dtype=float),
                        mode="lines",
                        line={"color": palette[idx % len(palette)], "width": 2.0 if col == "NIFTY 500" else 1.5},
                        name=str(col),
                    )
                )
                r_sub = sub_s.pct_change().dropna()
                bm_rows.append(
                    {
                        "index": str(col),
                        "win_cagr": metrics.cagr(sub_s),
                        "cagr_3y": metrics.cagr(full_s, years=3),
                        "vol": metrics.annualized_volatility(r_sub) if len(r_sub) >= 20 else None,
                        "sharpe": metrics.sharpe(r_sub, rf=rf, periods=metrics.TRADING_DAYS_PER_YEAR) if len(r_sub) >= 20 else None,
                        "mdd": metrics.max_drawdown(sub_s.to_numpy(dtype=float)),
                    }
                )
            fig_bm.update_layout(
                height=265,
                margin={"l": 44, "r": 14, "t": 12, "b": 28},
                paper_bgcolor="#FFFFFF",
                plot_bgcolor="#FFFFFF",
                legend={"orientation": "h", "y": -0.18, "x": 0},
                font={"family": "Source Sans Pro, sans-serif", "size": 11, "color": TOKENS["muted"]},
                xaxis={"showgrid": False, "linecolor": TOKENS["rule"], "fixedrange": True},
                yaxis={"gridcolor": "#EDF1F7", "zeroline": False, "fixedrange": True},
            )
            st.plotly_chart(fig_bm, width="stretch", config={"displayModeBar": False}, key="mo_bm_chart")

    with top_r, st.container(border=True):
        st.markdown("<div class='bs-panel-title'>Benchmark risk-return scorecard</div>", unsafe_allow_html=True)
        st.markdown(f"<div class='bs-panel-sub'>Window: {esc(win_lbl)}. Calculated on trading-day index closes.</div>", unsafe_allow_html=True)
        if bm.empty or not bm_rows:
            st.caption("Benchmark metrics unavailable.")
        else:
            btbl = [
                ("<table class='bs-table'><thead><tr>"
                "<th>Index</th><th style='text-align:right;'>CAGR</th>"
                "<th style='text-align:right;'>Vol</th><th style='text-align:right;'>Sharpe</th>"
                "<th style='text-align:right;'>Max DD</th>"
                "</tr></thead><tbody>")
            ]
            for br in bm_rows:
                sh_txt = f"{br['sharpe']:.2f}" if br["sharpe"] is not None else "-"
                btbl.append(
                    f"<tr><td style='font-weight:600;'>{esc(br['index'])}</td>"
                    f"<td style='text-align:right;'>{format_pct(br['win_cagr'], 1)}</td>"
                    f"<td style='text-align:right;'>{format_pct(br['vol'], 1)}</td>"
                    f"<td style='text-align:right;'>{sh_txt}</td>"
                    f"<td style='text-align:right;color:{TOKENS['loss']};'>{format_pct(br['mdd'], 1)}</td></tr>"
                )
            btbl.append("</tbody></table>")
            st.markdown("".join(btbl), unsafe_allow_html=True)

    bot_l, bot_r = st.columns([1.4, 1.0], gap="medium")

    with bot_l, st.container(border=True):
        st.markdown("<div class='bs-panel-title'>Mutual fund category landscape</div>", unsafe_allow_html=True)
        if screener.empty:
            st.info("No mutual fund screener statistics available yet.")
        else:
            cat_df = (
                screener.assign(category=screener["category"].fillna("Uncategorised"))
                .groupby("category", as_index=False)
                .agg(
                    schemes=("fund_id", "count"),
                    med_1y=("ret_1y_ann", "median"),
                    med_3y=("ret_3y_ann", "median"),
                    med_mdd=("worst_fall_5y", "median"),
                    med_ter=("expense_ratio", "median"),
                )
                .sort_values("med_3y", ascending=False, na_position="last")
            )
            plot_cat = cat_df.dropna(subset=["med_3y"]).sort_values("med_3y", ascending=True)
            if not plot_cat.empty:
                fig_cat = go.Figure(
                    go.Bar(
                        x=plot_cat["med_3y"] * 100.0,
                        y=plot_cat["category"],
                        orientation="h",
                        marker_color=TOKENS["cobalt"],
                        hovertemplate="%{y}<br>Median 3y CAGR: %{x:.1f}%<extra></extra>",
                    )
                )
                fig_cat.update_layout(
                    height=220,
                    margin={"l": 120, "r": 16, "t": 6, "b": 22},
                    paper_bgcolor="#FFFFFF",
                    plot_bgcolor="#FFFFFF",
                    xaxis={"ticksuffix": "%", "gridcolor": "#EDF1F7", "fixedrange": True},
                    yaxis={"showgrid": False, "fixedrange": True},
                    font={"family": "Source Sans Pro, sans-serif", "size": 11, "color": TOKENS["muted"]},
                )
                st.plotly_chart(fig_cat, width="stretch", config={"displayModeBar": False}, key="mo_cat_chart")

            ctbl = [
                ("<table class='bs-table'><thead><tr>"
                "<th>Category</th><th style='text-align:right;'>Funds</th>"
                "<th style='text-align:right;'>Med 1y</th><th style='text-align:right;'>Med 3y</th>"
                "<th style='text-align:right;'>Med 5y DD</th><th style='text-align:right;'>Med TER</th>"
                "</tr></thead><tbody>")
            ]
            for _, cr in cat_df.iterrows():
                ter_txt = f"{float(cr['med_ter']):.2f}%" if pd.notna(cr["med_ter"]) else "-"
                ctbl.append(
                    f"<tr><td style='font-weight:500;'>{esc(cr['category'])}</td>"
                    f"<td style='text-align:right;'>{int(cr['schemes'])}</td>"
                    f"<td style='text-align:right;'>{format_pct(cr['med_1y'], 1)}</td>"
                    f"<td style='text-align:right;font-weight:600;'>{format_pct(cr['med_3y'], 1)}</td>"
                    f"<td style='text-align:right;color:{TOKENS['loss']};'>{format_pct(cr['med_mdd'], 1)}</td>"
                    f"<td style='text-align:right;'>{ter_txt}</td></tr>"
                )
            ctbl.append("</tbody></table>")
            st.markdown("".join(ctbl), unsafe_allow_html=True)

    with bot_r, st.container(border=True):
        st.markdown("<div class='bs-panel-title'>AMFI monthly industry SIP inflows</div>", unsafe_allow_html=True)
        if macro_df.empty:
            st.info("Industry SIP macro inflows not loaded yet. Refresh AMFI data in Data Quality Monitor.")
        else:
            latest_m = macro_df.iloc[0]
            yoy_v = latest_m.get("yoy_growth_pct")
            yoy_s = f"{float(yoy_v):+.1f}%" if pd.notna(yoy_v) else "-"
            aum_rows = macro_df.dropna(subset=["sip_aum_lakh_crore"])
            aum_s = f"₹{float(aum_rows.iloc[0]['sip_aum_lakh_crore']):.2f} L Cr" if not aum_rows.empty else "-"
            k1, k2, k3 = st.columns(3)
            with k1:
                st.markdown(f"<div class='bs-kpi-label'>Monthly ({esc(latest_m['month'])})</div><div class='bs-kpi-value' style='font-size:20px;'>₹{float(latest_m['sip_inflow_crore']):,.0f} Cr</div>", unsafe_allow_html=True)
            with k2:
                st.markdown(f"<div class='bs-kpi-label'>YoY growth</div><div class='bs-kpi-value' style='font-size:20px;color:{TOKENS['gain']};'>{yoy_s}</div>", unsafe_allow_html=True)
            with k3:
                st.markdown(f"<div class='bs-kpi-label'>SIP AUM</div><div class='bs-kpi-value' style='font-size:20px;'>{aum_s}</div>", unsafe_allow_html=True)

            plot_m = macro_df.sort_values("month").tail(36)
            fig_sip = go.Figure(
                go.Bar(x=plot_m["month"], y=plot_m["sip_inflow_crore"], marker_color=TOKENS["cobalt_2"])
            )
            fig_sip.update_layout(
                height=220,
                margin={"l": 44, "r": 12, "t": 12, "b": 28},
                paper_bgcolor="#FFFFFF",
                plot_bgcolor="#FFFFFF",
                showlegend=False,
                xaxis={"showgrid": False, "linecolor": TOKENS["rule"], "nticks": 6, "fixedrange": True},
                yaxis={"ticksuffix": " Cr", "gridcolor": "#EDF1F7", "fixedrange": True},
                font={"family": "Source Sans Pro, sans-serif", "size": 11, "color": TOKENS["muted"]},
            )
            st.plotly_chart(fig_sip, width="stretch", config={"displayModeBar": False}, key="mo_sip_chart")

    render_disclosure_footer(status.get("is_synthetic_funds", False), status.get("has_synthetic_sips", True))
