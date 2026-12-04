"""Screen 10: Data pipeline — recent loads, stored table counts, and 11-rule audit checks."""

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
    render_disclosure_footer,
    render_page_header,
)
from bluestock import ingest


def render(cfg, status: dict) -> None:
    """Render Screen 10: Data pipeline."""
    asof_str = status.get("max_nav_date") or ""
    date_label = f"Data as of {dt.date.fromisoformat(asof_str[:10]).strftime('%d %b %Y')}" if asof_str else ""
    render_page_header("Data pipeline", "Daily NAV loads, checks and what is stored", right_text=date_label)

    runs = status["runs"]
    counts = status["counts"]
    latest_checks = status.get("latest_checks") or {}
    flags = status["flags"]
    rejects = status["rejects"]

    left_col, right_col = st.columns([1.45, 1.0], gap="medium")

    with left_col:
        with st.container(border=True):
            hl, hr = st.columns([1.2, 1.8])
            with hl:
                st.markdown("<div class='bs-panel-title'>Recent loads</div>", unsafe_allow_html=True)
            with hr:
                st.markdown(f"<div style='text-align:right;font-size:12px;color:{TOKENS['muted']};'>Nightly schedule 22:30 IST</div>", unsafe_allow_html=True)

            if runs.empty:
                st.info("No ingestion runs recorded yet.")
            else:
                tbl = [
                    ("<table class='bs-table'><thead><tr>"
                    "<th>Started</th><th>Source</th><th style='text-align:right;'>Rows read</th>"
                    "<th style='text-align:right;'>Rows added</th><th style='text-align:right;'>Time</th><th>Status</th>"
                    "</tr></thead><tbody>")
                ]
                for _, r in runs.head(8).iterrows():
                    st_txt = str(r["status"] or "ok")
                    if "fail" in st_txt.lower():
                        chip = chip_html(st_txt[:26], "loss")
                    elif int(r["warnings_count"] or 0) > 0 or int(r["rows_rejected"] or 0) > 0:
                        chip = chip_html(f"Done · {int(r['rows_rejected'] or 0)} rej / {int(r['warnings_count'] or 0)} flags", "amber")
                    else:
                        chip = chip_html("Done", "gain")
                    dur = f"{float(r['duration_s'] or 0):.1f}s"
                    tbl.append(
                        f"<tr><td style='color:{TOKENS['muted']};'>{esc(str(r['started_at'])[:16])}</td>"
                        f"<td style='font-weight:500;'>{esc(str(r['source'])[:24])}</td>"
                        f"<td style='text-align:right;'>{int(r['rows_read'] or 0):,}</td>"
                        f"<td style='text-align:right;'>{int(r['rows_added'] or 0):,}</td>"
                        f"<td style='text-align:right;color:{TOKENS['muted']};'>{dur}</td>"
                        f"<td>{chip}</td></tr>"
                    )
                tbl.append("</tbody></table>")
                st.markdown("".join(tbl), unsafe_allow_html=True)

        with st.container(border=True):
            st.markdown("<div class='bs-panel-title'>What is stored</div>", unsafe_allow_html=True)
            max_cnt = max(counts.values()) if counts else 1
            stbl = ["<table class='bs-table'><thead><tr><th>Table</th><th style='text-align:right;'>Rows</th><th style='width:52%;'>Share</th></tr></thead><tbody>"]
            for tname, cnt in counts.items():
                pct = (cnt / max(max_cnt, 1)) * 100.0
                stbl.append(
                    f"<tr><td style='font-weight:500;'>{tname}</td>"
                    f"<td style='text-align:right;font-weight:600;'>{cnt:,}</td>"
                    f"<td><div style='height:6px;background:#EEF1F7;border-radius:2px;'>"
                    f"<div style='width:{max(pct, 1.5):.1f}%;height:100%;background:{TOKENS['cobalt']};border-radius:2px;'></div></div></td></tr>"
                )
            stbl.append("</tbody></table>")
            st.markdown("".join(stbl), unsafe_allow_html=True)

        dq = state.get_data_quality_report(cfg.db_path, state.get_data_version(cfg.db_path))
        with st.container(border=True):
            dq_l, dq_r = st.columns([2, 1])
            with dq_l:
                st.markdown("<div class='bs-panel-title'>Automated data quality report</div>", unsafe_allow_html=True)
            with dq_r:
                fk_chip = chip_html("FK healthy" if dq["fk_violations"] == 0 else f"{dq['fk_violations']} FK errors", "gain" if dq["fk_violations"] == 0 else "loss")
                st.markdown(f"<div style='text-align:right;'>{fk_chip}</div>", unsafe_allow_html=True)
            dk1, dk2, dk3, dk4 = st.columns(4)
            with dk1:
                st.markdown(f"<div class='bs-kpi-label'>Metadata fill</div><div class='bs-kpi-value' style='font-size:22px;'>{dq['metadata_completeness_pct']:.1f}%</div>", unsafe_allow_html=True)
            with dk2:
                st.markdown(f"<div class='bs-kpi-label'>Fresh active (&le;5d)</div><div class='bs-kpi-value' style='font-size:22px;color:{TOKENS['gain']};'>{dq['fresh_pct']:.1f}%</div>", unsafe_allow_html=True)
            with dk3:
                st.markdown(f"<div class='bs-kpi-label'>Stale / held out</div><div class='bs-kpi-value' style='font-size:22px;'>{dq['stale_funds']} · {dq['held_out_funds']}</div>", unsafe_allow_html=True)
            with dk4:
                st.markdown(f"<div class='bs-kpi-label'>Audit rejects / flags</div><div class='bs-kpi-value' style='font-size:22px;'>{dq['rejects_total']} · {dq['flags_total']}</div>", unsafe_allow_html=True)
            issues_df = dq["issues_df"]
            if not issues_df.empty:
                st.download_button(
                    "Download scheme anomaly report CSV",
                    data=issues_df.to_csv(index=False).encode("utf-8"),
                    file_name="bluestock_dq_anomalies.csv",
                    mime="text/csv",
                    key="dp_dl_dq",
                )
                with st.expander(f"Inspect {len(issues_df)} scheme freshness / metadata notes"):
                    st.dataframe(issues_df.head(25), hide_index=True, width="stretch")

        if not flags.empty or not rejects.empty:
            with st.expander("Inspect or export quarantined rejects and quality flags"):
                exp_l, exp_r = st.columns(2)
                if not rejects.empty:
                    with exp_l:
                        st.download_button(
                            "Download rejects CSV",
                            data=rejects.to_csv(index=False).encode("utf-8"),
                            file_name="bluestock_rejects.csv",
                            mime="text/csv",
                            key="dp_dl_rejects",
                        )
                    st.caption("Recent rejected rows (`rejects` table)")
                    st.dataframe(rejects.head(20), hide_index=True, width="stretch")
                if not flags.empty:
                    with exp_r:
                        st.download_button(
                            "Download quality flags CSV",
                            data=flags.to_csv(index=False).encode("utf-8"),
                            file_name="bluestock_quality_flags.csv",
                            mime="text/csv",
                            key="dp_dl_flags",
                        )
                    st.caption("Recent quality flags (`quality_flags` table)")
                    st.dataframe(flags.head(20), hide_index=True, width="stretch")

    with right_col, st.container(border=True):
            passed_cnt = sum(1 for r in ingest.ALL_RULES if latest_checks.get(r, "Passed") == "Passed")
            cl, cr = st.columns([1.8, 1])
            with cl:
                st.markdown("<div class='bs-panel-title'>Checks run on every load</div>", unsafe_allow_html=True)
            with cr:
                st.markdown(
                    f"<div style='text-align:right;'>{chip_html(f'{passed_cnt} of 11 passed', 'gain' if passed_cnt == 11 else 'amber')}</div>",
                    unsafe_allow_html=True,
                )

            ctbl = ["<table class='bs-table' style='margin-top:6px;'>"]
            for rule in ingest.ALL_RULES:
                desc = ingest.RULE_DESCRIPTIONS[rule]
                res_txt = latest_checks.get(rule, "Passed")
                tone = "gain" if res_txt == "Passed" else ("loss" if "Rejected" in res_txt else "amber")
                ctbl.append(
                    f"<tr><td>{esc(desc)} <span style='color:{TOKENS['muted']};font-size:11px;'>({esc(rule)})</span></td>"
                    f"<td style='text-align:right;'>{chip_html(res_txt, tone)}</td></tr>"
                )
            ctbl.append("</table>")
            st.markdown("".join(ctbl), unsafe_allow_html=True)

    with st.container(border=True):
        st.markdown("<div class='bs-panel-title'>Live refresh & CSV imports</div>", unsafe_allow_html=True)
        st.markdown("<div class='bs-panel-sub'>Fetch today's AMFI NAVAll.txt and NSE/Yahoo benchmarks, score all 4 horizons, or upload real NAV/SIP files.</div>", unsafe_allow_html=True)
        op1, op2, op3 = st.columns(3, gap="medium")
        with op1:
            if st.button("Fetch live AMFI NAVs & benchmarks", type="primary", key="dp_fetch_live", width="stretch"):
                try:
                    with st.spinner("Downloading live AMFI NAVAll.txt, benchmarks, and scoring all horizons..."):
                        out = state.trigger_live_nav_refresh(cfg.db_path)
                    st.success(
                        f"Live refresh complete: +{out['ingest']['added']} NAV rows, "
                        f"+{out.get('benchmarks', {}).get('added', 0)} benchmark rows, {out['scored']} predictions updated."
                    )
                    st.rerun()
                except Exception as exc:  # noqa: BLE001
                    st.error(f"Live AMFI refresh failed: {exc}")
        with op2:
            nav_file = st.file_uploader("Upload AMFI TXT or NAV CSV", type=["txt", "csv"], key="dp_nav_upload")
            if nav_file is not None and st.button("Import NAV file", key="dp_nav_import_btn", width="stretch"):
                try:
                    res = state.ingest_nav_upload(cfg.db_path, nav_file.getvalue(), filename=nav_file.name)
                    st.success(f"Imported {res['added']} NAV rows (rejected: {res['rejected']}, flags: {res['flagged']}).")
                    st.rerun()
                except Exception as exc:  # noqa: BLE001
                    st.error(f"NAV import failed: {exc}")
        with op3:
            up_file = st.file_uploader("Upload real SIP CSV (scheme_code, sip_date, amount, nav, units)", type=["csv"], key="dp_sip_upload")
            if up_file is not None and st.button("Import SIP CSV", key="dp_sip_import_btn", width="stretch"):
                try:
                    res = state.ingest_sip_upload(cfg.db_path, up_file.getvalue(), source_name=up_file.name)
                    st.success(f"Imported {res['added']} SIP rows (rejected: {res['rejected']}, Q11 flags: {res['flagged']}).")
                    st.rerun()
                except Exception as exc:  # noqa: BLE001
                    st.error(f"SIP CSV import failed: {exc}")

    macro_df = state.get_macro_sip_df(cfg.db_path, state.get_data_version(cfg.db_path))
    if not macro_df.empty:
        latest_m = macro_df.iloc[0]
        acct_rows = macro_df.dropna(subset=["active_sip_accounts_crore"])
        aum_rows = macro_df.dropna(subset=["sip_aum_lakh_crore"])
        acct_txt = f"{float(acct_rows.iloc[0]['active_sip_accounts_crore']):.2f} Cr" if not acct_rows.empty else "-"
        aum_txt = f"₹{float(aum_rows.iloc[0]['sip_aum_lakh_crore']):.2f} L Cr" if not aum_rows.empty else "-"
        yoy_val = latest_m.get("yoy_growth_pct")
        yoy_txt = f"{float(yoy_val):+.1f}%" if pd.notna(yoy_val) else "-"
        with st.container(border=True):
            ml, mr = st.columns([2, 1.2])
            with ml:
                st.markdown("<div class='bs-panel-title'>AMFI industry SIP inflow context</div>", unsafe_allow_html=True)
            with mr:
                st.markdown(f"<div style='text-align:right;font-size:12px;color:{TOKENS['muted']};'>{len(macro_df)} official AMFI months ({esc(macro_df['month'].iloc[-1])} to {esc(latest_m['month'])})</div>", unsafe_allow_html=True)

            mk1, mk2, mk3, mk4 = st.columns(4)
            with mk1:
                st.markdown(f"<div class='bs-kpi-label'>Latest inflow ({esc(latest_m['month'])})</div><div class='bs-kpi-value' style='font-size:22px;'>₹{float(latest_m['sip_inflow_crore']):,.0f} Cr</div>", unsafe_allow_html=True)
            with mk2:
                st.markdown(f"<div class='bs-kpi-label'>YoY inflow growth</div><div class='bs-kpi-value' style='font-size:22px;color:{TOKENS['gain']};'>{yoy_txt}</div>", unsafe_allow_html=True)
            with mk3:
                st.markdown(f"<div class='bs-kpi-label'>Outstanding SIP accounts</div><div class='bs-kpi-value' style='font-size:22px;'>{acct_txt}</div>", unsafe_allow_html=True)
            with mk4:
                st.markdown(f"<div class='bs-kpi-label'>Industry SIP AUM</div><div class='bs-kpi-value' style='font-size:22px;'>{aum_txt}</div>", unsafe_allow_html=True)

            plot_m = macro_df.sort_values("month")
            fig_m = go.Figure(
                go.Bar(
                    x=plot_m["month"],
                    y=plot_m["sip_inflow_crore"],
                    marker_color=TOKENS["cobalt"],
                    hovertemplate="%{x}<br>₹%{y:,.0f} Cr<extra></extra>",
                )
            )
            fig_m.update_layout(
                height=190,
                margin={"l": 46, "r": 14, "t": 12, "b": 28},
                paper_bgcolor="#FFFFFF",
                plot_bgcolor="#FFFFFF",
                showlegend=False,
                font={"family": "Source Sans Pro, sans-serif", "size": 11, "color": TOKENS["muted"]},
                xaxis={"showgrid": False, "linecolor": TOKENS["rule"], "nticks": 8, "fixedrange": True},
                yaxis={"gridcolor": "#EDF1F7", "zeroline": False, "ticksuffix": " Cr", "fixedrange": True},
            )
            st.plotly_chart(fig_m, width="stretch", config={"displayModeBar": False}, key="dp_macro_sip_chart")

    render_disclosure_footer(status.get("is_synthetic_funds", False), status.get("has_synthetic_sips", True))
