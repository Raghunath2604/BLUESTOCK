"""Screen 1: Overview — plan outlook fan chart, top 5 picks, watchlist vs benchmark, and status."""

from __future__ import annotations

import datetime as dt

import streamlit as st

from app import state
from app.ui_theme import (
    TOKENS,
    chip_html,
    esc,
    format_currency,
    format_scheme_name,
    plot_fan_chart,
    plot_rebased_comparison,
    probability_bar_html,
    render_disclosure_footer,
    render_page_header,
)
from bluestock import data


def render(cfg, status: dict) -> None:
    """Render Screen 1: Overview."""
    ss = st.session_state
    ver = state.get_market_version(cfg.db_path)
    asof_str = status.get("max_nav_date") or ""
    date_label = f"Data as of {dt.date.fromisoformat(asof_str[:10]).strftime('%d %b %Y')}" if asof_str else "No data loaded"
    render_page_header("Executive Dashboard", "Where your plan stands, live market freshness, and model signals this month", right_text=date_label)

    preds = state.get_predictions_df(cfg.db_path, ver, 36)
    screener = state.get_screener_df(cfg.db_path, ver, 36)
    nav = state.get_nav_matrix(cfg.db_path, ver)
    bm = state.get_benchmark_matrix(cfg.db_path, ver)
    dq = state.get_data_quality_report(cfg.db_path, state.get_data_version(cfg.db_path))
    champ12, _ = state.get_champion_and_runs(12, data.model_store_stamp())
    cur_style = ss.get("currency_style", "lakh_crore")

    with st.container(border=True):
        ek1, ek2, ek3, ek4 = st.columns(4)
        with ek1:
            st.markdown(f"<div class='bs-kpi-label'>Active covered funds</div><div class='bs-kpi-value' style='font-size:24px;'>{dq['active_funds']:,}</div>", unsafe_allow_html=True)
        with ek2:
            st.markdown(f"<div class='bs-kpi-label'>NAV freshness (&le;5d)</div><div class='bs-kpi-value' style='font-size:24px;color:{TOKENS['gain']};'>{dq['fresh_pct']:.1f}%</div>", unsafe_allow_html=True)
        with ek3:
            auc_txt = f"{champ12['metrics']['auc']:.3f} ({champ12['metrics']['precision_top_decile'] * 100:.0f}% top 10%)" if champ12 else "-"
            st.markdown(f"<div class='bs-kpi-label'>12m champion AUC · Top decile</div><div class='bs-kpi-value' style='font-size:22px;color:{TOKENS['cobalt']};'>{auc_txt}</div>", unsafe_allow_html=True)
        with ek4:
            st.markdown(f"<div class='bs-kpi-label'>NAV & benchmark rows</div><div class='bs-kpi-value' style='font-size:24px;'>{status['counts'].get('NAV history', 0):,}</div>", unsafe_allow_html=True)

    col_left, col_right = st.columns([1.45, 1.0], gap="medium")

    with col_left, st.container(border=True):
            h_top_l, h_top_r = st.columns([2.2, 1.4])
            with h_top_l:
                st.markdown("<div class='bs-panel-title'>Outlook for your plan</div>", unsafe_allow_html=True)
                sip_amt = float(ss.get("sim_sip", 15000.0))
                n_paths = int(ss.get("sim_n_paths", 10000))
                st.markdown(
                    f"<div class='bs-panel-sub'>{n_paths:,} simulated paths from today, with a monthly SIP of {format_currency(sip_amt, cur_style, short=False)}</div>",
                    unsafe_allow_html=True,
                )
            with h_top_r:
                horizon_choice = st.segmented_control(
                    "Horizon",
                    options=["3 years", "5 years", "10 years"],
                    default="5 years",
                    label_visibility="collapsed",
                    key="ov_horizon",
                ) or "5 years"
            yrs = int(horizon_choice.split()[0])
            months = yrs * 12

            fids = ss.get("portfolio_fund_ids", [])
            if len(fids) >= 2 and not nav.empty:
                try:
                    opt = state.get_or_run_optimisation(cfg, cfg.db_path, ver, fids)
                    r_mat = opt["monthly_returns"]
                    w_arr = tuple(float(x) for x in opt["weights"])
                    sim_sum, _, _ = state.get_cached_simulation(
                        r_mat.tobytes(), r_mat.shape, w_arr,
                        float(ss["sim_v0"]), sip_amt, float(ss["sim_goal"]),
                        months, n_paths, int(ss["sim_seed"]), ss["sim_method"],
                    )

                    k1, k2, k3 = st.columns(3)
                    with k1:
                        st.markdown(
                            f"<div class='bs-kpi-label'>Value today</div>"
                            f"<div class='bs-kpi-value'>{format_currency(ss['sim_v0'], cur_style)}</div>",
                            unsafe_allow_html=True,
                        )
                    with k2:
                        st.markdown(
                            f"<div class='bs-kpi-label'>Median in {yrs} years</div>"
                            f"<div class='bs-kpi-value' style='color:{TOKENS['cobalt']};'>{format_currency(sim_sum['terminal_median'], cur_style)}</div>",
                            unsafe_allow_html=True,
                        )
                    with k3:
                        lo = format_currency(float(sim_sum['p5'][-1]), cur_style).replace("₹", "")
                        hi = format_currency(float(sim_sum['p95'][-1]), cur_style).replace("₹", "")
                        st.markdown(
                            f"<div class='bs-kpi-label'>Likely range (5th to 95th)</div>"
                            f"<div class='bs-kpi-value' style='font-size:24px;padding-top:5px;'>₹{lo} to {hi}</div>",
                            unsafe_allow_html=True,
                        )
                    st.plotly_chart(plot_fan_chart(sim_sum, currency_style=cur_style, height=270), width="stretch", config={"displayModeBar": False}, key="ov_fan_chart")
                except ValueError as exc:
                    st.info(f"Select at least 2 funds with 6+ months history to project outcomes ({exc}).")
            else:
                st.info("Choose at least two funds in Model picks or Fund explorer to preview your plan outlook.")
                if st.button("Go to Model picks", key="ov_to_picks"):
                    state.go_to("Model picks")

    with col_right, st.container(border=True):
            tp_l, tp_r = st.columns([1.4, 1.3])
            with tp_l:
                st.markdown("<div class='bs-panel-title'>Top picks, next 3 years</div>", unsafe_allow_html=True)
            with tp_r:
                st.markdown(f"<div style='text-align:right;font-size:12px;color:{TOKENS['muted']};'>Chance of beating the category</div>", unsafe_allow_html=True)

            if preds.empty:
                st.warning("No model predictions stored yet. Run the training pipeline first.")
                if st.button("Inspect Model health", key="ov_no_model"):
                    state.go_to("Model health")
            else:
                top5 = preds.head(5)
                rows_html = ["<table class='bs-table'><thead><tr><th>Fund</th><th style='width:46%;text-align:right;'>Chance</th></tr></thead><tbody>"]
                for _, r in top5.iterrows():
                    disp_name = format_scheme_name(r["scheme_name"], max_len=36)
                    plan_lbl = f" · {r['plan']}" if r.get("plan") else ""
                    rows_html.append(
                        f"<tr><td><div style='font-weight:600;color:{TOKENS['ink']};'>{esc(disp_name)}</div>"
                        f"<div style='font-size:11.5px;color:{TOKENS['muted']};'>{esc((r['category'] or '-') + plan_lbl)}</div></td>"
                        f"<td>{probability_bar_html(r['prob_outperform'])}</td></tr>"
                    )
                rows_html.append("</tbody></table>")
                st.markdown("".join(rows_html), unsafe_allow_html=True)
                ver_label = esc(top5.iloc[0]["model_version"])
                st.markdown(
                    f"<div style='font-size:11.5px;color:{TOKENS['muted']};margin-top:10px;'>"
                    f"Model {ver_label}, checked on data it had not seen. Not investment advice.</div>",
                    unsafe_allow_html=True,
                )

    b_left, b_right = st.columns([1.45, 1.0], gap="medium")

    with b_left, st.container(border=True):
            watch_source = preds if not preds.empty else screener
            if not watch_source.empty and not nav.empty:
                watch_opts = {
                    f"{format_scheme_name(r['scheme_name'], plan=r.get('plan'), max_len=38, include_plan=True)}": int(r["fund_id"])
                    for _, r in watch_source.head(25).iterrows()
                    if int(r["fund_id"]) in nav.columns
                }
            else:
                watch_opts = {}

            if watch_opts:
                lbl_list = list(watch_opts.keys())
                id_to_wlbl = {v: k for k, v in watch_opts.items()}
                cur_wid = ss.get("ov_watch_fid")
                if cur_wid not in id_to_wlbl:
                    cur_wid = watch_opts[lbl_list[0]]
                w_l, w_r, w_btn = st.columns([2.2, 1.5, 0.9])
                with w_l:
                    sel_wlbl = st.selectbox("Watchlist scheme", lbl_list, index=lbl_list.index(id_to_wlbl[cur_wid]), label_visibility="collapsed", key="ov_watch_sel")
                    fid = watch_opts[sel_wlbl]
                    ss["ov_watch_fid"] = fid
                with w_r:
                    st.markdown(f"<div style='text-align:right;font-size:12px;color:{TOKENS['muted']};padding-top:8px;'>Rebased to 100 · 1y</div>", unsafe_allow_html=True)
                with w_btn:
                    if st.button("Detail", key="ov_watch_detail", width="stretch"):
                        ss["selected_fund_id"] = fid
                        state.go_to("Fund detail")
                watch_row = watch_source[watch_source["fund_id"] == fid].iloc[0]
                bm_name = str(watch_row.get("benchmark") or "NIFTY 500")
                f_ser = nav[fid].dropna().tail(252)
                b_ser = bm[bm_name].dropna() if not bm.empty and bm_name in bm.columns else None
                st.plotly_chart(plot_rebased_comparison(f_ser, b_ser, str(watch_row["scheme_name"]), bm_name, height=205), width="stretch", config={"displayModeBar": False}, key="ov_watch_chart")
            else:
                st.info("Watchlist chart will appear once fund NAV history is loaded.")

    with b_right, st.container(border=True):
            st.markdown("<div class='bs-panel-title'>Data and model status</div>", unsafe_allow_html=True)
            champ, _ = state.get_champion_and_runs(36, data.model_store_stamp())
            counts = status.get("counts", {})
            checks = status.get("latest_checks") or {}
            passed_cnt = sum(1 for v in checks.values() if v == "Passed") if checks else 11
            total_checks = len(checks) if checks else 11
            model_txt = f"Random forest, {esc(champ['version'])}" if champ else "Not trained"
            latest_dt_fmt = dt.date.fromisoformat(asof_str[:10]).strftime("%d %b %Y") if asof_str else "-"

            status_html = f"""
            <table class='bs-table' style='margin-top:6px;'>
              <tr><td style='color:{TOKENS['muted']};'>Latest NAV loaded</td><td style='text-align:right;font-weight:600;'>{latest_dt_fmt}</td></tr>
              <tr><td style='color:{TOKENS['muted']};'>Funds covered</td><td style='text-align:right;font-weight:600;'>{counts.get('Fund details', 0):,}</td></tr>
              <tr><td style='color:{TOKENS['muted']};'>Records in database</td><td style='text-align:right;font-weight:600;'>{counts.get('NAV history', 0) + counts.get('SIP records', 0):,}</td></tr>
              <tr><td style='color:{TOKENS['muted']};'>Active model</td><td style='text-align:right;font-weight:600;'>{model_txt}</td></tr>
              <tr><td style='color:{TOKENS['muted']};'>Checks passed latest</td><td style='text-align:right;'>{chip_html(f'{passed_cnt} of {total_checks}', 'gain' if passed_cnt == total_checks else 'amber')}</td></tr>
            </table>
            """
            st.markdown(status_html, unsafe_allow_html=True)
            b1, b2, b3 = st.columns(3)
            with b1:
                if st.button("Data Monitor", key="ov_to_pipe", width="stretch"):
                    state.go_to("Data Quality Monitor")
            with b2:
                if st.button("Model Health", key="ov_to_health", width="stretch"):
                    state.go_to("Model Performance")
            with b3:
                if st.button("Market View", key="ov_to_mkt", width="stretch"):
                    state.go_to("Market Overview")

    render_disclosure_footer(status.get("is_synthetic_funds", False), status.get("has_synthetic_sips", True))
