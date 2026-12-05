"""Deterministic, data-grounded financial research copilot for Bluestock.

Never invents metrics or market forecasts; answers strictly from live fund telemetry,
explainability drivers, walk-forward validation ledgers, portfolio optimization results,
and closed-form SIP compounding math, separating Facts, Signals, and Assumptions.
"""

from __future__ import annotations

import json
import math
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


def _get_gemini_api_key() -> str:
    """Resolve optional server-side GEMINI_API_KEY from env or local untracked .env file."""
    if "GEMINI_API_KEY" in os.environ:
        return os.environ["GEMINI_API_KEY"].strip()
    if os.getenv("PYTEST_CURRENT_TEST"):
        return ""
    env_file = Path(__file__).resolve().parent.parent / ".env"
    if env_file.is_file():
        try:
            for line in env_file.read_text(encoding="utf-8").splitlines():
                s = line.strip()
                if s and not s.startswith("#") and s.startswith("GEMINI_API_KEY="):
                    return s.split("=", 1)[1].strip().strip('"').strip("'")
        except OSError:
            return ""
    return ""


def _synthesize_with_gemini(question: str, verified: dict[str, Any], api_key: str) -> dict[str, Any]:
    """Optionally refine summary/bullets with Gemini constrained strictly to verified metrics."""
    primary = os.getenv("BLUESTOCK_GEMINI_MODEL", "gemini-flash-lite-latest").strip() or "gemini-flash-lite-latest"
    candidates: list[str] = []
    for m in (primary, "gemini-3.5-flash-lite"):
        if m and m not in candidates:
            candidates.append(m)
    compact_ctx = {
        "intent": verified.get("intent"),
        "headline": verified.get("headline"),
        "summary": verified.get("summary"),
        "key_metrics": verified.get("key_metrics"),
        "bullets": verified.get("bullets"),
        "context_facts": verified.get("context_facts"),
        "disclaimer": verified.get("disclaimer"),
    }
    sys_prompt = (
        "You are Bluestock AI, a concise SEBI-mindful quantitative mutual fund research assistant. "
        "Respond strictly using numbers present in VERIFIED_CONTEXT; never invent numbers, returns, rankings, or guarantees. "
        "Cite exact overall Rank numbers as printed (e.g. Overall Rank #25) rather than calling a category leader '#1 overall'. "
        "Keep Historical Facts separate from Model Signals and Scenario Assumptions. "
        "Return a compact JSON object with keys: headline (string), summary (2-3 crisp sentences directly answering USER_QUESTION), "
        "bullets (2-4 concise actionable strings), and follow_ups (2 short user follow-up questions)."
    )
    body = json.dumps(
        {
            "systemInstruction": {"parts": [{"text": sys_prompt}]},
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": f"USER_QUESTION: {question}\n\nVERIFIED_CONTEXT:\n{json.dumps(compact_ctx, ensure_ascii=False)}"
                        }
                    ],
                }
            ],
            "generationConfig": {
                "temperature": 0.2,
                "maxOutputTokens": 550,
                "responseMimeType": "application/json",
            },
        }
    ).encode("utf-8")

    deadline = time.monotonic() + 9.0
    for model in candidates:
        remaining = deadline - time.monotonic()
        if remaining <= 0.8:
            break
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        req = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=min(5.0, remaining)) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            text = str(raw["candidates"][0]["content"]["parts"][0]["text"]).strip()
            if text.startswith("```"):
                text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.DOTALL).strip()
            parsed = json.loads(text)
            if isinstance(parsed, dict) and parsed.get("summary"):
                return {
                    **verified,
                    "ai_engine": model,
                    "ai_mode": "live-gemini",
                    "gemini_configured": True,
                    "headline": str(parsed.get("headline") or verified["headline"]),
                    "summary": str(parsed["summary"]),
                    "bullets": [str(b) for b in (parsed.get("bullets") or verified["bullets"])][:4],
                    "follow_ups": [str(f) for f in (parsed.get("follow_ups") or verified["follow_ups"])][:3],
                }
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError, IndexError, TypeError):
            continue
    return {
        **verified,
        "ai_engine": "bluestock-quant",
        "ai_mode": "quant-fallback",
        "gemini_configured": True,
    }


def _fmt_pct(val: float | None, decimals: int = 1, signed: bool = False) -> str:
    if val is None or (isinstance(val, float) and (math.isnan(val) or math.isinf(val))):
        return "—"
    pct = float(val) * 100.0
    if signed:
        return f"+{pct:.{decimals}f}%" if pct > 0 else f"-{abs(pct):.{decimals}f}%"
    return f"{pct:.{decimals}f}%"


