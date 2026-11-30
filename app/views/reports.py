"""Screen 11: Reports — toggleable sections, live preview sheet, and ReportLab PDF export."""

from __future__ import annotations

import datetime as dt

import streamlit as st

from app import state
from app.ui_theme import (
    TOKENS,
    allocation_ribbon_html,
    esc,
    format_currency,
    format_pct,
    format_scheme_name,
    plot_fan_chart,
    render_disclosure_footer,
    render_page_header,
)
from bluestock import data, optimise, report


def render(cfg, status: dict) -> None:
    """Render Screen 11: Reports."""
    ss = st.session_state
    ver = state.get_market_version(cfg.db_path)
    port_ver = state.get_portfolio_version(cfg.db_path)
    cur_style = ss.get("currency_style", "lakh_crore")
    asof_str = status.get("max_nav_date") or ""
    date_label = f"Data as of {dt.date.fromisoformat(asof_str[:10]).strftime('%d %b %Y')}" if asof_str else ""
    render_page_header("Reports", "Turn any portfolio into a document you can keep or share", right_text=date_label)

    saved_df = state.get_saved_portfolios(cfg.db_path, port_ver)
    screener = state.get_screener_df(cfg.db_path, ver, 36)

    port_choices = ["Active mix (current session)"]
    saved_map = {}
    if not saved_df.empty:
        for _, r in saved_df.iterrows():
            lbl = f"{r['name']} ({int(r['n_funds'])} funds) #{int(r['portfolio_id'])}"
            port_choices.append(lbl)
            saved_map[lbl] = int(r["portfolio_id"])

    left_col, right_col = st.columns([1.0, 1.9], gap="medium")
    sel_port = ss.get("rep_port_sel", "Active mix (current session)")
    if sel_port not in port_choices:
        sel_port = port_choices[0]

    with left_col, st.container(border=True):
        st.markdown("<div class='bs-panel-title'>Report contents</div>", unsafe_allow_html=True)
        sel_port = st.selectbox("Portfolio", port_choices, key="rep_port_sel")
        sec_summary = st.toggle("Summary and suggested mix", value=True, key="rep_s_sum")
        sec_rr = st.toggle("Risk and return chart", value=True, key="rep_s_rr")
        sec_outlook = st.toggle("Five-year outlook", value=True, key="rep_s_out")
        sec_funds = st.toggle("Fund-by-fund details", value=True, key="rep_s_fund")
        sec_method = st.toggle("How the model was tested", value=False, key="rep_s_meth")
        st.toggle("Disclosures (mandatory)", value=True, disabled=True, key="rep_s_disc")

        if sel_port == "Active mix (current session)":
            fids = list(ss.get("portfolio_fund_ids", []))
            port_title = f"Growth mix ({len(fids)} funds)"
            saved_weights_map = None
            saved_params = None
        else:
            loaded = state.load_portfolio_for_ui(cfg.db_path, saved_map[sel_port])
            wdf = loaded["weights_df"]
            fids = [int(x) for x in wdf["fund_id"].tolist()]
            saved_weights_map = dict(zip(wdf["fund_id"].astype(int), wdf["weight"].astype(float)))
            saved_params = loaded.get("params") or {}
            port_title = loaded["name"]

        ready = len(fids) >= 2
        if not ready:
            st.info("Select at least two funds in Model picks or Portfolio builder to build a report.")
        else:
            try:
                if saved_weights_map is None:
                    opt = state.get_or_run_optimisation(cfg, cfg.db_path, ver, fids)
                    weights_vec = list(opt["weights"])
                    opt_info = dict(opt["info"])
                    eq_m = dict(opt["eq_metrics"])
                    opt_m = dict(opt["opt_metrics"])
                    r_mat = opt["monthly_returns"]
                else:
                    lb_y = int(saved_params.get("lookback_y", ss["builder_lookback_y"]))
                    cov_m = str(saved_params.get("cov_method", ss["builder_cov_method"]))
                    rf_val = float(saved_params.get("rf", ss["risk_free_rate"]))
                    nav_mat = state.get_nav_matrix(cfg.db_path, ver)
                    r_df = data.monthly_returns(nav_mat, fids).tail(lb_y * 12).dropna()
                    if len(r_df) < 6:
                        raise ValueError("Saved portfolio funds have fewer than 6 overlapping monthly observations.")
                    r_mat = r_df.values
                    weights_vec = [float(saved_weights_map[int(c)]) for c in r_df.columns]
                    mu_v, cov_v = optimise.estimate_inputs(r_mat, shrink_mu=float(cfg.optimiser["shrink_mu"]), cov_method=cov_m)
                    w_eq, _ = optimise.equal_weight_stats(mu_v, cov_v, rf=rf_val)
                    eq_m = optimise.portfolio_metrics(w_eq, r_mat, mu_v, cov_v, rf=rf_val)
                    opt_m = optimise.portfolio_metrics(weights_vec, r_mat, mu_v, cov_v, rf=rf_val)
                    opt_info = {**opt_m, "equal_weight": eq_m}
                    fids = [int(c) for c in r_df.columns]

                sip_amt = float(ss["sim_sip"])
                v0 = float(ss["sim_v0"])
                months = int(ss["sim_months"])
                sim_sum, _, _ = state.get_cached_simulation(
                    r_mat.tobytes(),
                    r_mat.shape,
                    tuple(float(w) for w in weights_vec),
                    v0,
                    sip_amt,
                    float(ss["sim_goal"]),
                    months,
                    int(ss["sim_n_paths"]),
                    int(ss["sim_seed"]),
                    ss["sim_method"],
                )

                funds_sub = screener[screener["fund_id"].isin(fids)].copy()
                order_map = {fid: i for i, fid in enumerate(fids)}
                funds_sub["_ord"] = funds_sub["fund_id"].map(order_map)
                funds_sub = funds_sub.sort_values("_ord").drop(columns=["_ord"])

                champ, _ = state.get_champion_and_runs(36, data.model_store_stamp())
                sections_cfg = {
                    "summary": sec_summary,
                    "risk_return": sec_rr,
                    "outlook": sec_outlook,
                    "fund_details": sec_funds,
                    "model_method": sec_method,
                    "disclosures": True,
                }
                pdf_bytes = report.generate_portfolio_pdf(
                    port_title,
                    funds_sub,
                    weights_vec,
                    opt_info,
                    sim_sum,
                    model_summary=champ,
                    sections=sections_cfg,
                    sip_amount=sip_amt,
                    asof_date=dt.date.fromisoformat(asof_str[:10]).strftime("%d %b %Y") if asof_str else None,
                    is_synthetic_data=status.get("is_synthetic_funds", False),
                )

                c_dl, c_cp = st.columns(2)
                with c_dl:
                    st.download_button(
                        "Download PDF",
                        data=pdf_bytes,
                        file_name="bluestock_portfolio_review.pdf",
                        mime="application/pdf",
                        width="stretch",
                    )
                with c_cp:
                    copy_lbl = "Hide text summary" if ss.get("rep_show_copy") else "Copy summary"
                    if st.button(copy_lbl, key="rep_copy", width="stretch"):
                        ss["rep_show_copy"] = not bool(ss.get("rep_show_copy", False))
                        st.rerun()
            except ValueError as exc:
                ready = False
                st.error(str(exc))

    if ready:
        with right_col, st.container(border=True):
            ph_l, ph_r = st.columns([2, 1])
            with ph_l:
                st.markdown("<div style='font-weight:600;font-size:13px;'>Bluestock</div>", unsafe_allow_html=True)
            with ph_r:
                st.markdown(f"<div style='text-align:right;font-size:12px;color:{TOKENS['muted']};'>{dt.date.fromisoformat(asof_str[:10]).strftime('%d %b %Y') if asof_str else ''}</div>", unsafe_allow_html=True)

            st.markdown(f"<h2 style='font-family:Source Serif Pro,Georgia,serif;font-size:24px;margin:8px 0 2px 0;'>{esc(port_title)}: portfolio review</h2>", unsafe_allow_html=True)
            st.markdown(f"<div class='bs-panel-sub'>{len(fids)} funds, SIP of {format_currency(sip_amt, cur_style, short=False)} a month, {months // 12}-year view</div>", unsafe_allow_html=True)

            if sec_summary:
                st.markdown(allocation_ribbon_html(weights_vec, funds_sub["scheme_name"].tolist()), unsafe_allow_html=True)
                k1, k2, k3 = st.columns(3)
                with k1:
                    st.markdown(f"<div class='bs-kpi-label'>Expected return</div><div class='bs-kpi-value' style='font-size:22px;'>{format_pct(opt_info['ret'], 1)}</div>", unsafe_allow_html=True)
                with k2:
                    st.markdown(f"<div class='bs-kpi-label'>Volatility</div><div class='bs-kpi-value' style='font-size:22px;'>{format_pct(opt_info['vol'], 1)}</div>", unsafe_allow_html=True)
                with k3:
                    st.markdown(f"<div class='bs-kpi-label'>Median in {months // 12} years</div><div class='bs-kpi-value' style='font-size:22px;'>{format_currency(sim_sum['terminal_median'], cur_style)}</div>", unsafe_allow_html=True)

            if sec_rr:
                st.markdown("<div style='font-weight:600;font-size:13px;margin:10px 0 4px 0;'>Risk and return comparison</div>", unsafe_allow_html=True)
                rr_html = (
                    "<table class='bs-table'><thead><tr><th>Measure</th><th style='text-align:right;'>Equal weight</th><th style='text-align:right;'>Portfolio mix</th></tr></thead><tbody>"
                    f"<tr><td>Expected return a year</td><td style='text-align:right;'>{format_pct(eq_m['ret'], 1)}</td><td style='text-align:right;font-weight:600;'>{format_pct(opt_m['ret'], 1)}</td></tr>"
                    f"<tr><td>Annual volatility</td><td style='text-align:right;'>{format_pct(eq_m['vol'], 1)}</td><td style='text-align:right;font-weight:600;'>{format_pct(opt_m['vol'], 1)}</td></tr>"
                    f"<tr><td>Sharpe ratio</td><td style='text-align:right;'>{eq_m['sharpe']:.2f}</td><td style='text-align:right;font-weight:600;'>{opt_m['sharpe']:.2f}</td></tr>"
                    "</tbody></table>"
                )
                st.markdown(rr_html, unsafe_allow_html=True)

            if sec_outlook:
                st.plotly_chart(plot_fan_chart(sim_sum, currency_style=cur_style, height=220), width="stretch", config={"displayModeBar": False}, key="rep_fan_chart")

            if sec_funds:
                st.markdown("<div style='font-weight:600;font-size:13px;margin:8px 0 4px 0;'>Fund-by-fund allocation</div>", unsafe_allow_html=True)
                ftbl = ["<table class='bs-table'><thead><tr><th>Scheme</th><th>Category</th><th style='text-align:right;'>Weight</th></tr></thead><tbody>"]
                for (_, fr), wt in zip(funds_sub.iterrows(), weights_vec):
                    ftbl.append(f"<tr><td>{esc(format_scheme_name(fr['scheme_name'], max_len=38))}</td><td style='color:{TOKENS['muted']};'>{esc(fr['category'])}</td><td style='text-align:right;font-weight:600;'>{wt * 100:.1f}%</td></tr>")
                ftbl.append("</tbody></table>")
                st.markdown("".join(ftbl), unsafe_allow_html=True)

            if sec_method and champ:
                cm = champ["metrics"]
                st.markdown(
                    f"<div style='font-size:12px;color:{TOKENS['muted']};margin-top:8px;'>"
                    f"<b>Validation method:</b> Expanding walk-forward folds with {champ.get('horizon', 36)}-month embargo. "
                    f"Cross-validated balanced accuracy: {cm['balanced_acc'] * 100:.1f}% vs {cm.get('baseline_acc', 0.5) * 100:.1f}% baseline.</div>",
                    unsafe_allow_html=True,
                )

            if ss.get("rep_show_copy"):
                alloc_lines = "\n".join(
                    f"- {fr['scheme_name']} ({fr['category']}): {wt * 100:.1f}%"
                    for (_, fr), wt in zip(funds_sub.iterrows(), weights_vec)
                )
                copy_md = (
                    f"# {port_title}: portfolio review\n"
                    f"Data as of: {dt.date.fromisoformat(asof_str[:10]).strftime('%d %b %Y') if asof_str else 'N/A'}\n"
                    f"Expected return: {format_pct(opt_info['ret'], 1)} | Volatility: {format_pct(opt_info['vol'], 1)} | Sharpe: {opt_info['sharpe']:.2f}\n"
                    f"Median {months // 12}y value (SIP {format_currency(sip_amt, cur_style, short=False)}): {format_currency(sim_sum['terminal_median'], cur_style)}\n\n"
                    f"## Allocation\n{alloc_lines}\n\n"
                    f"Disclosure: {report.DISCLOSURE_TEXT}"
                )
                st.code(copy_md, language="markdown")

            st.markdown(
                f"<div style='border-top:1px solid {TOKENS['rule']};margin-top:14px;padding-top:10px;font-size:11.5px;color:{TOKENS['muted']};'>"
                f"Projections come from simulated markets and are not a promise. {report.DISCLOSURE_TEXT}</div>",
                unsafe_allow_html=True,
            )

    render_disclosure_footer(status.get("is_synthetic_funds", False), status.get("has_synthetic_sips", True))
