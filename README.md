# Bluestock

Mutual fund predictive analytics, constrained portfolio optimisation, and goal-based SIP risk projection engine built with Python, SQLite, scikit-learn, MLflow, SciPy, ReportLab, and Streamlit.

> **Disclosure:** Mutual fund investments are subject to market risks. Past performance may or may not be sustained in the future. Read all scheme-related documents carefully before investing. Bluestock is an educational and quantitative research tool — not investment advice, and not a broker or execution system.

---

## Architecture

Bluestock separates market ingestion, leakage-safe modelling, portfolio allocation, Monte Carlo projection, and presentation into clean module boundaries (`app/` contains zero SQL):

```text
bluestock-project/
├── bluestock/
│   ├── config.py          # Immutable YAML settings loader (config.yaml)
│   ├── db.py              # SQLite connection (WAL mode, FK enforcement) and schema migrations
│   ├── schema.sql         # Normalized schema for funds, NAVs, benchmarks, SIPs, features, predictions, runs
│   ├── data.py            # Read-only query layer, forward-filled NAV/benchmark matrices, cache tokens
│   ├── ingest.py          # AMFI parser (6/8-col), Q1-Q11 validation rules, rejects & quality flags
│   ├── features.py        # Causal month-end returns, Sharpe/Sortino, CAPM beta/alpha, consistency, SIP XIRR
│   ├── labels.py          # Forward category-excess binary labels with incomplete-horizon exclusion
│   ├── metrics.py         # Sharpe, max drawdown, VaR/CVaR, top-decile precision, calibration error (ECE)
│   ├── train.py           # Walk-forward CV with embargo, 4 baselines, random search, >1 SE champion gate, drift
│   ├── predict.py         # Idempotent fund scoring and median-perturbation feature attribution
│   ├── optimise.py        # Ledoit-Wolf shrinkage covariance, constrained SLSQP, efficient frontier, persistence
│   ├── simulate.py        # Vectorised bootstrap and parametric multivariate normal Monte Carlo engine
│   ├── sip.py             # Closed-form annuity-due SIP valuation and inverse step-up solver
│   ├── report.py          # ReportLab A4 PDF export with vector fan chart and mandatory disclosure block
│   └── logging_utils.py   # Rotating file logger (logs/bluestock.log)
├── app/
│   ├── streamlit_app.py   # 12-screen navigation shell and stale-data monitor
│   ├── state.py           # Parameter-keyed optimisation cache, simulation cache, and thin DB delegates
│   ├── ui_theme.py        # Design tokens, local TTF fonts, Indian lakh/crore formatters, HTML escaping
│   └── views/             # Overview, Fund explorer, Fund detail, Model picks, Portfolio builder,
│                          # Optimiser, Simulator, SIP planner, Model health, Data pipeline, Reports, Settings
├── scripts/
│   ├── fetch_real_data.py # CLI fetcher for AMFI NAVAll, Scheme Master, AAUM, SEBI TER, MFAPI & NSE benchmarks
│   ├── ingest_csv.py      # Generic CSV CLI importer for fund master, NAVs, benchmarks, corporate actions, SIPs
│   ├── make_demo_db.py    # Offline synthetic random-walk DB generator for CI and local demos
│   ├── run_pipeline.py    # End-to-end feature -> label -> walk-forward CV -> MLflow -> scoring runner
│   └── nightly_job.py     # Scheduled incremental AMFI refresh, Q1-Q11 auditing, and champion re-scoring
├── tests/                 # Automated tests mapping to T-01 through T-14
├── docs/                  # Project technical specification (Bluestock_Project_Documentation.pdf)
├── Dockerfile             # Production container image with Streamlit healthcheck
├── docker-compose.yml     # Single-command service stack with persistent volumes
└── .github/workflows/ci.yml
```

---

## Quick Start

### 1. Local Setup with Real Indian Mutual Fund Data

Requires Python `>= 3.11` (verified on Python `3.12`).

```bash
git clone https://github.com/Raghunath2604/BLUESTOCK.git
cd BLUESTOCK

python -m venv .venv
# Linux/macOS:
source .venv/bin/activate
# Windows PowerShell:
# .venv\Scripts\Activate.ps1

pip install -r requirements.txt
export PYTHONPATH=.   # Windows PowerShell: $env:PYTHONPATH="."

# Fetch real AMFI scheme master, NAVAll.txt, multi-year MFAPI NAV history, AAUM, SEBI TER, and NSE benchmarks
python scripts/fetch_real_data.py

# Train walk-forward models, evaluate baselines, register champions in MLflow, and score all horizons
python scripts/run_pipeline.py --all-horizons --mlflow

# Launch the 12-screen UI (on restricted Windows hosts, use: python -m streamlit run app/streamlit_app.py)
streamlit run app/streamlit_app.py
```

