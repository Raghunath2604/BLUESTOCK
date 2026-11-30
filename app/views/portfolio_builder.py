"""Screen 5: Portfolio builder — select 2-8 funds, set look-back, covariance, and feasibility-checked limits."""

from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd
import streamlit as st

from app import state
from app.ui_theme import (
    TOKENS,
    esc,
    format_pct,
    format_scheme_name,
    probability_bar_html,
    render_disclosure_footer,
    render_page_header,
)
from bluestock import data, optimise


def render(cfg, status: dict) -> None:
    """Render Screen 5: Portfolio builder."""
    ss = st.session_state
    ver = state.get_market_version(cfg.db_path)
    asof_str = status.get("max_nav_date") or ""
    date_label = f"Data as of {dt.date.fromisoformat(asof_str[:10]).strftime('%d %b %Y')}" if asof_str else ""
    render_page_header("Portfolio builder", "Pick funds and set the limits the optimiser must respect", right_text=date_label)

    screener = state.get_screener_df(cfg.db_path, ver, 36)
    nav = state.get_nav_matrix(cfg.db_path, ver)
    fids = list(ss.get("portfolio_fund_ids", []))

    left_col, right_col = st.columns([1.45, 1.0], gap="medium")

    with left_col, st.container(border=True):
            fh_l, fh_r = st.columns([3, 1])
            with fh_l:
                st.markdown("<div class='bs-panel-title'>Funds in this portfolio</div>", unsafe_allow_html=True)
            with fh_r:
                st.markdown(f"<div style='text-align:right;font-size:12.5px;color:{TOKENS['muted']};'>{len(fids)} of 8</div>", unsafe_allow_html=True)

            # Look-back & covariance controls (placed before computing table stats)
            lookback_lbl = st.segmented_control(
                "Look back at past returns over",
                ["3 years", "5 years", "10 years"],
                default=f"{ss.get('builder_lookback_y', 5)} years",
                key="pb_lb_ctrl",
            ) or "5 years"
            lookback_y = int(lookback_lbl.split()[0])
            ss["builder_lookback_y"] = lookback_y

            cov_choice = st.selectbox(
                "Estimate how funds move together using",
                ["Shrinkage (steadier with short history)", "Sample covariance"],
                index=0 if ss.get("builder_cov_method", "ledoit_wolf") == "ledoit_wolf" else 1,
                key="pb_cov_sel",
            )
            ss["builder_cov_method"] = "ledoit_wolf" if cov_choice.startswith("Shrinkage") else "sample"

            if len(fids) == 0:
                st.info("Choose at least two funds to build a mix.")
                if st.button("Open Model picks", key="pb_to_picks"):
                    state.go_to("Model picks")
            else:
                sel_df = screener[screener["fund_id"].isin(fids)].copy()
                # Preserve order
                order_map = {fid: i for i, fid in enumerate(fids)}
                sel_df["_ord"] = sel_df["fund_id"].map(order_map)
                sel_df = sel_df.sort_values("_ord")

                R_sub = data.monthly_returns(nav, fids).tail(lookback_y * 12).dropna() if not nav.empty else pd.DataFrame()
                overlap_months = len(R_sub)
                if not R_sub.empty and overlap_months >= 3:
                    mu_vec, cov_mat = optimise.estimate_inputs(R_sub.values, shrink_mu=float(cfg.optimiser["shrink_mu"]), cov_method=ss["builder_cov_method"])
                    vol_vec = np.sqrt(np.diag(cov_mat))
                    mu_map = dict(zip(R_sub.columns, mu_vec))
                    vol_map = dict(zip(R_sub.columns, vol_vec))
                else:
                    mu_map, vol_map = {}, {}

                tbl = [
                    ("<table class='bs-table'><thead><tr>"
                    "<th>Fund</th><th>Category</th><th style='text-align:right;'>Expected return</th>"
                    "<th style='text-align:right;'>Volatility</th><th style='width:24%;'>Chance</th>"
                    "</tr></thead><tbody>")
                ]
                for _, r in sel_df.iterrows():
                    fid = int(r["fund_id"])
                    tbl.append(
                        f"<tr>"
                        f"<td style='font-weight:600;'>{esc(format_scheme_name(r['scheme_name'], plan=r.get('plan'), max_len=34, include_plan=True))}</td>"
                        f"<td style='color:{TOKENS['muted']};'>{esc(r['category'] or '-')}</td>"
                        f"<td style='text-align:right;'>{format_pct(mu_map.get(fid, r['ret_3y_ann']), 1)}</td>"
                        f"<td style='text-align:right;'>{format_pct(vol_map.get(fid, r['vol_12m']), 1)}</td>"
                        f"<td>{probability_bar_html(r['prob_outperform'])}</td>"
                        f"</tr>"
                    )
                tbl.append("</tbody></table>")
                st.markdown("".join(tbl), unsafe_allow_html=True)
                if len(fids) >= 2 and overlap_months < 6:
                    st.warning(f"Selected funds only share {overlap_months} overlapping months (< 6 required to optimise). Choose funds with longer shared history.")

            # Add / remove fund controls
            if not screener.empty:
                st.markdown("<div style='margin-top:10px;'></div>", unsafe_allow_html=True)
                id_to_name = {int(r["fund_id"]): f"{r['scheme_name']} ({r['category']})" for _, r in screener.iterrows()}
                name_to_id = {v: k for k, v in id_to_name.items()}
                c_add, c_rem = st.columns(2)
                with c_add:
                    avail = [lbl for fid, lbl in id_to_name.items() if fid not in fids]
                    add_lbl = st.selectbox("Add fund to mix", ["+ Add a fund"] + avail, label_visibility="collapsed", key="pb_add_sel")
                    if add_lbl != "+ Add a fund" and len(fids) < 8:
                        ss["portfolio_fund_ids"] = fids + [name_to_id[add_lbl]]
                        st.rerun()
                with c_rem:
                    cur_names = [id_to_name[fid] for fid in fids if fid in id_to_name]
                    rem_lbl = st.selectbox("Remove fund", ["- Remove a fund"] + cur_names, label_visibility="collapsed", key="pb_rem_sel")
                    if rem_lbl != "- Remove a fund":
                        rid = name_to_id[rem_lbl]
                        ss["portfolio_fund_ids"] = [x for x in fids if x != rid]
                        st.rerun()

            st.markdown(
                f"<div style='font-size:12px;color:{TOKENS['muted']};margin-top:10px;'>"
                "With only a few years of data, raw averages can swing the result a lot. Shrinkage pulls the estimates toward a calmer middle so one good year does not dominate."
                "</div>",
                unsafe_allow_html=True,
            )

    with right_col, st.container(border=True):
            st.markdown("<div class='bs-panel-title'>Limits</div>", unsafe_allow_html=True)

            w_max_pct = st.slider("Largest share in any one fund", 15, 100, round(float(ss["builder_w_max"]) * 100), step=5, format="%d%%", key="pb_wmax")
            w_min_pct = st.slider("Smallest share if a fund is included", 0, 25, round(float(ss["builder_w_min"]) * 100), step=1, format="%d%%", key="pb_wmin")
            obj_lbl = st.segmented_control(
                "Optimisation goal",
                ["Best return for risk", "Lowest risk", "Target return"],
                default=ss.get("builder_objective", "Best return for risk"),
                key="pb_obj",
            ) or ss.get("builder_objective", "Best return for risk")
            ss["builder_objective"] = obj_lbl
            target_pct = st.slider("Return you are aiming for", 6.0, 25.0, float(ss["builder_target_ret"]) * 100.0, step=0.5, format="%.1f%% a year", key="pb_tgt")
            rf_pct = st.number_input("Risk-free rate (% a year)", 2.0, 12.0, float(ss["risk_free_rate"]) * 100.0, step=0.25, key="pb_rf")

            ss["builder_w_max"] = w_max_pct / 100.0
            ss["builder_w_min"] = w_min_pct / 100.0
            ss["builder_target_ret"] = target_pct / 100.0
            ss["risk_free_rate"] = rf_pct / 100.0

            st.toggle("Allow selling short (Off. Mutual funds cannot be sold short.)", value=False, disabled=True, key="pb_short")

            k = len(fids)
            infeasible_msg = None
            if k < 2:
                infeasible_msg = "Choose at least two funds in Model picks or Fund explorer to build a mix."
            elif k * ss["builder_w_max"] < 1.0 - 1e-6:
                infeasible_msg = f"{k} funds cannot each be capped at {w_max_pct}%. Raise the cap to at least {int(np.ceil(100 / k))}% or add a fund."
            elif k * ss["builder_w_min"] > 1.0 + 1e-6:
                infeasible_msg = f"{k} funds cannot each require at least {w_min_pct}% (sums to {k * w_min_pct}%). Lower the minimum share."
            elif ss["builder_w_min"] > ss["builder_w_max"]:
                infeasible_msg = "Smallest share cannot exceed largest share."

            if infeasible_msg:
                st.error(infeasible_msg)

            b_run, b_rst = st.columns(2)
            with b_run:
                if st.button("Build the mix", type="primary", disabled=infeasible_msg is not None, key="pb_build", width="stretch"):
                    try:
                        state.get_or_run_optimisation(cfg, cfg.db_path, ver, fids, objective_label=obj_lbl, target=ss["builder_target_ret"])
                        state.go_to("Optimiser")
                    except ValueError as exc:
                        st.error(str(exc))
            with b_rst:
                if st.button("Reset limits", key="pb_reset", width="stretch"):
                    ss["builder_w_max"] = float(cfg.optimiser["w_max"])
                    ss["builder_w_min"] = float(cfg.optimiser["w_min"])
                    ss["builder_target_ret"] = 0.12
                    ss["builder_objective"] = "Best return for risk"
                    ss["risk_free_rate"] = float(cfg.risk_free_rate)
                    for wk in ("pb_wmax", "pb_wmin", "pb_tgt", "pb_rf", "pb_obj"):
                        ss.pop(wk, None)
                    ss.pop("last_optimisation", None)
                    st.rerun()

    render_disclosure_footer(status.get("is_synthetic_funds", False), status.get("has_synthetic_sips", True))