def _short_scheme(name: Any, max_len: int = 24) -> str:
    s = str(name or "").strip()
    if len(s) <= max_len:
        return s
    cut = s[: max_len - 1]
    if " " in cut and len(cut.rsplit(" ", 1)[0]) >= 6:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip(" -·") + "…"


def _fmt_inr(val: float | None, short: bool = True) -> str:
    if val is None or (isinstance(val, float) and (math.isnan(val) or math.isinf(val))):
        return "—"
    neg = val < 0
    av = abs(float(val))
    prefix = "-" if neg else ""
    if not short:
        return f"{prefix}₹{round(av):,}"
    if av >= 1e7:
        return f"{prefix}₹{av / 1e7:.2f} Cr"
    if av >= 1e5:
        return f"{prefix}₹{av / 1e5:.1f} L"
    return f"{prefix}₹{round(av):,}"


def solve_required_sip(
    goal: float,
    annual_return: float,
    years: int,
    step_up: float = 0.0,
    v0: float = 0.0,
    inflation: float = 0.06,
    goal_in_today_money: bool = True,
) -> tuple[float, float, float]:
    """Closed-form start-of-month SIP solver matching bluestock.sip conventions."""
    target_nom = float(goal) * ((1.0 + float(inflation)) ** years) if goal_in_today_money else float(goal)
    i = (1.0 + float(annual_return)) ** (1.0 / 12.0) - 1.0
    fv_v0 = float(v0) * ((1.0 + i) ** (12 * years))
    rem = max(target_nom - fv_v0, 0.0)

    def fv_unit(su: float) -> float:
        if abs(i) <= 1e-12:
            return sum(12.0 * ((1.0 + su) ** y) for y in range(years))
        ann1 = ((1.0 + i) ** 12 - 1.0) / i * (1.0 + i)
        return sum(((1.0 + su) ** y) * ann1 * ((1.0 + i) ** (12 * (years - 1 - y))) for y in range(years))

    sip_step = rem / max(fv_unit(step_up), 1e-12)
    sip_flat = rem / max(fv_unit(0.0), 1e-12)
    return float(sip_step), float(sip_flat), float(target_nom)


_STOP_TOKENS = {
    "fund", "mutual", "plan", "direct", "growth", "why", "rank", "does", "compare", "with",
    "what", "how", "best", "top", "show", "the", "for", "and", "versus", "between", "should",
    "invest", "which", "better", "right", "now", "about", "explain", "scheme", "schemes",
}


_GENERIC_CAT_WORDS = {
    "large", "mid", "small", "flexi", "multi", "cap", "hybrid", "debt", "index", "elss",
    "tax", "saver", "advantage", "balanced", "liquid", "overnight", "short", "corporate",
    "gilt", "value", "contra", "focused", "equity", "arbitrage", "duration", "nifty", "to", "in",
}


def _match_funds_in_text(text: str, funds: list[dict[str, Any]]) -> list[dict[str, Any]]:
    q = text.lower().replace("ppfas", "parag parikh")
    clauses = re.split(r"\b(?:vs\.?|versus|against|or)\b|,", q)
    out: list[dict[str, Any]] = []
    seen_ids: set[int] = set()

    for clause in clauses:
        tokens = [t for t in re.findall(r"[a-z0-9]{2,}", clause) if t not in _STOP_TOKENS]
        spec_tokens = [t for t in tokens if len(t) >= 3 and t not in _GENERIC_CAT_WORDS]
        if not spec_tokens:
            continue
        want_reg = "regular" in clause
        scored: list[tuple[int, int, int, dict[str, Any]]] = []
        for f in funds:
            name = str(f.get("scheme_name") or "").lower()
            amc = str(f.get("amc") or "").lower()
            cat = str(f.get("category") or "").lower()
            plan_str = str(f.get("plan") or "Direct").lower()
            if not any((t in name or t in amc) for t in spec_tokens):
                continue
            hits = sum(3 if t in name else (2 if t in amc else (1 if t in cat else 0)) for t in tokens)
            if hits >= 3:
                plan_match = 1 if (want_reg and "regular" in plan_str) or (not want_reg and "direct" in plan_str) else 0
                scored.append((hits, plan_match, -(f.get("rank") or 9999), f))
        scored.sort(key=lambda x: (-x[0], -x[1], -x[2]))
        if scored:
            best = scored[0][3]
            fid = int(best["fund_id"])
            if fid not in seen_ids:
                out.append(best)
                seen_ids.add(fid)

    if len(out) < 2 and len(clauses) == 1:
        tokens = [t for t in re.findall(r"[a-z0-9]{3,}", q) if t not in _STOP_TOKENS]
        spec_tokens = [t for t in tokens if t not in _GENERIC_CAT_WORDS]
        if spec_tokens:
            want_reg_all = "regular" in q
            scored_all: list[tuple[int, int, int, dict[str, Any]]] = []
            for f in funds:
                fid = int(f["fund_id"])
                if fid in seen_ids:
                    continue
                name = str(f.get("scheme_name") or "").lower()
                amc = str(f.get("amc") or "").lower()
                cat = str(f.get("category") or "").lower()
                plan_str = str(f.get("plan") or "Direct").lower()
                if not any((t in name or t in amc) for t in spec_tokens):
                    continue
                hits = sum(3 if t in name else (2 if t in amc else (1 if t in cat else 0)) for t in tokens)
                if hits >= 3:
                    plan_match = 1 if (want_reg_all and "regular" in plan_str) or (not want_reg_all and "direct" in plan_str) else 0
                    scored_all.append((hits, plan_match, -(f.get("rank") or 9999), f))
            scored_all.sort(key=lambda x: (-x[0], -x[1], -x[2]))
            for _, _, _, f in scored_all[: 4 - len(out)]:
                out.append(f)
    return out[:4]


