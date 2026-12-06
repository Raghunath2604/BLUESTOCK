import { useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { ArrowUpRight, Download, Maximize2, X } from "lucide-react";
import { downloadFundsCsv, formatInr, formatPct, shortenSchemeName } from "../api";
import type {
  FundDetailResponse,
  FundSummary,
  OverviewResponse,
  PortfolioOptimizeResponse,
} from "../types";

interface UpdatedFramesGalleryProps {
  overview: OverviewResponse | null;
  funds: FundSummary[];
  selectedFund: FundSummary | null;
  fundDetail: FundDetailResponse | null;
  portfolio: PortfolioOptimizeResponse | null;
  horizon: number;
}

type FrameGroup = "All" | "Intelligence" | "Portfolio & Risk" | "Governance";

interface ShowcaseFrame {
  id: string;
  num: string;
  title: string;
  group: Exclude<FrameGroup, "All">;
  urlPath: string;
  targetSection: string;
  headlineMetric: string;
  headlineLabel: string;
  subStats: Array<{ label: string; value: string }>;
  summary: string;
}

export function UpdatedFramesGallery({
  overview,
  funds,
  selectedFund,
  fundDetail,
  portfolio,
  horizon,
}: UpdatedFramesGalleryProps) {
  const [groupFilter, setGroupFilter] = useState<FrameGroup>("All");
  const [activeFrame, setActiveFrame] = useState<ShowcaseFrame | null>(null);

  const isLocalHost =
    typeof window !== "undefined" &&
    (window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1");
  const terminalUrl = import.meta.env.VITE_STREAMLIT_URL || (isLocalHost ? "http://localhost:8501" : "");

  const modelMeta = overview?.models?.[String(horizon)];
  const dq = overview?.dq;
  const topPick = overview?.top_picks?.[0];
  const nifty500 =
    overview?.benchmarks?.find((b) => b.name.toUpperCase().includes("NIFTY 500")) ??
    overview?.benchmarks?.[0];
  const macroLatest = overview?.macro_sip?.[overview.macro_sip.length - 1];
  const sim = portfolio?.simulation;
  const sug = portfolio?.metrics.suggested;
  const firstSip = fundDetail?.historical_sip_backtest?.[fundDetail.historical_sip_backtest.length - 1];

  const frames: ShowcaseFrame[] = [
    {
      id: "landing",
      num: "01",
      title: "Platform Entry & Thesis",
      group: "Intelligence",
      urlPath: "/api/overview",
      targetSection: "#hero",
      headlineMetric: dq ? `${dq.active_funds} Funds` : "AMFI Live",
      headlineLabel: "Verified AMFI Growth Universe",
      subStats: [
        { label: "Freshness", value: dq ? `${dq.fresh_pct.toFixed(1)}%` : "—" },
        { label: "Horizon", value: `${horizon}m` },
      ],
      summary:
        "Clear separation of Historical Facts, Model Signals, and Scenario Assumptions over live AMFI/MFAPI data.",
    },
    {
      id: "dashboard",
      num: "02",
      title: "Executive Overview",
      group: "Intelligence",
      urlPath: "/api/overview",
      targetSection: "#hero",
      headlineMetric: nifty500 ? formatPct(nifty500.cagr_3y, 1, true) : "—",
      headlineLabel: `${nifty500?.name ?? "NIFTY 500"} 3Y CAGR`,
      subStats: [
        { label: "Latest NAV", value: overview?.max_nav_date ?? "—" },
        { label: "5Y Max DD", value: nifty500 ? formatPct(nifty500.max_dd_5y, 1) : "—" },
      ],
      summary:
        "Cross-category summary tracking TRI benchmarks, universe coverage, and top walk-forward ranked schemes.",
    },
    {
      id: "explorer",
      num: "03",
      title: "Mutual Fund Explorer",
      group: "Intelligence",
      urlPath: "/api/funds",
      targetSection: "#explorer",
      headlineMetric: dq ? `${dq.total_funds} Total` : "—",
      headlineLabel: "Search, Category & Sharpe Filters",
      subStats: [
        { label: "Top Pick", value: topPick ? shortenSchemeName(topPick.scheme_name, 18) : "—" },
        { label: "Top Hit", value: topPick ? formatPct(topPick.prob_outperform, 0) : "—" },
      ],
      summary:
        "Filter Direct & Regular Growth funds across Large, Flexi, Mid, Small, Hybrid, and ELSS cohorts with zero silent coercion.",
    },
    {
      id: "detail",
      num: "04",
      title: "Scheme Deep-Dive & Risk",
      group: "Intelligence",
      urlPath: "/api/funds/{id}",
      targetSection: "#explorer",
      headlineMetric: fundDetail ? formatPct(fundDetail.risk_summary.ret_3y, 1, true) : "—",
      headlineLabel: `${shortenSchemeName(selectedFund?.scheme_name, 22)} 3Y CAGR`,
      subStats: [
        {
          label: "Sharpe 1Y",
          value: fundDetail?.risk_summary.sharpe_1y != null ? fundDetail.risk_summary.sharpe_1y.toFixed(2) : "—",
        },
        {
          label: "Sortino 1Y",
          value: fundDetail?.risk_summary.sortino_1y != null ? fundDetail.risk_summary.sortino_1y.toFixed(2) : "—",
        },
      ],
      summary:
        "Rebased NAV comparison vs assigned NIFTY TRI benchmark plus Sharpe, Sortino, Calmar, Beta, and CAPM Alpha.",
    },
    {
      id: "predictions",
      num: "05",
      title: "Prediction Center",
      group: "Intelligence",
      urlPath: "/api/overview",
      targetSection: "#hero",
      headlineMetric: modelMeta?.metrics.precision_top_decile != null
        ? formatPct(modelMeta.metrics.precision_top_decile, 1)
        : "—",
      headlineLabel: `${horizon}m Top-Decile Precision`,
      subStats: [
        { label: "Bal Acc", value: modelMeta ? formatPct(modelMeta.metrics.balanced_acc, 1) : "—" },
        { label: "ROC AUC", value: modelMeta ? modelMeta.metrics.auc.toFixed(3) : "—" },
      ],
      summary:
        "Outperformance probabilities calibrated via expanding-window walk-forward validation with 90% empirical CIs.",
    },
    {
      id: "xai",
      num: "06",
      title: "Explainable AI Drivers",
      group: "Intelligence",
      urlPath: "/api/funds/{id}",
      targetSection: "#intelligence",
      headlineMetric: `${fundDetail?.drivers?.length ?? 0} Drivers`,
      headlineLabel: "Feature Impact vs Peer Median",
      subStats: [
        {
          label: "Top Factor",
          value: fundDetail?.drivers?.[0]
            ? `${fundDetail.drivers[0].impact_pts >= 0 ? "+" : ""}${fundDetail.drivers[0].impact_pts.toFixed(1)} pts`
            : "—",
        },
        { label: "Flags", value: `${fundDetail?.explanation.risk_factors?.length ?? 0} alert(s)` },
      ],
      summary:
        "Surfaces exact positive and negative feature drivers shifting each scheme away from cross-sectional medians.",
    },
    {
      id: "benchmarks",
      num: "07",
      title: "6-Model Audit Matrix",
      group: "Governance",
      urlPath: "/api/overview",
      targetSection: "#intelligence",
      headlineMetric: `${modelMeta?.model_comparison?.length ?? 0} Families`,
      headlineLabel: modelMeta?.model_family ?? "Calibrated Champion",
      subStats: [
        {
          label: "ECE",
          value: modelMeta?.metrics.ece != null ? modelMeta.metrics.ece.toFixed(3) : "—",
        },
        { label: "Holdout", value: dq ? `${dq.held_out_funds} funds` : "—" },
      ],
      summary:
        "Side-by-side ROC AUC, PR AUC, ECE, and usefulness verdict against logistic and naive baselines.",
    },
    {
      id: "sip-xirr",
      num: "08",
      title: "Real-NAV SIP Backtester",
      group: "Intelligence",
      urlPath: "/api/funds/{id}",
      targetSection: "#explorer",
      headlineMetric: firstSip ? formatPct(firstSip.xirr, 1, true) : "—",
      headlineLabel: `${firstSip?.horizon_y ?? 3}Y Realized SIP XIRR`,
      subStats: [
        { label: "Invested", value: firstSip ? formatInr(firstSip.invested, true) : "—" },
        { label: "Corpus", value: firstSip ? formatInr(firstSip.current_value, true) : "—" },
      ],
      summary:
        "Simulates historical unit purchases on actual monthly AMFI NAV dates and solves exact Newton-Raphson XIRR.",
    },
    {
      id: "optimizer",
      num: "09",
      title: "SLSQP Portfolio Optimizer",
      group: "Portfolio & Risk",
      urlPath: "/api/portfolio/optimize",
      targetSection: "#portfolio",
      headlineMetric: sug ? formatPct(sug.ret, 1, true) : "—",
      headlineLabel: "Expected Annualized Return",
      subStats: [
        { label: "Vol (Ann)", value: sug ? formatPct(sug.vol, 1) : "—" },
        { label: "Sharpe", value: sug ? sug.sharpe.toFixed(2) : "—" },
      ],
      summary:
        "Ledoit-Wolf covariance shrinkage paired with Max Sharpe, Min Variance, Risk Parity, and Inverse Vol constraints.",
    },
    {
      id: "diversification",
      num: "10",
      title: "Concentration & TER Lens",
      group: "Portfolio & Risk",
      urlPath: "/api/portfolio/optimize",
      targetSection: "#portfolio",
      headlineMetric: portfolio ? `Eff N ${portfolio.diversification.effective_n.toFixed(2)}` : "—",
      headlineLabel: `Grade ${portfolio?.explanation.diversification_summary.grade ?? "—"} Diversification`,
      subStats: [
        {
          label: "Weighted TER",
          value: portfolio?.cost_analysis.target_ter_pct != null ? `${portfolio.cost_analysis.target_ter_pct.toFixed(2)}%` : "—",
        },
        {
          label: "Div Ratio",
          value: portfolio ? portfolio.diversification.diversification_ratio.toFixed(2) : "—",
        },
      ],
      summary:
        "Audits Herfindahl concentration, weight vs risk-share parity, pairwise correlations, and one-way turnover cost.",
    },
    {
      id: "montecarlo",
      num: "11",
      title: "2,500-Path Monte Carlo",
      group: "Portfolio & Risk",
      urlPath: "/api/portfolio/optimize",
      targetSection: "#portfolio",
      headlineMetric: sim ? formatInr(sim.terminal_median, true) : "—",
      headlineLabel: "5Y Median Simulated Corpus",
      subStats: [
        { label: "Goal Odds", value: sim ? formatPct(sim.prob_goal, 1) : "—" },
        { label: "VaR 95%", value: sim ? formatInr(sim.var95, true) : "—" },
      ],
      summary:
        "Preserves serial crash clustering via block bootstrap across Base, Bull, Bear, and Crash regimes.",
    },
    {
      id: "stress",
      num: "12",
      title: "Historical Shock Stress",
      group: "Portfolio & Risk",
      urlPath: "/api/portfolio/optimize",
      targetSection: "#portfolio",
      headlineMetric: sim ? formatPct(sim.max_dd_p95, 1) : "—",
      headlineLabel: "95th-Pctile Peak Drawdown",
      subStats: [
        { label: "CVaR 95%", value: sim ? formatInr(sim.cvar95, true) : "—" },
        { label: "Overlap", value: portfolio ? `${portfolio.n_obs_months}m` : "—" },
      ],
      summary:
        "Evaluates portfolio drawdown behavior during 2020 COVID liquidity shocks, 2022 rate hikes, and synthetic stress.",
    },
    {
      id: "sip-planner",
      num: "13",
      title: "Goal Step-Up SIP Planner",
      group: "Portfolio & Risk",
      urlPath: "/api/sip/plan",
      targetSection: "#sip-planner",
      headlineMetric: "CPI Real",
      headlineLabel: "Inflation-Adjusted Corpus Solver",
      subStats: [
        { label: "Modes", value: "Flat / Step-up" },
        { label: "API", value: "/api/sip/plan" },
      ],
      summary:
        "Computes exact starting SIP required in today's purchasing power with configurable step-up and lump-sum headstart.",
    },
    {
      id: "macro-sip",
      num: "14",
      title: "AMFI Macro SIP Flows",
      group: "Governance",
      urlPath: "/api/overview",
      targetSection: "#intelligence",
      headlineMetric: macroLatest ? `₹${macroLatest.sip_inflow_crore.toLocaleString("en-IN")} Cr` : "—",
      headlineLabel: macroLatest ? `Official ${macroLatest.month} Inflow` : "Macro Flow Tracker",
      subStats: [
        {
          label: "YoY Growth",
          value: macroLatest?.yoy_growth_pct != null ? `+${macroLatest.yoy_growth_pct.toFixed(1)}%` : "—",
        },
        { label: "Series", value: dq ? `${dq.macro_sip_months} mos` : "—" },
      ],
      summary:
        "Tracks official AMFI retail SIP inflows, active accounts, and industry AUM across market cycles.",
    },
    {
      id: "dq-monitor",
      num: "15",
      title: "Q1–Q11 Data Quality Gate",
      group: "Governance",
      urlPath: "/api/health",
      targetSection: "#intelligence",
      headlineMetric: dq ? `${dq.nav_rows.toLocaleString("en-IN")}` : "—",
      headlineLabel: "Verified Daily NAV Rows",
      subStats: [
        { label: "FK Checks", value: dq ? `${dq.fk_violations} err` : "—" },
        { label: "Rejects", value: dq ? `${dq.rejects_total}` : "—" },
      ],
      summary:
        "Automated ingestion firewall enforcing foreign-key checks, extreme NAV jump quarantine, and stale-fund alerts.",
    },
    {
      id: "reports",
      num: "16",
      title: "Peer Comparator & Export",
      group: "Governance",
      urlPath: "/api/compare",
      targetSection: "#compare",
      headlineMetric: "SQLite WAL",
      headlineLabel: "Transparent Audit & Downloads",
      subStats: [
        { label: "Export", value: "CSV / JSON" },
        { label: "Runtime", value: "FastAPI + UI" },
      ],
      summary:
        "Downloadable CSV analytics, mathematical methodology disclosure, and zero-key reproducible CLI architecture.",
    },
  ];

  const groups: FrameGroup[] = ["All", "Intelligence", "Portfolio & Risk", "Governance"];
  const visibleFrames =
    groupFilter === "All" ? frames : frames.filter((f) => f.group === groupFilter);

  return (
    <section id="frames" className="bs-section" style={{ background: "#ffffff" }}>
      <div className="container-max">
        <div className="bs-section-header" style={{ marginBottom: 28 }}>
          <span className="bs-eyebrow bs-eyebrow-light">
            Updated Project Frames · 16 Live Screens
          </span>
          <h2 className="bs-section-h2">
            Every screen updated with{" "}
            <span className="font-serif" style={{ fontStyle: "italic", fontWeight: 500, color: "var(--cobalt)" }}>
              real backend telemetry.
            </span>
          </h2>
          <p className="bs-section-lead">
            Explore the complete 16-frame Bluestock platform board — every card displays live
            metrics computed from live API &amp; AMFI feeds. Click any screen to inspect it or jump straight in.
          </p>
        </div>

        {/* Category Filter Bar */}
        <div style={{ display: "flex", justifyContent: "center", flexWrap: "wrap", gap: 8, marginBottom: 28 }}>
          {groups.map((grp) => {
            const active = grp === groupFilter;
            return (
              <button
                key={grp}
                type="button"
                onClick={() => setGroupFilter(grp)}
                style={{
                  border: `1px solid ${active ? "var(--cobalt)" : "var(--rule)"}`,
                  background: active ? "var(--cobalt)" : "#f8faff",
                  color: active ? "#ffffff" : "var(--ink)",
                  borderRadius: 999,
                  padding: "7px 15px",
                  fontSize: 12.5,
                  fontWeight: 600,
                  cursor: "pointer",
                }}
              >
                {grp === "All" ? "All 16 Frames" : grp}
              </button>
            );
          })}
        </div>

        {/* 16-Frame Showcase Grid */}
        <div className="bs-frames-grid-4">
          {visibleFrames.map((frame) => (
            <button
              key={frame.id}
              type="button"
              onClick={() => setActiveFrame(frame)}
              className="bs-frame-card"
            >
              <div className="bs-frame-browser-bar">
                <div className="bs-frame-dots">
                  <span />
                  <span />
                  <span />
                </div>
                <span className="font-mono-num" style={{ fontSize: 10, color: "rgba(255,255,255,0.72)" }}>
                  {frame.num} · {frame.urlPath}
                </span>
                <Maximize2 size={11} color="rgba(255,255,255,0.65)" />
              </div>

              <div style={{ padding: "14px 15px 16px 15px", flex: 1, display: "flex", flexDirection: "column", justifyContent: "space-between", gap: 10 }}>
                <div>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6, marginBottom: 6 }}>
                    <span
                      className="bs-pill"
                      style={{
                        background:
                          frame.group === "Intelligence"
                            ? "#eef3ff"
                            : frame.group === "Portfolio & Risk"
                            ? "#e3f5f1"
                            : "#f1f5f9",
                        color:
                          frame.group === "Intelligence"
                            ? "var(--cobalt)"
                            : frame.group === "Portfolio & Risk"
                            ? "var(--gain)"
                            : "#334155",
                        fontSize: 10.5,
                      }}
                    >
                      {frame.group}
                    </span>
                  </div>

                  <div style={{ fontSize: 14.5, fontWeight: 700, color: "var(--ink)", marginBottom: 8 }}>
                    {frame.num}. {frame.title}
                  </div>

                  <div
                    style={{
                      background: "#f7f9fe",
                      border: "1px solid #e4ebf8",
                      borderRadius: 10,
                      padding: "10px 11px",
                    }}
                  >
                    <div className="font-mono-num" style={{ fontSize: 18, fontWeight: 700, color: "var(--cobalt)" }}>
                      {frame.headlineMetric}
                    </div>
                    <div style={{ fontSize: 11, color: "var(--muted)", marginTop: 2 }}>
                      {frame.headlineLabel}
                    </div>
                  </div>
                </div>

                <div
                  style={{
                    display: "grid",
                    gridTemplateColumns: "1fr 1fr",
                    gap: 6,
                    paddingTop: 8,
                    borderTop: "1px dashed var(--rule)",
                    fontSize: 11,
                  }}
                >
                  {frame.subStats.map((st) => (
                    <div key={st.label}>
                      <div style={{ color: "var(--muted)", fontSize: 10 }}>{st.label}</div>
                      <div className="font-mono-num" style={{ fontWeight: 600, color: "var(--ink)" }}>
                        {st.value}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </button>
          ))}
        </div>
      </div>

      {/* Interactive Enlarged Frame Modal */}
      <AnimatePresence>
        {activeFrame && (
          <motion.div
            className="bs-modal-backdrop"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={() => setActiveFrame(null)}
          >
            <motion.div
              className="bs-modal-card"
              initial={{ opacity: 0, scale: 0.94, y: 14 }}
              animate={{ opacity: 1, scale: 1, y: 0 }}
              exit={{ opacity: 0, scale: 0.96, y: 10 }}
              transition={{ duration: 0.22 }}
              onClick={(e) => e.stopPropagation()}
            >
              <div
                style={{
                  background: "#071129",
                  color: "#ffffff",
                  padding: "16px 22px",
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                }}
              >
                <div>
                  <div className="font-mono-num" style={{ fontSize: 11.5, color: "#93b4ff" }}>
                    FRAME {activeFrame.num} · Live API {activeFrame.urlPath}
                  </div>
                  <h3 style={{ margin: "3px 0 0 0", fontSize: 20, fontWeight: 700 }}>
                    {activeFrame.title}
                  </h3>
                </div>
                <button
                  type="button"
                  aria-label="Close frame preview"
                  onClick={() => setActiveFrame(null)}
                  style={{
                    border: "1px solid rgba(255,255,255,0.24)",
                    background: "rgba(255,255,255,0.1)",
                    color: "#ffffff",
                    borderRadius: 999,
                    width: 34,
                    height: 34,
                    display: "inline-flex",
                    alignItems: "center",
                    justifyContent: "center",
                    cursor: "pointer",
                  }}
                >
                  <X size={16} />
                </button>
              </div>

              <div style={{ padding: 24 }}>
                <div
                  style={{
                    background: "#f5f8ff",
                    border: "1px solid #d8e2f8",
                    borderRadius: 16,
                    padding: 20,
                    marginBottom: 18,
                  }}
                >
                  <div style={{ fontSize: 12, color: "var(--muted)", marginBottom: 4 }}>
                    {activeFrame.headlineLabel}
                  </div>
                  <div className="font-mono-num" style={{ fontSize: 32, fontWeight: 700, color: "var(--cobalt)" }}>
                    {activeFrame.headlineMetric}
                  </div>

                  <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12, marginTop: 16 }}>
                    {activeFrame.subStats.map((st) => (
                      <div key={st.label} className="bs-mini-metric">
                        <div style={{ fontSize: 11.5, color: "var(--muted)" }}>{st.label}</div>
                        <div className="font-mono-num" style={{ fontSize: 16, fontWeight: 700 }}>
                          {st.value}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>

                <p style={{ margin: "0 0 20px 0", fontSize: 15, lineHeight: 1.6, color: "#334155" }}>
                  {activeFrame.summary}
                </p>

                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 12 }}>
                  <span style={{ fontSize: 12, color: "var(--muted)" }}>
                    Powered by live Bluestock API &amp; AMFI telemetry.
                  </span>
                  <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                    <a
                      href={activeFrame.targetSection}
                      onClick={() => setActiveFrame(null)}
                      className="bs-btn-secondary"
                      style={{ borderColor: "var(--rule)" }}
                    >
                      <span>Jump to Live Workbench</span>
                    </a>
                    <button
                      type="button"
                      onClick={() => downloadFundsCsv(funds, horizon)}
                      className="bs-btn-secondary"
                      style={{ borderColor: "var(--rule)" }}
                    >
                      <Download size={14} />
                      <span>Export Universe CSV</span>
                    </button>
                    {terminalUrl && (
                      <a
                        href={terminalUrl}
                        target="_blank"
                        rel="noreferrer"
                        className="bs-btn-primary"
                      >
                        <span>Open 16-Screen Terminal</span>
                        <ArrowUpRight size={15} />
                      </a>
                    )}
                  </div>
                </div>
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </section>
  );
}
