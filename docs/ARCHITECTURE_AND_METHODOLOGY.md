# Bluestock — Architecture, Quantitative Methodology & Operations Manual

## 1. Project Overview & Problem Statement

Indian retail and institutional mutual fund investors face over a thousand active equity and hybrid schemes across Regular and Direct plans. Naive selection traps — chasing 1-year trailing winners, ignoring Direct-vs-Regular expense-ratio compounding, overlooking single-category concentration, and planning goals with fixed-return calculators — lead to poor risk-adjusted outcomes and unquantified drawdown shocks.

**Bluestock** is a full-stack FinTech analytics, quantitative risk, machine learning intelligence, and portfolio simulation platform built on verified public Indian mutual fund data (**AMFI NAVAll**, **MFAPI historical series**, **NSE equity indices**, **SEBI TER & AAUM**, and official **AMFI monthly macro SIP flows**).

### Business Use Case
- **Mutual Fund Research & Due Diligence:** Filter schemes with normalized calendar-exact analytics (`CAGR`, `Volatility`, `Sharpe`, `Sortino`, `Max Drawdown`, `Calmar`, `CAPM Beta`, `Jensen's Alpha`, `Tracking Error`, `Information Ratio`), real historical NAV SIP XIRR backtesting, and head-to-head correlation analysis.
- **Leakage-Safe Outperformance Screening:** Evaluate Random Forest, Histogram Gradient Boosting (`HistGradientBoostingClassifier`), Logistic Regression, and structural baselines strictly forward in time with horizon-matched embargoes, confidence intervals, and validation permutation explainability.
- **Constrained Allocation & Goal Planning:** Build box- and category-constrained Markowitz / Risk-Parity (Equal Risk Contribution) portfolios benchmarked against `NIFTY 500`, stress-tested against macro shocks and worst rolling episodes, and projected across `2,500–10,000`-path Monte Carlo scenarios with step-up contributions and inflation adjustment.

---

## 2. System Architecture

```mermaid
flowchart LR
    subgraph Sources["External Public Data & User CSV"]
        AMFI["AMFI NAVAll.txt & Macro SIP HTML"]
        MFAPI["MFAPI Historical NAVs"]
        NSE["NSE / Yahoo Indices"]
        CSV["Optional Investor SIP / NAV CSV"]
    end

    subgraph Core["bluestock/ Domain & ML Engine"]
        ING["ingest.py (Retry HTTP + Q1-Q11 Audit)"]
        DB["db.py & schema.sql (SQLite WAL + FK)"]
        FEAT["features.py & labels.py (17 Causal Features + Embargo Labels)"]
        MET["metrics.py (Calendar CAGR, CAPM, Calmar, Rolling)"]
        ML["train.py & predict.py (RF vs HistGB + Uncertainty + MLflow)"]
        OPT["optimise.py (Ledoit-Wolf SLSQP, ERC Risk Parity, Diversity)"]
        SIM["simulate.py & sip.py (Step-up MC + 4 Scenarios + XIRR)"]
        EXP["explain.py & report.py (Attribution, Weaknesses, Stress, PDF)"]
        COP["copilot.py (Deterministic Quant + Gemini Flash)"]
        API["api.py (FastAPI Bridge + SPA)"]
        PIPE["pipeline.py (Shared CLI & UI Orchestrator)"]
    end

    subgraph Web["React 18 + Vercel Serverless Layer"]
        EDGE["api/index.py & api/snapshot.json.gz"]
        REACT["frontend/ (TypeScript · Framer Motion · Three.js)"]
    end

    subgraph UI["app/ 16-Screen Streamlit Dashboard (Zero Direct SQL)"]
        STATE["state.py (Versioned Cache & Service Delegates)"]
        THEME["ui_theme.py (Responsive CSS & Design Tokens)"]
        VIEWS["16 Modular Views across 4 Navigation Groups"]
    end

    AMFI --> ING
    MFAPI --> ING
    NSE --> ING
    CSV --> ING
    ING --> DB
    DB --> FEAT
    FEAT --> ML
    DB --> MET
    MET --> OPT
    OPT --> SIM
    ML --> EXP
    OPT --> EXP
    SIM --> EXP
    EXP --> COP
    CORE --> API
    API --> REACT
    CORE --> EDGE
    EDGE --> REACT
    PIPE --> ING
    PIPE --> ML
    DB --> STATE
    EXP --> STATE
    SIM --> STATE
    PIPE --> STATE
    STATE --> THEME --> VIEWS
```

