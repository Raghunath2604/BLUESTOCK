# Bluestock — Mutual Fund Predictive Analytics & Portfolio Intelligence Platform

An industry-standard FinTech analytics platform for Indian mutual fund research, leakage-safe outperformance modelling, constrained portfolio optimization, step-up Monte Carlo planning, stress testing, and explainable investment intelligence. Built with **Python**, **SQLite (WAL)**, **scikit-learn**, **SciPy**, **MLflow**, **Plotly**, **ReportLab**, and a responsive **16-screen Streamlit** interface.

> **Disclosure:** Mutual fund investments are subject to market risks. Past performance may or may not be sustained in the future. Read all scheme-related documents carefully before investing. Bluestock is an educational and quantitative research platform — not investment advice, and not a broker or order-execution system.

---

## System Architecture

```mermaid
flowchart LR
    EXT["AMFI NAVAll · MFAPI · NSE Indices · AMFI Macro SIP · User CSV"] --> ING["ingest.py (Retry HTTP + Q1-Q11 Audit)"]
    ING --> DB["SQLite WAL DB + Migrations"]
    DB --> CORE["features · metrics · train (RF/HistGB) · predict (Uncertainty) · optimise (SLSQP/ERC) · simulate (Scenarios) · explain"]
    CORE --> PIPE["pipeline.py & app/state.py (Zero SQL in UI)"]
    PIPE --> UI["16-Screen Responsive Streamlit UI & ReportLab A4 PDF"]
```

Detailed architecture, data-flow diagrams, full database schema, mathematical formulas, and methodology notes live in [docs/ARCHITECTURE_AND_METHODOLOGY.md](docs/ARCHITECTURE_AND_METHODOLOGY.md).

---

## Repository Structure

```text
bluestock-project/
├── bluestock/
│   ├── config.py          # YAML settings (config.yaml) + BLUESTOCK_* & .env overrides
│   ├── db.py              # SQLite WAL + FK enforcement, allowlisted migrations, PRAGMA integrity check
│   ├── schema.sql         # 14 tables: funds, nav_history, benchmarks, sip_records, features, predictions, etc.
│   ├── ingest.py          # Exponential-backoff HTTP, 6/8-col AMFI parser, AMFI macro SIPs, Q1-Q11 validation
│   ├── data.py            # Query layer, forward-filled matrices, automated DQ freshness/completeness report
│   ├── features.py & labels.py # 17 causal month-end features & incomplete-horizon-safe category excess labels
│   ├── metrics.py         # Calendar-exact CAGR, Volatility, Sharpe, Sortino, Max DD, Calmar, CAPM Beta/Alpha, TE/IR
│   ├── train.py & predict.py  # Embargoed walk-forward CV, anti-leakage tuning, RF vs HistGB vs baselines, uncertainty
│   ├── optimise.py        # Ledoit-Wolf shrinkage, Max Sharpe, Min Var, Target Return, Risk Parity (ERC), Category Caps
│   ├── simulate.py & sip.py   # Step-up annuity-due SIP, real-NAV XIRR, 10k MC paths across Base/Bull/Bear/Crash regimes
│   ├── explain.py         # Separated Historical Facts, Model Signals, Risk Factors, Portfolio Weaknesses & Stress Tests
│   ├── pipeline.py        # Shared orchestration layer decoupled from CLI and UI
│   ├── report.py          # Vector A4 PDF portfolio briefing generator with mandatory disclosures
│   └── logging_utils.py   # Environment-configured rotating logger
├── app/
│   ├── streamlit_app.py   # 16-screen institutional shell with legacy route alias support
│   ├── state.py           # Version-keyed caches & thin service delegates (zero direct SQL)
│   ├── ui_theme.py        # Responsive breakpoints, mobile scroll tables, local fonts, Indian formatters
│   └── views/             # 16 dedicated screen modules across 4 navigation groups
├── scripts/               # fetch_real_data.py, run_pipeline.py, nightly_job.py, ingest_csv.py, make_demo_db.py
├── tests/                 # 34 automated unit, integration, security, workflow, and clean-install tests
├── docs/                  # ARCHITECTURE_AND_METHODOLOGY.md & Bluestock_Project_Documentation.pdf
├── Dockerfile             # Hardened non-root container build with healthcheck
├── docker-compose.yml     # Stack with persistent volumes and optional .env loading
└── .github/workflows/ci.yml
```

---

## 16-Screen Dashboard Overview

| Group | Screens | Key Capabilities |
|---|---|---|
| **Markets & Funds** | **Executive Dashboard**, **Market Overview**, **Mutual Fund Explorer**, **Fund Comparison**, **Fund Risk Analysis** | Live executive KPIs & fan outlook; multi-index NSE trajectory (`NIFTY 50`/`100`/`500`/`Midcap 150`/`Next 50`), category breadth & AMFI SIP flows; peer screener; 2–5 fund growth/correlation matrix; scheme-level CAPM Beta/Alpha, Sortino, Calmar, rolling 1y chart & real-NAV SIP XIRR |
| **AI & Intelligence** | **ML Prediction Center**, **Explainable AI**, **Model Performance** | Horizon predictions with 90% confidence intervals & conviction tiers; interactive scheme perturbation drivers & separated fact/signal/risk hub; 6-model walk-forward comparison (`RF`, `HistGB`, `Logistic`, naive ranks), untouched holdout fold, validation permutation importances, usefulness verdict & 2-check drift trigger |
| **Portfolio & Simulation** | **Portfolio Builder**, **Portfolio Optimizer**, **SIP Planner**, **Monte Carlo Simulator**, **Portfolio Stress Testing** | 2–8 fund basket with feasibility & category caps; Efficient Frontier + Risk Parity (ERC) + Effective N / Diversification Ratio / Turnover & Exit-Load + NIFTY 500 comparison; inflation-aware target SIP solver; 10k-path step-up MC (`Base`, `Bull`, `Bear`, `Crash`); interactive custom shock lab & underwater drawdown curve |
| **Governance & Reports** | **Data Quality Monitor**, **Reports and Exports**, **Application Settings** | Q1–Q11 audit log, live AMFI/benchmark refresh, scheme freshness/completeness scorecard & CSV export; customizable A4 PDF briefing; defaults & disclosures |

