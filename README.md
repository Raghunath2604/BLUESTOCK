# Bluestock — Mutual Fund Predictive Analytics & Portfolio Intelligence Platform

An institutional-grade Indian mutual fund research, leakage-safe walk-forward ML ranking, constrained portfolio optimization, block-bootstrap Monte Carlo stress testing, and explainable portfolio intelligence platform. Built cleanly across:

- **Interactive Web Platform (`frontend/` + `bluestock/api.py`):** Scroll-choreographed React 18 + TypeScript + Framer Motion + restrained Three.js frontend backed live by FastAPI and mirrored to serverless Vercel (`api/index.py`).
- **Responsive Grounded AI Copilot (`bluestock/copilot.py`):** Quantitative research drawer & inline query bar separating **Historical Facts**, **Model Signals**, and **Scenario Assumptions** across fund explainability, head-to-head fund/category comparisons, portfolio crash stress tests, and step-up SIP math — optionally enhanced server-side via Google Gemini Flash (`GEMINI_API_KEY`).
- **16-Screen Analytical Terminal & PDF Reports (`app/` + `bluestock/report.py`):** Full Streamlit quant console with ReportLab A4 vector PDF export and zero SQL in presentation layers.

> **SEBI-Mindful Disclosure:** Mutual fund investments are subject to market risks. Past NAV performance and expanding-window out-of-sample probabilities do not guarantee future returns. Bluestock is an educational and quantitative research platform — not investment advice, and not a broker or order-execution system.

---

## System Architecture

```mermaid
flowchart LR
    EXT["AMFI NAVAll · MFAPI · NSE TRI · AMFI Macro SIP · CSV"] --> ING["ingest.py (Retry HTTP + Q1–Q11 Gate)"]
    ING --> DB["SQLite WAL DB + Migrations (bluestock/schema.sql)"]
    DB --> CORE["features · labels · metrics · train · predict · optimise · simulate · explain · copilot"]
    CORE --> API["bluestock/api.py (FastAPI + SPA)"]
    CORE --> SNAP["scripts/export_vercel_snapshot.py -> api/snapshot.json.gz"]
    SNAP --> VERCEL["api/index.py (Vercel Serverless Runtime)"]
    API --> REACT["frontend/ (React 18 · Framer Motion · Three.js · Crosshair SVG)"]
    VERCEL --> REACT
    CORE --> ST["app/streamlit_app.py (16-Screen Terminal + A4 PDF)"]
```

Detailed system diagrams, database schema (`14` normalized tables), mathematical derivations, and methodology documentation live in [docs/ARCHITECTURE_AND_METHODOLOGY.md](docs/ARCHITECTURE_AND_METHODOLOGY.md) and [docs/Bluestock_Project_Documentation.pdf](docs/Bluestock_Project_Documentation.pdf).

---

## Platform Capabilities

### 1. Interactive Web Showcase & Workstation (`frontend/`)
- **Restrained Three.js Walk-Forward Hero (`HeroSection`, `HeroCanvas`):** Interactive `12m / 24m / 36m / 60m` model horizon switcher, floating frosted telemetry cards (Top-Decile Hit, NIFTY 500 anchor, Q1–Q11 freshness, record volume), live top-ranked Direct Growth schemes, and an inline Bluestock AI prompt bar.
- **MacBook Live AMFI Fund Workstation (`LaptopExplorerSection`):**
  - Searchable, category-filterable, sortable screener across all active Direct Growth funds (`Model Rank`, `3Y CAGR`, `1Y CAGR`, `5Y CAGR`, `Sharpe`, `Lowest TER`).
  - Official AMFI scheme code badge (`AMFI #<scheme_code>`), latest AMFI NAV & cumulative ₹1L compounding readout, and `90% CI` model probability interval.
  - **`6M / 1Y / 3Y / 5Y / 10Y / MAX`** history windows and **`₹1L Growth / AMFI NAV (₹) / Index 100 / Drawdown %`** scale modes with magnetic mouse/touch crosshair scrubbing.
  - Switchable **`Metrics & SIP XIRR`** and **`Daily AMFI NAV Ledger`** tabs + **`Export Curve CSV`**.
