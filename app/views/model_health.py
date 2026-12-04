"""Screen 9: Model health — multi-model comparison, permutation importance, calibration, usefulness, and drift."""

from __future__ import annotations

import datetime as dt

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
from bluestock import data, train


def _plot_walk_forward_diagram(horizon_m: int, n_folds: int = 5, test_m: int = 12) -> go.Figure:
    """Draw expanding-window walk-forward fold diagram with embargo gap."""
    total = 168
    fig = go.Figure()
    rounds = []
    train_lens = []
    embargo_lens = []
    test_lens = []
    for k in range(n_folds):
        test_end = total - (n_folds - 1 - k) * test_m
        test_start = test_end - test_m
        train_end = max(12, test_start - horizon_m)
        rounds.append(f"Round {k + 1}")
        train_lens.append(train_end)
        embargo_lens.append(test_start - train_end)
        test_lens.append(test_end - test_start)

    rounds = rounds[::-1]
    train_lens = train_lens[::-1]
    embargo_lens = embargo_lens[::-1]
    test_lens = test_lens[::-1]

    fig.add_trace(go.Bar(y=rounds, x=train_lens, orientation="h", name="Learn from", marker_color=TOKENS["cobalt_2"]))
    fig.add_trace(go.Bar(y=rounds, x=embargo_lens, orientation="h", name="Skipped gap", marker_color="#E5E9F2"))
    fig.add_trace(go.Bar(y=rounds, x=test_lens, orientation="h", name="Test", marker_color=TOKENS["amber"]))
    fig.update_layout(
        barmode="stack",
        height=190,
        margin={"l": 64, "r": 14, "t": 8, "b": 16},
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        showlegend=False,
        xaxis={"visible": False, "fixedrange": True},
        yaxis={"showgrid": False, "fixedrange": True},
        font={"family": "Hanken Grotesk, sans-serif", "size": 12, "color": TOKENS["muted"]},
    )
    return fig


def _family_label(fam: str | None) -> str:
    return {
        "random_forest": "Random Forest",
        "hist_gradient_boosting": "HistGradientBoosting",
        "logistic_regression": "Logistic regression",
        "rank_ret_12m": "Rank by 12m return",
        "rank_expense_ratio": "Rank by lower expense ratio",
        "majority_class": "Majority class",
    }.get(str(fam or "random_forest"), str(fam))


