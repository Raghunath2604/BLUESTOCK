"""Screen 4: Model picks — ranked scores by horizon, always-visible trust panel, and basket."""

from __future__ import annotations

import datetime as dt

import pandas as pd
import streamlit as st

from app import state
from app.ui_theme import (
    TOKENS,
    chip_html,
    esc,
    format_pct,
    format_scheme_name,
    probability_bar_html,
    render_disclosure_footer,
    render_page_header,
)
from bluestock import data


def _confidence_chip(label: str | None, p: float, low: float | None, high: float | None) -> str:
    txt = str(label or ("High" if abs(p - 0.5) >= 0.14 else ("Moderate" if abs(p - 0.5) >= 0.06 else "Low (toss-up)")))
    tone = "gain" if txt.startswith("High") else ("amber" if txt.startswith("Moderate") else "muted")
    if low is not None and high is not None and pd.notna(low) and pd.notna(high):
        band = f" <span style='font-size:10.5px;color:{TOKENS['muted']};'>({low * 100:.0f}-{high * 100:.0f}%)</span>"
    else:
        band = ""
    return f"{chip_html(txt, tone)}{band}"


def _risk_chip(vol: float | None) -> str:
    if vol is None or pd.isna(vol):
        return chip_html("Moderate", "muted")
    if vol >= 0.20:
        return chip_html("High", "loss")
    if vol >= 0.145:
        return chip_html("Elevated", "amber")
    return chip_html("Moderate", "gain")


