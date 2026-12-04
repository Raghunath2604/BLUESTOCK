"""Core workflow orchestrators shared across CLI scripts and the UI service layer."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import joblib

from . import data, db, features, ingest, labels, predict, train
from .config import load_config
from .logging_utils import get_logger

AMFI_NAV_URL = "https://www.amfiindia.com/spages/NAVAll.txt"
_logger = get_logger("bluestock.pipeline")


def run_training_pipeline(
    horizon: int = 36,
    use_mlflow: bool = False,
    tune: bool = False,
    version: str | None = None,
    all_horizons: bool = False,
    verbose: bool = True,
) -> dict[int, dict[str, Any]]:
    """Run feature build, label generation, walk-forward CV, MLflow logging, and scoring."""
    cfg = load_config()
    store_dir = Path(cfg.model_dir)
    con = db.connect(cfg.db_path)
    db.init_db(con)
    summary: dict[int, dict[str, Any]] = {}
    try:
        funds = data.load_funds(con, include_held_out=False)
        nav = data.nav_wide(con, funds["fund_id"].tolist())
        benchmarks = data.benchmark_wide(con)

        feat_df = features.build_features(nav, funds, cfg.risk_free_rate, benchmarks=benchmarks)
        features.save_features(con, feat_df)

        horizons = list(cfg.horizons_months) if all_horizons else [horizon]
        for h in horizons:
            lbl_df = labels.build_labels(nav, funds, h)
            labels.save_labels(con, lbl_df)
            merged = feat_df.merge(
                lbl_df[["asof_date", "fund_id", "label", "fwd_excess"]],
                on=["asof_date", "fund_id"],
                how="left",
            )
            train_df = merged.dropna(subset=["label", "ret_36m"]).copy()
            res, model = train.evaluate(
                train_df,
                h,
                cfg,
                use_mlflow=use_mlflow,
                tune=tune,
                model_version=version,
                store_dir=store_dir,
            )

            latest = feat_df[feat_df["asof_date"] == feat_df["asof_date"].max()].dropna(subset=["ret_36m"])
            champ_meta = store_dir / f"champion_h{h}.json"
            brier_val = None
            if champ_meta.exists():
                meta = json.loads(champ_meta.read_text(encoding="utf-8"))
                ver_tag = meta["version"]
                brier_val = meta.get("metrics", {}).get("brier")
                champ_model = joblib.load(meta["model_path"])
            else:
                ver_tag = version or "v1"
                champ_model = model
            scores = predict.score_funds(champ_model, latest, h, ver_tag, validation_brier=brier_val)
            predict.save_predictions(con, scores)

            if verbose:
                print(f"\n=== Horizon {h}m Walk-Forward Results ===")
                print(res.round(3).to_string(index=False))
                print("Mean:", json.dumps(res.mean(numeric_only=True).round(3).to_dict()))
                print(f"Top 5 scored funds (h={h}m, model={ver_tag}):")
                print(scores.sort_values("rank").head(5).to_string(index=False))

            summary[int(h)] = {
                "model_version": ver_tag,
                "scored": len(scores),
                "mean_balanced_acc": float(res["balanced_acc"].mean()),
                "mean_auc": float(res["auc"].mean()),
            }
        return summary
    finally:
        con.close()


def run_nightly_refresh(
    db_path: str | None = None,
    nav_file: str | None = None,
    fetch_live: bool = False,
    horizon: int = 36,
    model_path: str | None = None,
    auto_score: bool = False,
    all_horizons: bool = False,
    fetch_benchmarks: bool = False,
) -> dict[str, Any]:
    """Ingest daily NAVs (plus optional live benchmarks & macro SIPs) and score active champions."""
    cfg = load_config()
    con = db.connect(db_path or cfg.db_path)
    db.init_db(con)
    source_path = Path(nav_file) if nav_file else Path("data/raw/NAVAll.txt")
    try:
        if fetch_live or not source_path.exists():
            source_path.parent.mkdir(parents=True, exist_ok=True)
            source_path.write_bytes(ingest.http_get_bytes(AMFI_NAV_URL, timeout=30, retries=3))

        raw_df = ingest.read_amfi(source_path)
        master_codes = {r[0] for r in con.execute("SELECT scheme_code FROM funds").fetchall()}
        if master_codes:
            raw_df = raw_df[raw_df["scheme_code"].isin(master_codes)].copy()

        ingest_report = ingest.load_nav(con, raw_df, source=source_path.name, require_master=bool(master_codes))
        _logger.info("Nightly ingestion completed: %s", ingest_report)

        bm_report = {"read": 0, "added": 0}
        macro_months = 0
        if fetch_benchmarks:
            bm_df = ingest.fetch_yahoo_benchmarks(range_period="1mo")
            if not bm_df.empty:
                bm_report = ingest.load_benchmarks(con, bm_df, source="yahoo_nse")
                _logger.info("Benchmark incremental refresh: %s", bm_report)
        if fetch_live or fetch_benchmarks:
            try:
                macro_df = ingest.fetch_amfi_macro_sip(timeout=15)
                if not macro_df.empty:
                    macro_months = ingest.load_macro_sip_inflows(con, macro_df)
                    _logger.info("AMFI macro SIP refresh: %d months", macro_months)
            except Exception as exc:  # noqa: BLE001
                _logger.warning("AMFI macro SIP refresh skipped: %s", exc)

        target_horizons = list(cfg.horizons_months) if all_horizons else [horizon]
        targets: list[tuple[int, str, str, float | None]] = []
        if model_path and Path(model_path).exists():
            targets.append((horizon, str(model_path), Path(model_path).stem, None))
        elif auto_score:
            for h in target_horizons:
                champ = data.load_champion_meta(h, store_dir=cfg.model_dir)
                if champ and champ.get("model_path") and Path(champ["model_path"]).exists():
                    targets.append(
                        (
                            int(h),
                            str(champ["model_path"]),
                            str(champ.get("version") or Path(champ["model_path"]).stem),
                            champ.get("metrics", {}).get("brier"),
                        )
                    )

        scored = 0
        if targets:
            funds = data.load_funds(con, include_held_out=False)
            nav = data.nav_wide(con, funds["fund_id"].tolist())
            benchmarks = data.benchmark_wide(con)
            feats = features.build_features(nav, funds, cfg.risk_free_rate, benchmarks=benchmarks)
            features.save_features(con, feats)
            latest = feats[feats["asof_date"] == feats["asof_date"].max()].dropna(subset=["ret_36m"])
            if not latest.empty:
                for h, m_path, ver, brier_val in targets:
                    model = joblib.load(m_path)
                    scores = predict.score_funds(model, latest, h, ver, validation_brier=brier_val)
                    scored += predict.save_predictions(con, scores)

        return {"status": "ok", "ingest": ingest_report, "benchmarks": bm_report, "macro_sip_months": macro_months, "scored": scored}
    except Exception as exc:
        _logger.exception("Nightly job failed")
        with con:
            con.execute(
                "INSERT INTO ingestion_runs(source, rows_read, rows_added, rows_rejected, status) VALUES (?,?,?,?,?)",
                (source_path.name, 0, 0, 0, f"failed: {exc}"),
            )
        raise
    finally:
        con.close()