### 2. Offline Synthetic Demo Mode

For disconnected environments or reproducible testing without downloading external feeds:

```bash
export PYTHONPATH=.   # Windows PowerShell: $env:PYTHONPATH="."
python scripts/make_demo_db.py
python scripts/run_pipeline.py 36 --mlflow
streamlit run app/streamlit_app.py
```

### 3. Docker & Docker Compose

```bash
# Recommended one-command stack (builds image and mounts data/, models/, mlruns/, logs/)
docker compose up -d --build

# Or run directly with Docker CLI:
docker build -t bluestock .
docker run -p 8501:8501 -v "$(pwd)/data:/app/data" -v "$(pwd)/models:/app/models" bluestock
```

If `data/bluestock.db` is absent on first boot, the container entrypoint initializes the offline demo database, scores the 36-month model, and serves Streamlit on `http://localhost:8501` with `/_stcore/health` active.

---

## Data Pipeline & Quality Rules (`Q1`–`Q11`)

All market ingestion flows are transactional (`INSERT OR IGNORE` / `ON CONFLICT DO UPDATE`), idempotent on repeated execution, and enforce 11 audit checks on every batch:

| Rule | Validation Check | Failure Action |
|---|---|---|
| `Q1` | NAV strictly positive (`> 0`) | Quarantine in `rejects` |
| `Q2` | Date not in the future | Quarantine in `rejects` |
| `Q3` | Unique `(scheme_code, nav_date)` | Keep first, log duplicate |
| `Q4` | Day-on-day NAV change `< 20%` | Flag in `quality_flags` (retained if matching `corporate_actions`) |
| `Q5` | Scheme category populated | Hold scheme out of scoring (`hold_out = 1`) |
| `Q6` | Chronological input order & date gaps `<= 7` days | Flag scheme in `quality_flags` |
| `Q7` | Batch row count within `5%` of prior load | Warn and continue |
| `Q8` | Scheme code present in `funds` master (when `require_master=True`) | Quarantine in `rejects` |
| `Q9` | Corporate action date/type/ratio valid | Flag in `quality_flags` |
| `Q10` | SIP amount strictly positive (`> 0`) | Quarantine in `rejects` |
| `Q11` | SIP units match `amount / nav_at_buy` within `0.5%` | Flag row (`flagged = 1`) |

### Data Provenance & Privacy

- **100% real public market datasets (`scripts/fetch_real_data.py` & `scripts/nightly_job.py`):** Populates `166` real Indian equity/hybrid/index schemes across `10` categories, `654,154+` historical NAV rows (`2006-04-02` to `2026-12-02`, `13` `Q1` rejects quarantined, `19` `Q4`/`Q6` quality flags logged), `16,711+` daily benchmark rows (`NIFTY 50`, `NIFTY 100`, `NIFTY 500`, `NIFTY NEXT 50`, `NIFTY MIDCAP 150`, through `2026-12-03`), and `127` official monthly AMFI industry SIP inflow records (`macro_sip_inflows`, `2016-04` to `2026-10`). Scheme-level systematic SIP returns and XIRR on **Fund detail** (`1y`/`3y`/`5y`) are computed directly from real historical AMFI NAV dates without seeding synthetic transactions.
- **Personal investor SIP ledgers (`sip_records`):** Zero personal financial data is stored or seeded by default. Import your own CAMS/KFintech/broker SIP transactions (`is_synthetic = 0`) anytime via the **Data pipeline** uploader or CLI:

```bash
python scripts/ingest_csv.py --sip-csv path/to/your_sips.csv
```

---

## Model Validation & Measured Results

To prevent temporal overlap leakage across adjacent multi-year labels, Bluestock trains and evaluates exclusively via expanding-window walk-forward folds with an embargo equal to the label horizon $H$ ($s + H < \tau_k$). Shuffled $K$-fold cross-validation is prohibited.

### Reported Specification Claims vs. Measured Runs

The specification ([docs/Bluestock_Project_Documentation.pdf](docs/Bluestock_Project_Documentation.pdf)) cites three project-level figures — **92% cross-validated accuracy**, **40% feature preprocessing time reduction**, and **>80,000 NAV and SIP records**. Treat those three numbers strictly as reported claims from the paper unless reproduced under identical conditions.