def _parse_sip_query(text: str) -> dict[str, Any]:
    q = text.lower().replace(",", "")
    goal = 10_000_000.0
    m_goal = re.search(r"(\d+(?:\.\d+)?)\s*(cr|crore|crores|l|lac|lakh|lakhs|k)\b", q)
    if m_goal:
        num = float(m_goal.group(1))
        unit = m_goal.group(2)
        if unit.startswith("cr"):
            goal = num * 1e7
        elif unit.startswith("l"):
            goal = num * 1e5
        elif unit == "k":
            goal = num * 1e3
    m_yrs = re.search(r"(\d{1,2})\s*(?:yr|yrs|year|years|y)\b", q)
    years = max(1, min(40, int(m_yrs.group(1)))) if m_yrs else 12
    m_step = re.search(r"(\d{1,2}(?:\.\d+)?)\s*%?\s*(?:step|step-up|stepup)", q)
    step_up = min(0.30, max(0.0, float(m_step.group(1)) / 100.0)) if m_step else 0.08
    m_ret = re.search(r"(\d{1,2}(?:\.\d+)?)\s*%?\s*(?:return|cagr|pa|p\.a\.)", q)
    annual = min(0.25, max(0.04, float(m_ret.group(1)) / 100.0)) if m_ret else 0.12
    return {"goal": goal, "years": years, "step_up": step_up, "annual_return": annual}


