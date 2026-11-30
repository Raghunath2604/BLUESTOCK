"""Screen 10: Data pipeline — recent loads, stored table counts, and 11-rule audit checks."""

from __future__ import annotations

import datetime as dt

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

        if not flags.empty or not rejects.empty:
            with st.expander("Inspect quarantined rejects and quality flags"):
                if not rejects.empty:
                    st.caption("Recent rejected rows (`rejects` table)")
                    st.dataframe(rejects.head(20), hide_index=True, width="stretch")
                if not flags.empty:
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

    with st.expander("Run live AMFI refresh or import SIP CSV"):
        op_l, op_r = st.columns(2, gap="medium")
        with op_l:
            if st.button("Fetch latest AMFI NAVs", type="primary", key="dp_fetch_live"):
                try:
                    out = state.trigger_live_nav_refresh(cfg.db_path)
                    st.success(f"AMFI refresh complete: {out['ingest']['added']} NAV rows added, {out['scored']} predictions updated.")
                    st.rerun()
                except Exception as exc:  # noqa: BLE001
                    st.error(f"Live AMFI refresh failed: {exc}")
        with op_r:
            up_file = st.file_uploader("Upload real SIP CSV (scheme_code, sip_date, amount, nav_at_buy, units)", type=["csv"], key="dp_sip_upload")
            if up_file is not None and st.button("Import SIP CSV", key="dp_sip_import_btn"):
                try:
                    res = state.ingest_sip_upload(cfg.db_path, up_file.getvalue(), source_name=up_file.name)
                    st.success(f"Imported {res['added']} SIP rows (rejected: {res['rejected']}, Q11 flags: {res['flagged']}).")
                    st.rerun()
                except Exception as exc:  # noqa: BLE001
                    st.error(f"SIP CSV import failed: {exc}")

    render_disclosure_footer(status.get("is_synthetic_funds", False), status.get("has_synthetic_sips", True))