- **Synchronized Peer Comparator (`FundComparisonSection`):** Side-by-side comparison of `2–4` mutual funds with aligned `1Y / 3Y / 5Y / MAX` cumulative curves, crosshair hover HUD, Sharpe/Sortino/Calmar/TER table, and pairwise historical correlation matrix.
- **Clear Math & Governance Bento (`ExplainableBentoSection`):** Per-fund feature attributions vs peer medians, `6`-family walk-forward model comparison matrix & honesty verdict, Q1–Q11 pipeline audit metrics, and official AMFI industry Macro SIP inflows.
- **SLSQP Optimizer & 2,500-Path Stress Cone (`OptimizerAndMobileSection`):** Custom `2–6` fund basket builder (`Max Sharpe`, `Min Variance`, `Risk Parity`, `Inverse Vol` with Ledoit-Wolf shrinkage and category caps) alongside block-bootstrap Monte Carlo projections (`Base`, `Bull`, `Bear`, `Crash`), CPI-adjusted real wealth, VaR95 / Expected Shortfall, and historical shock stress tests.
- **Inflation-Adjusted Target-to-SIP Solver (`SipPlannerSection`):** Interactive corpus, horizon, expected CAGR, annual step-up, and CPI inflation controls plotting stacked principal vs compounding schedules.
- **16 Live Screen Cards (`UpdatedFramesGallery`):** Interactive platform board inspecting live backend telemetry with jump-to-workbench links, CSV export, and local Streamlit launch.
- **Responsive Bluestock AI Drawer (`ResponsiveAiDrawer`):** Adapts cleanly between a desktop docked side drawer and a mobile bottom sheet (`390px`–`1440px` zero horizontal overflow), surfacing live **Gemini Live** vs **Quant Engine** provenance.

### 2. Responsive AI Copilot (`bluestock/copilot.py`)
- Handles natural-language queries across **6 analytical intents**:
  1. `fund_compare` (e.g., `"Compare Parag Parikh Flexi Cap vs HDFC Flexi Cap"`)
  2. `fund_explain` / `selected_fund_explain` (feature drivers, Sharpe, TER, drawdown)
  3. `category_compare` (e.g., `"Should I invest in small cap or flexi cap for 5 years?"`)
  4. `category_ranking` (e.g., `"Best mid cap fund to invest right now"`)
  5. `portfolio_stress` (auto-computes SLSQP + Monte Carlo crash metrics even if no basket is selected yet)
  6. `sip_plan` & `macro_sip` / `model_audit` (closed-form start-of-month step-up SIP solver & walk-forward honesty checks)
- Reads optional server-side `GEMINI_API_KEY` from process environment or gitignored `.env` (`gemini-flash-lite-latest` -> `gemini-3.5-flash-lite` with wall-clock deadline cap) strictly constrained to verified database numbers, gracefully falling back to deterministic quantitative output when offline or unconfigured.

### 3. Rest API Endpoints (`bluestock/api.py` & `api/index.py`)
| Endpoint | Method | Purpose |
|---|---|---|
| `/api/health` (alias `/health`) | `GET` | SQLite/snapshot freshness, active schemes, NAV/benchmark counts, FK integrity |
| `/api/overview?horizon=36` | `GET` | Horizon top picks, TRI benchmark curves, model diagnostics, DQ metrics, AMFI macro SIP series |
| `/api/funds?horizon=36&limit=250` | `GET` | Ranked mutual fund screener with search & category filters |
| `/api/funds/{id}?horizon=36&months=36` | `GET` | Risk summary, `6M–MAX` curve (`months=0` for full history), `recent_daily_navs` ledger, SIP XIRR backtest, XAI drivers |
| `/api/compare?ids=...&months=36` | `GET` | Aligned `2–4` scheme trajectories, comparative ratios, and correlation matrix |
| `/api/portfolio/optimize` | `POST` | Ledoit-Wolf + SLSQP constrained optimization, stress tests, underwater drawdowns, and 2,500-path MC simulation |
| `/api/sip/plan` | `POST` | Exact closed-form flat vs step-up SIP schedule in nominal and CPI-real terms |
| `/api/ai/ask` | `POST` | Grounded quantitative copilot with optional Gemini synthesis |

---

## Repository Structure