### Clean Boundary Enforcements
- **Zero SQL in UI (`app/`):** Enforced by automated test `test_config_env_overrides_and_architecture_boundaries`; all queries route through `bluestock/data.py`, `bluestock/optimise.py`, `bluestock/predict.py`, and `app/state.py`.
- **Zero CLI Imports in UI (`app/`):** Core workflows live in `bluestock/pipeline.py`, shared cleanly by `scripts/run_pipeline.py`, `scripts/nightly_job.py`, `bluestock/api.py`, and `app/state.py`.
- **Local & Serverless API Parity:** Both `bluestock/api.py` and `api/index.py` expose identical `/api/*` analytics contracts for the React UI (`frontend/`).
- **Immutable Config & Environment Overrides:** `bluestock/config.py` loads `config.yaml` and overrides `BLUESTOCK_DB_PATH`, `BLUESTOCK_RISK_FREE_RATE`, `BLUESTOCK_MLFLOW_URI`, `BLUESTOCK_MLFLOW_EXPERIMENT`, `BLUESTOCK_MODEL_DIR`, `BLUESTOCK_LOG_LEVEL`, and `BLUESTOCK_LOG_PATH` cleanly from environment or `.env`.

---

## 3. End-to-End Data Flow

```mermaid
flowchart TD
    A["HTTP / File Ingest (Exponential Backoff + Empty Guards)"] --> B["Q1-Q11 Transactional Audit"]
    B -->|Valid rows| C["SQLite WAL DB (nav_history, benchmarks, sip_records, funds)"]
    B -->|Hard failures Q1/Q2/Q8/Q10| R["Quarantined -> rejects"]
    B -->|Soft anomalies Q4/Q5/Q6/Q9/Q11| F["Logged -> quality_flags / hold_out"]
    C --> D["Automated DQ Scorecard (Freshness <=5d, Metadata Fill %, FK Check)"]
    C --> E["Causal Month-End Feature Build (Strictly t <= asof_date)"]
    C --> G["Forward Excess Labels (Excluded until horizon H closes)"]
    E --> H["Nested Dev-Fold Hyperparameter Search (Splits[:-1])"]
    G --> H
    H --> I["Walk-Forward Embargoed Evaluation (RF vs HistGB vs 4 Baselines)"]
    I --> J{"> 1 SE Champion Gate"}
    J -->|Promoted| K["Save Champion JSON/Joblib + MLflow Alias"]
    J -->|Preserved| L["Archive Run Metadata + Keep Active Champion"]
    K --> M["Latest Fund Scoring (prob_outperform, prob_std, prob_low..high, tier)"]
    C --> N["Portfolio Optimizer & Risk Parity + Stress Testing + 2.5k–10k Monte Carlo"]
    M --> O["React Web + 16-Screen Streamlit UI + A4 ReportLab PDF Export"]
    N --> O
```

---

## 4. Database Schema (`bluestock/schema.sql`)

