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
    format_scheme_name,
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
    ordered_fids = opt.get("fund_ids", fids)
    names = [id_to_name.get(fid, f"Fund {fid}") for fid in ordered_fids]

    col_left, col_right = st.columns([1.45, 1.0], gap="medium")

    with col_left:
        with st.container(border=True):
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
            rp_m = opt.get("rp_metrics") or opt["eq_metrics"]
            opt_m = opt["opt_metrics"]
            eq_m = opt["eq_metrics"]

            min_x, min_y = min_i["vol"] * 100.0, min_i["ret"] * 100.0
            rp_x, rp_y = rp_m["vol"] * 100.0, rp_m["ret"] * 100.0
            opt_x, opt_y = opt_m["vol"] * 100.0, opt_m["ret"] * 100.0
            eq_x, eq_y = eq_m["vol"] * 100.0, eq_m["ret"] * 100.0

            x_vals = [min_x, rp_x, opt_x, eq_x]
            y_vals = [min_y, rp_y, opt_y, eq_y]
            if not cloud.empty:
                x_vals.extend((cloud["vol"] * 100.0).tolist())
                y_vals.extend((cloud["ret"] * 100.0).tolist())
            if not fr.empty:
                x_vals.extend((fr["vol"] * 100.0).tolist())
                y_vals.extend((fr["ret"] * 100.0).tolist())
            x_min, x_max = min(x_vals), max(x_vals)
            y_min, y_max = min(y_vals), max(y_vals)
            x_span = max(x_max - x_min, 0.5)
            y_span = max(y_max - y_min, 0.5)

            # Place suggested label cleanly in open space without clipping or touching the frontier curve
            left_pad = 0.30 * x_span if (opt_x - x_min < 0.30 * x_span) else 0.14 * x_span
            eq_pos = "top center" if abs(eq_y - y_min) < 0.12 * y_span else "bottom center"

            fig.add_trace(
                go.Scatter(
                    x=[min_x], y=[min_y],
                    mode="markers+text", text=["Lowest risk"], textposition="bottom right",
                    marker={"color": TOKENS["ink"], "symbol": "square", "size": 9},
                    textfont={"size": 11, "color": TOKENS["ink"]},
                    name="Lowest risk",
                )
            )
            fig.add_trace(
                go.Scatter(
                    x=[opt_x], y=[opt_y],
                    mode="markers",
                    marker={"color": TOKENS["cobalt"], "symbol": "circle", "size": 10},
                    name="Suggested mix",
                )
            )
            fig.add_annotation(
                x=opt_x,
                y=opt_y,
                text=opt.get("objective_label", "Suggested mix"),
                showarrow=False,
                xanchor="right",
                xshift=-8,
                yshift=10,
                font={"size": 11, "color": TOKENS["ink"]},
            )
            fig.add_trace(
                go.Scatter(
                    x=[rp_x], y=[rp_y],
                    mode="markers+text", text=["Risk parity"], textposition="top left",
                    marker={"color": TOKENS.get("teal", "#0D9488"), "symbol": "triangle-up", "size": 9},
                    textfont={"size": 10.5, "color": TOKENS["muted"]},
                    name="Risk parity (ERC)",
                )
            )
            fig.add_trace(
                go.Scatter(
                    x=[eq_x], y=[eq_y],
                    mode="markers+text", text=["Your current mix (1/N)"], textposition=eq_pos,
                    marker={"color": TOKENS["amber"], "symbol": "diamond", "size": 10},
                    textfont={"size": 11, "color": TOKENS["ink"]},
                    name="Current equal-weight mix",
                )
            )
            fig.update_layout(
                height=435,
                margin={"l": 46, "r": 24, "t": 22, "b": 46},
                paper_bgcolor="#FFFFFF",
                plot_bgcolor="#FFFFFF",
                showlegend=False,
                font={"family": "Source Sans Pro, sans-serif", "size": 11.5, "color": TOKENS["muted"]},
                xaxis={
                    "title": "Risk (annual volatility %)",
                    "gridcolor": "#EDF1F7",
                    "zeroline": False,
                    "ticksuffix": "%",
                    "range": [x_min - left_pad, x_max + 0.14 * x_span],
                    "fixedrange": True,
                },
                yaxis={
                    "title": "Return a year (%)",
                    "gridcolor": "#EDF1F7",
                    "zeroline": False,
                    "ticksuffix": "%",
                    "range": [y_min - 0.18 * y_span, y_max + 0.16 * y_span],
                    "fixedrange": True,
                },
            )
            st.plotly_chart(fig, width="stretch", config={"displayModeBar": False}, key="opt_frontier_chart")

        exp_port = state.build_portfolio_explanation_for_ui(opt["weights"], names, opt.get("categories"), opt)
        with st.container(border=True):
            ds = exp_port["diversification_summary"]
            el, er = st.columns([1.8, 1.0])
            with el:
                st.markdown("<div class='bs-panel-title'>Portfolio intelligence, weaknesses & stress scenarios</div>", unsafe_allow_html=True)
            with er:
                g_tone = "gain" if ds["grade"] == "Well-diversified" else ("amber" if ds["grade"] == "Moderately concentrated" else "loss")
                st.markdown(f"<div style='text-align:right;'>{chip_html(ds['grade'], g_tone)}</div>", unsafe_allow_html=True)
            st.markdown(
                f"<div style='font-size:12px;color:{TOKENS['ink']};margin-top:4px;'><b>Diversification (Portfolio fact):</b> {esc(ds['narrative'])}</div>",
                unsafe_allow_html=True,
            )
            wk_html = []
            for wk in exp_port["weaknesses"]:
                sev = wk["severity"]
                wtone = "loss" if sev == "High" else ("amber" if sev == "Moderate" else ("tint" if sev == "Info" else "gain"))
                wk_html.append(
                    f"<div style='font-size:12px;margin-top:6px;'>{chip_html(sev, wtone)} "
                    f"<b>{esc(wk['issue'])}:</b> <span style='color:{TOKENS['muted']};'>{esc(wk['detail'])}</span></div>"
                )
            st.markdown("".join(wk_html), unsafe_allow_html=True)

            stress = exp_port.get("stress_tests") or []
            if stress:
                st.markdown("<div style='font-size:12px;font-weight:600;margin:10px 0 4px 0;'>Stress sensitivity & historical episodes</div>", unsafe_allow_html=True)
                stbl = ["<table class='bs-table'><thead><tr><th>Regime</th><th>Basis</th><th style='text-align:right;'>Impact</th></tr></thead><tbody>"]
                for sr in stress:
                    ev = float(sr["estimated_return"])
                    scol = TOKENS["gain"] if ev >= 0 else TOKENS["loss"]
                    stbl.append(
                        f"<tr><td>{esc(sr['regime'])}</td>"
                        f"<td style='color:{TOKENS['muted']};font-size:11.5px;'>{esc(sr['note'])}</td>"
                        f"<td style='text-align:right;font-weight:600;color:{scol};'>{format_pct(ev, 1, signed=True)}</td></tr>"
                    )
                stbl.append("</tbody></table>")
                st.markdown("".join(stbl), unsafe_allow_html=True)

    with col_right:
        with st.container(border=True):
            sm_l, sm_r = st.columns([1.2, 1.4])
            with sm_l:
                st.markdown("<div class='bs-panel-title'>Suggested mix</div>", unsafe_allow_html=True)
            with sm_r:
                st.markdown(f"<div style='text-align:right;'>{chip_html(opt.get('objective_label', 'Best return for the risk'), 'tint')}</div>", unsafe_allow_html=True)

            w_opt = opt["weights"]
            w_eq = opt["eq_weights"]
            div_info = opt.get("diversification") or {}
            rc_list = div_info.get("risk_contributions") or list(w_opt)
            st.markdown(allocation_ribbon_html(list(w_opt), names), unsafe_allow_html=True)

            rows = sorted(zip(names, w_eq, w_opt, rc_list), key=lambda x: -x[2])
            tbl = ["<table class='bs-table'><thead><tr><th>Fund</th><th style='text-align:right;'>Today</th><th style='text-align:right;'>Suggested</th><th style='text-align:right;'>Risk share</th></tr></thead><tbody>"]
            for nm, we, wo, rc in rows:
                tbl.append(
                    f"<tr><td style='font-weight:500;'>{esc(format_scheme_name(nm, max_len=32))}</td>"
                    f"<td style='text-align:right;color:{TOKENS['muted']};'>{we * 100:.0f}%</td>"
                    f"<td style='text-align:right;font-weight:600;'>{wo * 100:.0f}%</td>"
                    f"<td style='text-align:right;color:{TOKENS['muted']};'>{float(rc) * 100:.0f}%</td></tr>"
                )
            tbl.append("</tbody></table>")
            st.markdown("".join(tbl), unsafe_allow_html=True)

        with st.container(border=True):
            st.markdown("<div class='bs-panel-title'>Portfolio & benchmark comparison</div>", unsafe_allow_html=True)
            sh_color = TOKENS["gain"] if opt_m["sharpe"] >= eq_m["sharpe"] else TOKENS["loss"]
            bm_comp = opt.get("benchmark_comp")
            bm_lbl = str(opt.get("benchmark_label") or "NIFTY 500")
            comp_rows = [
                ("Suggested mix", opt_m, True),
                ("Risk parity (ERC)", rp_m, False),
                ("1/N Equal weight", eq_m, False),
            ]
            ctbl = ["<table class='bs-table' style='margin-top:4px;'><thead><tr><th>Mix</th><th style='text-align:right;'>Ret</th><th style='text-align:right;'>Vol</th><th style='text-align:right;'>Sharpe</th><th style='text-align:right;'>Max DD</th></tr></thead><tbody>"]
            for label, mvals, hi in comp_rows:
                st_w = f"font-weight:600;color:{TOKENS['cobalt']};" if hi else ""
                sh_c = sh_color if hi else ""
                ctbl.append(
                    f"<tr><td style='{st_w}'>{esc(label)}</td>"
                    f"<td style='text-align:right;{st_w}'>{format_pct(mvals['ret'], 1)}</td>"
                    f"<td style='text-align:right;'>{format_pct(mvals['vol'], 1)}</td>"
                    f"<td style='text-align:right;{sh_c}'>{mvals['sharpe']:.2f}</td>"
                    f"<td style='text-align:right;'>{format_pct(mvals['max_dd'], 1)}</td></tr>"
                )
            if bm_comp:
                ctbl.append(
                    f"<tr><td style='color:{TOKENS['muted']};'>{esc(bm_lbl)}</td>"
                    f"<td style='text-align:right;color:{TOKENS['muted']};'>{format_pct(bm_comp['bm_ret'], 1)}</td>"
                    f"<td style='text-align:right;color:{TOKENS['muted']};'>{format_pct(bm_comp['bm_vol'], 1)}</td>"
                    f"<td style='text-align:right;color:{TOKENS['muted']};'>{bm_comp['bm_sharpe']:.2f}</td>"
                    f"<td style='text-align:right;color:{TOKENS['muted']};'>{format_pct(bm_comp['bm_max_dd'], 1)}</td></tr>"
                )
            ctbl.append("</tbody></table>")
            st.markdown("".join(ctbl), unsafe_allow_html=True)

            cost_info = opt.get("cost_analysis") or {}
            cov_notes = opt.get("cov_notes") or {}
            eff_n = div_info.get("effective_n", len(fids))
            div_ratio = div_info.get("diversification_ratio", 1.0)
            avg_corr = div_info.get("avg_pairwise_corr", 0.0)
            turn_pct = (cost_info.get("one_way_turnover") or 0.0) * 100.0
            ter_txt = f"{cost_info['target_ter_pct']:.2f}%" if cost_info.get("target_ter_pct") is not None else "-"
            load_txt = f"{cost_info['estimated_exit_load_pct']:.2f}%" if cost_info.get("estimated_exit_load_pct") is not None else "-"
            bm_rel_txt = f" · Corr {bm_comp['corr']:.2f}, Beta {bm_comp['beta']:.2f}" if bm_comp else ""
            st.markdown(
                f"<div style='font-size:12px;color:{TOKENS['muted']};margin:6px 0 8px 0;'>"
                f"Effective bets: <b>{eff_n:.2f} / {len(fids)}</b> · Div ratio: <b>{div_ratio:.2f}</b> · Avg corr: <b>{avg_corr:.2f}</b>{esc(bm_rel_txt)}<br/>"
                f"Turnover vs 1/N: <b>{turn_pct:.1f}%</b> · Weighted TER: <b>{ter_txt}</b> · Est exit-load drag: <b>{load_txt}</b>"
                "</div>",
                unsafe_allow_html=True,
            )
            if cov_notes:
                with st.expander("Covariance assumptions & limitations"):
                    st.markdown(
                        f"<div style='font-size:12px;color:{TOKENS['ink']};'>{esc(cov_notes.get('method_summary', ''))} "
                        f"({cov_notes.get('n_obs', 0)} months across {cov_notes.get('n_funds', len(fids))} funds, {cov_notes.get('obs_per_fund', 0)} obs/fund).</div>",
                        unsafe_allow_html=True,
                    )
                    lims = "".join(f"<li>{esc(x)}</li>" for x in cov_notes.get("limitations", []))
                    if lims:
                        st.markdown(f"<ul style='font-size:11.5px;color:{TOKENS['muted']};margin:6px 0 0 16px;padding:0;'>{lims}</ul>", unsafe_allow_html=True)

            pname = st.text_input("Portfolio name", value="Bluestock growth mix", label_visibility="collapsed", key="opt_pname")
            b1, b2, b3 = st.columns([1.2, 1.1, 1.0])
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
                                "max_cat_weight": ss.get("builder_cat_max", 1.0),
                                "lookback_y": ss["builder_lookback_y"],
                                "cov_method": ss["builder_cov_method"],
                                "rf": ss["risk_free_rate"],
                            },
                        )
                        st.success(f"Saved '{clean_name}' (#{pid}).")
            with b3:
                csv_df = state.pd.DataFrame(
                    [
                        {
                            "scheme_name": nm,
                            "equal_weight_pct": round(we * 100, 2),
                            "suggested_weight_pct": round(wo * 100, 2),
                            "risk_contribution_pct": round(float(rc) * 100, 2),
                        }
                        for nm, we, wo, rc in rows
                    ]
                )
                st.download_button(
                    "Export CSV",
                    data=csv_df.to_csv(index=False).encode("utf-8"),
                    file_name="bluestock_suggested_mix.csv",
                    mime="text/csv",
                    key="opt_csv_dl",
                    width="stretch",
                )

    render_disclosure_footer(status.get("is_synthetic_funds", False), status.get("has_synthetic_sips", True))