```text
bluestock-project/
├── bluestock/
│   ├── api.py               # FastAPI analytics bridge & zero-stale SPA server
│   ├── copilot.py           # Deterministic quant QA + bounded-latency Gemini synthesis
│   ├── config.py            # YAML settings (config.yaml) + BLUESTOCK_* & .env overrides
│   ├── db.py & schema.sql   # SQLite WAL engine, allowlisted migrations, 14 normalized tables
│   ├── ingest.py            # Exponential-backoff HTTP, 6/8-col AMFI parser, AMFI macro SIPs, Q1–Q11 checks
│   ├── data.py              # Query layer, forward-filled matrices, DQ freshness/completeness report
│   ├── features.py & labels.py # 17 causal month-end features & embargoed category-excess labels
│   ├── metrics.py           # Calendar-exact CAGR, Vol, Sharpe, Sortino, Max DD, Calmar, Beta/Alpha, TE/IR
│   ├── train.py & predict.py# Walk-forward CV, anti-leakage tuning, RF vs HistGB vs baselines, CIs
│   ├── optimise.py          # Ledoit-Wolf shrinkage, Max Sharpe, Min Var, Risk Parity, Category Caps
│   ├── simulate.py & sip.py # Step-up annuity-due SIP, real-NAV XIRR, 2.5k–10k MC stress regimes
│   ├── explain.py & report.py# Facts vs Signals separation, stress tests, ReportLab A4 PDF export
│   └── pipeline.py          # Decoupled end-to-end orchestration pipeline
├── frontend/                # Vite + React 18 + TypeScript + Framer Motion + Three.js application
│   └── src/
│       ├── components/      # HeroCanvas, HeroSection, LaptopExplorerSection, FundComparisonSection,
│       │                    # ExplainableBentoSection, OptimizerAndMobileSection, SipPlannerSection,
│       │                    # UpdatedFramesGallery, ResponsiveAiDrawer, SvgCharts, Navbar, DisclosuresFooter
│       ├── styles/          # Editorial fintech responsive stylesheet
│       ├── api.ts & types.ts
│       └── App.tsx
├── api/                     # Slim Vercel Python serverless bridge
│   ├── index.py             # Serverless FastAPI matching bluestock/api.py contracts
│   ├── requirements.txt     # Lightweight numpy + fastapi serverless dependencies
│   └── snapshot.json.gz     # Precomputed gzipped market snapshot (~984 KB)
├── app/                     # 16-screen Streamlit quantitative terminal & views/
├── scripts/
│   ├── fetch_real_data.py   # Live public AMFI / MFAPI / NSE TRI / AMFI macro ingestion
│   ├── run_pipeline.py      # Walk-forward training & champion promotion across 12m/24m/36m/60m
│   ├── nightly_job.py       # Scheduled refresh + Q1–Q11 rollback + auto-scoring
│   ├── export_vercel_snapshot.py # Builds compressed api/snapshot.json.gz from SQLite + champions
│   ├── ingest_csv.py        # Custom AMFI/NAV CSV loader
│   └── make_demo_db.py      # Offline synthetic showcase generator
├── tests/                   # 37 automated tests (core math, ingestion, models, portfolio, API, Streamlit, PDF)
├── docs/                    # Architecture specs & PDF project documentation
├── vercel.json & .vercelignore
├── Dockerfile & docker-compose.yml
└── .github/workflows/ci.yml
```

---

## Live Market Data & Measured Walk-Forward Results

- **Real Public Indian Dataset (`data/bluestock.db`):** `166` AMFI Direct Growth schemes (`105` active), `654,320+` historical daily AMFI NAV rows (`2006-04-02` to `2026-12-03`), `16,716+` NSE TRI benchmark observations (`NIFTY 50`, `NIFTY 100`, `NIFTY 500`, `NIFTY NEXT 50`, `NIFTY MIDCAP 150`), and `127` official AMFI monthly macro SIP inflow disclosures (`2016-04` to `2026-10`). Zero synthetic investor transactions are seeded.
- **Measured Out-of-Sample Walk-Forward Evaluation (Expanding Window + Embargo H):**

