"""Screen 6: Optimiser — efficient frontier, random mixes, current vs suggested mix, and save."""

from __future__ import annotations

import datetime as dt

import plotly.graph_objects as go
import streamlit as st

from app import state
from app.ui_theme import (
    TOKENS,
    allocation_ribbon_html,
    chip_html,
    esc,
    format_pct,
    render_disclosure_footer,
    render_page_header,
)


def render(cfg, status: dict) -> None:
    """Render Screen 6: Optimiser."""
    ss = st.session_state
    ver = state.get_market_version(cfg.db_path)
    asof_str = status.get("max_nav_date") or ""
    date_label = f"Data as of {dt.date.fromisoformat(asof_str[:10]).strftime('%d %b %Y')}" if asof_str else ""
    render_page_header("Optimiser", "The mix with the best return for each level of risk", right_text=date_label)

    fids = list(ss.get("portfolio_fund_ids", []))
    if len(fids) < 2:
        st.info("Choose at least two funds first so the optimiser can build a mix.")
        if st.button("Go to Portfolio builder", type="primary", key="opt_need_funds"):
            state.go_to("Portfolio builder")
        render_disclosure_footer(status.get("is_synthetic_funds", False), status.get("has_synthetic_sips", True))
        return

    try:
        opt = state.get_or_run_optimisation(cfg, cfg.db_path, ver, fids)
    except ValueError as exc:
        st.error(str(exc))
        if st.button("Adjust funds in Portfolio builder"):
            state.go_to("Portfolio builder")
        render_disclosure_footer(status.get("is_synthetic_funds", False), status.get("has_synthetic_sips", True))
        return

    if not opt["info"].get("solved", True):
        st.warning("Solver did not converge under the strict constraints; showing equal-weight fallback mix.")

    screener = state.get_screener_df(cfg.db_path, ver, 36)
    id_to_name = screener.set_index("fund_id")["scheme_name"].to_dict()
    names = [id_to_name.get(fid, f"Fund {fid}") for fid in fids]

    col_left, col_right = st.columns([1.45, 1.0], gap="medium")

    with col_left, st.container(border=True):
            fh_l, fh_r = st.columns([1.1, 1.5])
            with fh_l:
                st.markdown(f"<div class='bs-panel-title'>Risk and return of every mix of your {len(fids)} funds</div>", unsafe_allow_html=True)
            with fh_r:
                st.markdown(f"<div style='text-align:right;font-size:12px;color:{TOKENS['muted']};'>Grey dots are random mixes. The blue line is the best you can do.</div>", unsafe_allow_html=True)

            fig = go.Figure()
            cloud = opt["cloud"]
            if not cloud.empty:
                fig.add_trace(
                    go.Scatter(
                        x=cloud["vol"] * 100.0, y=cloud["ret"] * 100.0,
                        mode="markers",
                        marker={"color": "rgba(166, 175, 191, 0.55)", "size": 5},
                        name="Random feasible mixes",
                        hovertemplate="Vol: %{x:.1f}%<br>Ret: %{y:.1f}%<extra></extra>",
                    )
                )
            fr = opt["frontier"]
            if not fr.empty:
                fig.add_trace(
                    go.Scatter(
                        x=fr["vol"] * 100.0, y=fr["ret"] * 100.0,
                        mode="lines",
                        line={"color": TOKENS["cobalt"], "width": 2.5},
                        name="Efficient frontier",
                    )
                )
            min_i = opt["min_info"]
            opt_m = opt["opt_metrics"]
            eq_m = opt["eq_metrics"]

            fig.add_trace(
                go.Scatter(
                    x=[min_i["vol"] * 100.0], y=[min_i["ret"] * 100.0],
                    mode="markers+text", text=["Lowest risk"], textposition="bottom right",
                    marker={"color": TOKENS["ink"], "symbol": "square", "size": 9},
                    textfont={"size": 11, "color": TOKENS["ink"]},
                    name="Lowest risk",
                )
            )
            fig.add_trace(
                go.Scatter(
                    x=[opt_m["vol"] * 100.0], y=[opt_m["ret"] * 100.0],
                    mode="markers+text", text=[opt.get("objective_label", "Suggested mix")], textposition="top left",
                    marker={"color": TOKENS["cobalt"], "symbol": "circle", "size": 10},
                    textfont={"size": 11, "color": TOKENS["ink"]},
                    name="Suggested mix",
                )
            )
            fig.add_trace(
                go.Scatter(
                    x=[eq_m["vol"] * 100.0], y=[eq_m["ret"] * 100.0],
                    mode="markers+text", text=["Your current mix (1/N)"], textposition="bottom center",
                    marker={"color": TOKENS["amber"], "symbol": "diamond", "size": 10},
                    textfont={"size": 11, "color": TOKENS["ink"]},
                    name="Current equal-weight mix",
                )
            )
            fig.update_layout(
                height=470,
                margin={"l": 46, "r": 20, "t": 18, "b": 46},
                paper_bgcolor="#FFFFFF",
                plot_bgcolor="#FFFFFF",
                showlegend=False,
                font={"family": "Source Sans Pro, sans-serif", "size": 11.5, "color": TOKENS["muted"]},
                xaxis={"title": "Risk (annual volatility %)", "gridcolor": "#EDF1F7", "zeroline": False, "ticksuffix": "%"},
                yaxis={"title": "Return a year (%)", "gridcolor": "#EDF1F7", "zeroline": False, "ticksuffix": "%"},
            )
            st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

    with col_right:
        with st.container(border=True):
            sm_l, sm_r = st.columns([1.2, 1.4])
            with sm_l:
                st.markdown("<div class='bs-panel-title'>Suggested mix</div>", unsafe_allow_html=True)
            with sm_r:
                st.markdown(f"<div style='text-align:right;'>{chip_html(opt.get('objective_label', 'Best return for the risk'), 'tint')}</div>", unsafe_allow_html=True)

            w_opt = opt["weights"]
            w_eq = opt["eq_weights"]
            st.markdown(allocation_ribbon_html(list(w_opt), names), unsafe_allow_html=True)

            rows = sorted(zip(names, w_eq, w_opt), key=lambda x: -x[2])
            tbl = ["<table class='bs-table'><thead><tr><th>Fund</th><th style='text-align:right;'>Today</th><th style='text-align:right;'>Suggested</th></tr></thead><tbody>"]
            for nm, we, wo in rows:
                tbl.append(
                    f"<tr><td style='font-weight:500;'>{esc(str(nm)[:30])}</td>"
                    f"<td style='text-align:right;color:{TOKENS['muted']};'>{we * 100:.0f}%</td>"
                    f"<td style='text-align:right;font-weight:600;'>{wo * 100:.0f}%</td></tr>"
                )
            tbl.append("</tbody></table>")
            st.markdown("".join(tbl), unsafe_allow_html=True)

        with st.container(border=True):
            st.markdown("<div class='bs-panel-title'>What changes</div>", unsafe_allow_html=True)
            sh_color = TOKENS["gain"] if opt_m["sharpe"] >= eq_m["sharpe"] else TOKENS["loss"]
            wc_html = f"""
            <table class='bs-table' style='margin-top:4px;'>
              <tr><td style='color:{TOKENS['muted']};'>Expected return a year</td><td style='text-align:right;font-weight:600;'>{format_pct(eq_m['ret'], 1)} to {format_pct(opt_m['ret'], 1)}</td></tr>
              <tr><td style='color:{TOKENS['muted']};'>Volatility a year</td><td style='text-align:right;font-weight:600;'>{format_pct(eq_m['vol'], 1)} to {format_pct(opt_m['vol'], 1)}</td></tr>
              <tr><td style='color:{TOKENS['muted']};'>Sharpe ratio</td><td style='text-align:right;font-weight:600;color:{sh_color};'>{eq_m['sharpe']:.2f} to {opt_m['sharpe']:.2f}</td></tr>
              <tr><td style='color:{TOKENS['muted']};'>Worst fall in look-back</td><td style='text-align:right;font-weight:600;'>{format_pct(eq_m['max_dd'], 1)} to {format_pct(opt_m['max_dd'], 1)}</td></tr>
            </table>
            """
            st.markdown(wc_html, unsafe_allow_html=True)
            pname = st.text_input("Portfolio name", value="Bluestock growth mix", label_visibility="collapsed", key="opt_pname")
            b1, b2 = st.columns(2)
            with b1:
                if st.button("Simulate this mix", type="primary", key="opt_sim", width="stretch"):
                    state.go_to("Simulator")
            with b2:
                if st.button("Save portfolio", key="opt_save", width="stretch"):
                    clean_name = (pname or "").strip()
                    if not clean_name:
                        st.warning("Enter a portfolio name before saving.")
                    else:
                        pid = state.save_portfolio_for_ui(
                            cfg.db_path, clean_name, fids, w_opt,
                            {
                                "w_min": ss["builder_w_min"],
                                "w_max": ss["builder_w_max"],
                                "lookback_y": ss["builder_lookback_y"],
                                "cov_method": ss["builder_cov_method"],
                                "rf": ss["risk_free_rate"],
                            },
                        )
                        st.success(f"Saved '{clean_name}' (#{pid}).")

    render_disclosure_footer(status.get("is_synthetic_funds", False), status.get("has_synthetic_sips", True))
