"""Screen 2: Fund explorer — filter scheme universe, peer range bars, and 3-fund comparison."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app import state
from app.ui_theme import (
    TOKENS,
    chip_html,
    esc,
    format_pct,
    format_scheme_name,
    peer_range_bar_html,
    probability_bar_html,
    render_disclosure_footer,
    render_page_header,
)


def render(cfg, status: dict) -> None:
    """Render Screen 2: Fund explorer."""
    ss = st.session_state
    ver = state.get_market_version(cfg.db_path)
    df = state.get_screener_df(cfg.db_path, ver, 36)

    hdr_l, hdr_r = st.columns([4, 1.3])
    with hdr_l:
        render_page_header("Fund explorer", f"Filter {len(df):,} schemes and compare them on the same terms")

    if df.empty:
        st.warning("No funds found in the database. Run data ingestion first.")
        if st.button("Go to Data pipeline"):
            state.go_to("Data pipeline")
        render_disclosure_footer(status.get("is_synthetic_funds", False), status.get("has_synthetic_sips", True))
        return

    f_col, t_col = st.columns([1.0, 3.1], gap="medium")

    with f_col, st.container(border=True):
            st.markdown("<div class='bs-panel-title'>Filters</div>", unsafe_allow_html=True)
            cats = ["Equity: all"] + sorted([c for c in df["category"].dropna().unique()])
            sel_cat = st.selectbox("Category", cats, key="fe_cat")
            amcs = ["Any"] + sorted([a for a in df["amc"].dropna().unique()])
            sel_amc = st.selectbox("Fund house", amcs, key="fe_amc")
            max_er = st.slider("Maximum expense ratio", 0.2, 2.5, 2.0, step=0.05, format="%.2f%% a year", key="fe_er")
            min_aum = st.slider("Minimum fund size", 0, 20000, 500, step=250, format="₹%d crore", key="fe_aum")
            track_opt = st.selectbox("Minimum track record", ["All", "1 year", "3 years", "5 years", "10 years"], index=2, key="fe_track")
            default_plan = "Direct" if ss.get("direct_first", True) else "All"
            sel_plan = st.segmented_control("Plan", ["All", "Direct", "Regular"], default=default_plan, key="fe_plan") or "All"
            if st.button("Reset filters", key="fe_reset_filters", width="stretch"):
                for fk in ("fe_cat", "fe_amc", "fe_er", "fe_aum", "fe_track", "fe_plan"):
                    ss.pop(fk, None)
                st.rerun()

    # Apply filters immediately
    filtered = df.copy()
    if sel_cat != "Equity: all":
        filtered = filtered[filtered["category"] == sel_cat]
    if sel_amc != "Any":
        filtered = filtered[filtered["amc"] == sel_amc]
    filtered = filtered[filtered["expense_ratio"].fillna(0.0) <= max_er]
    filtered = filtered[filtered["aum_cr"].fillna(0.0) >= min_aum]
    min_yrs = {"All": 0.0, "1 year": 1.0, "3 years": 3.0, "5 years": 5.0, "10 years": 10.0}[track_opt]
    filtered = filtered[filtered["history_years"].fillna(0.0) >= min_yrs]
    if sel_plan != "All":
        filtered = filtered[filtered["plan"] == sel_plan]
    filtered = filtered.sort_values(["prob_outperform", "ret_3y_ann"], ascending=[False, False], na_position="last")

    # Compute peer quartiles on 3-year annualized return per category across full universe
    peer_stats = (
        df.dropna(subset=["ret_3y_ann"])
        .groupby("category")["ret_3y_ann"]
        .agg(q25=lambda s: float(s.quantile(0.25)), q75=lambda s: float(s.quantile(0.75)), vmin="min", vmax="max")
        .to_dict("index")
    )

    with t_col, st.container(border=True):
            th_l, th_r = st.columns([1.4, 2.0])
            with th_l:
                st.markdown(f"<div class='bs-panel-title'>{len(filtered):,} schemes match</div>", unsafe_allow_html=True)
            with th_r:
                st.markdown(
                    f"<div style='text-align:right;font-size:12px;color:{TOKENS['muted']};'>Sorted by chance of beating the category, 3 years</div>",
                    unsafe_allow_html=True,
                )

            if ss.get("fe_show_compare") and len(ss.get("compare_fund_ids", [])) >= 2:
                cmp_df = df[df["fund_id"].isin(ss["compare_fund_ids"])]
                st.markdown("<div style='font-weight:600;margin:6px 0;'>Side-by-side comparison (up to 3 schemes)</div>", unsafe_allow_html=True)
                st.dataframe(
                    cmp_df[["scheme_name", "category", "plan", "expense_ratio", "aum_cr", "ret_1y_ann", "ret_3y_ann", "worst_fall_5y", "sharpe_12m", "prob_outperform"]].assign(
                        ret_1y_ann=lambda x: (x["ret_1y_ann"] * 100).round(1),
                        ret_3y_ann=lambda x: (x["ret_3y_ann"] * 100).round(1),
                        worst_fall_5y=lambda x: (x["worst_fall_5y"] * 100).round(1),
                        prob_outperform=lambda x: (x["prob_outperform"] * 100).round(0),
                    ),
                    hide_index=True,
                    width="stretch",
                )
                c_b1, c_b2 = st.columns(2)
                with c_b1:
                    if st.button("Use compared schemes in Portfolio Builder", type="primary", key="fe_cmp_to_pb", width="stretch"):
                        ss["portfolio_fund_ids"] = [int(x) for x in cmp_df["fund_id"].tolist()][:8]
                        state.go_to("Portfolio Builder")
                with c_b2:
                    if st.button("Open full Fund Comparison", key="fe_cmp_to_fc", width="stretch"):
                        state.go_to("Fund Comparison")

            row_limit_lbl = ss.get("fe_rows_limit", "15")
            row_limit = len(filtered) if row_limit_lbl == "All" else int(row_limit_lbl)
            display_rows = filtered.head(row_limit)
            rows_html = [
                ("<table class='bs-table'><thead><tr>"
                "<th>Fund</th><th>Category</th><th style='text-align:right;'>1 year</th>"
                "<th style='text-align:right;'>3 year</th><th style='text-align:right;'>5 year</th>"
                "<th style='text-align:right;'>Worst fall</th><th style='text-align:right;'>Sharpe</th>"
                "<th style='width:16%;'>Chance</th><th style='width:16%;'>Return against peers</th>"
                "</tr></thead><tbody>")
            ]
            for _, r in display_rows.iterrows():
                ps = peer_stats.get(r["category"], {})
                r1_cls = TOKENS["gain"] if pd.notna(r["ret_1y_ann"]) and r["ret_1y_ann"] >= 0 else TOKENS["loss"]
                wf_cls = TOKENS["loss"]
                sh_txt = f"{r['sharpe_12m']:.2f}" if pd.notna(r["sharpe_12m"]) else "-"
                chance_cell = (
                    chip_html("Under 3y · Not scored", "muted")
                    if bool(r["short_history"]) and ss.get("warn_short_history", True)
                    else probability_bar_html(r["prob_outperform"])
                )
                rows_html.append(
                    f"<tr>"
                    f"<td style='font-weight:600;'>{esc(format_scheme_name(r['scheme_name'], plan=r.get('plan'), max_len=36, include_plan=(sel_plan == 'All')))}</td>"
                    f"<td style='color:{TOKENS['muted']};'>{esc(r['category'] or '-')}</td>"
                    f"<td style='text-align:right;color:{r1_cls};font-weight:500;'>{format_pct(r['ret_1y_ann'], 1)}</td>"
                    f"<td style='text-align:right;'>{format_pct(r['ret_3y_ann'], 1)}</td>"
                    f"<td style='text-align:right;'>{format_pct(r['ret_5y_ann'], 1)}</td>"
                    f"<td style='text-align:right;color:{wf_cls};'>{format_pct(r['worst_fall_5y'], 1)}</td>"
                    f"<td style='text-align:right;'>{sh_txt}</td>"
                    f"<td>{chance_cell}</td>"
                    f"<td>{peer_range_bar_html(r['ret_3y_ann'], ps.get('q25'), ps.get('q75'), ps.get('vmin'), ps.get('vmax'))}</td>"
                    f"</tr>"
                )
            rows_html.append("</tbody></table>")
            st.markdown("".join(rows_html), unsafe_allow_html=True)

            st.markdown(
                f"<div style='display:flex;justify-content:space-between;font-size:11.5px;color:{TOKENS['muted']};margin-top:10px;'>"
                "<span>Returns are annualised. Worst fall is the largest drop from a peak over 5 years.</span>"
                "<span>The bar shows where the middle half of peers sit; the tick is this fund.</span></div>",
                unsafe_allow_html=True,
            )

            # Interactive fund detail & compare actions
            if not display_rows.empty:
                a1, a2, a3, a4 = st.columns([2.0, 1.0, 2.0, 0.75])
                name_to_id = {f"{r['scheme_name']} ({r['plan']})": int(r["fund_id"]) for _, r in filtered.iterrows()}
                with a1:
                    chosen_lbl = st.selectbox("Inspect scheme detail", list(name_to_id.keys()), label_visibility="collapsed", key="fe_inspect_sel")
                with a2:
                    if st.button("Open Risk Analysis", type="primary", key="fe_open_detail", width="stretch"):
                        ss["selected_fund_id"] = name_to_id[chosen_lbl]
                        state.go_to("Fund Risk Analysis")
                with a3:
                    comp_ids = list(ss.get("compare_fund_ids", []))
                    cmp_labels = st.multiselect(
                        "Compare up to 3",
                        list(name_to_id.keys()),
                        default=[k for k, v in name_to_id.items() if v in comp_ids][:3],
                        max_selections=3,
                        label_visibility="collapsed",
                        placeholder="Select up to 3 schemes to compare",
                        key="fe_cmp_ms",
                    )
                    ss["compare_fund_ids"] = [name_to_id[k] for k in cmp_labels]
                with a4:
                    st.selectbox("Rows", ["15", "50", "All"], label_visibility="collapsed", key="fe_rows_limit")

    with hdr_r:
        comp_ids = ss.get("compare_fund_ids", [])
        btn_lbl = "Hide comparison" if ss.get("fe_show_compare") and len(comp_ids) >= 2 else f"Compare {len(comp_ids)} selected"
        if st.button(btn_lbl, key="fe_cmp_btn", disabled=len(comp_ids) < 2, width="stretch"):
            ss["fe_show_compare"] = not bool(ss.get("fe_show_compare", False))
            st.rerun()

    render_disclosure_footer(status.get("is_synthetic_funds", False), status.get("has_synthetic_sips", True))
