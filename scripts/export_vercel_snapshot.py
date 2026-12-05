"""Export a compact gzipped production telemetry snapshot from data/bluestock.db for Vercel deployment."""

from __future__ import annotations

import gzip
import json
import warnings
from pathlib import Path
from typing import Any

warnings.filterwarnings("ignore", category=UserWarning)

import joblib
import numpy as np
import pandas as pd

from bluestock import config, data, db, explain, metrics, predict, sip
from bluestock.api import _clean_json_val, _downsample_rebased


def export_snapshot(
    config_path: str = "config.yaml",
    out_path: str = "api/snapshot.json.gz",
) -> Path:
    """Export active AMFI funds, 4 horizons, curves, drivers, SIP backtests, and monthly returns."""
    cfg = config.load_config(config_path)
    con = db.connect(cfg.db_path)
    try:
        db.init_db(con)
        dq = data.load_data_quality_report(con)
        macro_df = data.load_macro_sip_inflows(con)
        status = data.load_pipeline_status(con)
        nav = data.nav_wide(con)
        bm = data.benchmark_wide(con)
        feats = data.load_latest_features(con).drop_duplicates(subset=["fund_id"], keep="first")

        # 1. Benchmarks + NIFTY 500 monthly return series
        benchmarks_out: list[dict[str, Any]] = []
        bm_monthly: dict[str, Any] = {}
        if not bm.empty:
            for col in bm.columns:
                s = bm[col].dropna()
                if len(s) < 2:
                    continue
                r_1y = metrics.slice_calendar_window(s, months=12).pct_change().dropna()
                benchmarks_out.append(
                    {
                        "name": str(col),
                        "cagr_1y": metrics.cagr(s, years=1),
                        "cagr_3y": metrics.cagr(s, years=3),
                        "vol_1y": metrics.annualized_volatility(r_1y) if len(r_1y) >= 20 else None,
                        "max_dd_5y": metrics.max_drawdown(metrics.slice_calendar_window(s, months=60).to_numpy(dtype=float)),
                        "series_3y": _downsample_rebased(s, months=36, max_points=60),
                    }
                )
            if "NIFTY 500" in bm.columns:
                bs = bm["NIFTY 500"].dropna()
                bme = bs.groupby(bs.index.to_period("M")).tail(1).pct_change().dropna()
                bm_monthly = {
                    idx.to_period("M").strftime("%Y-%m"): round(float(val), 6)
                    for idx, val in bme.items()
                    if pd.notna(val)
                }

        # 2. Load screener + models across all 4 horizons
        screeners: dict[int, pd.DataFrame] = {}
        models_meta: dict[str, Any] = {}
        loaded_models: dict[int, tuple[Any, dict[str, Any] | None]] = {}
        for h in (12, 24, 36, 60):
            scr_h = data.load_fund_screener_data(con, horizon_m=h, nav=nav).drop_duplicates(
                subset=["fund_id"], keep="first"
            )
            screeners[h] = scr_h
            champ = data.load_champion_meta(h, store_dir=cfg.model_dir)
            runs = data.load_model_runs(h, store_dir=cfg.model_dir)
            diag = champ if (champ and champ.get("model_comparison")) else (runs[-1] if runs else champ)
            if diag:
                models_meta[str(h)] = {
                    "version": diag.get("version"),
                    "champion_version": champ.get("version") if champ else None,
                    "model_family": diag.get("model_family", "random_forest"),
                    "metrics": diag.get("metrics", {}),
                    "holdout_metrics": diag.get("holdout_metrics", {}),
                    "usefulness_assessment": diag.get("usefulness_assessment", {}),
                    "model_comparison": diag.get("model_comparison", []),
                    "feature_importances": (diag.get("feature_importances") or [])[:8],
                }
            if champ and champ.get("model_path") and Path(str(champ["model_path"])).exists():
                try:
                    mdl_loaded = joblib.load(champ["model_path"])

                    def _force_single_job(est: Any) -> None:
                        if hasattr(est, "n_jobs"):
                            est.n_jobs = 1
                        if hasattr(est, "named_steps"):
                            for sub in est.named_steps.values():
                                _force_single_job(sub)
                        if hasattr(est, "calibrated_classifiers_"):
                            for cc in est.calibrated_classifiers_:
                                _force_single_job(getattr(cc, "estimator", cc))
                        if hasattr(est, "estimator"):
                            _force_single_job(est.estimator)

                    _force_single_job(mdl_loaded)
                    loaded_models[h] = (mdl_loaded, champ)
                except (OSError, ValueError, TypeError) as exc:
                    print(f"Skipping driver model for horizon {h}m: {exc}")

        # 3. Export active / ranked funds (using 36m as base metadata spine)
        base_scr = screeners[36]
        active_funds_ids = [
            int(fid)
            for fid in base_scr["fund_id"].tolist()
            if int(fid) in nav.columns and nav[int(fid)].dropna().shape[0] >= 12
        ]

        # Batch explain_fund_drivers across ALL active funds at once (4 predict_proba calls total!)
        labels_map = {
            "ret_36m": "3-year return",
            "ret_12m": "1-year return",
            "ret_6m": "6-month return",
            "ret_3m": "3-month return",
            "ret_1m": "1-month return",
            "sharpe_12m": "Sharpe ratio (12m)",
            "sortino_12m": "Sortino ratio (12m)",
            "mdd_12m": "Drawdown control",
            "vol_12m": "Volatility",
            "rank_12m_cat": "Category rank",
            "expense_ratio": "Expense ratio",
            "aum_log": "Fund size (AUM)",
            "fund_age_years": "Track record length",
            "beta_12m": "Market sensitivity (beta)",
            "alpha_12m": "Benchmark alpha",
            "consistency_36m": "3-year consistency",
            "sip_xirr_3y": "3-year SIP XIRR",
        }
        drivers_map: dict[int, dict[int, list[dict[str, Any]]]] = {h: {} for h in (12, 24, 36, 60)}
        feats_idx = feats.set_index("fund_id") if not feats.empty else pd.DataFrame()
        valid_feat_fids = [fid for fid in active_funds_ids if not feats_idx.empty and fid in feats_idx.index]
        for h, (mdl, champ_h) in loaded_models.items():
            if not valid_feat_fids:
                continue
            print(f"Scoring batched XAI drivers for {len(valid_feat_fids)} funds at {h}m...")
            feat_cols = list(getattr(mdl, "feature_names_in_", [c for c in predict.FEATURES if c in feats_idx.columns]))
            f_stats = champ_h.get("feature_stats") if champ_h else None
            medians = {c: (f_stats[c]["median"] if f_stats and c in f_stats else 0.0) for c in feat_cols}
            base_block = feats_idx.loc[valid_feat_fids, feat_cols]
            blocks = [base_block]
            for col in feat_cols:
                alt = base_block.copy()
                alt[col] = medians[col]
                blocks.append(alt)
            giant_batch = pd.concat(blocks, ignore_index=True)
            all_probs = mdl.predict_proba(giant_batch)[:, 1]
            n_f = len(valid_feat_fids)
            for row_i, fid in enumerate(valid_feat_fids):
                base_p = float(all_probs[row_i])
                drv_rows = [
                    {
                        "feature": col,
                        "label": labels_map.get(col, col),
                        "impact_pts": round((base_p - float(all_probs[(c_i + 1) * n_f + row_i])) * 100.0, 1),
                    }
                    for c_i, col in enumerate(feat_cols)
                ]
                drv_rows.sort(key=lambda d: abs(float(d["impact_pts"])), reverse=True)
                drivers_map[h][fid] = drv_rows[:8]

        funds_out: list[dict[str, Any]] = []
        screener_idx = {h: s.set_index("fund_id") for h, s in screeners.items() if not s.empty}
        print(f"Building summary & curve records for {len(active_funds_ids)} funds...")

        for fid in active_funds_ids:
            row36 = screener_idx[36].loc[fid]
            bname = str(row36.get("benchmark") or "NIFTY 500")
            f_ser = nav[fid].dropna()
            b_ser = bm[bname].dropna() if not bm.empty and bname in bm.columns else None

            risk_sum = metrics.fund_risk_summary(f_ser, b_ser, rf=cfg.risk_free_rate)
            bt_sum, _ = sip.historical_sip_backtest(f_ser, monthly_amount=15000.0)
            fund_curve = _downsample_rebased(f_ser, months=0, max_points=180)
            tail_ser = f_ser.tail(26)
            bm_tail = b_ser.reindex(tail_ser.index).ffill() if b_ser is not None and not tail_ser.empty else None
            recent_daily: list[dict[str, Any]] = []
            if len(tail_ser) >= 2:
                prev_vals = tail_ser.shift(1)
                for idx_d, nav_v in tail_ser.iloc[1:].items():
                    prev_v = prev_vals.loc[idx_d]
                    dpct = (float(nav_v) / float(prev_v) - 1.0) if (pd.notna(prev_v) and float(prev_v) > 0) else None
                    bm_v = float(bm_tail.loc[idx_d]) if (bm_tail is not None and pd.notna(bm_tail.loc[idx_d])) else None
                    recent_daily.append(
                        {
                            "date": idx_d.strftime("%Y-%m-%d"),
                            "nav": round(float(nav_v), 4),
                            "daily_pct": round(dpct, 6) if dpct is not None else None,
                            "bm_close": round(bm_v, 2) if bm_v is not None else None,
                        }
                    )
                recent_daily.reverse()
            bm_curve: list[dict[str, Any]] = []
            if b_ser is not None and not f_ser.empty:
                b_al = b_ser.reindex(f_ser.index).ffill().dropna()
                if len(b_al) >= 2:
                    step = max(1, len(b_al) // 180)
                    b_pts = b_al.iloc[::step]
                    if b_pts.index[-1] != b_al.index[-1]:
                        b_pts = pd.concat([b_pts, b_al.iloc[[-1]]])
                    b0 = float(b_pts.iloc[0])
                    if b0 > 0:
                        bm_curve = [
                            {
                                "date": idx.strftime("%Y-%m-%d"),
                                "value": round(float(val) / b0 * 100.0, 2),
                                "nav": round(float(val), 2),
                            }
                            for idx, val in b_pts.items()
                        ]

            preds_by_h: dict[str, Any] = {}
            for h in (12, 24, 36, 60):
                s_idx = screener_idx.get(h)
                if s_idx is None or fid not in s_idx.index:
                    continue
                rh = s_idx.loc[fid]
                drv = drivers_map.get(h, {}).get(fid, [])
                champ_h = loaded_models[h][1] if h in loaded_models else None
                exp_b = explain.explain_fund(rh, risk_summary=risk_sum, drivers=drv, champ_meta=champ_h)
                preds_by_h[str(h)] = {
                    "rank": int(rh["rank"]) if pd.notna(rh.get("rank")) else None,
                    "prob_outperform": rh.get("prob_outperform"),
                    "prob_low": rh.get("prob_low"),
                    "prob_high": rh.get("prob_high"),
                    "confidence_label": rh.get("confidence_label"),
                    "drivers": drv,
                    "explanation": exp_b,
                }

            funds_out.append(
                {
                    "fund_id": fid,
                    "scheme_code": row36.get("scheme_code"),
                    "scheme_name": row36.get("scheme_name"),
                    "amc": row36.get("amc"),
                    "category": row36.get("category") or "Uncategorised",
                    "plan": row36.get("plan") or "Direct",
                    "benchmark": bname,
                    "expense_ratio": row36.get("expense_ratio"),
                    "aum_cr": row36.get("aum_cr"),
                    "exit_load_pct": row36.get("exit_load_pct", 0.0),
                    "history_years": row36.get("history_years"),
                    "short_history": bool(row36.get("short_history", False)),
                    "ret_1y_ann": row36.get("ret_1y_ann"),
                    "ret_3y_ann": row36.get("ret_3y_ann"),
                    "ret_5y_ann": row36.get("ret_5y_ann"),
                    "worst_fall_5y": row36.get("worst_fall_5y"),
                    "sharpe_12m": row36.get("sharpe_12m"),
                    "calmar_3y": row36.get("calmar_3y"),
                    "risk_summary": risk_sum,
                    "total_daily_rows": len(f_ser),
                    "fund_curve": fund_curve,
                    "benchmark_curve": bm_curve,
                    "recent_daily_navs": recent_daily,
                    "historical_sip_backtest": bt_sum.to_dict("records") if not bt_sum.empty else [],
                    "horizons": preds_by_h,
                }
            )

        # 4. Compact monthly return matrix across active_funds_ids for live SLSQP & Monte Carlo on Vercel
        m_df = data.monthly_returns(nav, active_funds_ids).tail(120)
        m_dates = [idx.strftime("%Y-%m") for idx in m_df.index]
        m_series = {}
        for fid in active_funds_ids:
            if fid in m_df.columns:
                vals = m_df[fid].tolist()
                m_series[str(fid)] = [
                    None if (v is None or (isinstance(v, float) and np.isnan(v))) else round(float(v), 5)
                    for v in vals
                ]

        payload = _clean_json_val(
            {
                "generated_at": pd.Timestamp.now("UTC").isoformat()[:19] + "Z",
                "risk_free_rate": cfg.risk_free_rate,
                "shrink_mu": float(cfg.optimiser["shrink_mu"]),
                "max_nav_date": status.get("max_nav_date"),
                "days_stale": status.get("days_stale"),
                "dq": {
                    "active_funds": dq.get("active_funds", 0),
                    "total_funds": dq.get("total_funds", 0),
                    "fresh_pct": dq.get("fresh_pct", 100.0),
                    "metadata_completeness_pct": dq.get("metadata_completeness_pct", 100.0),
                    "stale_funds": dq.get("stale_funds", 0),
                    "held_out_funds": dq.get("held_out_funds", 0),
                    "rejects_total": dq.get("rejects_total", 0),
                    "flags_total": dq.get("flags_total", 0),
                    "fk_violations": dq.get("fk_violations", 0),
                    "nav_rows": status.get("counts", {}).get("NAV history", 0),
                    "benchmark_rows": status.get("counts", {}).get("Benchmarks", 0),
                    "macro_sip_months": len(macro_df),
                },
                "benchmarks": benchmarks_out,
                "benchmark_monthly": bm_monthly,
                "models": models_meta,
                "macro_sip": macro_df.head(24).sort_values("month").to_dict("records") if not macro_df.empty else [],
                "funds": funds_out,
                "monthly_returns": {"dates": m_dates, "series": m_series},
            }
        )

        out = Path(out_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(out, "wt", encoding="utf-8") as gz:
            json.dump(payload, gz, separators=(",", ":"))
        print(f"Exported {len(funds_out)} active funds to {out} ({out.stat().st_size / 1024:.1f} KB)")
        return out
    finally:
        con.close()


if __name__ == "__main__":
    export_snapshot()
