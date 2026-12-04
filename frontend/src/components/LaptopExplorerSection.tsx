import { useState } from "react";
import { motion } from "framer-motion";
import { GitCompare, Search, SlidersHorizontal, Sparkles } from "lucide-react";
import { formatPct, shortenSchemeName } from "../api";
import type { FundDetailResponse, FundSummary } from "../types";
import { RebasedDualCurve } from "./SvgCharts";

interface LaptopExplorerSectionProps {
  funds: FundSummary[];
  categories: string[];
  selectedFundId: number | null;
  onSelectFund: (fundId: number) => void;
  onAddToCompare: (fundId: number) => void;
  onAskAiAboutFund: (fundName: string) => void;
  fundDetail: FundDetailResponse | null;
  loadingDetail: boolean;
  horizon: number;
}

export function LaptopExplorerSection({
  funds,
  categories,
  selectedFundId,
  onSelectFund,
  onAddToCompare,
  onAskAiAboutFund,
  fundDetail,
  loadingDetail,
  horizon,
}: LaptopExplorerSectionProps) {
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("All");

  const filteredFunds = funds.filter((f) => {
    const matchCat = category === "All" || f.category === category;
    const q = search.trim().toLowerCase();
    const matchQ =
      !q ||
      f.scheme_name.toLowerCase().includes(q) ||
      (f.amc ?? "").toLowerCase().includes(q) ||
      f.category.toLowerCase().includes(q);
    return matchCat && matchQ;
  });

  const selectedSummary =
    funds.find((f) => f.fund_id === selectedFundId) ?? filteredFunds[0] ?? null;

  const risk = fundDetail?.risk_summary;
  const bmName =
    fundDetail?.explanation.benchmark_comparison.benchmark_name ??
    selectedSummary?.benchmark ??
    "Benchmark";

  return (
    <section
      id="explorer"
      className="bs-section"
      style={{ background: "#eef3fc", position: "relative" }}
    >
      <div className="container-max">
        <div className="bs-section-header">
          <span className="bs-eyebrow bs-eyebrow-light">
            Interactive Laptop Workbench · {horizon}m Lens
          </span>
          <h2 className="bs-section-h2">
            Everything your universe holds. <br />
            <span className="font-serif" style={{ fontStyle: "italic", fontWeight: 500 }}>
              In one calm view.
            </span>
          </h2>
          <p className="bs-section-lead">
            Filter active AMFI Direct Growth schemes, inspect rebased growth against each
            fund&apos;s true NIFTY TRI benchmark, and verify real-NAV SIP XIRR backtests.
          </p>
        </div>

        <motion.div
          initial={{ opacity: 0.92, y: 18, scale: 0.985 }}
          whileInView={{ opacity: 1, y: 0, scale: 1 }}
          viewport={{ once: true, amount: 0.12 }}
          transition={{ duration: 0.55, ease: "easeOut" }}
        >
          <div className="bs-laptop-bezel">
            <div className="bs-laptop-screen">
              {/* Top Browser / App Bar */}
              <div className="bs-laptop-toolbar">
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <span style={{ width: 9, height: 9, borderRadius: 99, background: "#ef4444" }} />
                  <span style={{ width: 9, height: 9, borderRadius: 99, background: "#f59e0b" }} />
                  <span style={{ width: 9, height: 9, borderRadius: 99, background: "#10b981" }} />
                  <span
                    className="font-mono-num"
                    style={{ fontSize: 12, color: "var(--muted)", marginLeft: 8 }}
                  >
                    bluestock://explorer · {filteredFunds.length} matched schemes
                  </span>
                </div>
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <span className="bs-pill" style={{ background: "#eef3ff", color: "var(--cobalt)" }}>
                    Direct Growth Verified
                  </span>
                </div>
              </div>

              {/* Inner Workbench Body */}
              <div className="bs-laptop-body">
                <div className="bs-laptop-grid">
                  {/* Left: Searchable Fund Selector */}
                  <div>
                    <div style={{ display: "flex", gap: 6, marginBottom: 8 }}>
                      <div style={{ position: "relative", flex: 1 }}>
                        <Search
                          size={14}
                          color="#64748b"
                          style={{ position: "absolute", left: 10, top: 10 }}
                        />
                        <input
                          type="text"
                          value={search}
                          onChange={(e) => setSearch(e.target.value)}
                          placeholder="Search scheme or AMC..."
                          className="bs-input"
                          style={{ paddingLeft: 30, fontSize: 12.5 }}
                        />
                      </div>
                    </div>

                    <div style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 10 }}>
                      <SlidersHorizontal size={13} color="#64748b" />
                      <select
                        aria-label="Filter scheme category"
                        value={category}
                        onChange={(e) => setCategory(e.target.value)}
                        className="bs-input"
                        style={{ padding: "6px 9px", fontSize: 12.5 }}
                      >
                        <option value="All">All Categories</option>
                        {categories.map((cat) => (
                          <option key={cat} value={cat}>
                            {cat}
                          </option>
                        ))}
                      </select>
                    </div>

                    <div className="bs-fund-list">
                      {filteredFunds.slice(0, 120).map((f) => {
                        const isSel = f.fund_id === selectedSummary?.fund_id;
                        return (
                          <button
                            key={f.fund_id}
                            type="button"
                            onClick={() => onSelectFund(f.fund_id)}
                            className={`bs-fund-item ${isSel ? "selected" : ""}`}
                          >
                            <div
                              style={{
                                display: "flex",
                                justifyContent: "space-between",
                                alignItems: "center",
                                gap: 6,
                              }}
                            >
                              <span
                                style={{
                                  fontSize: 12.5,
                                  fontWeight: 600,
                                  color: "var(--ink)",
                                  lineHeight: 1.3,
                                }}
                              >
                                {shortenSchemeName(f.scheme_name, 30)}
                              </span>
                              <span
                                className="font-mono-num"
                                style={{
                                  fontSize: 11.5,
                                  fontWeight: 700,
                                  color: "var(--cobalt)",
                                  whiteSpace: "nowrap",
                                }}
                              >
                                #{f.rank ?? "—"}
                              </span>
                            </div>
                            <div
                              style={{
                                display: "flex",
                                justifyContent: "space-between",
                                fontSize: 11,
                                color: "var(--muted)",
                                marginTop: 4,
                              }}
                            >
                              <span>{f.category}</span>
                              <span className="font-mono-num" style={{ color: "var(--gain)" }}>
                                {formatPct(f.prob_outperform, 0)} beat
                              </span>
                            </div>
                          </button>
                        );
                      })}
                      {filteredFunds.length === 0 && (
                        <div style={{ padding: 18, fontSize: 12.5, color: "var(--muted)", textAlign: "center" }}>
                          No schemes match &ldquo;{search}&rdquo;.
                        </div>
                      )}
                    </div>
                  </div>

                  {/* Right: Selected Fund Analytics */}
                  <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
                    <div className="bs-card" style={{ padding: "16px 18px" }}>
                      <div
                        style={{
                          display: "flex",
                          justifyContent: "space-between",
                          alignItems: "flex-start",
                          flexWrap: "wrap",
                          gap: 10,
                          marginBottom: 12,
                        }}
                      >
                        <div>
                          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                            <span
                              className="bs-pill"
                              style={{ background: "#eef3ff", color: "var(--cobalt)" }}
                            >
                              {selectedSummary?.category ?? "Equity"}
                            </span>
                            {selectedSummary?.short_history && (
                              <span
                                className="bs-pill"
                                style={{ background: "var(--amber-bg)", color: "var(--amber)" }}
                              >
                                Short History (&lt;3Y)
                              </span>
                            )}
                            <span style={{ fontSize: 12, color: "var(--muted)" }}>
                              Benchmark: <strong>{bmName}</strong>
                            </span>
                          </div>
                          <h3 style={{ margin: "6px 0 0 0", fontSize: 19, fontWeight: 700 }}>
                            {selectedSummary?.scheme_name ?? "Loading Scheme..."}
                          </h3>
                          {selectedSummary && (
                            <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginTop: 10 }}>
                              <button
                                type="button"
                                onClick={() => onAskAiAboutFund(selectedSummary.scheme_name)}
                                className="bs-pill"
                                style={{
                                  border: "1px solid #cbd9fa",
                                  background: "#eef3ff",
                                  color: "var(--cobalt)",
                                  cursor: "pointer",
                                }}
                              >
                                <Sparkles size={12} /> Explain Why This Ranks
                              </button>
                              <a
                                href="#compare"
                                onClick={() => onAddToCompare(selectedSummary.fund_id)}
                                className="bs-pill"
                                style={{
                                  border: "1px solid var(--rule)",
                                  background: "#ffffff",
                                  color: "var(--ink)",
                                  textDecoration: "none",
                                }}
                              >
                                <GitCompare size={12} /> Pin to Peer Comparator
                              </a>
                            </div>
                          )}
                        </div>

                        <div style={{ textAlign: "right" }}>
                          <div style={{ fontSize: 11, color: "var(--muted)", textTransform: "uppercase" }}>
                            {horizon}m Model Probability
                          </div>
                          <div className="font-mono-num" style={{ fontSize: 23, fontWeight: 700, color: "var(--gain)" }}>
                            {loadingDetail
                              ? "..."
                              : formatPct(selectedSummary?.prob_outperform, 1)}
                          </div>
                          {selectedSummary?.prob_low !== null &&
                            selectedSummary?.prob_low !== undefined &&
                            selectedSummary?.prob_high !== null &&
                            selectedSummary?.prob_high !== undefined && (
                              <div className="font-mono-num" style={{ fontSize: 11, color: "var(--muted)" }}>
                                90% CI: {formatPct(selectedSummary.prob_low, 0)} –{" "}
                                {formatPct(selectedSummary.prob_high, 0)}
                              </div>
                            )}
                        </div>
                      </div>

                      <RebasedDualCurve
                        primary={fundDetail?.fund_curve ?? []}
                        secondary={fundDetail?.benchmark_curve ?? []}
                        primaryLabel={shortenSchemeName(selectedSummary?.scheme_name, 26)}
                        secondaryLabel={bmName}
                      />
                    </div>

                    {/* Historical Risk & Return Strip */}
                    <div className="bs-metric-grid-4">
                      {[
                        { label: "1Y CAGR", val: formatPct(risk?.ret_1y, 1, true), pos: (risk?.ret_1y ?? 0) >= 0 },
                        { label: "3Y CAGR", val: formatPct(risk?.ret_3y, 1, true), pos: (risk?.ret_3y ?? 0) >= 0 },
                        { label: "5Y CAGR", val: formatPct(risk?.ret_5y, 1, true), pos: (risk?.ret_5y ?? 0) >= 0 },
                        { label: "Sharpe (1Y)", val: risk?.sharpe_1y != null ? risk.sharpe_1y.toFixed(2) : "—", pos: (risk?.sharpe_1y ?? 0) >= 0.8 },
                        { label: "Sortino (1Y)", val: risk?.sortino_1y != null ? risk.sortino_1y.toFixed(2) : "—", pos: (risk?.sortino_1y ?? 0) >= 1 },
                        { label: "Calmar (3Y)", val: risk?.calmar_3y != null ? risk.calmar_3y.toFixed(2) : "—", pos: (risk?.calmar_3y ?? 0) >= 0.5 },
                        { label: "CAPM Alpha", val: formatPct(risk?.alpha_1y, 1, true), pos: (risk?.alpha_1y ?? 0) >= 0 },
                        { label: "5Y Max DD", val: formatPct(risk?.max_dd_5y, 1), pos: false },
                      ].map((m) => (
                        <div key={m.label} className="bs-mini-metric">
                          <div style={{ fontSize: 11, color: "var(--muted)", marginBottom: 3 }}>{m.label}</div>
                          <div
                            className="font-mono-num"
                            style={{
                              fontSize: 16,
                              fontWeight: 700,
                              color: m.label === "5Y Max DD" ? "var(--loss)" : m.pos ? "var(--ink)" : "#475569",
                            }}
                          >
                            {m.val}
                          </div>
                        </div>
                      ))}
                    </div>

                    {/* Real-NAV Monthly ₹10,000 SIP XIRR Table */}
                    <div className="bs-card" style={{ padding: "14px 16px" }}>
                      <div
                        style={{
                          display: "flex",
                          justifyContent: "space-between",
                          alignItems: "center",
                          marginBottom: 8,
                        }}
                      >
                        <span style={{ fontSize: 13, fontWeight: 700 }}>
                          Real Historical ₹15,000/mo SIP Backtest (NAV Units Purchased)
                        </span>
                        <span className="bs-pill" style={{ background: "#f1f5fb", color: "#475569", fontSize: 11 }}>
                          Historical Fact
                        </span>
                      </div>
                      <div className="bs-table-scroll">
                        <table className="bs-table">
                          <thead>
                            <tr>
                              <th>Window</th>
                              <th>Total Invested</th>
                              <th>Current Value</th>
                              <th>Net Gain</th>
                              <th>Realized XIRR</th>
                            </tr>
                          </thead>
                          <tbody>
                            {(fundDetail?.historical_sip_backtest ?? []).map((row) => (
                              <tr key={row.horizon_y}>
                                <td className="font-mono-num" style={{ fontWeight: 600 }}>
                                  {row.horizon_y}Y ({row.months}m)
                                </td>
                                <td className="font-mono-num">
                                  ₹{Math.round(row.invested).toLocaleString("en-IN")}
                                </td>
                                <td className="font-mono-num" style={{ fontWeight: 700 }}>
                                  ₹{Math.round(row.current_value).toLocaleString("en-IN")}
                                </td>
                                <td
                                  className="font-mono-num"
                                  style={{ color: row.gain >= 0 ? "var(--gain)" : "var(--loss)", fontWeight: 600 }}
                                >
                                  {row.gain >= 0 ? "+" : ""}₹{Math.round(row.gain).toLocaleString("en-IN")}
                                </td>
                                <td className="font-mono-num" style={{ fontWeight: 700, color: "var(--cobalt)" }}>
                                  {formatPct(row.xirr, 1, true)}
                                </td>
                              </tr>
                            ))}
                            {!fundDetail?.historical_sip_backtest?.length && (
                              <tr>
                                <td colSpan={5} style={{ color: "var(--muted)", textAlign: "center" }}>
                                  Insufficient contiguous monthly NAV dates for SIP backtest.
                                </td>
                              </tr>
                            )}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </motion.div>
      </div>
    </section>
  );
}