def render(cfg, status: dict) -> None:
    """Render Screen 4: Model picks."""
    ss = st.session_state
    ver = state.get_market_version(cfg.db_path)
    asof_str = status.get("max_nav_date") or ""
    date_label = f"Data as of {dt.date.fromisoformat(asof_str[:10]).strftime('%d %b %Y')}" if asof_str else ""
    render_page_header("Model picks", "Funds ranked by chance of beating their category", right_text=date_label)

    left_col, right_col = st.columns([1.8, 1.0], gap="medium")

    with left_col, st.container(border=True):
            top_l, top_r = st.columns([1.5, 1.2])
            h_to_lbl = {12: "1 year", 24: "2 years", 36: "3 years", 60: "5 years"}
            cur_h_lbl = h_to_lbl.get(int(ss.get("picks_horizon", 36)), "3 years")
            with top_l:
                h_lbl = st.segmented_control(
                    "Horizon",
                    ["1 year", "2 years", "3 years", "5 years"],
                    default=cur_h_lbl,
                    label_visibility="collapsed",
                    key="mp_horizon_sel",
                ) or cur_h_lbl
            h_m = {"1 year": 12, "2 years": 24, "3 years": 36, "5 years": 60}[h_lbl]
            ss["picks_horizon"] = h_m

            preds = state.get_predictions_df(cfg.db_path, ver, h_m)
            screener = state.get_screener_df(cfg.db_path, ver, h_m)
            if preds.empty or screener.empty:
                merged = pd.DataFrame()
            else:
                merged = preds.merge(
                    screener[["fund_id", "ret_3y_ann", "vol_12m"]],
                    on="fund_id",
                    how="left",
                )
            if ss.get("direct_first", True) and not merged.empty:
                merged["plan_sort"] = (merged["plan"] != "Direct").astype(int)
                merged = merged.sort_values(["rank", "plan_sort"]).drop(columns=["plan_sort"])

            with top_r:
                st.markdown(
                    f"<div style='text-align:right;font-size:12px;color:{TOKENS['muted']};padding-top:6px;'>"
                    f"Top {min(12, len(merged))} of {len(merged)} scored schemes</div>",
                    unsafe_allow_html=True,
                )

            if merged.empty:
                st.warning("No model predictions available for this horizon yet. See Model Performance.")
                if st.button("Go to Model Performance", key="mp_no_preds"):
                    state.go_to("Model Performance")
            else:
                top_rows = merged.head(12)
                tbl = [
                    ("<table class='bs-table'><thead><tr>"
                    "<th></th><th>Fund</th><th>Category</th><th style='width:22%;'>Chance of beating peers</th>"
                    "<th>Confidence (90% band)</th><th style='text-align:right;'>3y ret</th><th style='text-align:right;'>Risk</th>"
                    "</tr></thead><tbody>")
                ]
                for _, r in top_rows.iterrows():
                    conf_cell = _confidence_chip(
                        r.get("confidence_label"),
                        float(r["prob_outperform"]),
                        r.get("prob_low"),
                        r.get("prob_high"),
                    )
                    tbl.append(
                        f"<tr>"
                        f"<td style='color:{TOKENS['muted']};'>{int(r['rank'])}</td>"
                        f"<td style='font-weight:600;'>{esc(format_scheme_name(r['scheme_name'], plan=r.get('plan'), max_len=34, include_plan=True))}</td>"
                        f"<td style='color:{TOKENS['muted']};'>{esc(r['category'] or '-')}</td>"
                        f"<td>{probability_bar_html(r['prob_outperform'])}</td>"
                        f"<td>{conf_cell}</td>"
                        f"<td style='text-align:right;'>{format_pct(r['ret_3y_ann'], 1)}</td>"
                        f"<td style='text-align:right;'>{_risk_chip(r['vol_12m'])}</td>"
                        f"</tr>"
                    )
                tbl.append("</tbody></table>")
                st.markdown("".join(tbl), unsafe_allow_html=True)
                pick_map = {
                    f"{int(r['rank'])}. {format_scheme_name(r['scheme_name'], plan=r.get('plan'), max_len=40, include_plan=True)}": int(r["fund_id"])
                    for _, r in top_rows.iterrows()
                }
                d1, d2 = st.columns([2.2, 1.0])
                with d1:
                    chosen_pick = st.selectbox("Inspect scheme detail", list(pick_map.keys()), label_visibility="collapsed", key="mp_detail_sel")
                with d2:
                    if st.button("Open Fund detail", key="mp_open_detail", width="stretch"):
                        ss["selected_fund_id"] = pick_map[chosen_pick]
                        state.go_to("Fund detail")

    with right_col:
        with st.container(border=True):
            st.markdown("<div class='bs-panel-title'>How much to trust the ranking</div>", unsafe_allow_html=True)
            champ, _ = state.get_champion_and_runs(h_m, data.model_store_stamp())
            if not champ:
                st.info("No champion run metadata found yet.")
            else:
                m = champ["metrics"]
                bal_acc = m.get("balanced_acc", 0.0)
                base_acc = m.get("baseline_acc", 0.5)
                auc_val = m.get("auc", 0.5)
                f1_val = m.get("f1")
                top_dec = m.get("precision_top_decile", 0.5)
                fam_lbl = "HistGradientBoosting" if champ.get("model_family") == "hist_gradient_boosting" else "Random Forest"
                f1_row = f"<tr><td style='color:{TOKENS['muted']};'>Active model · F1</td><td style='text-align:right;font-weight:600;'>{fam_lbl} · {f1_val:.2f}</td></tr>" if f1_val is not None else ""
                u_note = (champ.get("usefulness_assessment") or {}).get("verdict")
                trust_html = f"""
                <table class='bs-table' style='margin-top:6px;'>
                  <tr><td style='color:{TOKENS['muted']};'>Cross-validated balanced acc</td><td style='text-align:right;font-weight:600;'>{bal_acc * 100:.1f}%</td></tr>
                  <tr><td style='color:{TOKENS['muted']};'>Always guessing common outcome</td><td style='text-align:right;font-weight:600;'>{base_acc * 100:.1f}%</td></tr>
                  <tr><td style='color:{TOKENS['muted']};'>Top-decile precision / AUC</td><td style='text-align:right;font-weight:600;'>{top_dec * 100:.1f}% · {auc_val:.2f}</td></tr>
                  {f1_row}
                  <tr><td style='color:{TOKENS['muted']};'>Gap kept between training and test</td><td style='text-align:right;font-weight:600;'>{h_m} months</td></tr>
                </table>
                <div style='font-size:12px;color:{TOKENS['muted']};margin-top:10px;'>
                  {esc(u_note + ': ') if u_note else ''}Every score is checked on years the model never saw with a {h_m}-month embargo. Past results do not guarantee future returns.
                </div>
                """
                st.markdown(trust_html, unsafe_allow_html=True)
            if st.button("Inspect test results in Model health", key="mp_to_health", width="stretch"):
                state.go_to("Model health")

        with st.container(border=True):
            st.markdown("<div class='bs-panel-title'>Add to a portfolio</div>", unsafe_allow_html=True)
            st.markdown("<div class='bs-panel-sub'>Select up to 8 funds, then continue to set limits and build the mix.</div>", unsafe_allow_html=True)
            if not merged.empty:
                opts = {
                    f"{int(r['rank'])}. {format_scheme_name(r['scheme_name'], plan=r.get('plan'), max_len=44, include_plan=True)}": int(r["fund_id"])
                    for _, r in merged.head(30).iterrows()
                }
                id_to_lbl = {v: k for k, v in opts.items()}
                cur_ids = [fid for fid in ss.get("portfolio_fund_ids", []) if fid in id_to_lbl]
                picked = st.multiselect(
                    "Selected funds",
                    list(opts.keys()),
                    default=[id_to_lbl[fid] for fid in cur_ids],
                    max_selections=8,
                    label_visibility="collapsed",
                    key="mp_basket_ms",
                )
                ss["portfolio_fund_ids"] = [opts[k] for k in picked]
                chips = " ".join(chip_html(format_scheme_name(k.split(". ", 1)[1], max_len=26), "tint") for k in picked)
                if chips:
                    st.markdown(f"<div style='margin:6px 0 10px 0;line-height:2.0;'>{chips}</div>", unsafe_allow_html=True)
                if st.button(f"Continue with {len(picked)} funds", type="primary", key="mp_continue", disabled=len(picked) < 2, width="stretch"):
                    state.go_to("Portfolio builder")
                if len(picked) < 2:
                    st.caption("Choose at least two funds to build a mix.")

    render_disclosure_footer(status.get("is_synthetic_funds", False), status.get("has_synthetic_sips", True))
