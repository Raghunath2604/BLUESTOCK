"""Explainable investment intelligence: fund rationale, risk factors, weaknesses, and stress tests."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


def _safe_float(val: Any) -> float | None:
    if val is None or pd.isna(val):
        return None
    return float(val)


def explain_fund(
    fund_row: dict[str, Any] | pd.Series,
    risk_summary: dict[str, Any] | None = None,
    drivers: list[dict[str, Any]] | None = None,
    champ_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate structured fund intelligence separating historical facts, model signals, risks, and assumptions."""
    r = dict(fund_row)
    rs = dict(risk_summary or {})
    drv = list(drivers or [])
    cm = dict(champ_meta or {})

    scheme_name = str(r.get("scheme_name") or f"Fund {r.get('fund_id', '')}")
    category = str(r.get("category") or "Uncategorised")
    plan = str(r.get("plan") or "Unknown")
    bm_name = str(r.get("benchmark") or "NIFTY 500")
    exp_ratio = _safe_float(r.get("expense_ratio"))
    hist_years = _safe_float(r.get("history_years")) or 0.0
    short_hist = bool(r.get("short_history", hist_years < 3.0))

    ret_1y = _safe_float(rs.get("ret_1y") if rs.get("ret_1y") is not None else r.get("ret_1y_ann"))
    ret_3y = _safe_float(rs.get("ret_3y") if rs.get("ret_3y") is not None else r.get("ret_3y_ann"))
    ret_5y = _safe_float(rs.get("ret_5y") if rs.get("ret_5y") is not None else r.get("ret_5y_ann"))
    bm_3y = _safe_float(rs.get("bm_ret_3y"))
    vol_1y = _safe_float(rs.get("vol_1y") if rs.get("vol_1y") is not None else r.get("vol_12m"))
    mdd_5y = _safe_float(rs.get("max_dd_5y") if rs.get("max_dd_5y") is not None else r.get("worst_fall_5y"))
    sharpe_1y = _safe_float(rs.get("sharpe_1y") if rs.get("sharpe_1y") is not None else r.get("sharpe_12m"))
    sortino_1y = _safe_float(rs.get("sortino_1y"))
    calmar_3y = _safe_float(rs.get("calmar_3y"))
    beta_1y = _safe_float(rs.get("beta_1y"))
    alpha_1y = _safe_float(rs.get("alpha_1y"))
    te_1y = _safe_float(rs.get("tracking_error_1y"))
    ir_1y = _safe_float(rs.get("information_ratio_1y"))

    historical_facts = {
        "scheme_name": scheme_name,
        "category": category,
        "plan": plan,
        "benchmark": bm_name,
        "expense_ratio": exp_ratio,
        "history_years": round(hist_years, 2),
        "ret_1y": ret_1y,
        "ret_3y": ret_3y,
        "ret_5y": ret_5y,
        "vol_1y": vol_1y,
        "max_dd_5y": mdd_5y,
        "sharpe_1y": sharpe_1y,
        "sortino_1y": sortino_1y,
        "calmar_3y": calmar_3y,
        "beta_1y": beta_1y,
        "alpha_1y": alpha_1y,
        "tracking_error_1y": te_1y,
        "information_ratio_1y": ir_1y,
    }

    # Benchmark comparison narrative (strictly factual)
    excess_3y = (ret_3y - bm_3y) if (ret_3y is not None and bm_3y is not None) else None
    if excess_3y is not None:
        direction = "outperformed" if excess_3y >= 0 else "trailed"
        bm_text = (
            f"Over 3 calendar years, the scheme {direction} {bm_name} by {abs(excess_3y) * 100:.1f} pct pts/yr "
            f"({ret_3y * 100:.1f}% vs {bm_3y * 100:.1f}% CAGR)."
        )
        if beta_1y is not None and alpha_1y is not None:
            bm_text += f" Trailing 1y market beta is {beta_1y:.2f} with annualized Jensen's alpha of {alpha_1y * 100:+.1f}%."
    elif ret_3y is not None:
        bm_text = f"3-year CAGR is {ret_3y * 100:.1f}%; matched {bm_name} index history was unavailable for full 3-year attribution."
    else:
        bm_text = f"Under 3 years of history relative to {bm_name}; multi-year active attribution is not yet mature."

    benchmark_comparison = {
        "benchmark_name": bm_name,
        "fund_cagr_3y": ret_3y,
        "bm_cagr_3y": bm_3y,
        "excess_cagr_3y": excess_3y,
        "beta_1y": beta_1y,
        "alpha_1y": alpha_1y,
        "tracking_error_1y": te_1y,
        "information_ratio_1y": ir_1y,
        "narrative": bm_text,
    }

    # Model signals (strictly separated from historical facts)
    prob = _safe_float(r.get("prob_outperform"))
    prob_low = _safe_float(r.get("prob_low"))
    prob_high = _safe_float(r.get("prob_high"))
    rank = int(r["rank"]) if r.get("rank") is not None and pd.notna(r.get("rank")) else None
    conf = str(r.get("confidence_label") or "")
    pos_drv = [d for d in drv if float(d.get("impact_pts", 0.0)) > 0][:3]
    neg_drv = [d for d in drv if float(d.get("impact_pts", 0.0)) < 0][:3]

    fam = str(cm.get("model_family") or "ensemble classifier").replace("_", " ")
    if short_hist or prob is None:
        selection_text = (
            "Scheme was excluded from ML ranking because fewer than 36 months of trailing NAV history exist to define causal features."
        )
    else:
        pos_names = ", ".join(f"{d['label']} ({float(d['impact_pts']):+.1f} pts)" for d in pos_drv) or "none"
        neg_names = ", ".join(f"{d['label']} ({float(d['impact_pts']):+.1f} pts)" for d in neg_drv) or "none"
        band_txt = f" (90% band {prob_low * 100:.0f}%-{prob_high * 100:.0f}%)" if (prob_low is not None and prob_high is not None) else ""
        conf_txt = f", {conf} conviction" if conf else ""
        rank_txt = f" (rank #{rank})" if rank is not None else ""
        selection_text = (
            f"The {fam} assigned a {prob * 100:.0f}% predicted probability{band_txt}{conf_txt}{rank_txt} "
            f"of beating category median peers. Top upward drivers vs training median: {pos_names}. "
            f"Primary downward offsets: {neg_names}."
        )

    model_signals = {
        "prob_outperform": prob,
        "prob_low": prob_low,
        "prob_high": prob_high,
        "confidence_label": conf or None,
        "rank": rank,
        "model_family": fam,
        "positive_drivers": pos_drv,
        "negative_drivers": neg_drv,
        "narrative": selection_text,
        "disclaimer": "Model score is a probabilistic estimate trained on past cross-sectional patterns, not a recommendation or guaranteed outcome.",
    }

    # Risk factors assessment
    risk_factors: list[dict[str, str]] = []
    if short_hist:
        risk_factors.append(
            {
                "severity": "High",
                "factor": "Short track record",
                "detail": f"Only {hist_years:.1f} years of NAV data (< 3.0 years required across a full market cycle).",
            }
        )
    if mdd_5y is not None and mdd_5y <= -0.25:
        risk_factors.append(
            {
                "severity": "High",
                "factor": "Severe historical drawdown",
                "detail": f"Experienced a peak-to-trough fall of {mdd_5y * 100:.1f}% over trailing 5 years.",
            }
        )
    elif mdd_5y is not None and mdd_5y <= -0.15:
        risk_factors.append(
            {
                "severity": "Moderate",
                "factor": "Material equity drawdown risk",
                "detail": f"Trailing 5-year maximum drawdown reached {mdd_5y * 100:.1f}%.",
            }
        )
    if vol_1y is not None and vol_1y >= 0.18:
        risk_factors.append(
            {
                "severity": "High",
                "factor": "Elevated return volatility",
                "detail": f"1-year annualised volatility is {vol_1y * 100:.1f}% (>= 18% threshold).",
            }
        )
    if beta_1y is not None and beta_1y >= 1.15:
        risk_factors.append(
            {
                "severity": "Moderate",
                "factor": "High market sensitivity",
                "detail": f"CAPM beta of {beta_1y:.2f} amplifies broad market declines.",
            }
        )
    if exp_ratio is not None and (plan.lower() == "regular" or exp_ratio >= 1.4):
        risk_factors.append(
            {
                "severity": "Moderate",
                "factor": "Expense ratio drag",
                "detail": f"TER of {exp_ratio:.2f}% ({plan} plan) compounds as a steady annual headwind against category medians.",
            }
        )
    if conf.startswith("Low") and prob is not None:
        risk_factors.append(
            {
                "severity": "Info",
                "factor": "Near-median ML conviction",
                "detail": "Ensemble spread or proximity to 50% places this prediction in the toss-up band.",
            }
        )
    if not risk_factors:
        risk_factors.append(
            {
                "severity": "Low",
                "factor": "Contained trailing risk indicators",
                "detail": "Volatility, drawdown, and fee drag remain within moderate bounds relative to standard equity thresholds.",
            }
        )

    assumptions = [
        "Historical return and risk ratios use calendar-exact NAV windows and 252 trading-day annualisation.",
        "Feature driver impacts (`impact_pts`) measure single-feature shifts to the training median while holding other fund traits constant.",
        "CAPM beta and alpha rely on trailing 1-year aligned daily returns vs the assigned benchmark index.",
    ]

    return {
        "historical_facts": historical_facts,
        "benchmark_comparison": benchmark_comparison,
        "model_signals": model_signals,
        "risk_factors": risk_factors,
        "assumptions": assumptions,
    }


