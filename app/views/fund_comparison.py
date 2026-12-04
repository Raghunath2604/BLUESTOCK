"""Screen 4: Fund comparison — head-to-head growth curves, correlation heatmap, and risk-return matrix."""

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
    format_pct,
    format_scheme_name,
    render_disclosure_footer,
    render_page_header,
)
from bluestock import data, metrics


def render(cfg, status: dict) -> None:
    """Render Screen 4: Fund Comparison."""
    ss = st.session_state
    ver = state.get_market_version(cfg.db_path)
    asof_str = status.get("max_nav_date") or ""
    date_label = f"Data as of {dt.date.fromisoformat(asof_str[:10]).strftime('%d %b %Y')}" if asof_str else ""
    render_page_header("Fund Comparison", "Side-by-side return curves, pairwise correlation, and risk-adjusted scorecard", right_text=date_label)

    screener = state.get_screener_df(cfg.db_path, ver, 36)
    nav = state.get_nav_matrix(cfg.db_path, ver)
    bm = state.get_benchmark_matrix(cfg.db_path, ver)
    if screener.empty or nav.empty:
        st.info("No fund history loaded yet. Visit Data Quality Monitor to ingest AMFI NAVs.")
        render_disclosure_footer(status.get("is_synthetic_funds", False), status.get("has_synthetic_sips", True))
        return

    rf = float(ss.get("risk_free_rate", cfg.risk_free_rate))
    opts = {
        f"{r['scheme_name']} ({r['category'] or '-'} · {r['plan'] or '-'})": int(r["fund_id"])
        for _, r in screener.iterrows()
        if int(r["fund_id"]) in nav.columns
    }
    id_to_lbl = {v: k for k, v in opts.items()}

    cur_ids = [int(x) for x in ss.get("compare_fund_ids", []) if int(x) in id_to_lbl]
    if len(cur_ids) < 2:
        # Sensible initial default across top 3 distinct schemes
        cur_ids = [int(x) for x in screener["fund_id"].tolist()[:3] if int(x) in id_to_lbl]

    with st.container(border=True):
        c1, c2, c3 = st.columns([2.4, 1.0, 1.0])
        with c1:
            sel_lbls = st.multiselect(
                "Choose 2 to 5 schemes to compare",
                list(opts.keys()),
                default=[id_to_lbl[i] for i in cur_ids],
                max_selections=5,
                key="fc_fund_ms",
            )
            sel_ids = [opts[k] for k in sel_lbls]
            ss["compare_fund_ids"] = sel_ids
        with c2:
            win_lbl = st.selectbox("Window", ["1 year", "3 years", "5 years", "All history"], index=1, key="fc_win_sel")
        with c3:
            bm_opts = ["None"] + list(bm.columns) if not bm.empty else ["None"]
            bm_sel = st.selectbox("Benchmark overlay", bm_opts, index=bm_opts.index("NIFTY 500") if "NIFTY 500" in bm_opts else 0, key="fc_bm_sel")

    if len(sel_ids) < 2:
        st.info("Select at least two schemes above to inspect growth, correlation, and risk-adjusted metrics.")
        render_disclosure_footer(status.get("is_synthetic_funds", False), status.get("has_synthetic_sips", True))
        return

    months_map = {"1 year": 12, "3 years": 36, "5 years": 60, "All history": None}
    m_win = months_map[win_lbl]
    palette = [TOKENS["cobalt"], TOKENS["gain"], TOKENS["amber"], "#7C3AED", TOKENS["loss"]]

    col_l, col_r = st.columns([1.45, 1.0], gap="medium")

    with col_l, st.container(border=True):
        st.markdown(f"<div class='bs-panel-title'>Normalized NAV growth ({esc(win_lbl)}, base = 100)</div>", unsafe_allow_html=True)
        fig = go.Figure()
        min_start = None
        series_map: dict[int, pd.Series] = {}
        for fid in sel_ids:
            s_full = nav[fid].dropna()
            s_sub = metrics.slice_calendar_window(s_full, months=m_win)
            series_map[fid] = s_full
            if not s_sub.empty and (min_start is None or s_sub.index[0] > min_start):
                min_start = s_sub.index[0]

        for idx, fid in enumerate(sel_ids):
            s_sub = metrics.slice_calendar_window(series_map[fid], months=m_win)
            if min_start is not None:
                s_sub = s_sub[s_sub.index >= min_start]
            if len(s_sub) < 2:
                continue
            reb = s_sub / float(s_sub.iloc[0]) * 100.0
            short_nm = format_scheme_name(screener.set_index("fund_id").at[fid, "scheme_name"], max_len=28)
            fig.add_trace(
                go.Scatter(
                    x=reb.index,
                    y=reb.to_numpy(dtype=float),
                    mode="lines",
                    line={"color": palette[idx % len(palette)], "width": 2.0},
                    name=short_nm,
                )
            )
        if bm_sel != "None" and not bm.empty and bm_sel in bm.columns and min_start is not None:
            b_sub = bm[bm_sel].dropna()
            b_sub = b_sub[b_sub.index >= min_start]
            if len(b_sub) >= 2:
                b_reb = b_sub / float(b_sub.iloc[0]) * 100.0
                fig.add_trace(
                    go.Scatter(
                        x=b_reb.index,
                        y=b_reb.to_numpy(dtype=float),
                        mode="lines",
                        line={"color": TOKENS["muted"], "width": 1.4, "dash": "dot"},
                        name=bm_sel,
                    )
                )
        fig.update_layout(
            height=290,
            margin={"l": 42, "r": 14, "t": 12, "b": 28},
            paper_bgcolor="#FFFFFF",
            plot_bgcolor="#FFFFFF",
            legend={"orientation": "h", "y": -0.18, "x": 0},
            font={"family": "Source Sans Pro, sans-serif", "size": 11, "color": TOKENS["muted"]},
            xaxis={"showgrid": False, "linecolor": TOKENS["rule"], "fixedrange": True},
            yaxis={"gridcolor": "#EDF1F7", "zeroline": False, "fixedrange": True},
        )
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False}, key="fc_growth_chart")

    with col_r, st.container(border=True):
        st.markdown("<div class='bs-panel-title'>Monthly return correlation matrix</div>", unsafe_allow_html=True)
        r_mat = data.monthly_returns(nav, sel_ids).tail(36).dropna()
        if len(r_mat) < 6:
            st.info("Fewer than 6 overlapping monthly periods across these schemes.")
        else:
            corr = r_mat.corr()
            short_labels = [format_scheme_name(screener.set_index("fund_id").at[int(c), "scheme_name"], max_len=20) for c in corr.columns]
            z = corr.to_numpy(dtype=float)
            fig_corr = go.Figure(
                go.Heatmap(
                    z=z,
                    x=short_labels,
                    y=short_labels,
                    zmin=0.0,
                    zmax=1.0,
                    colorscale=[[0.0, "#F2F4F8"], [0.5, "#9BB4EB"], [1.0, TOKENS["cobalt"]]],
                    text=[[f"{val:.2f}" for val in row] for row in z],
                    texttemplate="%{text}",
                    showscale=False,
                )
            )
            fig_corr.update_layout(
                height=290,
                margin={"l": 100, "r": 12, "t": 12, "b": 70},
                paper_bgcolor="#FFFFFF",
                plot_bgcolor="#FFFFFF",
                font={"family": "Source Sans Pro, sans-serif", "size": 10.5, "color": TOKENS["ink"]},
                xaxis={"fixedrange": True, "tickangle": -20},
                yaxis={"fixedrange": True, "autorange": "reversed"},
            )
            st.plotly_chart(fig_corr, width="stretch", config={"displayModeBar": False}, key="fc_corr_heatmap")

    with st.container(border=True):
        st.markdown("<div class='bs-panel-title'>Side-by-side quantitative matrix</div>", unsafe_allow_html=True)
        scr_idx = screener.set_index("fund_id")
        mtbl = [
            ("<table class='bs-table'><thead><tr>"
            "<th>Scheme</th><th>Category</th><th style='text-align:right;'>1y CAGR</th>"
            "<th style='text-align:right;'>3y CAGR</th><th style='text-align:right;'>5y Max DD</th>"
            "<th style='text-align:right;'>1y Vol</th><th style='text-align:right;'>Sharpe (1y)</th>"
            "<th style='text-align:right;'>Sortino (1y)</th><th style='text-align:right;'>Calmar (3y)</th>"
            "<th style='text-align:right;'>TER</th><th style='text-align:right;'>ML 3y Odds</th>"
            "</tr></thead><tbody>")
        ]
        for fid in sel_ids:
            row = scr_idx.loc[fid]
            bname = str(row.get("benchmark") or "NIFTY 500")
            b_ser = bm[bname].dropna() if not bm.empty and bname in bm.columns else None
            rs = metrics.fund_risk_summary(nav[fid].dropna(), b_ser, rf=rf)
            sh_s = f"{rs['sharpe_1y']:.2f}" if rs.get("sharpe_1y") is not None else "-"
            so_s = f"{rs['sortino_1y']:.2f}" if rs.get("sortino_1y") is not None else "-"
            ca_s = f"{rs['calmar_3y']:.2f}" if rs.get("calmar_3y") is not None else "-"
            er_s = f"{float(row['expense_ratio']):.2f}%" if pd.notna(row.get("expense_ratio")) else "-"
            prob_s = chip_html(f"{float(row['prob_outperform']) * 100:.0f}%", "tint") if pd.notna(row.get("prob_outperform")) else chip_html("N/A", "muted")
            mtbl.append(
                f"<tr><td style='font-weight:600;'>{esc(format_scheme_name(row['scheme_name'], plan=row.get('plan'), max_len=34, include_plan=True))}</td>"
                f"<td style='color:{TOKENS['muted']};'>{esc(row.get('category') or '-')}</td>"
                f"<td style='text-align:right;'>{format_pct(rs.get('ret_1y'), 1)}</td>"
                f"<td style='text-align:right;font-weight:600;'>{format_pct(rs.get('ret_3y'), 1)}</td>"
                f"<td style='text-align:right;color:{TOKENS['loss']};'>{format_pct(rs.get('max_dd_5y'), 1)}</td>"
                f"<td style='text-align:right;'>{format_pct(rs.get('vol_1y'), 1)}</td>"
                f"<td style='text-align:right;'>{sh_s}</td>"
                f"<td style='text-align:right;'>{so_s}</td>"
                f"<td style='text-align:right;'>{ca_s}</td>"
                f"<td style='text-align:right;'>{er_s}</td>"
                f"<td style='text-align:right;'>{prob_s}</td></tr>"
            )
        mtbl.append("</tbody></table>")
        st.markdown("".join(mtbl), unsafe_allow_html=True)

        a1, a2, _ = st.columns([1.4, 1.4, 2.0])
        with a1:
            if st.button("Build portfolio with selected funds", type="primary", key="fc_to_pb", width="stretch"):
                ss["portfolio_fund_ids"] = sel_ids[:8]
                state.go_to("Portfolio Builder")
        with a2:
            if st.button("Open primary scheme Risk Analysis", key="fc_to_ra", width="stretch"):
                ss["selected_fund_id"] = sel_ids[0]
                state.go_to("Fund Risk Analysis")

    render_disclosure_footer(status.get("is_synthetic_funds", False), status.get("has_synthetic_sips", True))