def answer_question(
    *,
    question: str,
    horizon: int,
    overview: dict[str, Any],
    funds: list[dict[str, Any]],
    selected_fund: dict[str, Any] | None = None,
    selected_detail: dict[str, Any] | None = None,
    portfolio_result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate a structured, strictly factual analytics response (optionally enhanced via GEMINI_API_KEY)."""
    verified = _deterministic_answer(
        question=question,
        horizon=horizon,
        overview=overview,
        funds=funds,
        selected_fund=selected_fund,
        selected_detail=selected_detail,
        portfolio_result=portfolio_result,
    )
    api_key = _get_gemini_api_key()
    if api_key:
        return _synthesize_with_gemini(question=question, verified=verified, api_key=api_key)
    return {
        **verified,
        "ai_engine": "bluestock-quant",
        "ai_mode": "quant-fallback",
        "gemini_configured": False,
    }


def _deterministic_answer(
    *,
    question: str,
    horizon: int,
    overview: dict[str, Any],
    funds: list[dict[str, Any]],
    selected_fund: dict[str, Any] | None = None,
    selected_detail: dict[str, Any] | None = None,
    portfolio_result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute exact grounded answer directly from Bluestock quantitative metrics."""
    q = (question or "").strip()
    ql = q.lower()
    dq = overview.get("dq") or {}
    models = overview.get("models") or {}
    h_meta = models.get(str(horizon)) or {}
    benchmarks = overview.get("benchmarks") or []
    macro = overview.get("macro_sip") or []

    # 1. SIP Planning / Goal Calculation Intent
    if any(w in ql for w in ("sip", "crore", "lakh", "goal", "corpus", "target", "inflation", "monthly")):
        if "macro" in ql or "inflow" in ql or "amfi" in ql or "industry" in ql:
            latest = macro[-1] if macro else None
            return {
                "intent": "macro_sip",
                "headline": "Official AMFI Industry SIP Inflows",
                "summary": (
                    f"Latest AMFI monthly inflows reached ₹{int(latest['sip_inflow_crore']):,} Cr "
                    f"({latest['month']}) with {latest.get('yoy_growth_pct', 0):+.1f}% YoY growth across "
                    f"{latest.get('active_sip_accounts_crore', 0):.2f} Cr active accounts."
                    if latest
                    else "AMFI monthly macro SIP flow dataset is currently loaded."
                ),
                "key_metrics": [
                    {"label": "Latest Inflow", "value": f"₹{int(latest['sip_inflow_crore']):,} Cr" if latest else "—", "tag": "Fact"},
                    {"label": "Active Accounts", "value": f"{latest.get('active_sip_accounts_crore', 0):.2f} Cr" if latest else "—", "tag": "Fact"},
                    {"label": "SIP AUM", "value": f"₹{latest.get('sip_aum_lakh_crore', 0):.2f}L Cr" if latest else "—", "tag": "Fact"},
                ],
                "bullets": [
                    f"Tracked series covers {len(macro)} monthly disclosures ending {latest['month']}." if latest else "Monthly disclosure tracking enabled.",
                    "Rising structural SIP inflows reflect domestic retail participation, though aggregate flows do not guarantee individual fund alpha.",
                ],
                "follow_ups": [
                    "Calculate monthly SIP for ₹1 Cr in 12 years with 8% step-up",
                    "How does NIFTY 500 compare to top ranked schemes?",
                ],
                "disclaimer": "Facts sourced directly from AMFI macro disclosures.",
            }

        params = _parse_sip_query(q)
        sip_step, sip_flat, nom_target = solve_required_sip(
            goal=params["goal"],
            annual_return=params["annual_return"],
            years=params["years"],
            step_up=params["step_up"],
            v0=100_000.0,
            inflation=0.06,
            goal_in_today_money=True,
        )
        return {
            "intent": "sip_plan",
            "headline": f"Target {_fmt_inr(params['goal'])} Today's Power in {params['years']} Years",
            "summary": (
                f"Assuming {params['annual_return'] * 100:.1f}% annualized return and 6.0% CPI inflation "
                f"(starting with ₹1.0 L corpus), an annual {params['step_up'] * 100:.0f}% step-up requires "
                f"{_fmt_inr(sip_step, False)}/mo initially vs {_fmt_inr(sip_flat, False)}/mo for a flat SIP."
            ),
            "key_metrics": [
                {"label": "Starting Step-Up SIP", "value": f"{_fmt_inr(sip_step, False)}/mo", "tag": "Assumption"},
                {"label": "Flat SIP Alternative", "value": f"{_fmt_inr(sip_flat, False)}/mo", "tag": "Assumption"},
                {"label": "Inflation Target (6% CPI)", "value": _fmt_inr(nom_target), "tag": "Assumption"},
            ],
            "bullets": [
                f"Initial starting SIP drops by {max(0.0, (1.0 - sip_step / max(sip_flat, 1.0)) * 100):.0f}% in Year 1 when stepping up contributions by {params['step_up'] * 100:.0f}%/yr.",
                f"Compounded nominal target required after {params['years']} years at 6% annual inflation is {_fmt_inr(nom_target)}.",
                "Historical NAV return variance means actual equity SIP paths should also be crash-tested via the Monte Carlo section.",
            ],
            "follow_ups": [
                "How does my active portfolio perform in a Crash stress test?",
                f"Which funds lead the {horizon}m walk-forward rankings?",
            ],
            "disclaimer": "Deterministic SIP math under explicit return & inflation assumptions; not guaranteed outcomes.",
        }

    # 2. Portfolio / Optimizer / Crash Stress Intent
    if portfolio_result and any(w in ql for w in ("portfolio", "crash", "stress", "diversif", "risk parity", "sharpe", "allocation", "weight", "ter", "basket")):
        sug = portfolio_result.get("metrics", {}).get("suggested", {})
        sim = portfolio_result.get("simulation", {})
        div = portfolio_result.get("diversification", {})
        cost = portfolio_result.get("cost_analysis", {})
        exp = portfolio_result.get("explanation", {})
        allocs = portfolio_result.get("allocations", [])
        weak = (exp.get("weaknesses") or [{}])[0]
        top_w = ", ".join(f"{_short_scheme(a['scheme_name'], 24)} ({a['weight'] * 100:.0f}%)" for a in allocs[:4])
        ter_val = cost.get("target_ter_pct")
        return {
            "intent": "portfolio_stress",
            "headline": f"Active Basket: {exp.get('diversification_summary', {}).get('grade', 'Analyzed')} (Eff N = {div.get('effective_n', 0):.2f})",
            "summary": (
                f"Your {len(allocs)}-fund mix targets {_fmt_pct(sug.get('ret'), 1, True)} annualized return at "
                f"{_fmt_pct(sug.get('vol'), 1)} volatility (Sharpe {sug.get('sharpe', 0):.2f}). Over 2,500 block-bootstrap "
                f"paths, median terminal wealth is {_fmt_inr(sim.get('terminal_median'))} ({_fmt_inr(sim.get('real_terminal_median'))} real) "
                f"with 95th-pct drawdown {_fmt_pct(sim.get('max_dd_p95'), 1)}."
            ),
            "key_metrics": [
                {"label": "Median Corpus", "value": _fmt_inr(sim.get("terminal_median")), "tag": "Assumption"},
                {"label": "95% Worst DD", "value": _fmt_pct(sim.get("max_dd_p95"), 1), "tag": "Signal"},
                {"label": "Weighted TER", "value": f"{ter_val:.2f}%" if ter_val is not None else "—", "tag": "Fact"},
                {"label": "Goal Odds", "value": _fmt_pct(sim.get("prob_goal"), 1), "tag": "Assumption"},
            ],
            "bullets": [
                f"Weights: {top_w}.",
                f"Watchpoint ({weak.get('issue', 'Concentration')}): {weak.get('detail', 'No severe flags detected.')}",
                f"Average pairwise correlation is {div.get('avg_pairwise_corr', 0):.2f} with {portfolio_result.get('n_obs_months', 0)} overlapping months.",
            ],
            "follow_ups": [
                f"Why does {_short_scheme(selected_fund['scheme_name'], 28) if selected_fund else 'top pick'} rank well?",
                "Is the walk-forward ML model overfitting or trustworthy?",
            ],
            "disclaimer": "Covariance uses Ledoit-Wolf shrinkage and Monte Carlo uses block bootstrap over aligned historical months.",
        }

    # 3. Model Honesty / Overfitting / Data Quality Intent
    if any(w in ql for w in ("model", "overfit", "accurac", "auc", "quality", "data", "trust", "reliable", "walk-forward", "backtest")):
        m = h_meta.get("metrics") or {}
        ua = h_meta.get("usefulness_assessment") or {}
        return {
            "intent": "model_audit",
            "headline": f"{horizon}m Walk-Forward Audit: {ua.get('verdict', 'Honest Validation')}",
            "summary": (
                f"At {horizon}m, {h_meta.get('model_family', 'ensemble')} achieves {_fmt_pct(m.get('balanced_acc'), 1)} balanced accuracy "
                f"(ROC-AUC {m.get('auc', 0):.3f}, Top-10% precision {_fmt_pct(m.get('precision_top_decile'), 1)}, ECE {m.get('ece', 0):.3f}). "
                f"{ua.get('summary', '')}"
            ),
            "key_metrics": [
                {"label": "Bal Accuracy", "value": _fmt_pct(m.get("balanced_acc"), 1), "tag": "Signal"},
                {"label": "Top-10% Hit", "value": _fmt_pct(m.get("precision_top_decile"), 1), "tag": "Signal"},
                {"label": "Pipeline Freshness", "value": f"{dq.get('fresh_pct', 100.0):.1f}%", "tag": "Fact"},
                {"label": "FK Violations", "value": str(dq.get("fk_violations", 0)), "tag": "Fact"},
            ],
            "bullets": [
                f"Dataset integrity covers {dq.get('active_funds', 0)} active Direct Growth funds across {int(dq.get('nav_rows', 0)):,} NAV rows and {dq.get('stale_funds', 0)} stale alert(s).",
                f"Calibration status: {ua.get('calibration_status', 'Checked')} · {dq.get('rejects_total', 0)} outlier/bad rows quarantined by Q1-Q11 checks.",
                "Model scores rank relative statistical tendencies; always combine them with TER, category diversification, and drawdown tolerance.",
            ],
            "follow_ups": [
                "Show top ranked funds right now and their Sharpe ratios",
                "How much monthly SIP for ₹1 Cr in 12 years?",
            ],
            "disclaimer": "Embargoed walk-forward out-of-sample metrics shown transparently; never guarantees future rankings.",
        }

    # 4. Compare 2+ Specific Matched Funds Intent ("Parag Parikh vs HDFC Flexi Cap")
    matched = _match_funds_in_text(q, funds)
    is_compare_q = any(w in ql for w in ("compare", " vs ", " vs.", "versus", "difference", "better between"))
    if len(matched) >= 2 and (is_compare_q or len(matched) >= 2):
        f1, f2 = matched[0], matched[1]
        leader = f1 if (f1.get("rank") or 9999) <= (f2.get("rank") or 9999) else f2
        sh1 = f"{f1['sharpe_12m']:.2f}" if f1.get("sharpe_12m") is not None else "—"
        sh2 = f"{f2['sharpe_12m']:.2f}" if f2.get("sharpe_12m") is not None else "—"
        ter1 = f"{f1['expense_ratio']:.2f}%" if f1.get("expense_ratio") is not None else "—"
        ter2 = f"{f2['expense_ratio']:.2f}%" if f2.get("expense_ratio") is not None else "—"
        p1 = f1.get("plan") or "Direct"
        p2 = f2.get("plan") or "Direct"
        return {
            "intent": "fund_compare",
            "headline": f"{_short_scheme(f1['scheme_name'], 22)} ({p1}) vs {_short_scheme(f2['scheme_name'], 22)} ({p2})",
            "summary": (
                f"Side-by-side comparison on the {horizon}m walk-forward lens: {f1['scheme_name']} ({p1} Plan, "
                f"Overall Rank #{f1.get('rank') or '—'}, Prob {_fmt_pct(f1.get('prob_outperform'), 1)}, 3Y CAGR {_fmt_pct(f1.get('ret_3y_ann'), 1, True)}, 5Y DD {_fmt_pct(f1.get('worst_fall_5y'), 1)}) "
                f"vs {f2['scheme_name']} ({p2} Plan, Overall Rank #{f2.get('rank') or '—'}, Prob {_fmt_pct(f2.get('prob_outperform'), 1)}, 3Y CAGR {_fmt_pct(f2.get('ret_3y_ann'), 1, True)}, 5Y DD {_fmt_pct(f2.get('worst_fall_5y'), 1)})."
            ),
            "key_metrics": [
                {"label": f"#{f1.get('rank') or '—'} {_short_scheme(f1['scheme_name'], 18)}", "value": f"3Y {_fmt_pct(f1.get('ret_3y_ann'), 1, True)}", "tag": "Fact"},
                {"label": f"#{f2.get('rank') or '—'} {_short_scheme(f2['scheme_name'], 18)}", "value": f"3Y {_fmt_pct(f2.get('ret_3y_ann'), 1, True)}", "tag": "Fact"},
                {"label": "Higher Model Rank", "value": f"#{leader.get('rank') or '—'} ({_fmt_pct(leader.get('prob_outperform'), 1)})", "tag": "Signal"},
                {"label": "5Y Max DD Diff", "value": f"{_fmt_pct(f1.get('worst_fall_5y'), 1)} vs {_fmt_pct(f2.get('worst_fall_5y'), 1)}", "tag": "Fact"},
            ],
            "bullets": [
                f"{f1['scheme_name']} ({p1}): Overall Rank #{f1.get('rank') or '—'}, Sharpe 1Y {sh1}, TER {ter1}.",
                f"{f2['scheme_name']} ({p2}): Overall Rank #{f2.get('rank') or '—'}, Sharpe 1Y {sh2}, TER {ter2}.",
                "Use the Peer Comparator section to inspect aligned index curves and pairwise return correlation across overlapping months.",
            ],
            "context_facts": [
                {
                    "scheme": f"{f['scheme_name']} ({f.get('plan') or 'Direct'})",
                    "overall_rank": f.get("rank"),
                    "category": f.get("category"),
                    "plan": f.get("plan") or "Direct",
                    "prob_outperform_pct": round((f.get("prob_outperform") or 0) * 100, 1),
                    "cagr_3y_pct": round((f.get("ret_3y_ann") or 0) * 100, 1) if f.get("ret_3y_ann") is not None else None,
                    "max_dd_5y_pct": round((f.get("worst_fall_5y") or 0) * 100, 1) if f.get("worst_fall_5y") is not None else None,
                    "sharpe_1y": f.get("sharpe_12m"),
                    "ter_pct": f.get("expense_ratio"),
                }
                for f in matched[:2]
            ],
            "follow_ups": [
                f"Why does {_short_scheme(leader['scheme_name'], 28)} rank #{leader.get('rank') or '—'}?",
                "How does my active portfolio perform in Crash stress?",
            ],
            "disclaimer": "Past NAV CAGR and walk-forward scores do not guarantee future relative outperformance.",
        }

    # 5. Single Fund Explain Intent
    if len(matched) >= 1 and not any(w in ql for w in ("top ", "best ", "list", "category")):
        f = matched[0]
        use_detail = selected_detail if (selected_fund and int(f["fund_id"]) == int(selected_fund["fund_id"])) else None
        drv = (use_detail or {}).get("drivers") or []
        top_drv = ", ".join(f"{d['label']} ({d['impact_pts']:+.1f} pts)" for d in drv[:3]) or "Expense ratio, trailing risk-adjusted consistency, and peer rank relative to training median"
        return {
            "intent": "fund_explain",
            "headline": f"{f['scheme_name']} (#{f.get('rank') or '—'} · {horizon}m)",
            "summary": (
                f"{f['category']} scheme carrying Overall Rank #{f.get('rank') or '—'} and {_fmt_pct(f.get('prob_outperform'), 1)} outperformance probability "
                f"({f.get('confidence_label') or 'empirical interval'}) with 3Y CAGR {_fmt_pct(f.get('ret_3y_ann'), 1, True)}, "
                f"5Y Max DD {_fmt_pct(f.get('worst_fall_5y'), 1)}, and 12m Sharpe {f['sharpe_12m']:.2f}."
                if f.get("sharpe_12m") is not None
                else f"{f['category']} scheme carrying Overall Rank #{f.get('rank') or '—'} and {_fmt_pct(f.get('prob_outperform'), 1)} outperformance probability with 3Y CAGR {_fmt_pct(f.get('ret_3y_ann'), 1, True)}."
            ),
            "key_metrics": [
                {"label": "Overall Rank", "value": f"#{f.get('rank') or '—'}", "tag": "Signal"},
                {"label": "Outperform Prob", "value": _fmt_pct(f.get('prob_outperform'), 1), "tag": "Signal"},
                {"label": "3Y CAGR", "value": _fmt_pct(f.get("ret_3y_ann"), 1, True), "tag": "Fact"},
                {"label": "5Y Worst DD", "value": _fmt_pct(f.get("worst_fall_5y"), 1), "tag": "Fact"},
            ],
            "bullets": [
                f"Key model drivers: {top_drv}.",
                f"Assigned benchmark: {f.get('benchmark', 'NIFTY 500')} · TER {f['expense_ratio']:.2f}%." if f.get("expense_ratio") is not None else f"Assigned benchmark: {f.get('benchmark', 'NIFTY 500')}.",
            ],
            "follow_ups": [
                f"Compare {_short_scheme(f['scheme_name'], 24)} vs Parag Parikh Flexi Cap",
                "How does my active portfolio handle a Crash shock?",
            ],
            "disclaimer": "Past returns and walk-forward model probabilities do not guarantee future fund performance.",
        }

    # 6. Category Leaders / Multi-Category Choice ("small cap vs flexi cap")
    all_cats = sorted({str(f.get("category") or "") for f in funds if f.get("category")})
    matched_cats = [c for c in all_cats if c.lower() in ql]
    bm_500 = next((b for b in benchmarks if "500" in str(b.get("name", ""))), benchmarks[0] if benchmarks else None)

    if len(matched_cats) >= 2:
        cat_rows = []
        bullets_out = []
        for cat_name in matched_cats[:3]:
            sub = [f for f in funds if f.get("category") == cat_name]
            sub.sort(key=lambda x: (x.get("rank") or 9999, -(x.get("prob_outperform") or 0.0)))
            c_3y = [float(f["ret_3y_ann"]) for f in sub if f.get("ret_3y_ann") is not None]
            c_dd = [float(f["worst_fall_5y"]) for f in sub if f.get("worst_fall_5y") is not None]
            avg_3y = sum(c_3y) / len(c_3y) if c_3y else None
            avg_dd = sum(c_dd) / len(c_dd) if c_dd else None
            top_c = sub[0] if sub else None
            cat_rows.append((cat_name, avg_3y, avg_dd, top_c))
            if top_c:
                bullets_out.append(
                    f"{cat_name} ({len(sub)} schemes): Avg 3Y CAGR {_fmt_pct(avg_3y, 1, True)}, Avg 5Y Worst DD {_fmt_pct(avg_dd, 1)} · Category leader: {top_c['scheme_name']} (Overall Rank #{top_c.get('rank') or '—'}, Prob {_fmt_pct(top_c.get('prob_outperform'), 1)}, 3Y {_fmt_pct(top_c.get('ret_3y_ann'), 1, True)})."
                )
        return {
            "intent": "category_compare",
            "headline": f"{matched_cats[0]} vs {matched_cats[1]} ({horizon}m Cohort Comparison)",
            "summary": (
                f"Comparing verified historical drawdown and return profiles across {' and '.join(matched_cats[:2])}: "
                + " | ".join(f"{c}: Avg 3Y {_fmt_pct(a3, 1, True)}, Avg 5Y DD {_fmt_pct(add, 1)}" for c, a3, add, _ in cat_rows)
                + "."
            ),
            "key_metrics": [
                {"label": f"{c} Avg 3Y", "value": _fmt_pct(a3, 1, True), "tag": "Fact"}
                for c, a3, _, _ in cat_rows[:2]
            ] + [
                {"label": f"{c} Avg DD", "value": _fmt_pct(add, 1), "tag": "Fact"}
                for c, _, add, _ in cat_rows[:2]
            ],
            "bullets": bullets_out,
            "follow_ups": [
                f"Show top {matched_cats[0]} schemes right now",
                "How does my active portfolio perform in Crash stress?",
            ],
            "disclaimer": "Historical category averages and drawdowns reflect realized NAV volatility; balance return targets with drawdown tolerance.",
        }

    cat_filter = matched_cats[0] if len(matched_cats) == 1 else None
    cohort = [f for f in funds if (cat_filter is None or f.get("category") == cat_filter)]
    cohort.sort(key=lambda x: (x.get("rank") or 9999, -(x.get("prob_outperform") or 0.0)))
    top_slice = cohort[:4]

    if selected_fund and not cat_filter and any(w in ql for w in ("why", "rank", "selected", "this fund", "driver")):
        drv = (selected_detail or {}).get("drivers") or []
        ms = (selected_detail or {}).get("explanation", {}).get("model_signals", {})
        return {
            "intent": "selected_fund_explain",
            "headline": f"Why {_short_scheme(selected_fund['scheme_name'], 34)} Ranks #{selected_fund.get('rank') or '—'}",
            "summary": ms.get("narrative") or f"Ranked #{selected_fund.get('rank') or '—'} on the {horizon}m lens with {_fmt_pct(selected_fund.get('prob_outperform'), 1)} outperformance probability.",
            "key_metrics": [
                {"label": "Outperform Prob", "value": _fmt_pct(selected_fund.get("prob_outperform"), 1), "tag": "Signal"},
                {"label": "3Y CAGR", "value": _fmt_pct(selected_fund.get("ret_3y_ann"), 1, True), "tag": "Fact"},
                {"label": "5Y Max DD", "value": _fmt_pct(selected_fund.get("worst_fall_5y"), 1), "tag": "Fact"},
            ],
            "bullets": [
                f"{d['label']}: {d['impact_pts']:+.1f} pts contribution vs peer median" for d in drv[:4]
            ] or ["Select any fund in the Laptop Explorer to inspect full feature attributions."],
            "follow_ups": [
                "How does my active portfolio perform in Crash stress?",
                "Is the walk-forward ML model overfitting?",
            ],
            "disclaimer": "Separates historical NAV realizations from statistical feature signals.",
        }

    return {
        "intent": "category_ranking",
        "headline": f"Top {cat_filter or 'AMFI Growth'} Schemes ({horizon}m Horizon)",
        "summary": (
            f"Showing the highest-ranked verified schemes across {len(cohort)} funds"
            + (f" vs {bm_500['name']} (3Y CAGR {_fmt_pct(bm_500.get('cagr_3y'), 1, True)}, 5Y DD {_fmt_pct(bm_500.get('max_dd_5y'), 1)})." if bm_500 else ".")
        ),
        "key_metrics": [
            {"label": "#1 Leader", "value": _short_scheme(top_slice[0]["scheme_name"], 22) if top_slice else "—", "tag": "Fact"},
            {"label": "Hit Prob", "value": _fmt_pct(top_slice[0].get("prob_outperform"), 1) if top_slice else "—", "tag": "Signal"},
            {"label": "NIFTY 500 3Y", "value": _fmt_pct(bm_500.get("cagr_3y"), 1, True) if bm_500 else "—", "tag": "Fact"},
        ],
        "bullets": [
            f"#{f.get('rank') or idx + 1} {f['scheme_name']} ({f.get('plan') or 'Direct'} · {f['category']}): Prob {_fmt_pct(f.get('prob_outperform'), 1)}, 3Y CAGR {_fmt_pct(f.get('ret_3y_ann'), 1, True)}, 5Y DD {_fmt_pct(f.get('worst_fall_5y'), 1)}"
            for idx, f in enumerate(top_slice)
        ],
        "follow_ups": [
            "Calculate monthly SIP for ₹1 Cr in 12 years",
            "How does my active portfolio handle a Crash stress test?",
        ],
        "disclaimer": "Historical facts and calibrated walk-forward probabilities; mutual funds carry market risk.",
    }