def stress_test_portfolio(
    weights,
    monthly_returns,
    beta: float | None = None,
) -> list[dict[str, Any]]:
    """Evaluate portfolio response to macro market shocks plus worst observed historical drawdowns."""
    w = np.asarray(weights, dtype=float)
    r = np.asarray(monthly_returns, dtype=float)
    if r.ndim != 2 or len(r) < 2:
        return []
    port_r = r @ w
    b_eff = float(beta) if beta is not None else 1.0

    rows: list[dict[str, Any]] = []
    # Parametric / beta-scaled market stress shocks
    for label, mkt_shock in (
        ("Moderate correction (-10% market)", -0.10),
        ("Severe bear shock (-25% market)", -0.25),
        ("High-vol stagnation (-5% + double vol)", -0.05),
        ("Risk-on rally (+15% market)", 0.15),
    ):
        est_impact = max(-0.95, float(mkt_shock * b_eff))
        rows.append(
            {
                "regime": label,
                "kind": "Beta shock",
                "estimated_return": est_impact,
                "note": f"Scaled by estimated benchmark beta {b_eff:.2f}",
            }
        )

    # Actual historical worst multi-month rolling return episodes on these funds
    s = pd.Series(port_r)
    for win, lbl in ((3, "Worst historical 3-month episode"), (6, "Worst historical 6-month episode"), (12, "Worst historical 12-month episode")):
        if len(s) >= win:
            cum_win = (1.0 + s).rolling(win).apply(np.prod, raw=True) - 1.0
            worst_val = float(cum_win.dropna().min())
            rows.append(
                {
                    "regime": lbl,
                    "kind": "Historical",
                    "estimated_return": worst_val,
                    "note": f"Observed across {len(s)}-month look-back",
                }
            )
    return rows