def render(cfg, status: dict) -> None:
    """Render Screen 9: Model health."""
    ver = state.get_market_version(cfg.db_path)
    asof_str = status.get("max_nav_date") or ""
    date_label = f"Data as of {dt.date.fromisoformat(asof_str[:10]).strftime('%d %b %Y')}" if asof_str else ""
    render_page_header("Model health", "Model comparison, walk-forward validation, calibration, and feature drift", right_text=date_label)

    h_lbl = st.segmented_control(
        "Horizon",
        ["12 months", "24 months", "36 months", "60 months"],
        default="36 months",
        key="mh_horizon",
    ) or "36 months"
    h_m = int(h_lbl.split()[0])
    champ, runs = state.get_champion_and_runs(h_m, data.model_store_stamp())
    diag = champ if (champ and champ.get("model_comparison")) else (runs[-1] if runs and runs[-1].get("model_comparison") else champ)

    left_col, right_col = st.columns([1.45, 1.0], gap="medium")

    with left_col:
        with st.container(border=True):
            hl, hr = st.columns([1.5, 1.5])
            with hl:
                st.markdown("<div class='bs-panel-title'>Accuracy by model version</div>", unsafe_allow_html=True)
            with hr:
                st.markdown(f"<div style='text-align:right;font-size:12px;color:{TOKENS['muted']};'>Cross-validated, forward in time</div>", unsafe_allow_html=True)

            if not runs:
                st.info(f"No training runs recorded for {h_m}-month horizon yet. Run `scripts/run_pipeline.py {h_m} --mlflow`.")
            else:
                labels = [f"r{i + 1} ({r['version'][-6:]})" for i, r in enumerate(runs)]
                accs = [r["metrics"]["balanced_acc"] * 100.0 for r in runs]
                bases = [r["metrics"].get("baseline_acc", 0.5) * 100.0 for r in runs]
                fig = go.Figure()
                fig.add_trace(
                    go.Scatter(
                        x=labels, y=accs, mode="lines+markers",
                        line={"color": TOKENS["cobalt"], "width": 2.2},
                        marker={"size": 7, "color": "#FFFFFF", "line": {"color": TOKENS["cobalt"], "width": 2}},
                        name="Selected champion",
                    )
                )
                fig.add_trace(
                    go.Scatter(
                        x=labels, y=bases, mode="lines",
                        line={"color": TOKENS["muted"], "width": 1.4, "dash": "dot"},
                        name="Majority baseline",
                    )
                )
                fig.update_layout(
                    height=205,
                    margin={"l": 42, "r": 18, "t": 12, "b": 30},
                    paper_bgcolor="#FFFFFF",
                    plot_bgcolor="#FFFFFF",
                    showlegend=False,
                    yaxis={"ticksuffix": "%", "gridcolor": "#EDF1F7", "range": [40, max(75, max(accs) + 5)], "fixedrange": True},
                    xaxis={"showgrid": False, "linecolor": TOKENS["rule"], "fixedrange": True},
                )
                st.plotly_chart(fig, width="stretch", config={"displayModeBar": False}, key="mh_acc_chart")

        with st.container(border=True):
            st.markdown("<div class='bs-panel-title'>Recent training runs and model comparison</div>", unsafe_allow_html=True)
            if not runs:
                st.caption("No logged runs yet.")
            else:
                champ_ver = champ["version"] if champ else ""
                tbl = [
                    ("<table class='bs-table'><thead><tr>"
                    "<th>Run</th><th>Family</th><th>Date</th>"
                    "<th style='text-align:right;'>Bal acc</th><th style='text-align:right;'>AUC</th>"
                    "<th style='text-align:right;'>F1</th><th style='text-align:right;'>Status</th>"
                    "</tr></thead><tbody>")
                ]
                for r in reversed(runs[-6:]):
                    m = r["metrics"]
                    fam = "HistGB" if r.get("model_family") == "hist_gradient_boosting" else "RF"
                    is_live = r["version"] == champ_ver
                    st_chip = chip_html("Live", "gain") if is_live else chip_html("Archived", "tint")
                    dt_lbl = dt.datetime.fromisoformat(r["created_at"]).strftime("%d %b %Y")
                    f1_txt = f"{m['f1']:.3f}" if m.get("f1") is not None else "-"
                    tbl.append(
                        f"<tr><td style='font-weight:600;'>{esc(r['version'])}</td>"
                        f"<td style='color:{TOKENS['muted']};'>{fam}</td>"
                        f"<td style='color:{TOKENS['muted']};'>{dt_lbl}</td>"
                        f"<td style='text-align:right;font-weight:600;'>{m['balanced_acc'] * 100:.1f}%</td>"
                        f"<td style='text-align:right;'>{m['auc']:.3f}</td>"
                        f"<td style='text-align:right;'>{f1_txt}</td>"
                        f"<td style='text-align:right;'>{st_chip}</td></tr>"
                    )
                tbl.append("</tbody></table>")
                st.markdown("".join(tbl), unsafe_allow_html=True)

                if diag and diag.get("model_comparison"):
                    diag_fam = diag.get("model_family", "random_forest")
                    st.markdown(
                        f"<div style='font-size:12px;font-weight:600;margin:12px 0 4px 0;'>Model comparison (run {esc(diag.get('version', ''))}, same embargoed folds)</div>",
                        unsafe_allow_html=True,
                    )
                    ctbl = [
                        ("<table class='bs-table'><thead><tr>"
                        "<th>Model</th><th style='text-align:right;'>Bal acc</th>"
                        "<th style='text-align:right;'>AUC</th><th style='text-align:right;'>F1</th>"
                        "<th style='text-align:right;'>Top 10%</th><th style='text-align:right;'>ECE / Brier</th>"
                        "</tr></thead><tbody>")
                    ]
                    for row_m in diag["model_comparison"]:
                        mname = row_m.get("model", "")
                        is_sel = mname == diag_fam
                        style = f"font-weight:600;color:{TOKENS['cobalt']};" if is_sel else ""
                        tag = " (selected)" if is_sel else ""
                        f1_s = f"{row_m['f1']:.2f}" if row_m.get("f1") is not None else "-"
                        br_s = f"{row_m['brier']:.2f}" if row_m.get("brier") is not None else "-"
                        ctbl.append(
                            f"<tr><td style='{style}'>{esc(_family_label(mname))}{tag}</td>"
                            f"<td style='text-align:right;{style}'>{row_m['balanced_acc'] * 100:.1f}%</td>"
                            f"<td style='text-align:right;'>{row_m['auc']:.3f}</td>"
                            f"<td style='text-align:right;'>{f1_s}</td>"
                            f"<td style='text-align:right;'>{row_m.get('precision_top_decile', 0) * 100:.1f}%</td>"
                            f"<td style='text-align:right;'>{row_m.get('ece', 0):.2f} / {br_s}</td></tr>"
                        )
                    ctbl.append("</tbody></table>")
                    st.markdown("".join(ctbl), unsafe_allow_html=True)
                elif champ and champ.get("baselines"):
                    st.markdown("<div style='font-size:12px;font-weight:600;margin:12px 0 4px 0;'>Baseline comparison (same folds)</div>", unsafe_allow_html=True)
                    btbl = ["<table class='bs-table'><thead><tr><th>Model</th><th style='text-align:right;'>Balanced acc</th><th style='text-align:right;'>AUC</th><th style='text-align:right;'>Top decile</th></tr></thead><tbody>"]
                    cm = champ["metrics"]
                    btbl.append(
                        f"<tr><td style='font-weight:600;color:{TOKENS['cobalt']};'>Random Forest (champion)</td>"
                        f"<td style='text-align:right;font-weight:600;'>{cm['balanced_acc'] * 100:.1f}%</td>"
                        f"<td style='text-align:right;'>{cm['auc']:.3f}</td>"
                        f"<td style='text-align:right;'>{cm.get('precision_top_decile', 0) * 100:.1f}%</td></tr>"
                    )
                    for bkey, bvals in champ["baselines"].items():
                        btbl.append(
                            f"<tr><td>{esc(_family_label(bkey))}</td>"
                            f"<td style='text-align:right;'>{bvals['balanced_acc'] * 100:.1f}%</td>"
                            f"<td style='text-align:right;'>{bvals['auc']:.3f}</td>"
                            f"<td style='text-align:right;'>{bvals.get('precision_top_decile', 0) * 100:.1f}%</td></tr>"
                        )
                    btbl.append("</tbody></table>")
                    st.markdown("".join(btbl), unsafe_allow_html=True)

        if diag and diag.get("feature_importances"):
            with st.container(border=True):
                st.markdown("<div class='bs-panel-title'>Out-of-sample feature importance</div>", unsafe_allow_html=True)
                st.markdown("<div class='bs-panel-sub'>Validation-fold permutation AUC drop on untouched final fold.</div>", unsafe_allow_html=True)
                top_fi = list(diag["feature_importances"])[:8][::-1]
                fig_fi = go.Figure(
                    go.Bar(
                        x=[float(d["importance"]) for d in top_fi],
                        y=[str(d["feature"]) for d in top_fi],
                        orientation="h",
                        marker_color=TOKENS["cobalt"],
                    )
                )
                fig_fi.update_layout(
                    height=220,
                    margin={"l": 115, "r": 16, "t": 8, "b": 22},
                    paper_bgcolor="#FFFFFF",
                    plot_bgcolor="#FFFFFF",
                    xaxis={"title": "AUC permutation impact", "gridcolor": "#EDF1F7", "fixedrange": True},
                    yaxis={"showgrid": False, "fixedrange": True},
                    font={"family": "Hanken Grotesk, sans-serif", "size": 11, "color": TOKENS["muted"]},
                )
                st.plotly_chart(fig_fi, width="stretch", config={"displayModeBar": False}, key="mh_fi_chart")

    with right_col:
        with st.container(border=True):
            st.markdown("<div class='bs-panel-title'>How the model is tested</div>", unsafe_allow_html=True)
            st.plotly_chart(
                _plot_walk_forward_diagram(h_m, cfg.walk_forward["n_folds"], cfg.walk_forward["test_months"]),
                width="stretch",
                config={"displayModeBar": False},
                key="mh_wf_chart",
            )
            ho = diag.get("holdout_metrics") if diag else None
            ho_txt = (
                f" Untouched final hold-out fold: Bal acc {ho['balanced_acc'] * 100:.1f}%, AUC {ho['auc']:.3f}, Top-decile {ho['precision_top_decile'] * 100:.1f}%."
                if ho and ho.get("balanced_acc") is not None
                else ""
            )
            st.markdown(
                f"<div style='font-size:12px;color:{TOKENS['muted']};'>"
                f"Blue: learn from. Grey gap: {h_m}-month embargo skipped (and excluded from tuning). Amber: test window.{esc(ho_txt)}</div>",
                unsafe_allow_html=True,
            )

        if diag and diag.get("usefulness_assessment"):
            u = diag["usefulness_assessment"]
            with st.container(border=True):
                ul, ur = st.columns([1.6, 1.2])
                with ul:
                    st.markdown("<div class='bs-panel-title'>Is the model genuinely useful?</div>", unsafe_allow_html=True)
                with ur:
                    tone = "gain" if u.get("top_decile_lift", 1.0) >= 1.1 else ("amber" if u.get("folds_above_chance", 0) >= 3 else "loss")
                    st.markdown(f"<div style='text-align:right;'>{chip_html(u.get('verdict', 'Diagnostic'), tone)}</div>", unsafe_allow_html=True)
                st.markdown(f"<div style='font-size:12.5px;color:{TOKENS['ink']};margin-top:6px;'>{esc(u.get('summary', ''))}</div>", unsafe_allow_html=True)
                lim_items = "".join(f"<li style='margin-bottom:3px;'>{esc(item)}</li>" for item in u.get("limitations", []))
                if lim_items:
                    st.markdown(f"<ul style='font-size:11.5px;color:{TOKENS['muted']};margin:8px 0 0 16px;padding:0;'>{lim_items}</ul>", unsafe_allow_html=True)

        with st.container(border=True):
            latest_feats = state.get_features_df(cfg.db_path, ver, offset=0)
            prior_feats = state.get_features_df(cfg.db_path, ver, offset=1)
            label_map_drift = {
                "ret_12m": "12-month return",
                "vol_12m": "Volatility",
                "expense_ratio": "Expense ratio",
                "aum_log": "Fund size",
            }
            drift_rows = []
            retrain_needed = False
            shifted_names: list[str] = []
            if champ and champ.get("feature_stats") and not latest_feats.empty:
                raw_drift = train.compute_drift_from_stats(champ["feature_stats"], latest_feats)
                drift_rows = [
                    {"label": label_map_drift.get(d["feature"], d["feature"]), "z": d["z_shift"], "status": d["status"]}
                    for d in raw_drift
                ]
                retrain_needed, shifted_cols = train.check_persistent_retrain_trigger(
                    champ["feature_stats"], latest_feats, prior_feats
                )
                shifted_names = [label_map_drift.get(c, c) for c in shifted_cols]
            if not drift_rows:
                drift_rows = [{"label": lbl, "z": 0.0, "status": "Steady"} for lbl in label_map_drift.values()]
            watch_cnt = sum(1 for d in drift_rows if d["status"] != "Steady")

            dl, dr = st.columns([1.8, 1])
            with dl:
                st.markdown("<div class='bs-panel-title'>Has new data changed?</div>", unsafe_allow_html=True)
            with dr:
                badge_txt = "Retrain flagged" if retrain_needed else (f"{watch_cnt} to watch" if watch_cnt else "All steady")
                badge = chip_html(badge_txt, "loss" if retrain_needed else ("amber" if watch_cnt else "gain"))
                st.markdown(f"<div style='text-align:right;'>{badge}</div>", unsafe_allow_html=True)

            dtbl = ["<table class='bs-table' style='margin-top:6px;'>"]
            for d in drift_rows:
                tone = "gain" if d["status"] == "Steady" else ("loss" if d["status"] == "Shifted" else "amber")
                dtbl.append(
                    f"<tr><td>{esc(d['label'])} <span style='color:{TOKENS['muted']};font-size:11px;'>(z={d['z']:.2f})</span></td>"
                    f"<td style='text-align:right;'>{chip_html(d['status'], tone)}</td></tr>"
                )
            dtbl.append("</table>")
            st.markdown("".join(dtbl), unsafe_allow_html=True)
            if retrain_needed:
                st.warning(f"Persistent shift detected in {', '.join(shifted_names)}; model flagged for retraining.")
            st.markdown(
                f"<div style='font-size:12px;color:{TOKENS['muted']};margin-top:10px;'>"
                "If a measure shifts for two checks in a row, the model is flagged for retraining.</div>",
                unsafe_allow_html=True,
            )

    render_disclosure_footer(status.get("is_synthetic_funds", False), status.get("has_synthetic_sips", True))
