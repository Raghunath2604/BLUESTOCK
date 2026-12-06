import { motion } from "framer-motion";
import { Plus, ShieldAlert, Smartphone, Sparkles, Tablet, X } from "lucide-react";
import { formatInr, formatPct, shortenSchemeName } from "../api";
import type { FundSummary, PortfolioOptimizeResponse } from "../types";
import { MonteCarloFanSvg } from "./SvgCharts";

interface OptimizerAndMobileSectionProps {
  funds: FundSummary[];
  portfolioIds: number[];
  onPortfolioIdsChange: (ids: number[]) => void;
  objective: string;
  onObjectiveChange: (obj: string) => void;
  scenario: string;
  onScenarioChange: (sc: string) => void;
  stepUp: number;
  onStepUpChange: (val: number) => void;
  monthlySip: number;
  onMonthlySipChange: (val: number) => void;
  goal: number;
  onGoalChange: (val: number) => void;
  portfolio: PortfolioOptimizeResponse | null;
  loadingPortfolio: boolean;
  onAskAiPortfolio: () => void;
  onInspectFund?: (fundId: number) => void;
}

const OBJECTIVES = [
  { id: "max_sharpe", label: "Max Sharpe" },
  { id: "min_variance", label: "Min Variance" },
  { id: "risk_parity", label: "Risk Parity" },
  { id: "inverse_volatility", label: "Inverse Vol" },
];

const SCENARIOS = [
  { id: "base", label: "Base" },
  { id: "bull", label: "Bull" },
  { id: "bear", label: "Bear" },
  { id: "crash", label: "Crash" },
];