Actual measured walk-forward metrics from this repository's real AMFI/MFAPI run (`2006–2026`, `166` schemes):

| Horizon | RF Balanced Acc | ROC-AUC | Top-Decile Precision | Majority Baseline | Notes |
|---|---|---|---|---|---|
| `12m` | `0.555` | `0.574` | `0.598` | `0.511` | `logistic_regression` `0.570`, `rank_expense_ratio` `0.602` |
| `24m` | `0.554` | `0.575` | `0.632` | `0.506` | `logistic_regression` `0.566`, `rank_expense_ratio` `0.619` |
| `36m` | `0.519` | `0.526` | `0.616` | `0.507` | Tuned challenger (`0.521` / `0.524` / `0.629`) rejected by `> 1 SE` promotion gate |
| `60m` | `0.509` | `0.510` | `0.512` | `0.508` | Fewer independent historical folds |

On the random-walk synthetic demo database (`scripts/make_demo_db.py`), measured walk-forward balanced accuracy is `0.545` (`ROC-AUC 0.539`) against the `0.545` majority baseline, confirming zero look-ahead leakage.

### Measured Runtime Performance (`653,828`-row baseline run; `41,334` current feature rows)

| Operation | Measured Wall Time | Design Target |
|---|---|---|
| Full feature engineering (`41,168` rows) | `3.11 s` | `< 60 s` |
| Constrained SLSQP optimisation (`8` funds) | `0.07 s` | `< 2 s` |
| Monte Carlo simulation (`10,000` paths × `60` months) | `0.36 s` | `< 3 s` |
| Cached fund screener query (`166` schemes) | `0.45 s` | `< 1 s` |

---

## Application Screens

All analytical screens avoid direct SQL, share constraints/selections via `st.session_state`, cache heavy computations by separated market/portfolio version tokens, escape rendered HTML strings, and display the market-risk disclosure footer:

| Group | Screens | Key Capabilities |
|---|---|---|
| Entry | **Overview**, **Fund explorer**, **Fund detail** | Plan fan chart, top-5 picks, benchmark watchlist, 11-check status; multi-filter screener with peer range bars & 3-fund comparison; NAV vs benchmark CAGR, perturbation drivers, real-NAV SIP XIRR & optional ledger |
| Analyse | **Model picks**, **Portfolio builder**, **Optimiser** | Horizon switch (`1y`/`2y`/`3y`/`5y`) + always-visible walk-forward trust panel; 2–8 fund builder with feasibility checks; Ledoit-Wolf SLSQP frontier, `1/N` comparison, SQLite persistence |
| Plan | **Simulator**, **SIP planner** | 10,000-path bootstrap & parametric normal Monte Carlo, histogram, goal odds, `95%` VaR/CVaR, drawdown; closed-form annuity-due goal-to-SIP solver with annual step-up |
| System | **Model health**, **Data pipeline**, **Reports**, **Settings** | Run table (with trees/depth), baseline comparison, embargo diagram, 2-check drift retrain trigger; Q1–Q11 audit, live AMFI refresh & SIP CSV upload; ReportLab PDF export & copyable summary; defaults & full disclosures |

---

## Testing, Operations & CI

```bash
# Lint (0 errors)
ruff check .

# Full test suite (25 tests covering T-01 through T-14, real AMFI macro SIP parsing, NAV SIP XIRR, Q1-Q11 rules, model gates, optimisation, simulation, UI workflows & PDF)
pytest -v

# Nightly scheduled AMFI ingestion + live benchmarks + all-horizon auto-scoring with champions
python scripts/nightly_job.py --fetch-live --fetch-benchmarks --all-horizons --auto-score

# Inspect MLflow runs and model registry locally
mlflow ui --backend-store-uri sqlite:///data/mlflow.db
```

GitHub Actions ([ci.yml](.github/workflows/ci.yml)) runs `ruff check .`, `scripts/make_demo_db.py`, `pytest -q`, and `scripts/run_pipeline.py 36` on every push and pull request.

---

## Limitations

- Transaction costs, exit loads, and capital-gains taxes are not modelled.
- Bootstrap Monte Carlo assumes monthly return vectors are independent across months and only draws regimes present in historical data (use the parametric multivariate normal option as an analytical cross-check).
- Portfolios are long-only across `2` to `8` schemes.
- Cross-sectional outperformance probabilities summarize historical patterns and do not guarantee future fund performance.