---

## Quick Start

### 1. Local Setup (Python `3.12`)

```bash
git clone https://github.com/Raghunath2604/BLUESTOCK.git
cd BLUESTOCK

python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env             # Optional: customize BLUESTOCK_* environment overrides

export PYTHONPATH=.              # Windows PowerShell: $env:PYTHONPATH="."

# Fetch 100% real public Indian market datasets (AMFI NAVAll, MFAPI, AAUM, SEBI TER, NSE indices, AMFI macro SIPs)
python scripts/fetch_real_data.py

# Run walk-forward training across all horizons (with anti-leakage dev tuning & MLflow logging)
python scripts/run_pipeline.py 36 --all-horizons --mlflow --tune

# Launch the 16-screen responsive platform
python -m streamlit run app/streamlit_app.py
```

### 2. Offline Synthetic Demo Mode

```bash
export PYTHONPATH=.              # Windows PowerShell: $env:PYTHONPATH="."
python scripts/make_demo_db.py
python scripts/run_pipeline.py 36 --mlflow
python -m streamlit run app/streamlit_app.py
```

### 3. Docker & Docker Compose

```bash
docker compose up -d --build
# Or directly with Docker:
docker build -t bluestock .
docker run -p 8501:8501 -v "$(pwd)/data:/app/data" -v "$(pwd)/models:/app/models" bluestock
```

---

## Live Market Data & Measured Walk-Forward Results

- **Live Indian Public Dataset (`data/bluestock.db`):** `166` mutual fund schemes (`105` active), `654,320+` historical daily NAVs (`2006-04-02` to `2026-12-03`), `16,716+` NSE daily benchmark observations (`NIFTY 50`, `NIFTY 100`, `NIFTY 500`, `NIFTY NEXT 50`, `NIFTY MIDCAP 150`), and `127` official monthly AMFI industry SIP inflow periods (`2016-04` to `2026-10`). Zero synthetic investor SIP transactions are seeded.
- **Measured Out-of-Sample Walk-Forward Evaluation (Anti-Leakage Nested Tuning + Embargo $H$):**

| Horizon | Selected Family | Balanced Acc | ROC-AUC | PR-AUC | F1 | Top-Decile Prec | Holdout AUC | Usefulness Assessment |
|---|---|---|---|---|---|---|---|---|
| `12m` | `Random Forest` (Promoted) | `57.1%` | `0.588` | `0.569` | `0.537` | `62.3%` (`1.27x` lift) | `0.629` | Useful ranking & directional signal |
| `24m` | `Random Forest` | `57.5%` | `0.581` | `0.582` | `0.522` | `64.1%` (`1.31x` lift) | `0.688` | Useful ranking & directional signal |
| `36m` | `HistGradientBoosting` | `51.8%` | `0.530` | `0.527` | `0.482` | `54.7%` (`1.11x` lift) | `0.595` | Modest signal — screening aid only |
| `60m` | `HistGradientBoosting` | `51.5%` | `0.512` | `0.504` | `0.384` | `49.2%` (`1.02x` lift) | `0.483` | Modest signal — screening aid only |

*(Honest empirical baseline note: Over 36m–60m, lower expense ratios — `rank_expense_ratio` `63.2%–66.6%` — and linear `LogisticRegression` up to `0.601` AUC outperform complex non-linear trees overall due to Direct-vs-Regular compounding fee drag.)*

---

## Testing & Verification

```bash
ruff check .
pytest -v
python scripts/nightly_job.py --fetch-live --fetch-benchmarks --all-horizons --auto-score
```

- Automated tests verify zero look-ahead leakage, embargo integrity, calendar-exact financial formulas, Q1–Q11 audit & rollback safety, HTTP retries, RF vs HistGradientBoosting + MLflow tracking, Markowitz + Risk Parity + category cap constraints, step-up/scenario/inflation Monte Carlo math, explainability & stress tests, ReportLab A4 PDF export, SQL/scripts layer separation, and clean-install (`0`-row DB) + full `16`-screen Streamlit rendering.

---

## Limitations

- Ongoing TER is already reflected inside daily AMFI NAVs; switching exit-loads are estimated diagnostically while capital gains taxes and brokerage/stamp charges are excluded.
- Monte Carlo bootstrap assumes independent monthly draws from observed historical vectors unless stress scenarios (`Bull`, `Bear`, `Crash`) are selected.
- Portfolios are long-only (`2–8` funds); predictive scores summarize historical cross-sectional statistical patterns and never guarantee future fund returns.