| Table | Primary Key | Purpose |
|---|---|---|
| `funds` | `fund_id` (unique `scheme_code`) | Fund master metadata (`scheme_name`, `amc`, `category`, `plan`, `launch_date`, `expense_ratio`, `aum_cr`, `benchmark`, `hold_out`, `is_active`, `data_source`) |
| `nav_history` | `(fund_id, nav_date)` | Validated daily NAVs (`CHECK nav > 0`) |
| `benchmarks` | `(benchmark_name, nav_date)` | NSE/Yahoo daily index levels (`NIFTY 50`, `NIFTY 100`, `NIFTY 500`, `NIFTY NEXT 50`, `NIFTY MIDCAP 150`) |
| `corporate_actions` | `(scheme_code, action_date, action_type)` | Corporate split/merger metadata explaining sharp NAV moves (`Q4`/`Q9`) |
| `sip_records` | `sip_id` (unique `(fund_id, sip_date, amount)`) | User-imported SIP transactions (`is_synthetic`, `flagged`, `flag_reason`) |
| `features` | `(fund_id, asof_date)` | 17 causal month-end ML features computed strictly from data on or before `asof_date` |
| `labels` | `(fund_id, asof_date, horizon_m)` | Binary label (`1` if forward return beats category median over `horizon_m`, else `0`) |
| `predictions` | `(fund_id, asof_date, horizon_m, model_version)` | Scored probabilities (`prob_outperform`), cross-sectional `rank`, and uncertainty fields (`prob_std`, `prob_low`, `prob_high`, `confidence_label`) |
| `portfolios` & `portfolio_weights` | `portfolio_id` / `(portfolio_id, fund_id)` | Persisted mixes, constraint parameters JSON, and weights (`0 <= w <= 1`) |
| `ingestion_runs`, `rejects`, `quality_flags` | `run_id` / `flag_id` | Full audit trail of rows read/added/rejected, runtime duration, and Q1–Q11 check JSON |
| `macro_sip_inflows` | `month` (`YYYY-MM`) | Official AMFI industry-wide monthly SIP inflows (`₹ Crore`), active accounts, and SIP AUM |

---

## 5. Financial Analytics & Feature Engineering

### Financial Metrics (`bluestock/metrics.py`)
- **Calendar-Exact CAGR:** $(NAV_{\text{end}} / NAV_{\text{start}})^{365.25 / \Delta\text{days}} - 1$ using `slice_calendar_window()` so public holidays or varied trading counts (~247.8 rows/yr in Indian mutual funds) never bias 1y/3y/5y growth rates. Returns `None` if history is shorter than the horizon.
- **Risk & Downside Ratios:** Sample annualized volatility ($\sigma \sqrt{252}$), Sharpe ($( \bar{r}_p \cdot p - r_f) / \sigma_p$), target downside Sortino (vs $r_f / p$), peak-to-trough Max Drawdown, and Calmar ($\text{CAGR} / |\text{MDD}|$, guarded at $0.0$ for zero drawdown).
- **Benchmark-Relative CAPM:** Single-index Beta ($\text{cov}(r_f, r_b)/\text{var}(r_b)$), annualized Jensen's Alpha, Tracking Error ($\text{std}(r_f - r_b)\sqrt{p}$), and Information Ratio ($\text{mean}(r_f - r_b)\cdot p / \text{TE}$) with `min_obs=20` and zero-variance guards.
- **Rolling Analytics:** Causal month-end `rolling_risk_return()` generating trailing rolling CAGR, volatility, Sharpe, drawdown, and excess return vs benchmark.

### 17 Causal ML Features (`bluestock/features.py`)
Computed strictly on trailing observations $\le t$:
1. **Trailing Returns (5):** `ret_1m` (21d), `ret_3m` (63d), `ret_6m` (126d), `ret_12m` (252d), `ret_36m` (756d) on forward-filled daily NAVs.
2. **Trailing Risk (4):** `vol_12m` (252d std $\times \sqrt{252}$), `mdd_12m`, `sharpe_12m`, `sortino_12m` (`min_periods=200`).
3. **Benchmark & Peer Relative (4):** `rank_12m_cat` (category percentile), `beta_12m`, `alpha_12m`, `consistency_36m` (share of trailing 36 months beating category median `ret_12m`).
4. **Structural & Systematic (4):** `expense_ratio`, `aum_log`, `fund_age_years`, and `sip_xirr_3y` (Newton-Raphson annualized monthly SIP IRR over trailing 36 month-ends).

---

## 6. Machine Learning Methodology & Empirical Results

