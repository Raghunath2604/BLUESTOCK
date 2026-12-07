"""Generate publication-grade 300 DPI IEEE figures, flow diagrams, STIX equations, and empirical plots."""

from __future__ import annotations

import json
import os
from pathlib import Path

os.environ.setdefault("MPLBACKEND", "Agg")

import matplotlib

matplotlib.use("Agg")
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

plt.rcParams["mathtext.fontset"] = "stix"
plt.rcParams["font.family"] = "serif"
plt.rcParams["font.serif"] = ["Times New Roman", "DejaVu Serif", "Times"]

NAVY = "#071129"
INK = "#151B2B"
COBALT = "#2147B8"
COBALT_2 = "#4E72D6"
TINT = "#E8EDFA"
TEAL = "#0D826F"
TEAL_BG = "#E3F5F1"
AMBER = "#B7791F"
AMBER_BG = "#FDF3E7"
SLATE = "#475569"
RULE = "#CBD5E1"
PAPER = "#F8FAFC"


def _box(ax, x, y, w, h, title, body="", fc="#FFFFFF", ec=COBALT, tc=INK, subc=SLATE, lw=1.2, fs=8.5, subfs=7.2):
    patch = mpatches.FancyBboxPatch(
        (x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.12", facecolor=fc, edgecolor=ec, linewidth=lw, zorder=3
    )
    ax.add_patch(patch)
    if body:
        ax.text(x + w / 2, y + h * 0.64, title, ha="center", va="center", fontsize=fs, fontweight="bold", color=tc, zorder=4)
        ax.text(x + w / 2, y + h * 0.30, body, ha="center", va="center", fontsize=subfs, color=subc, zorder=4)
    else:
        ax.text(x + w / 2, y + h / 2, title, ha="center", va="center", fontsize=fs, fontweight="bold", color=tc, zorder=4)


def _arrow(ax, x1, y1, x2, y2, label="", col=COBALT, rad=0.0, lpos=(0.5, 0.5), lw=1.25):
    ax.annotate(
        "",
        xy=(x2, y2),
        xytext=(x1, y1),
        arrowprops={"arrowstyle": "-|>,head_length=0.45,head_width=0.28", "color": col, "lw": lw, "connectionstyle": f"arc3,rad={rad}"},
        zorder=2,
    )
    if label:
        mx = x1 + (x2 - x1) * lpos[0]
        my = y1 + (y2 - y1) * lpos[1]
        ax.text(mx, my, label, ha="center", va="center", fontsize=7.0, color=SLATE, bbox={"boxstyle": "round,pad=0.15", "fc": "white", "ec": "none", "alpha": 0.9}, zorder=5)


def render_equations(out_dir: Path) -> dict[str, Path]:
    """Render numbered STIX mathematical equations as crisp 300 DPI white-backed PNGs."""
    eq_specs = [
        ("eq_01", r"$y_{i,t,H} = \mathbb{1}\left[\,R^{\mathrm{fwd}}_{i,t,H} > \operatorname{median}_{j \in c(i)}\, R^{\mathrm{fwd}}_{j,t,H}\,\right]$", "(1)"),
        ("eq_02", r"$\min_{\mathbf{w}}\ \mathbf{w}^{\top}\hat{\Sigma}_{\mathrm{LW}}\mathbf{w} \quad \mathrm{s.t.}\quad \mathbf{w}^{\top}\tilde{\boldsymbol{\mu}} \geq r^{*},\ \mathbf{1}^{\top}\mathbf{w}=1,\ w_{\min}\leq w_k\leq w_{\max},\ \sum_{k\in c} w_k \leq w_{\mathrm{cat}}$", "(2)"),
        ("eq_03", r"$\mathrm{reduction} = \frac{t_0 - t_1}{t_0}$", "(3)"),
        ("eq_04", r"$r_{i,t} = \frac{\mathrm{NAV}_{i,t}}{\mathrm{NAV}_{i,t-1}} - 1$", "(4)"),
        ("eq_05", r"$R_{i,t,k} = \frac{\mathrm{NAV}_{i,t}}{\mathrm{NAV}_{i,t-k}} - 1, \quad k \in \{21,\,63,\,126,\,252,\,756\}$", "(5)"),
        ("eq_06", r"$\mathrm{CAGR}(t_0, t_1) = \left(\frac{\mathrm{NAV}_{t_1}}{\mathrm{NAV}_{t_0}}\right)^{\frac{365.25}{\Delta\mathrm{days}}} - 1$", "(6)"),
        ("eq_07", r"$\sigma_{i,t} = \sqrt{252}\;\mathrm{std}\left(r_{i,t-251},\dots,r_{i,t}\right), \qquad S_{i,t} = \frac{252\,\bar{r}_{i,t} - r_f}{\sigma_{i,t}}$", "(7)"),
        ("eq_08", r"$\mathrm{MDD}_{i,t} = \min_{s \in [t-251,\,t]}\left(\frac{\mathrm{NAV}_{i,s}}{\max_{u \in [s-251,\,s]}\mathrm{NAV}_{i,u}} - 1\right), \qquad \mathrm{Calmar} = \frac{\mathrm{CAGR}}{|\mathrm{MDD}|}$", "(8)"),
        ("eq_09", r"$\sigma_{i,t}^{-} = \sqrt{252 \cdot \frac{1}{252}\sum_{s=t-251}^{t}\min\left(r_{i,s} - \frac{r_f}{252},\,0\right)^2}, \qquad \mathrm{Sortino}_{i,t} = \frac{252\,\bar{r}_{i,t} - r_f}{\sigma_{i,t}^{-}}$", "(9)"),
        ("eq_10", r"$\hat{\beta}_{12\mathrm{m}} = \frac{\mathrm{cov}(r_f, r_b)}{\mathrm{var}(r_b)}, \qquad \hat{\alpha}_{12\mathrm{m}} = 252\left(\bar{r}_f - \hat{\beta}_{12\mathrm{m}}\bar{r}_b\right)$", "(10)"),
        ("eq_11", r"$s + H < \tau_k \quad \forall\, s \in \mathcal{T}_k,\quad \mathrm{where}\ \tau_k = \min(\mathcal{V}_k)$", "(11)"),
        ("eq_12", r"$\mathrm{BalAcc} = \frac{1}{2}\left(\frac{\mathrm{TP}}{\mathrm{TP}+\mathrm{FN}} + \frac{\mathrm{TN}}{\mathrm{TN}+\mathrm{FP}}\right), \qquad \mathrm{ECE} = \sum_{b=1}^{B}\frac{n_b}{n}\left|\mathrm{acc}_b - \mathrm{conf}_b\right|$", "(12)"),
        ("eq_13", r"$\hat{\Sigma}_{\mathrm{LW}} = 12\left(\delta F + (1-\delta)S\right) + 10^{-8}I, \qquad \tilde{\mu}_i = (1-\theta)\hat{\mu}_i + \theta\bar{\mu}$", "(13)"),
        ("eq_14", r"$\mu_p = \mathbf{w}^{\top}\tilde{\boldsymbol{\mu}}, \qquad \sigma_p = \sqrt{\mathbf{w}^{\top}\hat{\Sigma}_{\mathrm{LW}}\mathbf{w}}$", "(14)"),
        ("eq_15", r"$\max_{\mathbf{w}}\ \frac{\mathbf{w}^{\top}\tilde{\boldsymbol{\mu}} - r_f}{\sqrt{\mathbf{w}^{\top}\hat{\Sigma}_{\mathrm{LW}}\mathbf{w}}} \qquad \mathrm{and\quad ERC\ Risk\ Parity:}\quad \min_{\mathbf{w}}\sum_{i=1}^{K}\left(\frac{w_i(\hat{\Sigma}_{\mathrm{LW}}\mathbf{w})_i}{\mathbf{w}^{\top}\hat{\Sigma}_{\mathrm{LW}}\mathbf{w}} - \frac{1}{K}\right)^2$", "(15)"),
        ("eq_16", r"$N_{\mathrm{eff}} = \frac{1}{\mathrm{HHI}} = \left(\sum_{i=1}^{K} w_i^2\right)^{-1}, \qquad \mathrm{Diversification\ Ratio} = \frac{\mathbf{w}^{\top}\boldsymbol{\sigma}}{\sigma_p}$", "(16)"),
        ("eq_17", r"$V_{m+1} = \max\left(0,\,(V_m + c_m)\left(1 + \mathbf{w}^{\top}\mathbf{r}^{*}_{m+1}\right)\right), \qquad c_m = c_0(1+g)^{\lfloor m/12\rfloor}$", "(17)"),
        ("eq_18", r"$\mathrm{VaR}_{0.95} = Q_{0.95}(I - V_T), \qquad \mathrm{CVaR}_{0.95} = \mathbb{E}\left[I - V_T \mid I - V_T \geq \mathrm{VaR}_{0.95}\right]$", "(18)"),
        ("eq_19", r"$i = (1 + r)^{1/12} - 1$", "(19)"),
        ("eq_20", r"$\mathrm{FV}(c, r, n) = c\,\frac{(1+i)^n - 1}{i}\,(1+i)$", "(20)"),
        ("eq_21", r"$\mathrm{FV}_{\mathrm{step}}(c, r, Y, g, V_0) = V_0(1+i)^{12Y} + \sum_{y=0}^{Y-1} c(1+g)^y\,\frac{(1+i)^{12}-1}{i}\,(1+i)\,(1+i)^{12(Y-1-y)}$", "(21)"),
        ("eq_22", r"$c_{\mathrm{req}} = \frac{\max\left(0,\,G_{\mathrm{nom}} - V_0(1+i)^{12Y}\right)}{\mathrm{FV}_{\mathrm{step}}(1,\,r,\,Y,\,g,\,0)}, \qquad G_{\mathrm{nom}} = G_{\mathrm{real}}(1 + \pi)^Y$", "(22)"),
        ("eq_23", r"$\sum_{j=0}^{m}\frac{\mathrm{CF}_j}{(1 + \mathrm{XIRR})^{(d_j - d_0)/365.25}} = 0$", "(23)"),
    ]
    paths: dict[str, Path] = {}
    for key, tex, num in eq_specs:
        fig = plt.figure(figsize=(7.1, 0.72), dpi=300)
        ax = fig.add_axes([0, 0, 1, 1])
        ax.axis("off")
        ax.text(0.47, 0.5, tex, ha="center", va="center", fontsize=10.2, color=INK)
        ax.text(0.985, 0.5, num, ha="right", va="center", fontsize=9.5, color=INK)
        out = out_dir / f"{key}.png"
        fig.savefig(out, dpi=300, bbox_inches="tight", pad_inches=0.05, facecolor="white")
        plt.close(fig)
        paths[key] = out
    return paths


def render_diagrams(out_dir: Path, root: Path) -> dict[str, Path]:
    """Render all vector architectural, workflow, ERD, CI/CD, and empirical charts."""
    paths: dict[str, Path] = {}

    # ---- Fig. 1: System Architecture ----
    fig, ax = plt.subplots(figsize=(8.4, 3.8), dpi=300)
    ax.set_xlim(0, 12)
    ax.set_ylim(0, 5.4)
    ax.axis("off")
    ax.add_patch(mpatches.FancyBboxPatch((0.1, 0.1), 11.8, 5.2, boxstyle="round,pad=0.05,rounding_size=0.2", fc=PAPER, ec=RULE, lw=1.0))

    _box(ax, 0.4, 3.9, 2.3, 1.0, "AMFI / MFAPI / NSE", "NAVAll.txt · Master · TRI\nMacro SIP HTML · User CSV", fc="#FFFFFF", ec=NAVY)
    _box(ax, 3.2, 3.9, 2.5, 1.0, "ingest.py (Q1-Q11)", "Retry HTTP · 6/8-Col Parser\nClosure Reactivation Gate", fc=TINT, ec=COBALT)
    _box(ax, 6.2, 3.9, 2.6, 1.0, "SQLite WAL (14 Tables)", "bluestock/schema.sql\n654,683 NAVs · FK Strict", fc=NAVY, ec=NAVY, tc="white", subc="#CBD5E1")
    _box(ax, 9.3, 3.9, 2.3, 1.0, "pipeline.py & DQ", "Shared Batch Orchestrator\nScorecard & Quarantine Log", fc="#FFFFFF", ec=TEAL)

    _box(ax, 0.4, 2.1, 2.6, 1.1, "Feature & Label Engine", "features.py (17 Causal)\nlabels.py (H-Embargo Safe)", fc="#FFFFFF", ec=COBALT)
    _box(ax, 3.4, 2.1, 2.8, 1.1, "Walk-Forward ML + XAI", "train.py (6 Model Families)\nNested Dev Tuning · MLflow", fc=TINT, ec=COBALT)
    _box(ax, 6.6, 2.1, 2.6, 1.1, "Optimizer & Stress MC", "Ledoit-Wolf · SLSQP / ERC\n2.5k-10k Bootstrap · XIRR", fc=TEAL_BG, ec=TEAL)
    _box(ax, 9.6, 2.1, 2.0, 1.1, "Grounded AI Copilot", "copilot.py Quant Router\n+ Optional Gemini Flash", fc=AMBER_BG, ec=AMBER)

    _box(ax, 0.6, 0.4, 3.3, 1.05, "Local FastAPI + React Web", "bluestock/api.py (SPA + REST)\nThree.js · Debounced Charts", fc=NAVY, ec=COBALT, tc="white", subc="#E2E8F0")
    _box(ax, 4.35, 0.4, 3.3, 1.05, "Vercel Serverless Edge", "api/index.py + snapshot.json.gz\nCDN s-maxage=3600 · No SQL", fc="#1E3A8A", ec=COBALT, tc="white", subc="#DBEAFE")
    _box(ax, 8.1, 0.4, 3.5, 1.05, "16-Screen Streamlit + PDF", "app/state.py (Zero Direct SQL)\nReportLab A4 Client Monographs", fc="#FFFFFF", ec=NAVY)

    _arrow(ax, 2.7, 4.4, 3.2, 4.4)
    _arrow(ax, 5.7, 4.4, 6.2, 4.4)
    _arrow(ax, 8.8, 4.4, 9.3, 4.4)
    _arrow(ax, 7.5, 3.9, 1.7, 3.2, lw=1.0)
    _arrow(ax, 7.5, 3.9, 7.9, 3.2, lw=1.0)
    _arrow(ax, 3.0, 2.65, 3.4, 2.65)
    _arrow(ax, 6.2, 2.65, 6.6, 2.65)
    _arrow(ax, 9.2, 2.65, 9.6, 2.65)
    _arrow(ax, 4.8, 2.1, 2.3, 1.45, lw=1.0)
    _arrow(ax, 7.8, 2.1, 6.0, 1.45, lw=1.0)
    _arrow(ax, 10.6, 2.1, 9.8, 1.45, lw=1.0)
    p = out_dir / "fig_01_architecture.png"
    fig.savefig(p, dpi=300, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)
    paths["fig_01"] = p

    # ---- Fig. 2: Model Lifecycle ----
    fig, ax = plt.subplots(figsize=(8.2, 2.55), dpi=300)
    ax.set_xlim(0, 12)
    ax.set_ylim(0, 3.6)
    ax.axis("off")
    _box(ax, 0.25, 2.15, 2.1, 0.95, "1. Ingest & Audit", "Q1-Q11 & Closure Heal", fc="#FFFFFF", ec=NAVY)
    _box(ax, 2.65, 2.15, 2.2, 0.95, "2. Causal Matrix", "17 Features & H-Labels", fc="#FFFFFF", ec=COBALT)
    _box(ax, 5.15, 2.15, 2.4, 0.95, "3. Walk-Forward CV", "Embargo H & Splits[:-1]", fc=TINT, ec=COBALT)
    _box(ax, 7.85, 2.15, 2.1, 0.95, "4. MLflow Log", "6 Families + Holdout", fc="#FFFFFF", ec=TEAL)
    _box(ax, 10.2, 2.15, 1.55, 0.95, "5. >1 SE Gate", "Champion Check", fc=AMBER_BG, ec=AMBER)

    _box(ax, 8.6, 0.45, 2.9, 0.95, "6. Promote & Alias", "Write champion_h{H}.json\nExport Vercel Snapshot", fc=TEAL_BG, ec=TEAL)
    _box(ax, 4.9, 0.45, 3.1, 0.95, "7. Score Eligible Schemes", "prob_outperform + 90% CI Band\nStore in predictions table", fc="#FFFFFF", ec=NAVY)
    _box(ax, 0.8, 0.45, 3.3, 0.95, "8. Drift & Freshness Watch", "Feature Shift / Rolling ECE\nRetrain Trigger on Degrade", fc="#FFFFFF", ec=AMBER)

    _arrow(ax, 2.35, 2.62, 2.65, 2.62)
    _arrow(ax, 4.85, 2.62, 5.15, 2.62)
    _arrow(ax, 7.55, 2.62, 7.85, 2.62)
    _arrow(ax, 9.95, 2.62, 10.2, 2.62)
    _arrow(ax, 10.95, 2.15, 10.1, 1.4, label="promoted")
    _arrow(ax, 8.6, 0.92, 8.0, 0.92)
    _arrow(ax, 4.9, 0.92, 4.1, 0.92)
    _arrow(ax, 2.45, 1.4, 5.8, 2.15, label="retrain trigger", col=AMBER, rad=-0.12, lpos=(0.4, 0.5))
    p = out_dir / "fig_02_lifecycle.png"
    fig.savefig(p, dpi=300, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)
    paths["fig_02"] = p

    # ---- Fig. 3: Module Dependency & Boundary Graph ----
    fig, ax = plt.subplots(figsize=(8.0, 3.7), dpi=300)
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 4.8)
    ax.axis("off")
    _box(ax, 4.1, 3.95, 1.8, 0.62, "config.py", "YAML + ENV", fc=TINT, ec=COBALT)
    _box(ax, 4.1, 3.05, 1.8, 0.62, "db.py / schema.sql", "SQLite WAL + FK", fc=NAVY, ec=NAVY, tc="white", subc="#CBD5E1")
    _box(ax, 0.4, 2.0, 1.8, 0.68, "ingest.py", "Q1-Q11 & HTTP", fc="#FFFFFF", ec=COBALT)
    _box(ax, 2.5, 2.0, 1.8, 0.68, "data.py", "Wide Matrices & DQ", fc="#FFFFFF", ec=COBALT)
    _box(ax, 4.6, 2.0, 1.9, 0.68, "features / labels", "17 Signals + Fwd Y", fc="#FFFFFF", ec=COBALT)
    _box(ax, 6.8, 2.0, 1.8, 0.68, "metrics / sip", "CAGR · XIRR · FV", fc="#FFFFFF", ec=COBALT)
    _box(ax, 1.3, 1.0, 2.1, 0.68, "train / predict", "CV · RF/HGB · CI", fc=TINT, ec=COBALT)
    _box(ax, 3.8, 1.0, 2.3, 0.68, "optimise / simulate", "SLSQP · ERC · MC", fc=TEAL_BG, ec=TEAL)
    _box(ax, 6.5, 1.0, 2.3, 0.68, "explain / copilot / report", "XAI · Gemini · PDF", fc=AMBER_BG, ec=AMBER)
    _box(ax, 0.8, 0.12, 2.5, 0.62, "api.py & api/index.py", "REST + Edge Mirror", fc=NAVY, ec=COBALT, tc="white", subc="#CBD5E1")
    _box(ax, 3.75, 0.12, 2.5, 0.62, "pipeline.py (Shared)", "CLI + Nightly Jobs", fc="#FFFFFF", ec=TEAL)
    _box(ax, 6.7, 0.12, 2.6, 0.62, "app/state.py -> views/", "Zero Raw SQL Boundary", fc=NAVY, ec=TEAL, tc="white", subc="#CBD5E1")

    _arrow(ax, 5.0, 3.95, 5.0, 3.67)
    for bx in (1.3, 3.4, 5.55, 7.7):
        _arrow(ax, 5.0, 3.05, bx, 2.68, lw=0.95)
    _arrow(ax, 5.2, 2.0, 2.35, 1.68, lw=0.95)
    _arrow(ax, 3.4, 2.0, 4.95, 1.68, lw=0.95)
    _arrow(ax, 7.7, 2.0, 7.65, 1.68, lw=0.95)
    _arrow(ax, 2.35, 1.0, 2.05, 0.74, lw=0.95)
    _arrow(ax, 4.95, 1.0, 5.0, 0.74, lw=0.95)
    _arrow(ax, 7.65, 1.0, 8.0, 0.74, lw=0.95)
    p = out_dir / "fig_03_module_deps.png"
    fig.savefig(p, dpi=300, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)
    paths["fig_03"] = p

    # ---- Fig. 4: Complete 14-Table ERD ----
    fig, ax = plt.subplots(figsize=(8.6, 4.7), dpi=300)
    ax.set_xlim(0, 12.2)
    ax.set_ylim(0, 6.8)
    ax.axis("off")
    ax.add_patch(mpatches.FancyBboxPatch((0.08, 0.08), 12.04, 6.64, boxstyle="round,pad=0.04,rounding_size=0.18", fc=PAPER, ec=RULE, lw=0.9))

    tables = [
        (4.5, 5.25, 3.2, 1.25, "funds (PK: fund_id)", "scheme_code (UQ), scheme_name, amc,\ncategory, plan, expense_ratio, aum_cr,\nbenchmark, is_active, closure_date, hold_out", NAVY, True),
        (0.3, 3.45, 2.4, 1.05, "nav_history", "PK: (fund_id, nav_date)\nnav REAL CHECK(nav>0)\nix_nav_date", "#FFFFFF", False),
        (3.0, 3.45, 2.4, 1.05, "sip_records", "PK: sip_id | FK: fund_id\nsip_date, amount, nav_at_buy\nunits, flagged, is_synthetic", "#FFFFFF", False),
        (5.7, 3.45, 2.9, 1.15, "features (17 signals)", "PK: (fund_id, asof_date)\nret_1m..36m, vol_12m, mdd_12m,\nsharpe, sortino, beta, alpha, sip_xirr_3y", TINT, False),
        (8.9, 3.45, 2.9, 1.05, "labels (horizon H)", "PK: (fund_id, asof_date, horizon_m)\nfwd_excess REAL, label INT\n(Incomplete horizons dropped)", "#FFFFFF", False),
        (5.7, 1.8, 3.1, 1.1, "predictions", "PK: (fund_id, asof_date, h, ver)\nprob_outperform, rank, prob_std,\nprob_low, prob_high, confidence_label", TEAL_BG, False),
        (0.3, 1.8, 2.4, 1.05, "portfolios", "PK: portfolio_id\nname, created_at,\nparams_json", "#FFFFFF", False),
        (2.95, 1.8, 2.5, 1.05, "portfolio_weights", "PK: (portfolio_id, fund_id)\nweight CHECK(0<=w<=1)\nSaved constrained mixes", "#FFFFFF", False),
        (9.1, 1.8, 2.7, 1.05, "benchmarks & macro", "benchmarks (name, nav_date)\nmacro_sip_inflows (month, cr)\ncorporate_actions (splits)", "#FFFFFF", False),
        (0.3, 0.3, 3.5, 1.0, "ingestion_runs", "PK: run_id | source, started_at,\nrows_read, added, rejected, status,\nduration_s, warnings_count, checks_json", "#FFFFFF", False),
        (4.1, 0.3, 3.6, 1.0, "rejects & quality_flags", "FK: run_id -> ingestion_runs\nQuarantined Q1/Q2/Q8 rows + Q4/Q6/Q9\nanomaly severity & action_taken", AMBER_BG, False),
        (8.0, 0.3, 3.8, 1.0, "Schema Enforcements", "PRAGMA foreign_keys=ON · WAL Mode\ncache_size=-65536 · temp_store=MEMORY\nAllowlisted DDL migrations (db.py)", TINT, False),
    ]
    for x, y, w, h, title, body, fc, dark in tables:
        tc = "white" if dark else INK
        sc = "#CBD5E1" if dark else SLATE
        ec = COBALT if fc != AMBER_BG else AMBER
        _box(ax, x, y, w, h, title, body, fc=fc, ec=ec, tc=tc, subc=sc, lw=1.0, fs=7.5, subfs=6.1)

    _arrow(ax, 5.2, 5.25, 1.5, 4.5, lw=0.9)
    _arrow(ax, 5.6, 5.25, 4.2, 4.5, lw=0.9)
    _arrow(ax, 6.2, 5.25, 7.1, 4.6, lw=0.9)
    _arrow(ax, 6.8, 5.25, 10.2, 4.5, lw=0.9)
    _arrow(ax, 7.1, 3.45, 7.1, 2.9, lw=0.9)
    _arrow(ax, 2.7, 2.32, 2.95, 2.32, lw=0.9)
    _arrow(ax, 3.8, 0.8, 4.1, 0.8, lw=0.9)
    p = out_dir / "fig_04_erd.png"
    fig.savefig(p, dpi=300, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)
    paths["fig_04"] = p

    # ---- Fig. 5: Expanding Walk-Forward CV with Embargo H ----
    fig, ax = plt.subplots(figsize=(8.0, 2.55), dpi=300)
    ax.set_xlim(0, 11)
    ax.set_ylim(0, 3.8)
    ax.axis("off")
    ax.text(0.2, 3.45, "Expanding Walk-Forward Splits with Embargo H (Nested Hyperparameter Search strictly on Folds 1-4)", fontsize=8.8, fontweight="bold", color=NAVY)
    for k in range(5):
        y = 2.7 - k * 0.52
        tw = 3.2 + k * 0.9
        ex = 1.1 + tw
        tx = ex + 1.35
        ax.text(0.2, y + 0.16, f"Fold {k + 1}", fontsize=8.0, fontweight="bold", color=INK)
        ax.add_patch(mpatches.Rectangle((1.1, y), tw, 0.34, fc=COBALT, ec="none"))
        ax.add_patch(mpatches.Rectangle((ex, y), 1.25, 0.34, fc=AMBER_BG, ec=AMBER, lw=0.9, hatch="///"))
        ax.add_patch(mpatches.Rectangle((tx, y), 0.95, 0.34, fc=TEAL if k == 4 else COBALT_2, ec="none"))
        ax.text(
            ex + 0.625,
            y + 0.17,
            "Embargo H",
            ha="center",
            va="center",
            fontsize=6.5,
            color=AMBER,
            fontweight="bold",
            bbox={"boxstyle": "round,pad=0.14", "fc": AMBER_BG, "ec": "none", "alpha": 0.94},
            zorder=5,
        )
        lbl = "Fold 5: Untouched Holdout" if k == 4 else "Dev Search (Splits[:-1])"
        ax.text(tx + 1.1, y + 0.17, lbl, va="center", fontsize=7.2, fontweight="bold" if k == 4 else "normal", color=TEAL if k == 4 else SLATE)
    ax.annotate("", xy=(10.5, 0.22), xytext=(1.1, 0.22), arrowprops={"arrowstyle": "-|>", "color": SLATE, "lw": 1.1})
    ax.text(5.8, 0.05, "Chronological As-Of Month-End Axis (Zero Label Overlap Between Train and Test)", ha="center", fontsize=7.3, color=SLATE)
    p = out_dir / "fig_05_walk_forward.png"
    fig.savefig(p, dpi=300, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)
    paths["fig_05"] = p

    # ---- Fig. 6: Application Flow ----
    fig, ax = plt.subplots(figsize=(8.6, 3.5), dpi=300)
    ax.set_xlim(0, 12)
    ax.set_ylim(-0.1, 4.35)
    ax.axis("off")
    _box(ax, 0.25, 2.75, 2.35, 1.15, "Session Start", "Load CDN SPA / Streamlit\nHydrate Cache & Check Stale", fc=NAVY, ec=COBALT, tc="white", subc="#CBD5E1", fs=8.8, subfs=7.3)
    _box(ax, 3.0, 2.75, 2.45, 1.15, "Cache & Edge Gate", "Vercel CDN s-maxage=3600\nStreamlit Data-Version Key", fc=TINT, ec=COBALT, fs=8.8, subfs=7.3)
    _box(ax, 5.85, 2.75, 2.75, 1.15, "Task Dispatch Router", "Explore · Compare · AI\nOptimize · Simulate · Report", fc="#FFFFFF", ec=COBALT, fs=8.8, subfs=7.3)
    _box(ax, 9.0, 2.75, 2.75, 1.15, "Abort & Debounce Guard", "110-140ms Slider Debounce\nAbortController Cancellation", fc=TEAL_BG, ec=TEAL, fs=8.8, subfs=7.3)

    _box(ax, 0.35, 0.35, 2.55, 1.25, "Explore / Compare API", "166 Schemes · Plan Filter\nAligned Curves & Ledger", fc="#FFFFFF", ec=NAVY, fs=8.8, subfs=7.3)
    _box(ax, 3.3, 0.35, 2.65, 1.25, "SLSQP & ERC Solver", "Ledoit-Wolf Cov · Caps\nVectorized 2.5k-10k MC", fc="#FFFFFF", ec=TEAL, fs=8.8, subfs=7.3)
    _box(ax, 6.3, 0.35, 2.65, 1.25, "Grounded AI Copilot", "Intent -> Verified Metrics\nOptional Gemini Flash", fc=AMBER_BG, ec=AMBER, fs=8.8, subfs=7.3)
    _box(ax, 9.3, 0.35, 2.45, 1.25, "SVG Scrub & PDF", "useMemo Path Caching\nA4 ReportLab + Disclosure", fc="#FFFFFF", ec=COBALT, fs=8.8, subfs=7.3)

    _arrow(ax, 2.6, 3.32, 3.0, 3.32)
    _arrow(ax, 5.45, 3.32, 5.85, 3.32)
    _arrow(ax, 8.6, 3.32, 9.0, 3.32)
    for bx in (1.62, 4.62, 7.62, 10.52):
        _arrow(ax, 7.22, 2.75, bx, 1.6, lw=1.05)
    p = out_dir / "fig_06_app_flow.png"
    fig.savefig(p, dpi=300, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)
    paths["fig_06"] = p

    # ---- Fig. 7: End-to-End User Flow ----
    fig, ax = plt.subplots(figsize=(8.6, 4.0), dpi=300)
    ax.set_xlim(0, 12)
    ax.set_ylim(-0.65, 4.6)
    ax.axis("off")
    _box(ax, 0.2, 1.75, 2.05, 1.15, "1. Overview Entry", "Horizon (12m-60m)\nTop Picks · AI Prompt", fc=NAVY, ec=COBALT, tc="white", subc="#CBD5E1", fs=8.6, subfs=7.2)
    _box(ax, 2.65, 2.9, 2.35, 1.0, "2a. Scheme Explorer", "Direct / Regular Toggle\n6M-MAX & NAV Ledger", fc="#FFFFFF", ec=COBALT, fs=8.6, subfs=7.2)
    _box(ax, 2.65, 1.6, 2.35, 1.0, "2b. Peer Comparator", "2-4 Aligned Schemes\nCorrelation & Ratios", fc="#FFFFFF", ec=COBALT, fs=8.6, subfs=7.2)
    _box(ax, 2.65, 0.3, 2.35, 1.0, "2c. SIP Goal Solver", "Inflation CPI Toggle\nStep-Up Schedule", fc="#FFFFFF", ec=TEAL, fs=8.6, subfs=7.2)

    _box(ax, 5.5, 1.75, 2.6, 1.15, "3. Constrained Mix", "Max Sharpe / Risk Parity\nAdjust Bounds Loop", fc=TINT, ec=COBALT, fs=8.6, subfs=7.2)
    _box(ax, 8.55, 1.75, 1.85, 1.15, "4. Stress Cone", "Base / Bull / Bear\nCrash VaR & Odds", fc=TEAL_BG, ec=TEAL, fs=8.6, subfs=7.2)
    _box(ax, 10.75, 1.75, 1.1, 1.15, "5. PDF", "Export\nReport", fc=NAVY, ec=NAVY, tc="white", subc="#CBD5E1", fs=8.6, subfs=7.2)

    _arrow(ax, 2.25, 2.55, 2.65, 3.4)
    _arrow(ax, 2.25, 2.32, 2.65, 2.1)
    _arrow(ax, 2.25, 2.05, 2.65, 0.8)
    _arrow(ax, 5.0, 3.4, 5.5, 2.52)
    _arrow(ax, 5.0, 2.1, 5.5, 2.32)
    _arrow(ax, 5.0, 0.8, 5.5, 2.02)
    _arrow(ax, 8.1, 2.32, 8.55, 2.32)
    _arrow(ax, 10.4, 2.32, 10.75, 2.32)
    _arrow(ax, 9.48, 2.9, 6.8, 2.9, col=AMBER, rad=0.38)
    ax.text(8.14, 3.48, "Loop: tighten cap or adjust bounds", ha="center", va="center", fontsize=7.2, color=AMBER, fontweight="bold", bbox={"boxstyle": "round,pad=0.18", "fc": "white", "ec": AMBER, "lw": 0.6, "alpha": 0.96}, zorder=5)
    _arrow(ax, 9.48, 1.75, 3.85, 0.3, col=TEAL, rad=-0.34)
    ax.text(7.2, -0.08, "Goal odds < target? Re-solve SIP", ha="center", va="center", fontsize=7.2, color=TEAL, fontweight="bold", bbox={"boxstyle": "round,pad=0.18", "fc": "white", "ec": TEAL, "lw": 0.6, "alpha": 0.96}, zorder=5)
    p = out_dir / "fig_07_user_flow.png"
    fig.savefig(p, dpi=300, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)
    paths["fig_07"] = p

    # ---- Fig. 25: Real Empirical Walk-Forward Benchmark & Feature Importances ----
    fig, axes = plt.subplots(1, 3, figsize=(10.5, 3.35), dpi=300)
    horizons = [12, 24, 36, 60]
    comp_map = {
        12: root / "models" / "comparison_h12_v20261205_183349.csv",
        24: root / "models" / "comparison_h24_v20261205_184812.csv",
        36: root / "models" / "comparison_h36_v20261205_190007.csv",
        60: root / "models" / "comparison_h60_v20261205_205955.csv",
    }
    models_to_plot = [
        ("random_forest", "Random Forest", COBALT, "-o"),
        ("hist_gradient_boosting", "HistGB", TEAL, "-s"),
        ("logistic_regression", "Logistic Reg.", AMBER, "-^"),
        ("rank_expense_ratio", "Expense Rank", "#475569", "--d"),
        ("rank_ret_12m", "12m Ret Rank", "#B5453A", ":x"),
    ]
    data_by_h = {h: pd.read_csv(cp).set_index("model") for h, cp in comp_map.items() if cp.exists()}

    ax0, ax1, ax2 = axes
    x_pos = np.arange(len(horizons))
    for mkey, lbl, col, fmt in models_to_plot:
        bacc = [data_by_h[h].loc[mkey, "balanced_acc"] * 100.0 for h in horizons]
        t10 = [data_by_h[h].loc[mkey, "precision_top_decile"] * 100.0 for h in horizons]
        ax0.plot(x_pos, bacc, fmt, label=lbl, color=col, lw=1.6, ms=4.5)
        ax1.plot(x_pos, t10, fmt, label=lbl, color=col, lw=1.6, ms=4.5)

    ax0.axhline(50.0, color=RULE, ls="--", lw=1.0)
    ax0.set_xticks(x_pos, [f"{h}m" for h in horizons], fontsize=8)
    ax0.set_title("A. Walk-Forward Balanced Acc (%)", fontsize=8.8, fontweight="bold", color=NAVY)
    ax0.set_ylim(45, 70)
    ax0.grid(axis="y", color="#E2E8F0", lw=0.6)
    ax0.legend(fontsize=6.5, frameon=False, loc="upper left")

    ax1.axhline(50.0, color=RULE, ls="--", lw=1.0)
    ax1.set_xticks(x_pos, [f"{h}m" for h in horizons], fontsize=8)
    ax1.set_title("B. Top-Decile Precision (%)", fontsize=8.8, fontweight="bold", color=NAVY)
    ax1.set_ylim(40, 74)
    ax1.grid(axis="y", color="#E2E8F0", lw=0.6)

    ch24_path = root / "models" / "champion_h24.json"
    if ch24_path.exists():
        fi = json.loads(ch24_path.read_text(encoding="utf-8")).get("feature_importances", [])[:7]
        names = [d["feature"] for d in reversed(fi)]
        vals = [d["importance"] * 100.0 for d in reversed(fi)]
        ax2.barh(names, vals, color=COBALT, height=0.6)
        ax2.set_title("C. 24m Champion Permutation (pts)", fontsize=8.8, fontweight="bold", color=NAVY)
        ax2.tick_params(axis="both", labelsize=7.3)
        ax2.grid(axis="x", color="#E2E8F0", lw=0.6)

    fig.tight_layout(pad=1.0)
    p = out_dir / "fig_25_empirical_eval.png"
    fig.savefig(p, dpi=300, bbox_inches="tight", pad_inches=0.06)
    plt.close(fig)
    paths["fig_25"] = p

    # ---- Fig. 26: CI/CD, Vercel Cloud Edge & Docker Topology ----
    fig, ax = plt.subplots(figsize=(8.2, 2.9), dpi=300)
    ax.set_xlim(0, 12)
    ax.set_ylim(0, 4.1)
    ax.axis("off")
    _box(ax, 0.15, 1.75, 2.25, 1.15, "Git Push (main)", "Raghunath2604/BLUESTOCK\nmain + .vercelignore", fc="#FFFFFF", ec=NAVY, fs=8.0, subfs=6.3)
    _box(ax, 2.8, 2.5, 2.95, 1.25, "GitHub Actions CI (2 Jobs)", "Job 1: ruff + demo + 37 pytest\nJob 2: npm ci + tsc -b + vite build", fc=TINT, ec=COBALT, fs=8.0, subfs=6.5)
    _box(ax, 2.8, 0.35, 2.95, 1.2, "Vercel Cloud Deploy", "vercel.json (frontend/dist)\napi/index.py + snapshot.json.gz", fc=NAVY, ec=COBALT, tc="white", subc="#CBD5E1", fs=8.0, subfs=6.5)
    _box(ax, 6.25, 2.5, 2.65, 1.25, "Edge CDN + Lambda", "Cache s-maxage=3600\nEnv GEMINI_API_KEY Live AI", fc=TEAL_BG, ec=TEAL, fs=8.0, subfs=6.5)
    _box(ax, 6.25, 0.35, 2.65, 1.2, "Docker & Local Host", "Non-Root bluestock User\nSQLite WAL + MLflow Volume", fc="#FFFFFF", ec=NAVY, fs=8.0, subfs=6.5)
    _box(ax, 9.35, 1.4, 2.45, 1.35, "End-User Clients", "Web 360-1440px UI\n16-Screen Streamlit\nA4 Client Reports", fc=AMBER_BG, ec=AMBER, fs=8.0, subfs=6.5)

    _arrow(ax, 2.4, 2.48, 2.8, 3.1)
    _arrow(ax, 2.4, 2.1, 2.8, 0.95)
    _arrow(ax, 5.75, 3.1, 6.25, 3.1)
    _arrow(ax, 5.75, 0.95, 6.25, 0.95)
    _arrow(ax, 8.9, 3.1, 9.35, 2.25)
    _arrow(ax, 8.9, 0.95, 9.35, 1.9)
    p = out_dir / "fig_26_deploy_topology.png"
    fig.savefig(p, dpi=300, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)
    paths["fig_26"] = p

    # ---- Fig. 27: Phased Roadmap (Jun - Dec 2026) ----
    fig, ax = plt.subplots(figsize=(8.0, 2.7), dpi=300)
    phases = [
        ("Phase 7: Optimization, CDN Edge & Docs v2.1", 24, 3, TEAL),
        ("Phase 6: React 18 + Three.js, Gemini AI & Vercel", 20, 5, COBALT),
        ("Phase 5: Hardening, 37 Tests, Docker & Two-Job CI", 17, 4, NAVY),
        ("Phase 4: 16-Screen Streamlit UI & A4 PDF Export", 14, 4, COBALT_2),
        ("Phase 3: Markowitz/ERC Optimiser & 10k Monte Carlo", 11, 4, TEAL),
        ("Phase 2: Causal Features, Walk-Forward CV & MLflow", 6, 6, COBALT),
        ("Phase 1: Requirements, AMFI/NSE Schema & Q1-Q11", 0, 7, NAVY),
    ]
    for i, (name, start, dur, col) in enumerate(phases):
        ax.barh(i, dur, left=start, height=0.58, color=col)
        ax.text(start + dur + 0.3, i, f"W{start + 1}-W{start + dur}", va="center", fontsize=7.0, color=SLATE)
    ax.set_yticks(range(len(phases)), [x[0] for x in phases], fontsize=7.6)
    ax.set_xlim(0, 30)
    ax.set_xticks([0, 4, 8, 12, 16, 20, 24, 27], ["W1\nJun", "W5", "W9", "W13", "W17", "W21", "W25", "W28\nDec"], fontsize=7.3)
    ax.grid(axis="x", color="#E2E8F0", lw=0.6)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.set_title("Phased Engineering Delivery Timeline (June to December 2026)", fontsize=8.8, fontweight="bold", color=NAVY)
    p = out_dir / "fig_27_project_plan.png"
    fig.savefig(p, dpi=300, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)
    paths["fig_27"] = p

    return paths
