import { Suspense, lazy, useState } from "react";
import { ArrowDownRight, ArrowUpRight, Send, ShieldCheck, Sparkles, TrendingUp } from "lucide-react";
import { motion } from "framer-motion";
import { formatPct, shortenSchemeName } from "../api";
import type { OverviewResponse } from "../types";

const LazyHeroCanvas = lazy(() =>
  import("./HeroCanvas").then((mod) => ({ default: mod.HeroCanvas }))
);

interface HeroSectionProps {
  overview: OverviewResponse | null;
  horizon: number;
  onHorizonChange: (h: number) => void;
  loadingOverview: boolean;
  onAskAi: (question?: string) => void;
  onSelectFund: (fundId: number) => void;
}

const HORIZONS = [12, 24, 36, 60];

export function HeroSection({
  overview,
  horizon,
  onHorizonChange,
  loadingOverview,
  onAskAi,
  onSelectFund,
}: HeroSectionProps) {
  const [quickPrompt, setQuickPrompt] = useState("");
  const modelMeta = overview?.models?.[String(horizon)];
  const topPicks = overview?.top_picks?.slice(0, 4) ?? [];
  const nifty500 = overview?.benchmarks?.find((b) => b.name.toUpperCase().includes("NIFTY 500"))
    ?? overview?.benchmarks?.[0];

  return (
    <section id="hero" className="bs-hero-band">
      <Suspense fallback={null}>
        <LazyHeroCanvas />
      </Suspense>

      <div className="container-max bs-hero-inner">
        <motion.div
          initial={{ opacity: 0, y: 14 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.55 }}
          className="bs-eyebrow bs-eyebrow-dark"
        >
          <Sparkles size={13} />
          <span>AMFI / MFAPI / NSE TRI Walk-Forward Intelligence</span>
        </motion.div>

        <motion.h1
          className="bs-hero-h1"
          initial={{ opacity: 0, y: 18 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.6, delay: 0.06 }}
        >
          Your mutual funds, <span className="font-serif" style={{ fontStyle: "italic", fontWeight: 500 }}>finally</span>{" "}
          understood.
        </motion.h1>

        <motion.p
          className="bs-hero-sub"
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.6, delay: 0.12 }}
        >
          Bluestock connects verified daily AMFI NAV histories, walk-forward ML probabilities,
          explainable drivers, and 2,500-path block-bootstrap stress tests — live via FastAPI &amp; Serverless API.
        </motion.p>

        <motion.div
          initial={{ opacity: 0, y: 14 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.55, delay: 0.18 }}
          style={{ display: "flex", flexWrap: "wrap", alignItems: "center", justifyContent: "center", gap: 12 }}
        >
          <a href="#explorer" className="bs-btn-secondary">
            <span>Inspect Live Funds</span>
            <ArrowDownRight size={15} />
          </a>
          <a
            href="#portfolio"
            className="bs-btn-primary"
            style={{ background: "rgba(11, 24, 62, 0.72)", border: "1px solid rgba(169, 198, 255, 0.4)" }}
          >
            <span>Stress-Test Portfolio</span>
            <ArrowUpRight size={15} />
          </a>

          <div className="bs-horizon-bar" role="group" aria-label="Prediction horizon">
            {HORIZONS.map((h) => {
              const active = h === horizon;
              return (
                <button
                  key={h}
                  type="button"
                  onClick={() => onHorizonChange(h)}
                  className={`bs-horizon-btn ${active ? "active" : ""}`}
                >
                  {active && (
                    <motion.span
                      layoutId="heroHorizonPill"
                      className="bs-horizon-pill-bg"
                      transition={{ type: "spring", stiffness: 360, damping: 28 }}
                    />
                  )}
                  {h}m
                </button>
              );
            })}
          </div>
        </motion.div>

        {/* Inline Responsive AI Copilot Bar */}
        <motion.form
          onSubmit={(e) => {
            e.preventDefault();
            onAskAi(quickPrompt.trim() || "Why does my top pick rank #1 and what are its risks?");
            setQuickPrompt("");
          }}
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.55, delay: 0.22 }}
          className="bs-hero-ai-form"
        >
          <Sparkles size={16} color="#93c5fd" style={{ flexShrink: 0 }} />
          <input
            id="hero-ai-input"
            name="heroAiQuestion"
            type="text"
            value={quickPrompt}
            onChange={(e) => setQuickPrompt(e.target.value)}
            placeholder="Ask Bluestock AI: 'Monthly SIP for ₹1 Cr in 12 yrs?' or 'Crash-test my basket'"
            aria-label="Ask Bluestock AI"
            className="bs-hero-ai-input"
          />
          <button type="submit" className="bs-hero-ai-submit">
            <span>Ask AI</span>
            <Send size={13} />
          </button>
        </motion.form>

        <div className="bs-hero-showcase">
          {/* Left Floating Telemetry Rail */}
          <div className="bs-hero-kpi-rail">
            <motion.div
              className="bs-glass-float-card"
              initial={{ opacity: 0, x: -24 }}
              animate={{ opacity: 1, x: 0 }}
              transition={{ duration: 0.6, delay: 0.22 }}
            >
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 6 }}>
                <span style={{ fontSize: 11.5, fontWeight: 700, color: "var(--cobalt)", textTransform: "uppercase" }}>
                  Top-Decile Hit ({horizon}m)
                </span>
                <TrendingUp size={15} color="#2147b8" />
              </div>
              <div className="font-mono-num" style={{ fontSize: 28, fontWeight: 700, color: "var(--ink)" }}>
                {modelMeta?.metrics.precision_top_decile !== undefined
                  ? formatPct(modelMeta.metrics.precision_top_decile, 1)
                  : "—"}
              </div>
              <div style={{ fontSize: 12, color: "var(--muted)", marginTop: 4 }}>
                Balanced Acc{" "}
                <strong className="font-mono-num" style={{ color: "var(--ink)" }}>
                  {modelMeta ? formatPct(modelMeta.metrics.balanced_acc, 1) : "—"}
                </strong>{" "}
                · AUC{" "}
                <strong className="font-mono-num" style={{ color: "var(--ink)" }}>
                  {modelMeta ? modelMeta.metrics.auc.toFixed(3) : "—"}
                </strong>
              </div>
            </motion.div>

            <motion.div
              className="bs-glass-float-card"
              initial={{ opacity: 0, x: -24 }}
              animate={{ opacity: 1, x: 0 }}
              transition={{ duration: 0.6, delay: 0.3 }}
            >
              <div style={{ fontSize: 11.5, fontWeight: 700, color: "var(--muted)", textTransform: "uppercase", marginBottom: 6 }}>
                Benchmark Anchor
              </div>
              <div style={{ fontWeight: 700, fontSize: 15 }}>
                {nifty500?.name ?? "NIFTY 500"}
              </div>
              <div style={{ display: "flex", gap: 14, marginTop: 8, fontSize: 12.5 }}>
                <div>
                  <div style={{ color: "var(--muted)", fontSize: 11 }}>3Y CAGR</div>
                  <div className="font-mono-num" style={{ fontWeight: 700, color: "var(--gain)" }}>
                    {formatPct(nifty500?.cagr_3y, 1, true)}
                  </div>
                </div>
                <div>
                  <div style={{ color: "var(--muted)", fontSize: 11 }}>5Y Max DD</div>
                  <div className="font-mono-num" style={{ fontWeight: 700, color: "var(--loss)" }}>
                    {formatPct(nifty500?.max_dd_5y, 1)}
                  </div>
                </div>
              </div>
            </motion.div>
          </div>

          {/* Central Live Ranking Showcase Card */}
          <motion.div
            className="bs-hero-terminal-preview"
            initial={{ opacity: 0, y: 26 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.65, delay: 0.16 }}
          >
            <div
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                flexWrap: "wrap",
                gap: 10,
                paddingBottom: 12,
                borderBottom: "1px solid var(--rule)",
                marginBottom: 12,
              }}
            >
              <div>
                <div style={{ fontSize: 11.5, fontWeight: 700, color: "var(--cobalt)", textTransform: "uppercase" }}>
                  Live Model Ranking · {horizon}m Horizon
                </div>
                <div style={{ fontSize: 17, fontWeight: 700, marginTop: 2 }}>
                  Top Walk-Forward Ranked AMFI Growth Schemes
                </div>
              </div>
              <span
                className="bs-pill font-mono-num"
                style={{ background: "var(--cobalt-soft)", color: "var(--cobalt)" }}
              >
                {loadingOverview
                  ? "Refreshing..."
                  : modelMeta?.model_family ?? "Calibrated Ensemble"}
              </span>
            </div>

            {topPicks.length === 0 ? (
              <div style={{ padding: "28px 0", textAlign: "center", color: "var(--muted)", fontSize: 14 }}>
                Fetching live ranked funds from FastAPI backend...
              </div>
            ) : (
              <div className="bs-table-scroll">
                <table className="bs-table">
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>Scheme (Plan)</th>
                      <th>Category</th>
                      <th>Outperform</th>
                      <th>3Y CAGR</th>
                      <th>Sharpe</th>
                    </tr>
                  </thead>
                  <tbody key={horizon}>
                    {topPicks.map((f) => (
                      <tr
                        key={`${horizon}-${f.fund_id}`}
                        className="bs-clickable-row"
                        tabIndex={0}
                        role="button"
                        aria-label={`Inspect ${f.scheme_name} in live Explorer`}
                        onClick={() => onSelectFund(f.fund_id)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" || e.key === " ") {
                            e.preventDefault();
                            onSelectFund(f.fund_id);
                          }
                        }}
                      >
                        <td className="font-mono-num" style={{ fontWeight: 700, color: "var(--cobalt)" }}>
                          {f.rank ?? "—"}
                        </td>
                        <td style={{ fontWeight: 600 }}>
                          <span>{shortenSchemeName(f.scheme_name, 30)}</span>{" "}
                          <span
                            className="bs-pill"
                            style={{
                              marginLeft: 6,
                              background: f.plan === "Direct" ? "#e3f5f1" : "#f1f5fb",
                              color: f.plan === "Direct" ? "#0d826f" : "#475569",
                              fontSize: 10,
                              padding: "1px 6px",
                            }}
                          >
                            {f.plan || "Direct"}
                          </span>
                        </td>
                        <td>
                          <span
                            className="bs-pill"
                            style={{ background: "#f1f5fb", color: "#334155", fontSize: 11 }}
                          >
                            {f.category}
                          </span>
                        </td>
                        <td className="font-mono-num" style={{ fontWeight: 700, color: "var(--gain)" }}>
                          {formatPct(f.prob_outperform, 1)}
                        </td>
                        <td className="font-mono-num">{formatPct(f.ret_3y_ann, 1, true)}</td>
                        <td className="font-mono-num">
                          {f.sharpe_12m !== null && f.sharpe_12m !== undefined ? f.sharpe_12m.toFixed(2) : "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            <div
              style={{
                marginTop: 10,
                paddingTop: 10,
                borderTop: "1px dashed var(--rule)",
                display: "flex",
                justifyContent: "space-between",
                flexWrap: "wrap",
                gap: 8,
                fontSize: 11.5,
                color: "var(--muted)",
              }}
            >
              <span>Historical signal; out-of-sample probabilities include 90% confidence bands.</span>
              <span className="font-mono-num">
                As of {overview?.max_nav_date ?? "—"}
              </span>
            </div>
          </motion.div>

          {/* Right Floating Telemetry Rail */}
          <div className="bs-hero-kpi-rail">
            <motion.div
              className="bs-glass-float-card"
              initial={{ opacity: 0, x: 24 }}
              animate={{ opacity: 1, x: 0 }}
              transition={{ duration: 0.6, delay: 0.24 }}
            >
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 6 }}>
                <span style={{ fontSize: 11.5, fontWeight: 700, color: "var(--gain)", textTransform: "uppercase" }}>
                  Pipeline Integrity
                </span>
                <ShieldCheck size={16} color="#0d826f" />
              </div>
              <div className="font-mono-num" style={{ fontSize: 28, fontWeight: 700 }}>
                {overview ? `${overview.dq.fresh_pct.toFixed(1)}%` : "—"}
              </div>
              <div style={{ fontSize: 12, color: "var(--muted)", marginTop: 4 }}>
                NAV freshness across{" "}
                <strong className="font-mono-num" style={{ color: "var(--ink)" }}>
                  {overview?.dq.active_funds ?? "—"}
                </strong>{" "}
                active funds ({overview?.dq.fk_violations ?? 0} FK violations)
              </div>
            </motion.div>

            <motion.div
              className="bs-glass-float-card"
              initial={{ opacity: 0, x: 24 }}
              animate={{ opacity: 1, x: 0 }}
              transition={{ duration: 0.6, delay: 0.32 }}
            >
              <div style={{ fontSize: 11.5, fontWeight: 700, color: "var(--muted)", textTransform: "uppercase", marginBottom: 6 }}>
                Verified Records
              </div>
              <div className="font-mono-num" style={{ fontSize: 24, fontWeight: 700 }}>
                {overview ? `${Math.round(overview.dq.nav_rows / 1000)}K+` : "—"}
              </div>
              <div style={{ fontSize: 12, color: "var(--muted)", marginTop: 4 }}>
                {overview?.dq.benchmark_rows?.toLocaleString("en-IN") ?? "—"} TRI benchmark rows ·{" "}
                {overview?.dq.held_out_funds ?? 0} holdout funds
              </div>
            </motion.div>
          </div>
        </div>
      </div>
    </section>
  );
}