export function OptimizerAndMobileSection({
  funds,
  portfolioIds,
  onPortfolioIdsChange,
  objective,
  onObjectiveChange,
  scenario,
  onScenarioChange,
  stepUp,
  onStepUpChange,
  monthlySip,
  onMonthlySipChange,
  goal,
  onGoalChange,
  portfolio,
  loadingPortfolio,
  onAskAiPortfolio,
  onInspectFund,
}: OptimizerAndMobileSectionProps) {
  const sug = portfolio?.metrics.suggested;
  const rp = portfolio?.metrics.risk_parity;
  const eq = portfolio?.metrics.equal_weight;
  const sim = portfolio?.simulation;
  const div = portfolio?.diversification;
  const cost = portfolio?.cost_analysis;

  const availableToAdd = funds.filter((f) => !portfolioIds.includes(f.fund_id) && !f.short_history);

  const handleAddScheme = (idStr: string) => {
    const id = Number(idStr);
    if (!id || portfolioIds.includes(id) || portfolioIds.length >= 6) return;
    onPortfolioIdsChange([...portfolioIds, id]);
  };

  const handleRemoveScheme = (id: number) => {
    if (portfolioIds.length <= 2) return;
    onPortfolioIdsChange(portfolioIds.filter((x) => x !== id));
  };

  return (
    <section id="portfolio" className="bs-dark-band">
      <div className="bs-watermark" aria-hidden="true">
        bluestock
      </div>

      <div className="container-max" style={{ position: "relative", zIndex: 2 }}>
        <div className="bs-section-header" style={{ color: "#ffffff", marginBottom: 34 }}>
          <span className="bs-eyebrow bs-eyebrow-dark">
            SLSQP Portfolio Optimizer &amp; 2,500-Path Stress Engine
          </span>
          <h2 className="bs-section-h2" style={{ color: "#ffffff" }}>
            Optimize constraints. <br />
            <span className="font-serif" style={{ fontStyle: "italic", fontWeight: 500 }}>
              Survive market shocks.
            </span>
          </h2>
          <p className="bs-section-lead" style={{ color: "rgba(226, 236, 255, 0.8)" }}>
            Ledoit-Wolf covariance shrinkage meets SLSQP category-capped allocation and
            block-bootstrap Monte Carlo stress testing across Base, Bull, Bear, and Crash
            regimes.
          </p>
        </div>

        {/* Interactive Custom Basket Selector */}
        <div className="bs-basket-bar">
          <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8 }}>
            <span style={{ fontSize: 12, fontWeight: 700, color: "#93c5fd", marginRight: 4 }}>
              Basket ({portfolioIds.length}/6):
            </span>
            {portfolioIds.map((fid) => {
              const f = funds.find((x) => x.fund_id === fid);
              return (
                <span key={fid} className="bs-basket-chip">
                  <span>{shortenSchemeName(f?.scheme_name ?? `Scheme #${fid}`, 24)}</span>
                  {portfolioIds.length > 2 && (
                    <button
                      type="button"
                      onClick={() => handleRemoveScheme(fid)}
                      aria-label={`Remove ${f?.scheme_name ?? fid} from basket`}
                      style={{
                        border: "none",
                        background: "transparent",
                        color: "rgba(255,255,255,0.75)",
                        cursor: "pointer",
                        padding: 0,
                        display: "inline-flex",
                      }}
                    >
                      <X size={13} />
                    </button>
                  )}
                </span>
              );
            })}
          </div>

          <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8, maxWidth: "100%", minWidth: 0 }}>
            {portfolioIds.length < 6 && availableToAdd.length > 0 && (
              <div style={{ display: "inline-flex", alignItems: "center", gap: 6, maxWidth: "100%", minWidth: 0 }}>
                <Plus size={14} color="#93c5fd" style={{ flexShrink: 0 }} />
                <select
                  id="portfolio-add-select"
                  name="portfolioAddScheme"
                  aria-label="Add scheme to portfolio basket"
                  value=""
                  onChange={(e) => handleAddScheme(e.target.value)}
                  className="bs-input"
                  style={{ width: "min(235px, 100%)", maxWidth: "100%", minWidth: 0, fontSize: 12, padding: "6px 10px" }}
                >
                  <option value="">+ Add scheme to mix</option>
                  {availableToAdd.map((f) => (
                    <option key={f.fund_id} value={f.fund_id}>
                      #{f.rank ?? "—"} {shortenSchemeName(f.scheme_name, 24)} [{f.plan || "Direct"}] ({f.category})
                    </option>
                  ))}
                </select>
              </div>
            )}

            <select
              id="portfolio-goal-select"
              name="portfolioGoal"
              aria-label="Portfolio simulation goal"
              value={goal}
              onChange={(e) => onGoalChange(Number(e.target.value))}
              className="bs-input"
              style={{ width: "auto", fontSize: 12, padding: "6px 10px" }}
            >
              <option value={1000000}>Goal: ₹10 L</option>
              <option value={2000000}>Goal: ₹20 L</option>
              <option value={5000000}>Goal: ₹50 L</option>
              <option value={10000000}>Goal: ₹1 Cr</option>
            </select>

            <button
              type="button"
              onClick={onAskAiPortfolio}
              className="bs-pill"
              style={{
                border: "1px solid rgba(169, 198, 255, 0.45)",
                background: "rgba(33, 71, 184, 0.55)",
                color: "#ffffff",
                padding: "7px 12px",
                cursor: "pointer",
              }}
            >
              <Sparkles size={12} /> Ask AI About Basket
            </button>
          </div>
        </div>

        {/* Interactive Strategy & Stress Controls */}
        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            justifyContent: "center",
            gap: 12,
            marginBottom: 28,
          }}
        >
          <div className="bs-tab-group" role="group" aria-label="Optimization objective">
            {OBJECTIVES.map((obj) => {
              const active = objective === obj.id;
              return (
                <button
                  key={obj.id}
                  type="button"
                  onClick={() => onObjectiveChange(obj.id)}
                  className={`bs-tab-btn ${active ? "active" : ""}`}
                >
                  {active && (
                    <motion.span
                      layoutId="optObjectivePill"
                      className="bs-tab-bg"
                      transition={{ type: "spring", stiffness: 360, damping: 28 }}
                    />
                  )}
                  {obj.label}
                </button>
              );
            })}
          </div>

          <div className="bs-tab-group" role="group" aria-label="Monte Carlo scenario">
            {SCENARIOS.map((sc) => {
              const active = scenario === sc.id;
              return (
                <button
                  key={sc.id}
                  type="button"
                  onClick={() => onScenarioChange(sc.id)}
                  className={`bs-tab-btn ${active ? "active" : ""}`}
                >
                  {active && (
                    <motion.span
                      layoutId="mcScenarioPill"
                      className="bs-tab-bg"
                      transition={{ type: "spring", stiffness: 360, damping: 28 }}
                    />
                  )}
                  {sc.label}
                </button>
              );
            })}
          </div>

          <div className="bs-tab-group" role="group" aria-label="Monthly SIP amount">
            {[10000, 25000, 50000].map((val) => {
              const active = monthlySip === val;
              return (
                <button
                  key={val}
                  type="button"
                  onClick={() => onMonthlySipChange(val)}
                  className={`bs-tab-btn ${active ? "active" : ""}`}
                >
                  {active && (
                    <motion.span
                      layoutId="mcSipPill"
                      className="bs-tab-bg"
                      transition={{ type: "spring", stiffness: 360, damping: 28 }}
                    />
                  )}
                  ₹{val / 1000}k/mo
                </button>
              );
            })}
          </div>

          <div className="bs-tab-group" role="group" aria-label="Annual SIP step-up">
            {[0, 0.1].map((su) => {
              const active = Math.abs(stepUp - su) < 0.01;
              return (
                <button
                  key={su}
                  type="button"
                  onClick={() => onStepUpChange(su)}
                  className={`bs-tab-btn ${active ? "active" : ""}`}
                >
                  {active && (
                    <motion.span
                      layoutId="mcStepUpPill"
                      className="bs-tab-bg"
                      transition={{ type: "spring", stiffness: 360, damping: 28 }}
                    />
                  )}
                  {su === 0 ? "Flat SIP" : "10% Step-up"}
                </button>
              );
            })}
          </div>
        </div>

        {/* Tablet + Mobile Device Showcase Pair */}
        <div className="bs-device-pair">
          {/* Left: Tablet Optimizer Matrix & Stress Tests */}
          <motion.div
            className="bs-tablet-frame"
            initial={{ opacity: 0, y: 24 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            transition={{ duration: 0.55 }}
          >
            <div className="bs-tablet-screen">
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  flexWrap: "wrap",
                  gap: 8,
                  paddingBottom: 12,
                  borderBottom: "1px solid var(--rule)",
                  marginBottom: 14,
                }}
              >
                <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                  <Tablet size={16} color="#2147b8" />
                  <strong style={{ fontSize: 15 }}>Portfolio Optimizer Matrix</strong>
                  <span className="bs-pill" style={{ background: "#eef3ff", color: "var(--cobalt)" }}>
                    Grade {portfolio?.explanation.diversification_summary.grade ?? "—"} ·{" "}
                    {portfolio?.n_obs_months ?? "—"}m overlap
                  </span>
                </div>
                <span className="font-mono-num" style={{ fontSize: 12, color: "var(--muted)" }}>
                  {loadingPortfolio
                    ? "Solving SLSQP..."
                    : `Effective N = ${div ? div.effective_n.toFixed(2) : "—"}`}
                </span>
              </div>

              {/* Suggested vs Baselines */}
              <div className="bs-metric-grid-4" style={{ marginBottom: 14 }}>
                {[
                  { label: "Suggested Return", val: formatPct(sug?.ret, 1, true), sub: `RP ${formatPct(rp?.ret, 1)} | EW ${formatPct(eq?.ret, 1)}` },
                  { label: "Volatility (Ann)", val: formatPct(sug?.vol, 1), sub: `Div Ratio ${div ? div.diversification_ratio.toFixed(2) : "—"}` },
                  { label: "Sharpe Ratio", val: sug ? sug.sharpe.toFixed(2) : "—", sub: `EW Sharpe ${eq ? eq.sharpe.toFixed(2) : "—"}` },
                  { label: "Weighted TER", val: cost?.target_ter_pct != null ? `${cost.target_ter_pct.toFixed(2)}%` : "—", sub: `Turnover ${formatPct(cost?.one_way_turnover, 0)}` },
                ].map((k) => (
                  <div key={k.label} className="bs-mini-metric">
                    <div style={{ fontSize: 11, color: "var(--muted)" }}>{k.label}</div>
                    <div className="font-mono-num" style={{ fontSize: 16.5, fontWeight: 700, marginTop: 2 }}>
                      {k.val}
                    </div>
                    <div className="font-mono-num" style={{ fontSize: 10.5, color: "var(--muted)", marginTop: 3 }}>
                      {k.sub}
                    </div>
                  </div>
                ))}
              </div>

              {/* Weight vs Risk Contribution Bars */}
              <div style={{ fontSize: 12.5, fontWeight: 700, marginBottom: 8 }}>
                Allocation Weight vs Risk Contribution Share
              </div>
              <div style={{ display: "flex", flexDirection: "column", gap: 9, marginBottom: 16 }}>
                {(portfolio?.allocations ?? []).map((alloc) => (
                  <div key={alloc.fund_id}>
                    <div
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        fontSize: 12,
                        marginBottom: 4,
                      }}
                    >
                      <button
                        type="button"
                        onClick={() => onInspectFund?.(alloc.fund_id)}
                        className="bs-inline-link-btn"
                        style={{ fontWeight: 600 }}
                        title="Open scheme inside Fund Explorer"
                      >
                        {shortenSchemeName(alloc.scheme_name, 30)}{" "}
                        <span style={{ color: "var(--muted)", fontWeight: 400 }}>
                          ({alloc.plan ? `${alloc.plan} · ` : ""}{alloc.category})
                        </span>
                      </button>
                      <span className="font-mono-num">
                        <strong>{formatPct(alloc.weight, 1)}</strong> wt ·{" "}
                        <span style={{ color: "var(--muted)" }}>{formatPct(alloc.risk_share, 1)} risk</span>
                      </span>
                    </div>
                    <div
                      style={{
                        height: 8,
                        background: "#e7edf9",
                        borderRadius: 999,
                        overflow: "hidden",
                        position: "relative",
                      }}
                    >
                      <div
                        style={{
                          width: `${Math.min(alloc.weight * 100, 100)}%`,
                          height: "100%",
                          background: "linear-gradient(90deg, #2147b8 0%, #3b82f6 100%)",
                          borderRadius: 999,
                        }}
                      />
                    </div>
                  </div>
                ))}
              </div>

              {/* Stress Tests Table */}
              <div style={{ fontSize: 12.5, fontWeight: 700, marginBottom: 6 }}>
                Historical &amp; Beta-Implied Regime Stress Tests
              </div>
              <div className="bs-table-scroll">
                <table className="bs-table" style={{ fontSize: 12 }}>
                  <thead>
                    <tr>
                      <th>Shock Regime</th>
                      <th>Type</th>
                      <th>Est. Portfolio Impact</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(portfolio?.explanation.stress_tests ?? []).slice(0, 4).map((st) => (
                      <tr key={st.regime}>
                        <td style={{ fontWeight: 600 }}>{st.regime}</td>
                        <td style={{ color: "var(--muted)" }}>{st.kind}</td>
                        <td
                          className="font-mono-num"
                          style={{
                            fontWeight: 700,
                            color: st.estimated_return >= 0 ? "var(--gain)" : "var(--loss)",
                          }}
                        >
                          {formatPct(st.estimated_return, 1, true)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {(portfolio?.explanation.weaknesses ?? []).length > 0 && (
                <div
                  style={{
                    marginTop: 12,
                    background: "#fffaf0",
                    border: "1px solid #f4dfb6",
                    borderRadius: 11,
                    padding: "9px 11px",
                    fontSize: 11.5,
                    color: "#7c5113",
                    display: "flex",
                    gap: 8,
                    alignItems: "flex-start",
                  }}
                >
                  <ShieldAlert size={14} style={{ flexShrink: 0, marginTop: 2 }} />
                  <div>
                    <strong>{portfolio!.explanation.weaknesses[0].issue}:</strong>{" "}
                    {portfolio!.explanation.weaknesses[0].detail}
                  </div>
                </div>
              )}
            </div>
          </motion.div>

          {/* Right: Mobile Notched 2,500-Path Monte Carlo Cone */}
          <motion.div
            className="bs-phone-frame"
            initial={{ opacity: 0, y: 30 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            transition={{ duration: 0.6, delay: 0.1 }}
          >
            <div className="bs-phone-notch" />
            <div className="bs-phone-screen">
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  marginBottom: 10,
                }}
              >
                <span style={{ display: "inline-flex", alignItems: "center", gap: 5, fontSize: 11.5, fontWeight: 700, color: "var(--cobalt)" }}>
                  <Smartphone size={13} /> 5Y Stress Cone
                </span>
                <span
                  className="bs-pill font-mono-num"
                  style={{
                    background: scenario === "crash" ? "var(--loss-bg)" : "#eef3ff",
                    color: scenario === "crash" ? "var(--loss)" : "var(--cobalt)",
                    fontSize: 10.5,
                    textTransform: "uppercase",
                  }}
                >
                  {scenario}
                </span>
              </div>

              <div style={{ fontSize: 11, color: "var(--muted)" }}>
                Median Terminal Corpus ({sim?.used_method ?? "Block Bootstrap"})
              </div>
              <div className="font-mono-num" style={{ fontSize: 27, fontWeight: 700, color: "var(--ink)" }}>
                {sim ? formatInr(sim.terminal_median, true) : "—"}
              </div>
              <div style={{ fontSize: 11.5, color: "var(--muted)", marginBottom: 10 }}>
                Real CPI-Adjusted:{" "}
                <strong className="font-mono-num" style={{ color: "var(--gain)" }}>
                  {sim ? formatInr(sim.real_terminal_median, true) : "—"}
                </strong>{" "}
                · Invested{" "}
                <strong className="font-mono-num">
                  {sim ? formatInr(sim.invested_total, true) : "—"}
                </strong>
              </div>

              {sim && (
                <MonteCarloFanSvg
                  months={sim.curve_months}
                  p5={sim.p5}
                  p25={sim.p25}
                  p50={sim.p50}
                  p75={sim.p75}
                  p95={sim.p95}
                  invested={sim.invested_curve}
                />
              )}

              <div
                style={{
                  display: "grid",
                  gridTemplateColumns: "1fr 1fr",
                  gap: 8,
                  marginTop: 12,
                }}
              >
                <div className="bs-mini-metric" style={{ padding: "8px 10px", background: "#f8faff" }}>
                  <div style={{ fontSize: 10.5, color: "var(--muted)" }}>
                    Goal Odds ({formatInr(goal, true)})
                  </div>
                  <div className="font-mono-num" style={{ fontSize: 14.5, fontWeight: 700, color: "var(--gain)" }}>
                    {sim ? formatPct(sim.prob_goal, 1) : "—"}
                  </div>
                </div>
                <div className="bs-mini-metric" style={{ padding: "8px 10px", background: "#f8faff" }}>
                  <div style={{ fontSize: 10.5, color: "var(--muted)" }}>95% Worst DD</div>
                  <div className="font-mono-num" style={{ fontSize: 14.5, fontWeight: 700, color: "var(--loss)" }}>
                    {sim ? formatPct(sim.max_dd_p95, 1) : "—"}
                  </div>
                </div>
                <div className="bs-mini-metric" style={{ padding: "8px 10px", background: "#f8faff" }}>
                  <div style={{ fontSize: 10.5, color: "var(--muted)" }}>5th Pctile Corpus</div>
                  <div className="font-mono-num" style={{ fontSize: 13.5, fontWeight: 700 }}>
                    {sim && sim.p5.length ? formatInr(sim.p5[sim.p5.length - 1], true) : "—"}
                  </div>
                </div>
                <div className="bs-mini-metric" style={{ padding: "8px 10px", background: "#f8faff" }}>
                  <div style={{ fontSize: 10.5, color: "var(--muted)" }}>95% VaR / ES (Loss)</div>
                  <div
                    className="font-mono-num"
                    style={{
                      fontSize: 12.5,
                      fontWeight: 700,
                      color: sim && sim.var95 <= 0 && sim.cvar95 <= 0 ? "var(--gain)" : "var(--loss)",
                    }}
                  >
                    {sim
                      ? sim.var95 <= 0 && sim.cvar95 <= 0
                        ? `+${formatInr(Math.abs(sim.var95), true)} surplus`
                        : `${formatInr(sim.var95, true)} / ${formatInr(sim.cvar95, true)}`
                      : "—"}
                  </div>
                </div>
              </div>
            </div>
          </motion.div>
        </div>
      </div>
    </section>
  );
}
