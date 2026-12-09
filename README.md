<div align="center">

# Bluestock

**Institutional-Grade Mutual Fund Predictive Analytics & Portfolio Intelligence Platform**

[![CI](https://github.com/Raghunath2604/BLUESTOCK/actions/workflows/ci.yml/badge.svg)](https://github.com/Raghunath2604/BLUESTOCK/actions/workflows/ci.yml)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-Analytics%20API-009688?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React 18 + TypeScript](https://img.shields.io/badge/React%2018-TypeScript%20%2B%20Three.js-2147B8?style=flat-square&logo=react&logoColor=white)](https://react.dev/)
[![Streamlit Terminal](https://img.shields.io/badge/Streamlit-16--Screen%20Terminal-FF4B4B?style=flat-square&logo=streamlit&logoColor=white)](https://streamlit.io/)
[![Live App](https://img.shields.io/badge/Live%20Demo-bluestock--analytics.vercel.app-071129?style=flat-square&logo=vercel&logoColor=white)](https://bluestock-analytics.vercel.app)
[![License: MIT](https://img.shields.io/badge/License-MIT-0D826F?style=flat-square)](LICENSE)

[Live App](https://bluestock-analytics.vercel.app) · [Quick Start](#quick-start) · [Walkthrough Video](#product-tour) · [UI/UX & Monograph](#uiux-design-board--technical-monograph) · [Architecture](#architecture) · [REST API](#rest-api) · [Benchmarks](#empirical-data--walk-forward-results) · [Contributing](CONTRIBUTING.md)

<br />

<img src="docs/screenshots/homepage.png" alt="Bluestock Homepage — Three.js Walk-Forward Hero & Live AMFI Growth Rankings" width="100%" />

</div>

> **SEBI-Mindful Disclosure:** Mutual fund investments are subject to market risks. Historical AMFI NAV realizations and out-of-sample walk-forward probabilities do not guarantee future fund performance. Bluestock is a quantitative research and portfolio simulation system — not investment advice or an execution broker.

---

## Why Bluestock

| Engineering Principle | Implementation |
|---|---|
| **Zero Look-Ahead Leakage** | Strict `H`-month embargoed walk-forward cross-validation (`12m`, `24m`, `36m`, `60m`) with point-in-time feature construction (`17` causal month-end signals) and untouched final holdout evaluation. |
| **Q1–Q11 Ingestion Firewall** | Automatic quarantine and transactional rollback (`SQLite WAL`) enforcing date ordering, foreign-key integrity, zero/negative NAV rejection, `>20%` jump flags, Direct vs Regular plan tracking, and stale-fund monitoring. |
| **Multi-Surface Architecture** | Single vectorized analytical engine (`bluestock/`) powering a **React 18 + TypeScript + Three.js** web platform (with WebGL viewport pause, memoized SVG scrubbing & debounced abortable requests), an edge-cached **Vercel Python Serverless** mirror, a **16-screen Streamlit** terminal, and **ReportLab A4 PDF** briefings. |
| **Grounded AI Copilot** | Dual-mode research assistant (`bluestock/copilot.py`) separating **Historical Facts**, **Model Signals**, and **Scenario Assumptions** across fund comparisons (`Direct` / `Regular` aware), category cohorts, Crash stress simulations, and closed-form SIP math — optionally enhanced with Google Gemini Flash. |

---

## Product Tour

### End-to-End 1080p Walkthrough Video (3m 34s · Indian English Narration)

[![Watch Bluestock 1080p Walkthrough Video](docs/screenshots/walkthrough_thumb.png)](https://bluestock-analytics.vercel.app/demo.html)

> **▶ [Watch Interactive 1080p Video Player](https://bluestock-analytics.vercel.app/demo.html)** · **⬇ [Direct MP4 Download (`8.37 MiB`)](https://bluestock-analytics.vercel.app/demo/bluestock_walkthrough.mp4)** — Instant HTML5 chapter-indexed streaming (`1920×1080`, `30 fps`, `H.264/AAC`) covering the Three.js Hero, Live AMFI Workstation, Peer Comparator, Walk-Forward ML Audit, SLSQP + `2,500`-Path Crash Stress Cone, Step-Up SIP Solver, Bluestock AI Copilot, and 16-Screen Streamlit Terminal.

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/screenshots/explorer_workstation.png" alt="Live AMFI Fund Workstation inside MacBook Workbench" width="100%" />
      <br />
      <strong>Live AMFI Fund Workstation (<code>#explorer</code>)</strong><br />
      Filter across all 166 active Growth schemes by <code>All / Direct / Regular Plan</code> and SEBI category, inspect official <code>AMFI #</code> scheme codes, toggle <code>6M–MAX</code> windows and <code>₹1L Growth / AMFI NAV (₹) / Index 100 / Drawdown %</code> scales with magnetic crosshair scrubbing, audit consecutive trading sessions in <code>Daily AMFI NAV Ledger</code>, and export CSVs.
    </td>
    <td width="50%" valign="top">
      <img src="docs/screenshots/portfolio_stress.png" alt="SLSQP Portfolio Optimizer & 2,500-Path Monte Carlo Crash Stress Cone" width="100%" />
      <br />
      <strong>SLSQP Optimizer &amp; 2,500-Path Stress Fan (<code>#portfolio</code>)</strong><br />
      Ledoit-Wolf covariance shrinkage paired with Max Sharpe, Min Variance, Risk Parity (ERC), and Inverse Volatility solvers alongside block-bootstrap simulations reporting Goal Odds, 95% Worst Drawdown, 5th Percentile Corpus, and 95% VaR / Expected Shortfall across Base, Bull, Bear, and Crash regimes.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/screenshots/streamlit_terminal.png" alt="16-Screen Responsive Streamlit Quantitative Terminal" width="100%" />
      <br />
      <strong>16-Screen Quantitative Terminal (<code>app/</code>)</strong><br />
      Deep research workspace covering Market Overview, Mutual Fund Explorer, Fund Risk Analysis, Explainable AI, Model Performance Audit, Custom Stress Testing, Data Quality Monitor, and Vector A4 PDF Export — completely decoupled from SQL via <code>app/state.py</code>.
    </td>
    <td width="50%" valign="top">
      <img src="docs/screenshots/mobile_ai_sheet.png" alt="Responsive Bluestock AI Mobile Bottom Sheet" width="100%" />
      <br />
      <strong>Responsive Bluestock AI &amp; Mobile Breakpoints</strong><br />
      Zero-overflow responsive interface verified across <code>360×780</code>, <code>390×844</code>, <code>768×1024</code>, and <code>1440×900</code> with docked desktop drawer and touch-friendly mobile bottom sheet.
    </td>
  </tr>
</table>

<details>
<summary><strong>Additional Interactive Views: Peer Comparator, Step-Up SIP Solver, Explainable Bento &amp; 16-Frame Gallery</strong></summary>

<br />
<table>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/screenshots/peer_comparator.png" alt="Peer Comparator with Normalized Return Curves and Correlation Matrix" width="100%" /><br />
      <strong>Peer Comparator (<code>#compare</code>)</strong> — Aligned normalized Growth curves, return/volatility ratios, and pairwise correlation matrix across Direct &amp; Regular schemes.
    </td>
    <td width="50%" valign="top">
      <img src="docs/screenshots/sip_planner.png" alt="Inflation-Adjusted Step-Up SIP Goal Solver" width="100%" /><br />
      <strong>Inflation-Adjusted SIP Solver (<code>#sip</code>)</strong> — Reverse-engineers monthly annuity-due contributions and 10% step-up schedules in nominal &amp; real purchasing power.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/screenshots/clear_math_bento.png" alt="Explainable AI Drivers, 6-Model Audit & AMFI Macro SIP Bento" width="100%" /><br />
      <strong>Explainable Math Bento (<code>#explain</code>)</strong> — Permutation importance drivers, 6-model walk-forward comparison table, Q1–Q11 audit strip, and AMFI macro SIP inflows.
    </td>
    <td width="50%" valign="top">
      <img src="docs/screenshots/frames_gallery.png" alt="Interactive 16-Frame Streamlit Gallery" width="100%" /><br />
      <strong>16-Screen Live Gallery (<code>#frames</code>)</strong> — Interactive card grid with category tabs, zoom modal inspection, and direct query-parameter deep-links into the Streamlit terminal.
    </td>
  </tr>
</table>

</details>

---

## UI/UX Design Board & Technical Monograph

| Resource | Specification | Link |
|---|---|---|
| **1080p Walkthrough Video (Indian English)** | `3m 34s` narrated full-stack product walkthrough with chapter jump player (`H.264/AAC`, `8.37 MiB`) | [`Watch Live Player`](https://bluestock-analytics.vercel.app/demo.html) · [`MP4`](https://bluestock-analytics.vercel.app/demo/bluestock_walkthrough.mp4) |
| **IEEE Technical Monograph (v2.1)** | `48` pages · `35` indexed figures · `26` tables · Full PRS, PRD, TRD, ER diagram, app/user flows, equations, schema & empirical audit | [`docs/Bluestock_Project_Documentation.pdf`](docs/Bluestock_Project_Documentation.pdf) |
| **Complete 24-Screen Composite PNG** | Single `3796×4163` high-resolution board capturing all `8` React + Three.js web frames and all `16` Streamlit workstation screens | [`docs/Bluestock_UI_Frames.png`](docs/Bluestock_UI_Frames.png) |
| **Engineering & Operations Manual** | Concise architectural boundaries, 17 causal features, optimizer math, scenarios & verification guide | [`docs/ARCHITECTURE_AND_METHODOLOGY.md`](docs/ARCHITECTURE_AND_METHODOLOGY.md) |

<details>
<summary><strong>Preview Complete 24-Screen UI/UX Composite Board (<code>3796×4163</code> PNG)</strong></summary>

<br />
<img src="docs/Bluestock_UI_Frames.png" alt="Bluestock Complete 24-Screen Institutional UI/UX Board (8 React Web Frames + 16 Streamlit Terminals)" width="100%" />

</details>

---

## Quick Start

### 1. Environment Setup (Python `3.12` & Node `20+`)

```bash
git clone https://github.com/Raghunath2604/BLUESTOCK.git
cd BLUESTOCK

python -m venv .venv
source .venv/bin/activate                 # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt

cp .env.example .env                      # Optional: add server-side GEMINI_API_KEY inside .env
export PYTHONPATH=.                       # Windows PowerShell: $env:PYTHONPATH="." (optional with pyproject.toml)
```

### 2. Ingest Live Public Data & Train Models

```bash
# Download public AMFI NAVAll, Scheme Master, MFAPI histories, NSE TRI indices & AMFI Macro SIP disclosures
python scripts/fetch_real_data.py --force

# Run embargoed walk-forward training, calibration & champion selection across 12m/24m/36m/60m
python scripts/run_pipeline.py 36 --all-horizons --mlflow --tune
```

### 3. Run the Application

| Mode | Command | URL |
|---|---|---|
| **Production Web App (FastAPI + Built React)** | `cd frontend && npm ci && npm run build && cd ..`<br>`uvicorn bluestock.api:app --host 127.0.0.1 --port 8000` | `http://127.0.0.1:8000/` |
| **React Dev + Hot Reload** | `uvicorn bluestock.api:app --host 127.0.0.1 --port 8000 --reload`<br>`cd frontend && npm ci && npm run dev` | `http://localhost:5173/` |
| **16-Screen Streamlit Terminal** | `python -m streamlit run app/streamlit_app.py --server.port 8501` | `http://localhost:8501/` |
| **Docker Compose Stack** | `docker compose up -d --build` | `http://localhost:8501/` |

*(For offline demos without live network fetch, run `python scripts/make_demo_db.py && python scripts/run_pipeline.py 36`.)*

---

## Architecture

```mermaid
flowchart LR
    EXT["AMFI NAVAll · MFAPI · NSE TRI · AMFI Macro SIP · CSV"] --> ING["ingest.py (Retry HTTP + Q1–Q11 Gate)"]
    ING --> DB["SQLite WAL DB (bluestock/schema.sql)"]
    DB --> CORE["data · features · metrics · train · predict · optimise · simulate · explain · copilot"]
    CORE --> API["bluestock/api.py (FastAPI + SPA)"]
    CORE --> SNAP["export_vercel_snapshot.py -> api/snapshot.json.gz"]
    SNAP --> EDGE["api/index.py (Vercel Python Runtime)"]
    API --> UI["frontend/ (React 18 · Framer Motion · Three.js)"]
    EDGE --> UI
    CORE --> ST["app/streamlit_app.py (16 Screens + A4 PDF)"]
```

<details>
<summary><strong>Repository Structure Breakdown</strong></summary>

```text
BLUESTOCK/
├── bluestock/                  # Core quantitative analytics, ingestion, ML, optimization & FastAPI package
│   ├── api.py                  # FastAPI bridge serving live analytics endpoints & zero-stale SPA
│   ├── copilot.py              # Plan-aware metric-grounded AI router + bounded-latency Gemini Flash synthesizer
│   ├── config.py               # YAML settings + BLUESTOCK_* & .env overrides
│   ├── db.py & schema.sql      # SQLite WAL engine, tuned page cache, allowlisted migrations, 14 tables
│   ├── ingest.py               # Exponential-backoff HTTP, 6/8-col AMFI parser, Q1–Q11 validation firewall
│   ├── data.py                 # Vectorized matrix builder, versioned caching, automated DQ scorecard
│   ├── features.py & labels.py # 17 causal month-end features & incomplete-horizon-safe category labels
│   ├── metrics.py              # Calendar-exact CAGR, Sharpe, Sortino, Max DD, Calmar, Beta/Alpha, TE/IR
│   ├── train.py & predict.py   # Embargoed walk-forward CV, RF vs HistGB tuning, single-job XAI perturbation
│   ├── optimise.py             # Ledoit-Wolf shrinkage, Max Sharpe, Min Var, Risk Parity, Category Caps
│   ├── simulate.py & sip.py    # Step-up annuity-due SIP, real-NAV XIRR, 2.5k–10k path block bootstrap
│   ├── explain.py & report.py  # Separated Facts vs Signals attributions + ReportLab A4 vector PDF export
│   └── pipeline.py             # Shared batch orchestration decoupled from CLI and UI
├── frontend/                   # Vite + React 18 + TypeScript + Framer Motion + Three.js + /demo.html video player
│   ├── public/                 # Hosted walkthrough player (`demo.html`) & edge-streamed 1080p MP4 asset
│   └── src/
│       ├── components/         # HeroCanvas (intersection-paused WebGL), HeroSection, LaptopExplorerSection,
│       │                       # FundComparisonSection, ExplainableBentoSection, OptimizerAndMobileSection,
│       │                       # SipPlannerSection, UpdatedFramesGallery, ResponsiveAiDrawer, SvgCharts
│       ├── styles/sections.css # Multi-breakpoint CSS grid, hardware frames & responsive drawer
│       ├── api.ts & types.ts   # Typed AbortSignal-aware FastAPI client & Indian number/pct formatters
│       └── App.tsx
├── api/                        # Slim Vercel serverless runtime (mirrors local FastAPI responses)
│   ├── index.py                # FastAPI entrypoint with edge Cache-Control & vectorized Monte Carlo
│   ├── requirements.txt        # Minimal cloud dependencies (fastapi, pydantic, numpy, scipy)
│   └── snapshot.json.gz        # Compressed analytics, curves & daily NAV snapshot (~1.04 MiB)
├── app/                        # 16-screen Streamlit analytics workstation + decoupled state.py + ?page= routing
├── scripts/                    # fetch_real_data.py, run_pipeline.py, nightly_job.py, ingest_csv.py,
│                               # export_vercel_snapshot.py, generate_documentation_pdf.py, _doc_assets.py, make_demo_db.py
├── tests/                      # 37 automated unit, security, API, serverless, PDF & Streamlit tests
├── docs/                       # ARCHITECTURE_AND_METHODOLOGY.md, Bluestock_Project_Documentation.pdf (48p IEEE),
│                               # Bluestock_UI_Frames.png (24 screens) & screenshots/ (Web + 16 Streamlit frames)
├── .github/                    # workflows/ci.yml, PULL_REQUEST_TEMPLATE.md & ISSUE_TEMPLATE/ (with config.yml)
├── pyproject.toml              # Project metadata (v2.1.0), optional dev/docs deps, Ruff & Pytest configuration
├── .gitattributes              # Binary rules protecting PDF, PNG & MP4 assets from CRLF normalization
├── vercel.json & .vercelignore # Hybrid static CDN + Python serverless routing config
├── Dockerfile & docker-compose.yml
├── .env.example & config.yaml
└── CONTRIBUTING.md, SECURITY.md & LICENSE
```

</details>

---

## REST API

Both the local FastAPI backend (`bluestock/api.py`) and serverless Vercel backend (`api/index.py`) expose matching JSON schemas:

| Endpoint | Method | Description |
|---|---|---|
| `/api/health` *(alias `/health`)* | `GET` | Data freshness, active fund count, NAV/benchmark volume, and FK integrity status |
| `/api/overview?horizon=36` | `GET` | Top walk-forward ranked schemes (`scheme_code`, `plan`), NSE TRI curves, diagnostics, DQ metrics, Macro SIP |
| `/api/funds?horizon=36&limit=250` | `GET` | Full scheme screener with search, category & `Direct`/`Regular` plan filters, TER, CAGR, Sharpe & probabilities |
| `/api/funds/{fund_id}?months=0` | `GET` | Risk summary, `6M–MAX` (`months=0`) daily curve, `recent_daily_navs`, realized SIP XIRR & XAI drivers |
| `/api/compare?ids=50,155,1&months=36` | `GET` | Aligned `2–4` scheme cumulative series, plan badges, financial ratios & pairwise correlation matrix |
| `/api/portfolio/optimize` | `POST` | Constrained SLSQP weights, Risk Parity & Equal Weight benchmarks, stress shocks & 2,500-path MC cone |
| `/api/sip/plan` | `POST` | Exact closed-form flat vs step-up SIP schedule in nominal & CPI-adjusted purchasing power |
| `/api/ai/ask` | `POST` | Plan-aware intent-routed quantitative answer across fund compare, cohorts, crash stress & SIP math + optional Gemini synthesis |

<details>
<summary><strong>Sample Live Cloud &amp; Local API Requests</strong></summary>

```bash
# Inspect live Vercel Edge-cached rankings (or use http://127.0.0.1:8000 locally)
curl -s "https://bluestock-analytics.vercel.app/api/overview?horizon=24"

# Query Bluestock AI cleanly against live market telemetry
curl -X POST https://bluestock-analytics.vercel.app/api/ai/ask \
  -H "Content-Type: application/json" \
  -d '{"question": "Compare Parag Parikh Flexi Cap vs HDFC Flexi Cap", "horizon": 36}'

# Solve constrained Risk Parity portfolio & 5Y Crash stress test
curl -X POST https://bluestock-analytics.vercel.app/api/portfolio/optimize \
  -H "Content-Type: application/json" \
  -d '{"fund_ids": [50, 155, 1, 88], "objective": "risk_parity", "scenario": "crash", "step_up": 0.1}'
```

</details>

---

## Empirical Data & Walk-Forward Results

- **Real Public Indian Dataset (`data/bluestock.db`):** `166` active AMFI Growth schemes (`56` Direct Plans + `110` Regular Plans across `10` SEBI equity/hybrid categories; `100%` active), `654,683` historical daily AMFI NAVs (`2006-04-02` to `2026-12-04`), `16,716` NSE TRI benchmark rows (`NIFTY 50`, `NIFTY 100`, `NIFTY 500`, `NIFTY NEXT 50`, `NIFTY MIDCAP 150`), and `127` official AMFI monthly SIP inflow disclosures (`2016-04` to `2026-10`). Zero synthetic investor transactions are seeded.
- **Measured Out-of-Sample Walk-Forward Evaluation (Anti-Leakage Nested Tuning + Embargo `H`):**

| Horizon | Evaluated Family *(Ref / Champion)* | Balanced Acc | ROC-AUC | PR-AUC | F1 | Top-Decile Prec | Holdout AUC | Usefulness Verdict |
|---|---|---|---|---|---|---|---|---|
| `12m` | `Random Forest` *(Champion `v20261204_135358`)* | `57.1%` | `0.588` | `0.569` | `0.537` | `62.3%` | `0.629` | Useful ranking & directional signal |
| `24m` | `Random Forest` *(Champion `v20261205_184812`)* | `57.4%` | `0.578` | `0.582` | `0.522` | `64.5%` | `0.680` | Useful ranking & directional signal |
| `36m` | `Random Forest` *(Eval `v20261205_190007`)* | `52.4%` | `0.523` | `0.540` | `0.431` | `63.2%` | `0.599` | Useful for top-decile shortlist; modest in noisy middle |
| `60m` | `Random Forest` *(Eval `v20261205_205955`)* | `50.3%` | `0.501` | `0.493` | `0.337` | `50.9%` | `0.509` | Weak / near-random — do not rely on predictions alone |

*(Honest empirical baseline note: Over `36m–60m` horizons, lower expense ratios `rank_expense_ratio` `63.3%–66.7%` and regularized `LogisticRegression` up to `0.601` AUC frequently compete closely with non-linear ensembles because Direct-vs-Regular TER compounding dominates long horizons.)*

---

## Configuration & Deploy to Vercel

### Environment Variables (`.env.example`)

| Variable | Default | Purpose |
|---|---|---|
| `BLUESTOCK_DB_PATH` | `data/bluestock.db` | Local SQLite WAL database path |
| `BLUESTOCK_RISK_FREE_RATE` | `0.065` | Risk-free rate for Sharpe / Sortino / Calmar / Alpha calculations |
| `BLUESTOCK_MLFLOW_URI` | `sqlite:///data/mlflow.db` | Experiment tracking database URI |
| `BLUESTOCK_MODEL_DIR` | `models` | Champion joblib & JSON artifacts folder |
| `GEMINI_API_KEY` | *(unset)* | Optional server-side Google Gemini Flash key for live AI prose synthesis (keep in gitignored `.env` locally or Vercel Env Vars in cloud; leave `.env.example` blank) |

### Serverless Production Deploy (`vercel.json`)

**Live Production Deployment:** [`https://bluestock-analytics.vercel.app`](https://bluestock-analytics.vercel.app)

```bash
# 1. Regenerate compressed market, daily NAV & curve snapshot from local SQLite
python scripts/export_vercel_snapshot.py

# 2. Deploy frontend + Python serverless /api/* endpoints to Vercel
vercel deploy --prod --yes
```

- **Performance Engineering:** `GET /api/*` routes emit `Cache-Control: public, max-age=60, s-maxage=3600, stale-while-revalidate=86400` (`x-vercel-cache: HIT` on repeat CDN reads); vectorized feature rolling, single-pass Monte Carlo percentile sweeps, lazy-loaded Three.js (`115.8 kB` gzip) paused offscreen, `useMemo`-cached SVG curves, and debounced `AbortController` requests keep interactive latency sub-second across cloud and desktop.
- **Gemini Cloud Integration:** Add `GEMINI_API_KEY` inside **Vercel Project Settings → Environment Variables** (`Production` & `Preview`) to activate live Gemini synthesis in cloud deployments; without it, Bluestock AI automatically runs in grounded `bluestock-quant` fallback mode.

---

## Testing & Verification

```bash
pip install pytest ruff          # Once in virtual environment (also available via `pip install -e ".[dev]"`)
ruff check .
pytest -v
cd frontend && npm run build
```

- **Automated Test Suite (`37 tests` across 7 modules):** Covers anti-leakage feature engineering, embargo integrity, calendar-exact return/risk formulas, Q1–Q11 audit & rollback safety (including active scheme reactivation recovery), HTTP retry guards, RF/HistGB + MLflow evaluation, constrained Markowitz/Risk Parity/category caps, Monte Carlo step-up/scenario/inflation math, ReportLab A4 PDF export, FastAPI & Vercel serverless parity, AI copilot intent routing & Gemini mocking, empty-DB clean installs, and full 16-screen Streamlit execution.
- **GitHub Actions CI (`.github/workflows/ci.yml`):** Automatically runs `python-lint-and-test` (`ruff check .`, synthetic bootstrap & pipeline, `pytest -v`) and `frontend-typecheck-and-build` (`npm ci && npm run build`) on every push and pull request.
- **Reproducing the 48-Page PDF Monograph:** Install optional doc tooling (`pip install matplotlib pillow` or `pip install -e ".[docs]"`) and run `python scripts/generate_documentation_pdf.py`.

---

## Known Boundaries, Contributing & License

- Ongoing expense ratios (TER) are already netted inside daily AMFI NAV series; switching exit loads are modeled diagnostically, while capital gains taxes, STT, and stamp duty are excluded.
- Block-bootstrap Monte Carlo resamples overlapping monthly return vectors under explicit regime adjustments (`Base`, `Bull`, `Bear`, `Crash`) rather than macro forecasts.
- Portfolios remain long-only (`2–8` funds); predictive probabilities summarize historical cross-sectional statistical tendencies and never constitute financial advice.

Contributions are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), and our technical reference in [docs/ARCHITECTURE_AND_METHODOLOGY.md](docs/ARCHITECTURE_AND_METHODOLOGY.md) · [docs/Bluestock_Project_Documentation.pdf](docs/Bluestock_Project_Documentation.pdf). Released under the [MIT License](LICENSE).