| Horizon | Selected Family | Balanced Acc | ROC-AUC | PR-AUC | F1 | Top-Decile Prec | Holdout AUC | Usefulness Assessment |
|---|---|---|---|---|---|---|---|---|
| `12m` | `Random Forest` (Promoted) | `57.1%` | `0.588` | `0.569` | `0.537` | `62.3%` (`1.27x` lift) | `0.629` | Useful ranking & directional signal |
| `24m` | `Random Forest` | `57.5%` | `0.581` | `0.582` | `0.522` | `64.1%` (`1.31x` lift) | `0.688` | Useful ranking & directional signal |
| `36m` | `HistGradientBoosting` | `51.8%` | `0.530` | `0.527` | `0.482` | `54.7%` (`1.11x` lift) | `0.595` | Modest signal — screening aid only |
| `60m` | `HistGradientBoosting` | `51.5%` | `0.512` | `0.504` | `0.384` | `49.2%` (`1.02x` lift) | `0.483` | Modest signal — screening aid only |

*(Empirical finding: At `36m–60m`, lower expense ratio `rank_expense_ratio` and regularized `LogisticRegression` up to `0.601` AUC frequently compete closely with non-linear tree ensembles because compounded TER fee drag is structurally persistent.)*

---

## Quick Start

### 1. Backend & Live Data Setup (Python `3.12`)

```bash
git clone https://github.com/Raghunath2604/BLUESTOCK.git
cd BLUESTOCK

python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt

cp .env.example .env             # Optional: add GEMINI_API_KEY=... inside .env (never commit .env)
export PYTHONPATH=.              # Windows PowerShell: $env:PYTHONPATH="."

# Fetch real public Indian datasets & train walk-forward models
python scripts/fetch_real_data.py
python scripts/run_pipeline.py 36 --all-horizons --mlflow --tune
```

### 2. Run Full-Stack Web UI + API

#### Option A: Production Single-Origin Server (FastAPI serving `frontend/dist`)
```bash
cd frontend && npm ci && npm run build && cd ..
uvicorn bluestock.api:app --host 127.0.0.1 --port 8000
# Open http://127.0.0.1:8000/
```

#### Option B: Interactive Development Mode (Vite HMR + FastAPI + Optional Streamlit)
```bash
# Terminal 1 — FastAPI API
uvicorn bluestock.api:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2 — React Dev Server (proxies /api to :8000)
cd frontend && npm ci && npm run dev

# Terminal 3 (Optional) — 16-Screen Streamlit Terminal
python -m streamlit run app/streamlit_app.py --server.port 8501
```

### 3. Deploy to Vercel (Serverless Backend + Static SPA)

`vercel.json` builds `frontend/` cleanly and bundles `api/index.py` with the precomputed market snapshot (`api/snapshot.json.gz`):

```bash
# Refresh Vercel snapshot whenever local SQLite/models update
python scripts/export_vercel_snapshot.py

# Deploy via Vercel CLI (or connect GitHub repo in Vercel Dashboard)
npx vercel --prod
```

To enable live Gemini prose synthesis on Vercel without exposing keys in Git, add `GEMINI_API_KEY` under **Vercel Project Settings → Environment Variables** (`Production` & `Preview`). Without it, Bluestock AI continues serving deterministic metric-grounded answers.

### 4. Docker Compose

```bash
docker compose up -d --build
```

---

## Testing & Verification

```bash
ruff check .
pytest -v
cd frontend && npm run build
```

- **Backend & Core Suite (`37 passed`):** Validates zero look-ahead leakage, embargo integrity, calendar-exact return/risk formulas, Q1–Q11 rollback safety, HTTP backoff retries, RF/HistGB + MLflow calibration, SLSQP & Risk Parity constraint feasibility, Monte Carlo bootstrap math, ReportLab PDF export, FastAPI & Vercel serverless parity (`/api/*` & `/health`), AI copilot intent classification & Gemini mocking, clean-install empty DB rendering, and full `16`-screen Streamlit execution.
- **Cross-Breakpoint Browser Verification:** Verified cleanly at `1440×900` (desktop), `768×1024` (tablet), and `390×844` (mobile) with `0` console errors, `0` uncaught exceptions, `0` failed API calls, and `0` horizontal overflow.

---

## Limitations

- Ongoing TER is embedded within historical AMFI NAVs; estimated exit loads use scheme rules diagnostically while capital gains tax, STT, and stamp duty are excluded.
- Monte Carlo block bootstrap samples monthly return blocks from overlapping historical distributions under named regime calibrations (`Base`, `Bull`, `Bear`, `Crash`).
- Portfolios are long-only (`2–8` schemes); walk-forward probabilities quantify historical cross-sectional statistics and never constitute investment guarantees.