### Leakage Prevention & Evaluation Protocol (`bluestock/train.py`)
- **Embargoed Expanding Walk-Forward Splits:** Training stops strictly `horizon_m` months before the test block begins (`train_end = test_start - embargo_months`), eliminating label-window overlap leakage.
- **Anti-Leakage Nested Tuning:** When `len(splits) >= 3` and `tune=True`, `random_search_rf` and `random_search_gb` tune hyperparameters solely on `splits[:-1]`, keeping the final walk-forward fold untouched out-of-sample.
- **Model Family Comparison:** Evaluates `RandomForestClassifier`, `HistGradientBoostingClassifier`, `LogisticRegression`, and three heuristics (`rank_ret_12m`, `rank_expense_ratio`, `majority_class`) on identical folds across `balanced_acc`, `ROC-AUC`, `PR-AUC`, `precision`, `recall`, `F1`, `Brier`, `ECE`, and `precision_top_decile`.
- **Explainability & Champion Promotion Gate:** Global validation permutation importance runs on untouched final folds (`permutation_importance`), while new models replace active champions only when exceeding champion balanced accuracy by `> 1 SE`.

### Actual Measured Walk-Forward Results (`166` Active AMFI Schemes, 2006–2026)

| Horizon | Best Evaluated Tree Model | Balanced Acc | ROC-AUC | PR-AUC | F1 | Top-Decile Prec | Untouched Holdout AUC | Verdict |
|---|---|---|---|---|---|---|---|---|
| `12m` | `Random Forest` (Champion `v20261204_135358`) | `0.571` | `0.588` | `0.569` | `0.537` | `0.623` | `0.629` | Useful ranking & directional signal |
| `24m` | `Random Forest` (Champion `v20261205_184812`) | `0.574` | `0.578` | `0.582` | `0.522` | `0.645` | `0.680` | Useful ranking & directional signal |
| `36m` | `Random Forest` (Eval `v20261205_190007`) | `0.524` | `0.523` | `0.540` | `0.431` | `0.632` | `0.599` | Useful for top-decile shortlist; modest in noisy middle |
| `60m` | `Random Forest` (Eval `v20261205_205955`) | `0.503` | `0.501` | `0.493` | `0.337` | `0.509` | `0.509` | Weak / near-random — do not rely on predictions alone |

**Key Quantitative Finding:** At `12m–24m`, tree ensembles meaningfully enrich top-decile shortlists (`62.3%–64.5%` precision vs `~50%` category-median base rate) and outperform naive 12m momentum ranking. Over `36m–60m`, mean-reversion noise around category medians lowers tree classification lift while structural fee advantage (`rank_expense_ratio`, `63.3%–66.7%` balanced accuracy) and linear `LogisticRegression` (up to `0.601` AUC) compete strongly — transparently surfaced via `assess_model_usefulness()`.

---

## 7. Portfolio Optimization & Monte Carlo Methodology

### Portfolio Engine (`bluestock/optimise.py`)
- **Input Shrinkage:** Shrinks historical mean returns 50% toward cross-sectional mean (`shrink_mu = 0.5`) and estimates covariance via Ledoit-Wolf shrinkage (or sample covariance) with numerical PD regularization (`+1e-8 I`).
- **Allocation Objectives:** `max_sharpe`, `min_variance`, `target_return`, **Risk Parity / Equal Risk Contribution** ($\min_w \sum_i (RC_i / \sigma_p^2 - 1/k)^2$), and **Inverse Volatility** projected onto box simplex `[w_min, w_max]` and optional **Category Concentration Caps**.
- **Diagnostics:** Effective N ($1 / \sum w_i^2$), HHI, Diversification Ratio ($w^\top \sigma / \sigma_p$), average pairwise correlation, one-way turnover, informational TER delta (never double-deducted from AMFI NAVs), exit-load drag proxy, and aligned `NIFTY 500` comparison.

### Monte Carlo & SIP Simulation (`bluestock/simulate.py`, `bluestock/sip.py`)
- **Conventions:** Monthly instalments occur at the start of each month (`annuity-due`), compounding via effective monthly rate $i = (1 + r)^{1/12} - 1$ with optional annual step-up $c_t = c_0(1+g)^{\lfloor t/12 \rfloor}$.
- **Scenarios (`SCENARIO_SPECS`):**
  - `base`: Historical bootstrap resampling joint cross-fund monthly vectors (falls back cleanly to parametric multivariate normal when overlapping history `< 12` months).
  - `bull`: `+3%/yr` annualised drift shift, `0.85x` volatility.
  - `bear`: `-4%/yr` drift shift, `1.35x` volatility.
  - `crash`: Early 6-month `-4.5%/mo` sequence-of-returns shock (`1.25x` volatility) followed by base recovery.
