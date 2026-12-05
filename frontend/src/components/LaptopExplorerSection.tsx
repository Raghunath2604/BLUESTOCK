import { useEffect, useRef, useState } from "react";
import { ArrowUpDown, Download, GitCompare, Search, SlidersHorizontal, Sparkles } from "lucide-react";
import { formatInr, formatPct, shortenSchemeName } from "../api";
import type { FundDetailResponse, FundSummary } from "../types";
import { RebasedDualCurve, type ChartScaleMode } from "./SvgCharts";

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
  chartMonths: number;
  onChartMonthsChange: (months: number) => void;
}

const TIMEFRAMES = [
  { label: "6M", months: 6 },
  { label: "1Y", months: 12 },
  { label: "3Y", months: 36 },
  { label: "5Y", months: 60 },
  { label: "10Y", months: 120 },
  { label: "MAX", months: 0 },
];

const SCALE_MODES: Array<{ id: ChartScaleMode; label: string }> = [
  { id: "lumpsum", label: "₹1L Growth" },
  { id: "nav", label: "AMFI NAV (₹)" },
  { id: "index", label: "Index 100" },
  { id: "drawdown", label: "Drawdown %" },
];

type SortKey = "rank" | "ret_3y" | "ret_1y" | "ret_5y" | "sharpe" | "ter";
type WorkstationTab = "metrics" | "ledger";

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
  chartMonths,
  onChartMonthsChange,
}: LaptopExplorerSectionProps) {
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("All");
  const [planFilter, setPlanFilter] = useState<"All" | "Direct" | "Regular">("All");
  const [sortBy, setSortBy] = useState<SortKey>("rank");
  const [scaleMode, setScaleMode] = useState<ChartScaleMode>("lumpsum");
  const [activeTab, setActiveTab] = useState<WorkstationTab>("metrics");
  const listRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (listRef.current) {
      listRef.current.scrollTop = 0;
    }
  }, [sortBy, category, planFilter, search]);

  const handleExportCurveCsv = () => {
    const rows = fundDetail?.fund_curve ?? [];
    if (!rows.length || !selectedSummary) return;
    const bmMap = new Map((fundDetail?.benchmark_curve ?? []).map((b) => [b.date, b.nav ?? ""]));
    const lines = ["date,nav_inr,rebased_100,benchmark_close"];
    for (const pt of rows) {
      lines.push(`${pt.date},${pt.nav ?? ""},${pt.value},${bmMap.get(pt.date) ?? ""}`);
    }
    const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `amfi_nav_${selectedSummary.scheme_code ?? selectedSummary.fund_id}.csv`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  };

  const filteredFunds = funds
    .filter((f) => {
      const matchCat = category === "All" || f.category === category;
      const matchPlan = planFilter === "All" || (f.plan || "Direct") === planFilter;
      const q = search.trim().toLowerCase();
      const matchQ =
        !q ||
        f.scheme_name.toLowerCase().includes(q) ||
        (f.amc ?? "").toLowerCase().includes(q) ||
        f.category.toLowerCase().includes(q) ||
        (f.plan ?? "").toLowerCase().includes(q);
      return matchCat && matchPlan && matchQ;
    })
    .sort((a, b) => {
      if (sortBy === "ret_3y") return (b.ret_3y_ann ?? -99) - (a.ret_3y_ann ?? -99);
      if (sortBy === "ret_1y") return (b.ret_1y_ann ?? -99) - (a.ret_1y_ann ?? -99);
      if (sortBy === "ret_5y") return (b.ret_5y_ann ?? -99) - (a.ret_5y_ann ?? -99);
      if (sortBy === "sharpe") return (b.sharpe_12m ?? -99) - (a.sharpe_12m ?? -99);
      if (sortBy === "ter") return (a.expense_ratio ?? 99) - (b.expense_ratio ?? 99);
      return (a.rank ?? 9999) - (b.rank ?? 9999);
    });

  const selectedSummary =
    funds.find((f) => f.fund_id === selectedFundId) ?? filteredFunds[0] ?? null;

  const risk = fundDetail?.risk_summary;
  const navStats = fundDetail?.nav_stats;
  const bmName =
    fundDetail?.explanation.benchmark_comparison.benchmark_name ??
    selectedSummary?.benchmark ??
    "Benchmark";

  const winRet = navStats?.window_return_pct;
  const lumpsumVal = winRet != null ? 100000 * (1 + winRet) : null;

  return (
    <section
      id="explorer"
      className="bs-section"
      style={{ background: "#eef3fc", position: "relative" }}
    >
      <div className="container-max">
        <div className="bs-section-header" style={{ marginBottom: 32 }}>
          <span className="bs-eyebrow bs-eyebrow-light">
            Live AMFI Scheme Explorer · {horizon}m Walk-Forward Lens
          </span>
          <h2 className="bs-section-h2">
            Real daily AMFI NAV histories. <br />
            <span className="font-serif" style={{ fontStyle: "italic", fontWeight: 500, color: "var(--cobalt)" }}>
              Interactive scheme workstation.
            </span>
          </h2>
          <p className="bs-section-lead">
            Inspect all {funds.length} AMFI Growth schemes (Direct &amp; Regular plans) in SQLite,
            scrub across real historical dates and Rupee NAVs from 6 months to MAX inception history,
            and audit realized SIP XIRRs.
          </p>
        </div>

        {/* Signature MacBook Hardware Workbench wrapping Live Interactive Workstation */}
        <div className="bs-laptop-bezel">
          <div className="bs-laptop-screen">
            {/* Live Status Header Bar */}
            <div className="bs-laptop-toolbar" style={{ padding: "11px 18px", background: "#071129", color: "#ffffff", flexWrap: "wrap", gap: 8 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap", minWidth: 0 }}>
                <span
                  style={{
                    width: 8,
                    height: 8,
                    borderRadius: 99,
                    background: "#10b981",
                    boxShadow: "0 0 8px #10b981",
                    flexShrink: 0,
                  }}
                />
                <strong style={{ fontSize: 13.5 }}>Live AMFI Fund Workstation</strong>
                <span className="font-mono-num" style={{ fontSize: 12, color: "#93c5fd", whiteSpace: "nowrap" }}>
                  · {filteredFunds.length} of {funds.length} matched schemes
                </span>
              </div>
              <div style={{ display: "flex", alignItems: "center", gap: 8, flexShrink: 0 }}>
                {navStats?.total_daily_rows ? (
                  <span
                    className="bs-pill font-mono-num"
                    style={{ background: "rgba(255,255,255,0.1)", color: "#e2e8f0", fontSize: 11, whiteSpace: "nowrap" }}
                  >
                    {navStats.total_daily_rows.toLocaleString("en-IN")} daily NAV rows
                  </span>
                ) : null}
              </div>
            </div>

          <div className="bs-laptop-body">
            <div className="bs-laptop-grid">
              {/* Left: Search, Category, Sort & Scheme Picker */}
              <div>
                <div style={{ position: "relative", marginBottom: 8 }}>
                  <Search
                    size={14}
                    color="#64748b"
                    style={{ position: "absolute", left: 10, top: 10 }}
                  />
                  <input
                    id="explorer-search"
                    name="explorerSearch"
                    type="text"
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    placeholder="Search scheme or AMC..."
                    aria-label="Search scheme or AMC"
                    className="bs-input"
                    style={{ paddingLeft: 30, fontSize: 12.5 }}
                  />
                </div>

                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 6, marginBottom: 10 }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 4, minWidth: 0 }}>
                    <SlidersHorizontal size={12} color="#64748b" style={{ flexShrink: 0 }} />
                    <select
                      id="explorer-category"
                      name="explorerCategory"
                      aria-label="Filter scheme category"
                      value={category}
                      onChange={(e) => setCategory(e.target.value)}
                      className="bs-input"
                      style={{ padding: "6px 7px", fontSize: 12 }}
                    >
                      <option value="All">All Categories</option>
                      {categories.map((cat) => (
                        <option key={cat} value={cat}>
                          {cat}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div style={{ display: "flex", alignItems: "center", gap: 4, minWidth: 0 }}>
                    <ArrowUpDown size={12} color="#64748b" style={{ flexShrink: 0 }} />
                    <select
                      id="explorer-sort"
                      name="explorerSort"
                      aria-label="Sort funds by"
                      value={sortBy}
                      onChange={(e) => setSortBy(e.target.value as SortKey)}
                      className="bs-input"
                      style={{ padding: "6px 7px", fontSize: 12 }}
                    >
                      <option value="rank">Model Rank</option>
                      <option value="ret_3y">3Y CAGR ↓</option>
                      <option value="ret_1y">1Y CAGR ↓</option>
                      <option value="ret_5y">5Y CAGR ↓</option>
                      <option value="sharpe">Sharpe ↓</option>
                      <option value="ter">Lowest TER</option>
                    </select>
                  </div>
                </div>

                <div className="bs-tab-group" role="group" aria-label="Filter plan type" style={{ width: "100%", justifyContent: "space-between", marginBottom: 10 }}>
                  {(["All", "Direct", "Regular"] as const).map((pl) => {
                    const active = planFilter === pl;
                    return (
                      <button
                        key={pl}
                        type="button"
                        onClick={() => setPlanFilter(pl)}
                        className="bs-tab-btn"
                        style={{
                          flex: 1,
                          padding: "4px 6px",
                          fontSize: 11.5,
                          background: active ? "var(--cobalt)" : "transparent",
                          color: active ? "#ffffff" : "#475569",
                        }}
                      >
                        {pl === "All" ? "All Plans" : `${pl} Plan`}
                      </button>
                    );
                  })}
                </div>

                <div ref={listRef} className="bs-fund-list">
                  {filteredFunds.map((f) => {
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
                          <span>
                            <strong style={{ color: f.plan === "Direct" ? "var(--gain)" : "var(--ink)" }}>
                              {f.plan || "Direct"}
                            </strong>{" "}
                            · {f.category}
                          </span>
                          <span className="font-mono-num" style={{ color: (f.ret_3y_ann ?? 0) >= 0 ? "var(--gain)" : "var(--loss)", fontWeight: 600 }}>
                            {formatPct(f.ret_3y_ann, 1, true)} 3Y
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

              {/* Right: Live Selected Fund Analytics */}
              <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
                <div className="bs-card" style={{ padding: "16px 18px" }}>
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "flex-start",
                      flexWrap: "wrap",
                      gap: 12,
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
                        <span
                          className="bs-pill"
                          style={{
                            background: selectedSummary?.plan === "Direct" ? "#e3f5f1" : "#f1f5fb",
                            color: selectedSummary?.plan === "Direct" ? "#0d826f" : "#334155",
                          }}
                        >
                          {selectedSummary?.plan ?? "Direct"} Plan
                        </span>
                        {(fundDetail?.scheme_code || selectedSummary?.scheme_code) && (
                          <span
                            className="bs-pill font-mono-num"
                            style={{ background: "#f1f5fb", color: "#334155" }}
                          >
                            AMFI #{fundDetail?.scheme_code ?? selectedSummary?.scheme_code}
                          </span>
                        )}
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

                    {/* Actual Latest AMFI NAV & Window Growth Readout */}
                    <div style={{ display: "flex", gap: 18, alignItems: "flex-start", flexWrap: "wrap" }}>
                      <div>
                        <div style={{ fontSize: 11, color: "var(--muted)", textTransform: "uppercase" }}>
                          Latest AMFI NAV ({navStats?.latest_date ?? "—"})
                        </div>
                        <div className="font-mono-num" style={{ fontSize: 23, fontWeight: 700, color: "var(--ink)" }}>
                          {navStats?.latest_nav != null ? `₹${navStats.latest_nav.toFixed(2)}` : "—"}
                        </div>
                        {lumpsumVal != null && (
                          <div className="font-mono-num" style={{ fontSize: 11.5, color: (winRet ?? 0) >= 0 ? "var(--gain)" : "var(--loss)", fontWeight: 600 }}>
                            ₹1L grew to {formatInr(lumpsumVal, true)} ({formatPct(winRet, 1, true)})
                          </div>
                        )}
                      </div>

                      <div style={{ textAlign: "right" }}>
                        <div style={{ fontSize: 11, color: "var(--muted)", textTransform: "uppercase" }}>
                          {horizon}m Model Prob
                        </div>
                        <div className="font-mono-num" style={{ fontSize: 23, fontWeight: 700, color: "var(--gain)" }}>
                          {loadingDetail
                            ? "..."
                            : formatPct(selectedSummary?.prob_outperform, 1)}
                        </div>
                        {selectedSummary?.prob_low != null && selectedSummary?.prob_high != null && (
                          <div className="font-mono-num" style={{ fontSize: 11, color: "var(--muted)" }}>
                            90% CI: {formatPct(selectedSummary.prob_low, 0)} – {formatPct(selectedSummary.prob_high, 0)}
                          </div>
                        )}
                      </div>
                    </div>
                  </div>

                  {/* Interactive Timeframe + Scale Controls */}
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      flexWrap: "wrap",
                      gap: 8,
                      marginBottom: 10,
                    }}
                  >
                    <div className="bs-tab-group" role="group" aria-label="Chart history window">
                      {TIMEFRAMES.map((tf) => {
                        const active = chartMonths === tf.months;
                        return (
                          <button
                            key={tf.label}
                            type="button"
                            onClick={() => onChartMonthsChange(tf.months)}
                            className="bs-tab-btn"
                            style={{
                              background: active ? "var(--cobalt)" : "transparent",
                              color: active ? "#ffffff" : "#475569",
                              padding: "5px 10px",
                              fontSize: 11.5,
                            }}
                          >
                            {tf.label}
                          </button>
                        );
                      })}
                    </div>

                    <div className="bs-tab-group" role="group" aria-label="Chart y-axis scale">
                      {SCALE_MODES.map((m) => {
                        const active = scaleMode === m.id;
                        return (
                          <button
                            key={m.id}
                            type="button"
                            onClick={() => setScaleMode(m.id)}
                            className="bs-tab-btn"
                            style={{
                              background: active ? "#0f172a" : "transparent",
                              color: active ? "#ffffff" : "#475569",
                              padding: "5px 10px",
                              fontSize: 11.5,
                            }}
                          >
                            {m.label}
                          </button>
                        );
                      })}
                    </div>
                  </div>

                  <RebasedDualCurve
                    primary={fundDetail?.fund_curve ?? []}
                    secondary={fundDetail?.benchmark_curve ?? []}
                    primaryLabel={shortenSchemeName(selectedSummary?.scheme_name, 26)}
                    secondaryLabel={bmName}
                    mode={scaleMode}
                  />
                </div>

                {/* Workstation Sub-Tabs: Ratios + Real SIP XIRR vs Daily AMFI NAV Ledger */}
                <div
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    flexWrap: "wrap",
                    gap: 8,
                  }}
                >
                  <div className="bs-tab-group" role="tablist" aria-label="Fund data tabs">
                    <button
                      type="button"
                      role="tab"
                      aria-selected={activeTab === "metrics"}
                      onClick={() => setActiveTab("metrics")}
                      className="bs-tab-btn"
                      style={{
                        background: activeTab === "metrics" ? "var(--cobalt)" : "transparent",
                        color: activeTab === "metrics" ? "#ffffff" : "#475569",
                        padding: "6px 12px",
                        fontSize: 12,
                      }}
                    >
                      Metrics &amp; SIP XIRR
                    </button>
                    <button
                      type="button"
                      role="tab"
                      aria-selected={activeTab === "ledger"}
                      onClick={() => setActiveTab("ledger")}
                      className="bs-tab-btn"
                      style={{
                        background: activeTab === "ledger" ? "var(--cobalt)" : "transparent",
                        color: activeTab === "ledger" ? "#ffffff" : "#475569",
                        padding: "6px 12px",
                        fontSize: 12,
                      }}
                    >
                      Daily AMFI NAV Ledger ({fundDetail?.recent_daily_navs?.length ?? 0})
                    </button>
                  </div>

                  <button
                    type="button"
                    onClick={handleExportCurveCsv}
                    className="bs-pill"
                    style={{
                      border: "1px solid var(--rule)",
                      background: "#ffffff",
                      color: "var(--ink)",
                      cursor: "pointer",
                      padding: "6px 11px",
                    }}
                  >
                    <Download size={12} /> Export Curve CSV
                  </button>
                </div>

                {activeTab === "metrics" ? (
                  <>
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

                    {/* Real-NAV Monthly ₹15,000 SIP XIRR Table */}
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
                  </>
                ) : (
                  <div className="bs-card" style={{ padding: "14px 16px" }}>
                    <div
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "center",
                        flexWrap: "wrap",
                        gap: 8,
                        marginBottom: 8,
                      }}
                    >
                      <span style={{ fontSize: 13, fontWeight: 700 }}>
                        Actual Recorded AMFI Daily NAVs (Latest Trading Sessions)
                      </span>
                      <span className="bs-pill font-mono-num" style={{ background: "#eef3ff", color: "var(--cobalt)", fontSize: 11 }}>
                        AMFI Code #{fundDetail?.scheme_code ?? selectedSummary?.scheme_code ?? "—"}
                      </span>
                    </div>
                    <div className="bs-table-scroll" style={{ maxHeight: 280, overflowY: "auto" }}>
                      <table className="bs-table">
                        <thead>
                          <tr>
                            <th>NAV Date</th>
                            <th>{selectedSummary?.plan ?? "Scheme"} Growth NAV</th>
                            <th>Daily Change</th>
                            <th>{bmName} Close</th>
                          </tr>
                        </thead>
                        <tbody>
                          {(fundDetail?.recent_daily_navs ?? []).map((row) => (
                            <tr key={row.date}>
                              <td className="font-mono-num" style={{ fontWeight: 600 }}>
                                {row.date}
                              </td>
                              <td className="font-mono-num" style={{ fontWeight: 700, color: "var(--ink)" }}>
                                {row.nav != null ? `₹${row.nav.toFixed(4)}` : "—"}
                              </td>
                              <td
                                className="font-mono-num"
                                style={{
                                  fontWeight: 600,
                                  color:
                                    row.daily_pct == null
                                      ? "var(--muted)"
                                      : row.daily_pct >= 0
                                      ? "var(--gain)"
                                      : "var(--loss)",
                                }}
                              >
                                {row.daily_pct != null
                                  ? `${row.daily_pct >= 0 ? "+" : ""}${(row.daily_pct * 100).toFixed(2)}%`
                                  : "—"}
                              </td>
                              <td className="font-mono-num" style={{ color: "var(--muted)" }}>
                                {row.bm_close != null ? row.bm_close.toLocaleString("en-IN") : "—"}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}
              </div>
            </div>
          </div>
          </div>
        </div>
      </div>
    </section>
  );
}
