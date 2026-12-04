"""Screen 7: Explainable AI — separated facts, ML feature attribution, risk drivers, and portfolio diagnostics."""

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
    """Render Screen 7: Explainable AI."""
    ss = st.session_state
    ver = state.get_market_version(cfg.db_path)
    asof_str = status.get("max_nav_date") or ""
    date_label = f"Data as of {dt.date.fromisoformat(asof_str[:10]).strftime('%d %b %Y')}" if asof_str else ""
    render_page_header("Explainable AI", "Why the model ranks a scheme, what risks exist, and what portfolio weaknesses matter", right_text=date_label)

    mode = st.segmented_control(
        "Explainability lens",
        ["Scheme attribution", "Portfolio intelligence"],
        default="Scheme attribution",
        key="xai_mode",
    ) or "Scheme attribution"

    screener = state.get_screener_df(cfg.db_path, ver, int(ss.get("picks_horizon", 36)))
    nav = state.get_nav_matrix(cfg.db_path, ver)
    bm = state.get_benchmark_matrix(cfg.db_path, ver)
    rf = float(ss.get("risk_free_rate", cfg.risk_free_rate))

    if mode == "Scheme attribution":
        if screener.empty:
            st.warning("No schemes available yet.")
            render_disclosure_footer(status.get("is_synthetic_funds", False), status.get("has_synthetic_sips", True))
            return

        c_sel, c_h = st.columns([2.2, 1.0])
        id_map = {
            f"{r['scheme_name']} ({r['category'] or '-'} · {r['plan'] or '-'})": int(r["fund_id"])
            for _, r in screener.iterrows()
        }
        rev_map = {v: k for k, v in id_map.items()}
        cur_fid = ss.get("selected_fund_id")
        if cur_fid not in rev_map:
            cur_fid = int(screener.iloc[0]["fund_id"])
        with c_sel:
            chosen = st.selectbox("Inspect scheme", list(id_map.keys()), index=list(id_map.keys()).index(rev_map[cur_fid]), key="xai_fund_sel")
            fid = id_map[chosen]
            ss["selected_fund_id"] = fid
        with c_h:
            h_m = st.selectbox("Horizon", [12, 24, 36, 60], index=[12, 24, 36, 60].index(int(ss.get("picks_horizon", 36))), format_func=lambda m: f"{m} months", key="xai_hor_sel")

        row = screener[screener["fund_id"] == fid].iloc[0]
        bname = str(row.get("benchmark") or "NIFTY 500")
        f_ser = nav[fid].dropna() if not nav.empty and fid in nav.columns else pd.Series(dtype=float)
        b_ser = bm[bname].dropna() if not bm.empty and bname in bm.columns else None
        risk_sum = metrics.fund_risk_summary(f_ser, b_ser, rf=rf)
        drivers = state.compute_fund_drivers_for_row(fid, horizon_m=h_m, db_path=cfg.db_path, version=ver)
        champ, _ = state.get_champion_and_runs(h_m, data.model_store_stamp())
        exp_f = state.build_fund_explanation_for_ui(row, risk_sum, h_m, cfg.db_path, ver)

        col_l, col_r = st.columns([1.35, 1.0], gap="medium")
        with col_l, st.container(border=True):
            st.markdown("<div class='bs-panel-title'>Per-feature model score attribution (perturbation vs training median)</div>", unsafe_allow_html=True)
            if not drivers:
                st.info("Per-fund perturbation drivers are unavailable (under 3 years of history or champion model missing).")
            else:
                top_d = drivers[:10][::-1]
                vals = [float(d["impact_pts"]) for d in top_d]
                cols = [TOKENS["cobalt"] if v >= 0 else TOKENS["amber"] for v in vals]
                fig_d = go.Figure(
                    go.Bar(
                        x=vals,
                        y=[str(d["label"]) for d in top_d],
                        orientation="h",
                        marker_color=cols,
                    )
                )
                fig_d.update_layout(
                    height=310,
                    margin={"l": 140, "r": 20, "t": 10, "b": 28},
                    paper_bgcolor="#FFFFFF",
                    plot_bgcolor="#FFFFFF",
                    xaxis={"title": "Probability shift (percentage points)", "gridcolor": "#EDF1F7", "zeroline": True, "zerolinecolor": TOKENS["ink"], "fixedrange": True},
                    yaxis={"showgrid": False, "fixedrange": True},
                    font={"family": "Source Sans Pro, sans-serif", "size": 11, "color": TOKENS["muted"]},
                )
                st.plotly_chart(fig_d, width="stretch", config={"displayModeBar": False}, key="xai_driver_chart")

            if champ and champ.get("feature_importances"):
                st.markdown("<div style='font-size:12px;font-weight:600;margin-top:8px;'>Global model validation permutation top drivers</div>", unsafe_allow_html=True)
                fi_line = ", ".join(f"{d['feature']} ({d['importance']:+.3f})" for d in champ["feature_importances"][:5])
                st.caption(fi_line)

        with col_r:
            ms = exp_f["model_signals"]
            bc = exp_f["benchmark_comparison"]
            hf = exp_f["historical_facts"]
            with st.container(border=True):
                st.markdown("<div class='bs-panel-title'>Prediction vs historical reality</div>", unsafe_allow_html=True)
                cal_txt = f"{hf['calmar_3y']:.2f}" if hf["calmar_3y"] is not None else "-"
                st.markdown(
                    f"<div style='font-size:12.5px;margin-top:6px;'>{chip_html('Model Prediction', 'tint')}<br/>{esc(ms['narrative'])}</div>"
                    f"<div style='font-size:11px;color:{TOKENS['muted']};margin-top:3px;'>{esc(ms['disclaimer'])}</div>"
                    f"<div style='font-size:12.5px;margin-top:10px;'>{chip_html('Historical Fact', 'gain')}<br/>"
                    f"1y CAGR: <b>{format_pct(hf['ret_1y'], 1)}</b> · 3y CAGR: <b>{format_pct(hf['ret_3y'], 1)}</b> · 5y Max DD: <b>{format_pct(hf['max_dd_5y'], 1)}</b> · Calmar 3y: <b>{cal_txt}</b></div>"
                    f"<div style='font-size:12px;color:{TOKENS['ink']};margin-top:6px;'>{esc(bc['narrative'])}</div>",
                    unsafe_allow_html=True,
                )

            with st.container(border=True):
                st.markdown("<div class='bs-panel-title'>Major risk factors & assumptions</div>", unsafe_allow_html=True)
                for rf_item in exp_f["risk_factors"]:
                    sev = rf_item["severity"]
                    tone = "loss" if sev == "High" else ("amber" if sev == "Moderate" else ("tint" if sev == "Info" else "gain"))
                    st.markdown(
                        f"<div style='font-size:12px;margin-top:6px;'>{chip_html(sev, tone)} <b>{esc(rf_item['factor'])}:</b> "
                        f"<span style='color:{TOKENS['muted']};'>{esc(rf_item['detail'])}</span></div>",
                        unsafe_allow_html=True,
                    )
                with st.expander("Analytical assumptions"):
                    for a in exp_f["assumptions"]:
                        st.markdown(f"- {a}")
    else:
        fids = list(ss.get("portfolio_fund_ids", []))
        if len(fids) < 2:
            st.info("Build or select at least two funds in Portfolio Builder to inspect portfolio intelligence.")
            if st.button("Open Portfolio Builder", key="xai_to_pb"):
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
        id_to_name = screener.set_index("fund_id")["scheme_name"].to_dict() if not screener.empty else {}
        names = [id_to_name.get(i, f"Fund {i}") for i in ordered_fids]
        exp_p = state.build_portfolio_explanation_for_ui(opt["weights"], names, opt.get("categories"), opt)
        rc = (opt.get("diversification") or {}).get("risk_contributions") or list(opt["weights"])

        col_l, col_r = st.columns([1.35, 1.0], gap="medium")
        with col_l, st.container(border=True):
            st.markdown("<div class='bs-panel-title'>Capital weight vs portfolio risk contribution</div>", unsafe_allow_html=True)
            short_names = [format_scheme_name(n, max_len=24) for n in names]
            fig_rc = go.Figure(
                data=[
                    go.Bar(name="Capital weight %", x=short_names, y=[float(w) * 100.0 for w in opt["weights"]], marker_color=TOKENS["cobalt"]),
                    go.Bar(name="Risk contribution %", x=short_names, y=[float(x) * 100.0 for x in rc], marker_color=TOKENS["amber"]),
                ]
            )
            fig_rc.update_layout(
                barmode="group",
                height=300,
                margin={"l": 42, "r": 14, "t": 12, "b": 60},
                paper_bgcolor="#FFFFFF",
                plot_bgcolor="#FFFFFF",
                legend={"orientation": "h", "y": 1.12, "x": 0},
                yaxis={"ticksuffix": "%", "gridcolor": "#EDF1F7", "fixedrange": True},
                xaxis={"showgrid": False, "fixedrange": True, "tickangle": -15},
                font={"family": "Source Sans Pro, sans-serif", "size": 11, "color": TOKENS["muted"]},
            )
            st.plotly_chart(fig_rc, width="stretch", config={"displayModeBar": False}, key="xai_rc_chart")

        with col_r, st.container(border=True):
            ds = exp_p["diversification_summary"]
            st.markdown(
                f"<div class='bs-panel-title'>Portfolio verdict: {chip_html(ds['grade'], 'gain' if ds['grade'] == 'Well-diversified' else 'amber')}</div>",
                unsafe_allow_html=True,
            )
            st.markdown(f"<div style='font-size:12.5px;margin-top:6px;'>{esc(ds['narrative'])}</div>", unsafe_allow_html=True)
            st.markdown("<div style='font-size:12px;font-weight:600;margin-top:10px;'>Weaknesses & structural checks</div>", unsafe_allow_html=True)
            for wk in exp_p["weaknesses"]:
                sev = wk["severity"]
                tone = "loss" if sev == "High" else ("amber" if sev == "Moderate" else ("tint" if sev == "Info" else "gain"))
                st.markdown(
                    f"<div style='font-size:12px;margin-top:6px;'>{chip_html(sev, tone)} <b>{esc(wk['issue'])}:</b> "
                    f"<span style='color:{TOKENS['muted']};'>{esc(wk['detail'])}</span> "
                    f"<div style='font-size:11px;color:{TOKENS['cobalt']};margin-left:10px;'>Consideration: {esc(wk['remedy'])}</div></div>",
                    unsafe_allow_html=True,
                )
            with st.expander("Portfolio modelling assumptions"):
                for a in exp_p["assumptions"]:
                    st.markdown(f"- {a}")

    render_disclosure_footer(status.get("is_synthetic_funds", False), status.get("has_synthetic_sips", True))