- **Outputs:** Percentile fans (`p5..p95`), nominal & CPI-deflated target probabilities (`prob_goal`, `prob_real_goal`), terminal `95% VaR` & `CVaR` vs contributed capital, median & 95th worst drawdown, and probability of finishing below contributed principal.

---

## 8. Security, Deployment & Testing Guides

### Security & Configuration
- Copy `.env.example` to `.env` for custom runtime settings (`BLUESTOCK_*`). `.env`, `.streamlit/secrets.toml`, keys, databases, logs, and trained binaries are excluded in `.gitignore` and `.dockerignore`.
- All container workloads run under non-root user `bluestock` with `/_stcore/health` active.

### Installation & Execution
```bash
git clone https://github.com/Raghunath2604/BLUESTOCK.git
cd BLUESTOCK
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
export PYTHONPATH=.                                # Windows PowerShell: $env:PYTHONPATH="."

# Real Indian market data + ML training + 16-screen dashboard
python scripts/fetch_real_data.py
python scripts/run_pipeline.py 36 --all-horizons --mlflow --tune
python -m streamlit run app/streamlit_app.py
```

- **Lineage & Versioning:** Each walk-forward training run logs `data_version`, fold metrics, and feature importances to `data/mlflow.db` and `models/`; the gzipped serverless telemetry bundle (`api/snapshot.json.gz`) mirrors all 4 horizons cleanly for Vercel edge deployments.

### Automated Test Suite (`37+` Tests across `7` Modules)
```bash
ruff check .
pytest -v
cd frontend && npm run build
```
- `tests/test_core.py`: Causality, embargoed splits, optimiser constraints, SIP closed-form & backtest XIRR, config env overrides, SQL/scripts boundary enforcement, calendar financial metrics & edge cases.
- `tests/test_ingest.py`: 6/8-col AMFI parsing, Q1–Q11 audit rules, rollback safety, official AMFI HTML macro SIP extraction, HTTP retry backoff, empty-upload validation, and DQ report completeness.
- `tests/test_model.py`: Extended causal features, calibration/top-decile metrics, champion promotion gate, RF vs HistGradientBoosting comparison, MLflow logging, usefulness verdict, and prediction confidence bounds.
- `tests/test_portfolio.py`: Efficient frontier monotonicity, parametric fallback, Risk Parity (ERC), inverse volatility, category caps, diversification metrics, turnover/benchmark math, and step-up/scenario/inflation Monte Carlo checks.
- `tests/test_explain.py`: Separated fund facts/predictions/risks/assumptions, portfolio weakness detection, and historical/macro stress tests.
- `tests/test_api.py`: Full end-to-end ASGI validation across `bluestock/api.py`, `api/index.py` serverless parity, `/api/ai/ask` intent routing, and Gemini response synthesis mocking.
- `tests/test_app_and_report.py`: Headless `AppTest` verification of all `16` screens (both populated live DB AND clean-install empty DB), legacy route alias compatibility, cross-screen workflows, and ReportLab A4 PDF export.

---

## 9. Known Limitations & Future Enhancements

### Limitations
- **Taxation & Brokerage:** Capital-gains tax slabs (STCG/LTCG), dividend TDS, and stamp duty are not deducted; ongoing TER is embedded in AMFI NAVs while switching exit-loads are estimated from static scheme schedules.
- **Stationarity Assumptions:** Historical covariance shrinkage cannot prevent correlations spiking toward `1.0` during acute liquidity crises; bootstrap scenarios only sample historical return blocks unless stress scenarios are selected.
- **Portfolio Scope:** Allocations are long-only across `2` to `8` schemes (`sum = 1`).

### Future Enhancements
1. Walk-forward **tax-lot & post-tax XIRR simulator** incorporating Indian equity LTCG/STCG rules.
2. Scheduled **multi-factor style attribution** (`Value` / `Quality` / `Momentum` / `Small-Cap` factor regressions against NSE TRI style indices).
3. Optional **PostgreSQL / TimescaleDB backend** with multi-user saved watchlists and authenticated CAS portfolio sync.