def explain_portfolio(
    weights,
    names: list[str],
    categories: list[str] | None,
    opt_result: dict[str, Any],
) -> dict[str, Any]:
    """Answer portfolio diversification, weaknesses, stress sensitivity, and assumptions cleanly."""
    w = np.asarray(weights, dtype=float)
    k = len(w)
    div = dict(opt_result.get("diversification") or {})
    cost = dict(opt_result.get("cost_analysis") or {})
    bm_comp = opt_result.get("benchmark_comp")
    cov_notes = dict(opt_result.get("cov_notes") or {})
    opt_m = dict(opt_result.get("opt_metrics") or {})
    eq_m = dict(opt_result.get("eq_metrics") or {})

    eff_n = float(div.get("effective_n") or k)
    hhi = float(div.get("hhi") or (1.0 / max(k, 1)))
    div_ratio = float(div.get("diversification_ratio") or 1.0)
    avg_corr = float(div.get("avg_pairwise_corr") or 0.0)
    cat_weights = dict(div.get("category_weights") or {})
    max_w = float(w.max()) if k else 0.0
    max_cat_entry = max(cat_weights.items(), key=lambda kv: kv[1]) if cat_weights else ("Uncategorised", max_w)
    n_obs = int(cov_notes.get("n_obs") or len(opt_result.get("monthly_returns", [])))

    if eff_n >= max(2.5, 0.72 * k) and max_cat_entry[1] <= 0.55 and avg_corr <= 0.78:
        div_grade = "Well-diversified"
    elif eff_n >= max(1.8, 0.50 * k) and max_cat_entry[1] <= 0.75:
        div_grade = "Moderately concentrated"
    else:
        div_grade = "Concentrated mix"

    div_narrative = (
        f"Effective independent positions: {eff_n:.2f} out of {k} funds (HHI {hhi:.2f}, diversification ratio {div_ratio:.2f}). "
        f"Average pairwise monthly return correlation is {avg_corr:.2f}; largest category allocation is {max_cat_entry[0]} at {max_cat_entry[1] * 100:.0f}%."
    )

    weaknesses: list[dict[str, str]] = []
    if max_w >= 0.35 and k >= 3:
        top_idx = int(np.argmax(w))
        top_nm = names[top_idx] if top_idx < len(names) else f"Fund {top_idx + 1}"
        weaknesses.append(
            {
                "severity": "Moderate",
                "issue": "Single-fund weight concentration",
                "detail": f"{top_nm} carries {max_w * 100:.0f}% of total capital (effective N reduced to {eff_n:.2f} / {k}).",
                "remedy": "Lower 'Largest share' cap in Portfolio builder or evaluate Risk Parity (ERC).",
            }
        )
    if max_cat_entry[1] >= 0.58 and len(cat_weights) > 1:
        weaknesses.append(
            {
                "severity": "Moderate",
                "issue": "Category style tilt",
                "detail": f"{max_cat_entry[0]} represents {max_cat_entry[1] * 100:.0f}% of the mix, leaving performance sensitive to one market-cap or asset style.",
                "remedy": "Set a Category cap (e.g. 50%-55%) in Portfolio builder.",
            }
        )
    elif len(cat_weights) == 1 and k >= 2:
        weaknesses.append(
            {
                "severity": "Moderate",
                "issue": "Single-category basket",
                "detail": f"All {k} selected schemes belong to {max_cat_entry[0]}; diversifying across categories mainly lowers manager-specific risk, not style cyclicality.",
                "remedy": "Consider mixing distinct categories (e.g. Flexi Cap + Balanced Advantage / Mid Cap / Index).",
            }
        )
    if avg_corr >= 0.80 and k >= 2:
        weaknesses.append(
            {
                "severity": "Moderate",
                "issue": "High co-movement across holdings",
                "detail": f"Average fund-to-fund correlation is {avg_corr:.2f}, limiting variance reduction during broad market sell-offs.",
                "remedy": "Include lower-correlation hybrid or debt-oriented schemes if lower drawdown is desired.",
            }
        )
    ter = _safe_float(cost.get("target_ter_pct"))
    if ter is not None and ter >= 1.1:
        weaknesses.append(
            {
                "severity": "Moderate",
                "issue": "Elevated weighted expense ratio",
                "detail": f"Weighted ongoing TER is {ter:.2f}%/yr, creating persistent net-return drag relative to low-cost Direct/Index funds.",
                "remedy": "Switch Regular-plan holdings to Direct plans where eligible.",
            }
        )
    if bm_comp and float(bm_comp.get("beta", 1.0)) >= 1.15:
        weaknesses.append(
            {
                "severity": "Info",
                "issue": "Above-market beta exposure",
                "detail": f"Portfolio beta of {bm_comp['beta']:.2f} vs {opt_result.get('benchmark_label', 'benchmark')} implies steeper downside sensitivity.",
                "remedy": "Review Minimum Variance weights or Risk Parity to moderate equity beta.",
            }
        )
    if n_obs < 36:
        weaknesses.append(
            {
                "severity": "Info",
                "issue": "Short overlapping covariance window",
                "detail": f"Only {n_obs} overlapping months exist across the chosen funds; covariance and return weights are noisier.",
                "remedy": "Rely on Ledoit-Wolf shrinkage or select funds with >= 36 overlapping months.",
            }
        )
    if not weaknesses:
        weaknesses.append(
            {
                "severity": "Low",
                "issue": "Balanced risk & concentration profile",
                "detail": "No severe single-fund, category-overweight, or excessive-correlation flags detected under current inputs.",
                "remedy": "Re-evaluate annually or after major market regime shifts.",
            }
        )

    beta_val = float(bm_comp["beta"]) if bm_comp and bm_comp.get("beta") is not None else None
    stress_rows = stress_test_portfolio(w, opt_result.get("monthly_returns", np.empty((0, 0))), beta=beta_val)

    assumptions = list(cov_notes.get("limitations") or [])
    if opt_m.get("sharpe") is not None and eq_m.get("sharpe") is not None:
        assumptions.append("Expected portfolio return shrinks sample averages 50% toward cross-sectional mean to curb outlier chasing.")
    assumptions.append("Stress impacts scale proportionally by historical benchmark beta (`beta * market shock`) and do not capture sudden liquidity freezes.")

    return {
        "historical_facts": {
            "n_funds": k,
            "n_obs_months": n_obs,
            "opt_metrics": opt_m,
            "eq_metrics": eq_m,
            "benchmark_comp": bm_comp,
            "cost_analysis": cost,
        },
        "diversification_summary": {
            "grade": div_grade,
            "effective_n": eff_n,
            "hhi": hhi,
            "diversification_ratio": div_ratio,
            "avg_pairwise_corr": avg_corr,
            "max_weight": max_w,
            "category_weights": cat_weights,
            "narrative": div_narrative,
        },
        "weaknesses": weaknesses,
        "stress_tests": stress_rows,
        "assumptions": assumptions,
    }
