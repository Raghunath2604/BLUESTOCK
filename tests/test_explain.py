"""Unit tests for Phase 8 explainable investment intelligence and stress testing."""

from __future__ import annotations

import numpy as np

from bluestock import explain


def test_explain_fund_separates_facts_predictions_risks_and_assumptions():
    strong_row = {
        "fund_id": 10,
        "scheme_name": "Bluestock Alpha Flexi Cap - Direct - Growth",
        "category": "Flexi cap",
        "plan": "Direct",
        "benchmark": "NIFTY 500",
        "expense_ratio": 0.58,
        "history_years": 8.5,
        "short_history": False,
        "prob_outperform": 0.78,
        "prob_low": 0.63,
        "prob_high": 0.93,
        "confidence_label": "High",
        "rank": 1,
    }
    risk_sum = {
        "ret_1y": 0.16,
        "ret_3y": 0.145,
        "ret_5y": 0.15,
        "bm_ret_3y": 0.115,
        "vol_1y": 0.125,
        "max_dd_5y": -0.13,
        "sharpe_1y": 0.85,
        "sortino_1y": 1.15,
        "calmar_3y": 1.12,
        "beta_1y": 0.88,
        "alpha_1y": 0.032,
        "tracking_error_1y": 0.055,
        "information_ratio_1y": 0.55,
    }
    drivers = [
        {"feature": "expense_ratio", "label": "Expense ratio", "impact_pts": 8.4},
        {"feature": "alpha_12m", "label": "Benchmark alpha", "impact_pts": 4.2},
        {"feature": "vol_12m", "label": "Volatility", "impact_pts": -1.5},
    ]
    bundle = explain.explain_fund(strong_row, risk_summary=risk_sum, drivers=drivers, champ_meta={"model_family": "random_forest"})

    assert bundle["historical_facts"]["ret_3y"] == 0.145
    assert bundle["benchmark_comparison"]["excess_cagr_3y"] > 0.029
    assert "outperformed NIFTY 500" in bundle["benchmark_comparison"]["narrative"]
    assert bundle["model_signals"]["prob_outperform"] == 0.78
    assert "not a recommendation or guaranteed outcome" in bundle["model_signals"]["disclaimer"].lower()
    assert bundle["risk_factors"][0]["severity"] == "Low"
    assert len(bundle["assumptions"]) >= 3

    # High-risk / Regular-plan / short-history case
    risky_row = {
        "fund_id": 99,
        "scheme_name": "Volatile Small Cap Regular",
        "category": "Small cap",
        "plan": "Regular",
        "benchmark": "NIFTY SMALLCAP 250",
        "expense_ratio": 1.95,
        "history_years": 1.8,
        "short_history": True,
        "prob_outperform": None,
    }
    risky_sum = {"vol_1y": 0.22, "max_dd_5y": -0.31, "beta_1y": 1.25}
    risky_bundle = explain.explain_fund(risky_row, risk_summary=risky_sum, drivers=[])
    sev_names = {d["factor"]: d["severity"] for d in risky_bundle["risk_factors"]}
    assert sev_names["Short track record"] == "High"
    assert sev_names["Severe historical drawdown"] == "High"
    assert sev_names["Elevated return volatility"] == "High"
    assert "Expense ratio drag" in sev_names
    assert "excluded from ml ranking" in risky_bundle["model_signals"]["narrative"].lower()


def test_explain_portfolio_weaknesses_diversification_and_stress_tests():
    rng = np.random.default_rng(123)
    r = rng.normal(0.008, 0.035, size=(24, 4))
    r[3, :] = -0.06  # realistic sharp drop across holdings

    conc_opt = {
        "monthly_returns": r,
        "opt_metrics": {"ret": 0.11, "vol": 0.16, "sharpe": 0.30, "max_dd": -0.18},
        "eq_metrics": {"ret": 0.10, "vol": 0.15, "sharpe": 0.25, "max_dd": -0.16},
        "diversification": {
            "effective_n": 1.88,
            "hhi": 0.532,
            "diversification_ratio": 1.04,
            "avg_pairwise_corr": 0.87,
            "category_weights": {"Mid cap": 1.0},
        },
        "cost_analysis": {"target_ter_pct": 1.25, "one_way_turnover": 0.45},
        "benchmark_comp": {"beta": 1.22, "corr": 0.94},
        "benchmark_label": "NIFTY 500",
        "cov_notes": {"n_obs": 24, "limitations": ["Short window caveat."]},
    }
    conc_exp = explain.explain_portfolio(
        weights=[0.70, 0.15, 0.10, 0.05],
        names=["Fund A", "Fund B", "Fund C", "Fund D"],
        categories=["Mid cap"] * 4,
        opt_result=conc_opt,
    )
    assert conc_exp["diversification_summary"]["grade"] == "Concentrated mix"
    issues = {w["issue"] for w in conc_exp["weaknesses"]}
    assert {
        "Single-fund weight concentration",
        "Single-category basket",
        "High co-movement across holdings",
        "Elevated weighted expense ratio",
        "Above-market beta exposure",
        "Short overlapping covariance window",
    }.issubset(issues)

    stress = {s["regime"]: s["estimated_return"] for s in conc_exp["stress_tests"]}
    assert stress["Severe bear shock (-25% market)"] < stress["Moderate correction (-10% market)"] < 0.0
    assert stress["Risk-on rally (+15% market)"] > 0.0
    assert "Worst historical 3-month episode" in stress and "Worst historical 12-month episode" in stress

    # Balanced diversified portfolio
    div_opt = {
        "monthly_returns": rng.normal(0.009, 0.025, size=(60, 4)),
        "opt_metrics": {"ret": 0.12, "vol": 0.11, "sharpe": 0.50, "max_dd": -0.10},
        "eq_metrics": {"ret": 0.115, "vol": 0.115, "sharpe": 0.43, "max_dd": -0.11},
        "diversification": {
            "effective_n": 3.9,
            "hhi": 0.256,
            "diversification_ratio": 1.32,
            "avg_pairwise_corr": 0.42,
            "category_weights": {"Flexi cap": 0.28, "Large cap": 0.25, "Hybrid": 0.24, "Debt": 0.23},
        },
        "cost_analysis": {"target_ter_pct": 0.55, "one_way_turnover": 0.08},
        "benchmark_comp": {"beta": 0.78, "corr": 0.80},
        "cov_notes": {"n_obs": 60, "limitations": ["Standard covariance caveat."]},
    }
    div_exp = explain.explain_portfolio(
        weights=[0.28, 0.25, 0.24, 0.23],
        names=["A", "B", "C", "D"],
        categories=["Flexi cap", "Large cap", "Hybrid", "Debt"],
        opt_result=div_opt,
    )
    assert div_exp["diversification_summary"]["grade"] == "Well-diversified"
    assert div_exp["weaknesses"][0]["issue"] == "Balanced risk & concentration profile"
