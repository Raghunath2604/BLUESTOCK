import { AlertTriangle, CheckCircle2, Database, GitBranch, Layers } from "lucide-react";
import { formatPct, shortenSchemeName } from "../api";
import type { FundDetailResponse, FundSummary, OverviewResponse } from "../types";
import { DivergingDriverBars, MacroSipBarSvg } from "./SvgCharts";

interface ExplainableBentoSectionProps {
  overview: OverviewResponse | null;
  selectedFund: FundSummary | null;
  fundDetail: FundDetailResponse | null;
  horizon: number;
}

export function ExplainableBentoSection({
  overview,
  selectedFund,
  fundDetail,
  horizon,
}: ExplainableBentoSectionProps) {
  const modelMeta = overview?.models?.[String(horizon)];
  const dq = overview?.dq;
  const macro = overview?.macro_sip ?? [];
  const latestMacro = macro[macro.length - 1];
  const ms = fundDetail?.explanation.model_signals;
  const riskFactors = fundDetail?.explanation.risk_factors ?? [];

  return (
    <section id="intelligence" className="bs-section" style={{ background: "#ffffff" }}>
      <div className="container-max">
        <div className="bs-section-header">
          <span className="bs-eyebrow bs-eyebrow-light">
            Intelligence &amp; Governance Audit
          </span>
          <h2 className="bs-section-h2">
            Not black-box hype. <br />
            <span className="font-serif" style={{ fontStyle: "italic", fontWeight: 500, color: "var(--cobalt)" }}>
              Clear answers.
            </span>
          </h2>
          <p className="bs-section-lead">
            Every ranking exposes its exact feature attributions against peer medians,
            out-of-sample balanced accuracy across 6 candidate families, Q1–Q11 pipeline
            health, and official AMFI industry SIP flows.
          </p>
        </div>

        <div className="bs-bento-grid-2x2">
          {/* Card 1: Per-Fund Explainable AI Drivers */}
          <div className="bs-bento-cell">
            <div>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                <span className="bs-pill" style={{ background: "#eef3ff", color: "var(--cobalt)" }}>
                  <GitBranch size={12} /> Model Signal Attribution
                </span>
                <span className="font-mono-num" style={{ fontSize: 12, color: "var(--muted)" }}>
                  {ms?.confidence_label ?? "90% Interval"}
                </span>
              </div>
              <h3 style={{ margin: "12px 0 6px 0", fontSize: 19, fontWeight: 700 }}>
                Why {shortenSchemeName(selectedFund?.scheme_name, 30)} ranks #{ms?.rank ?? selectedFund?.rank ?? "—"}
              </h3>
              <p style={{ margin: "0 0 14px 0", fontSize: 13.5, color: "var(--muted)", lineHeight: 1.55 }}>
                {ms?.narrative ??
                  "Inspecting feature contributions relative to cross-sectional category medians."}
              </p>

              <DivergingDriverBars drivers={fundDetail?.drivers ?? []} />
            </div>

            {riskFactors.length > 0 && (
              <div
                style={{
                  background: "#fffaf0",
                  border: "1px solid #f4dfb6",
                  borderRadius: 12,
                  padding: "10px 12px",
                  fontSize: 12,
                  color: "#7c5113",
                  display: "flex",
                  gap: 8,
                  alignItems: "flex-start",
                }}
              >
                <AlertTriangle size={15} style={{ flexShrink: 0, marginTop: 2 }} />
                <div>
                  <strong>{riskFactors[0].factor}:</strong> {riskFactors[0].detail}
                </div>
              </div>
            )}
          </div>

          {/* Card 2: Honest 6-Model Walk-Forward Benchmark Comparison */}
          <div className="bs-bento-cell">
            <div>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                <span className="bs-pill" style={{ background: "#e3f5f1", color: "var(--gain)" }}>
                  <Layers size={12} /> Honest Walk-Forward Audit ({horizon}m)
                </span>
                <span className="font-mono-num" style={{ fontSize: 12, color: "var(--muted)" }}>
                  {modelMeta?.version ?? "v-live"}
                </span>
              </div>
              <h3 style={{ margin: "12px 0 6px 0", fontSize: 19, fontWeight: 700 }}>
                Model Comparison &amp; Usefulness Verdict
              </h3>
              <p style={{ margin: "0 0 14px 0", fontSize: 13.5, color: "var(--muted)", lineHeight: 1.55 }}>
                {modelMeta?.usefulness_assessment?.summary ??
                  "Time-purged expanding-window validation across 6 model families."}
              </p>

              <div className="bs-table-scroll">
                <table className="bs-table">
                  <thead>
                    <tr>
                      <th>Model Family</th>
                      <th>Bal Acc</th>
                      <th>ROC AUC</th>
                      <th>Top-10% Hit</th>
                      <th>ECE</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(modelMeta?.model_comparison ?? []).map((row) => {
                      const isWinner = row.model === modelMeta?.model_family;
                      return (
                        <tr
                          key={row.model}
                          style={{ background: isWinner ? "#f2f6ff" : "transparent" }}
                        >
                          <td style={{ fontWeight: isWinner ? 700 : 500 }}>
                            {row.model} {isWinner ? "★" : ""}
                          </td>
                          <td className="font-mono-num">{formatPct(row.balanced_acc, 1)}</td>
                          <td className="font-mono-num">{row.auc.toFixed(3)}</td>
                          <td className="font-mono-num" style={{ fontWeight: 600, color: "var(--cobalt)" }}>
                            {row.precision_top_decile !== undefined
                              ? formatPct(row.precision_top_decile, 1)
                              : "—"}
                          </td>
                          <td className="font-mono-num">
                            {row.ece !== undefined ? row.ece.toFixed(3) : "—"}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>

            <div
              style={{
                background: "#f4f7fd",
                borderRadius: 12,
                padding: "10px 12px",
                fontSize: 12,
                color: "#334155",
                display: "flex",
                justifyContent: "space-between",
                gap: 8,
              }}
            >
              <span>
                <strong>Verdict:</strong> {modelMeta?.usefulness_assessment?.verdict ?? "Calibrated"}
              </span>
              <span className="font-mono-num">
                Calibration: {modelMeta?.usefulness_assessment?.calibration_status ?? "Isotonic"}
              </span>
            </div>
          </div>

          {/* Card 3: Automated Q1–Q11 Data Quality Scorecard */}
          <div className="bs-bento-cell">
            <div>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                <span className="bs-pill" style={{ background: "#e3f5f1", color: "var(--gain)" }}>
                  <Database size={12} /> Q1–Q11 SQLite Integrity Gate
                </span>
                <span className="font-mono-num" style={{ fontSize: 12, color: "var(--gain)", fontWeight: 700 }}>
                  {dq ? `${dq.fk_violations} FK Violations` : "—"}
                </span>
              </div>
              <h3 style={{ margin: "12px 0 6px 0", fontSize: 19, fontWeight: 700 }}>
                Verified Ingestion &amp; Quarantine Audit
              </h3>
              <p style={{ margin: "0 0 14px 0", fontSize: 13.5, color: "var(--muted)", lineHeight: 1.55 }}>
                Every AMFI, MFAPI, and NSE TRI load passes deterministic schema, outlier, and
                survivorship checks before entering model inference.
              </p>

              <div className="bs-metric-grid-3">
                {[
                  { label: "Active Funds", val: dq ? `${dq.active_funds}/${dq.total_funds}` : "—" },
                  { label: "NAV Freshness", val: dq ? `${dq.fresh_pct.toFixed(1)}%` : "—" },
                  { label: "Metadata", val: dq ? `${dq.metadata_completeness_pct.toFixed(1)}%` : "—" },
                  { label: "Holdout Cohort", val: dq ? `${dq.held_out_funds} funds` : "—" },
                  { label: "Rejected Rows", val: dq ? dq.rejects_total.toLocaleString("en-IN") : "—" },
                  { label: "Outlier Flags", val: dq ? dq.flags_total.toLocaleString("en-IN") : "—" },
                ].map((item) => (
                  <div key={item.label} className="bs-mini-metric" style={{ background: "#f8faff" }}>
                    <div style={{ fontSize: 11, color: "var(--muted)", marginBottom: 3 }}>{item.label}</div>
                    <div className="font-mono-num" style={{ fontSize: 15.5, fontWeight: 700 }}>
                      {item.val}
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div style={{ display: "flex", alignItems: "center", gap: 7, fontSize: 12, color: "var(--gain)", fontWeight: 600 }}>
              <CheckCircle2 size={15} />
              <span>
                Zero silent coercion — {dq?.stale_funds ?? 0} stale scheme(s) flagged openly in Data Quality Monitor.
              </span>
            </div>
          </div>

          {/* Card 4: Official AMFI Macro SIP Inflows */}
          <div className="bs-bento-cell">
            <div>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                <span className="bs-pill" style={{ background: "#eef3ff", color: "var(--cobalt)" }}>
                  AMFI Official Macro Series
                </span>
                <span className="font-mono-num" style={{ fontSize: 12, color: "var(--muted)" }}>
                  {dq?.macro_sip_months ?? macro.length} monthly obs
                </span>
              </div>
              <h3 style={{ margin: "12px 0 6px 0", fontSize: 19, fontWeight: 700 }}>
                Industry Monthly SIP Inflows
              </h3>
              <p style={{ margin: "0 0 10px 0", fontSize: 13.5, color: "var(--muted)", lineHeight: 1.55 }}>
                Latest AMFI aggregate inflows reached{" "}
                <strong className="font-mono-num" style={{ color: "var(--ink)" }}>
                  {latestMacro ? `₹${latestMacro.sip_inflow_crore.toLocaleString("en-IN")} Cr` : "—"}
                </strong>
                {latestMacro?.yoy_growth_pct != null && (
                  <>
                    {" "}
                    (<span className="font-mono-num" style={{ color: "var(--gain)", fontWeight: 600 }}>
                      +{latestMacro.yoy_growth_pct.toFixed(1)}% YoY
                    </span>)
                  </>
                )}
                .
              </p>

              <MacroSipBarSvg data={macro} />
            </div>

            <div
              style={{
                display: "flex",
                justifyContent: "space-between",
                flexWrap: "wrap",
                gap: "8px 16px",
                fontSize: 12,
                color: "var(--muted)",
                borderTop: "1px solid var(--rule)",
                paddingTop: 10,
              }}
            >
              <span>
                Active Accounts:{" "}
                <strong className="font-mono-num" style={{ color: "var(--ink)" }}>
                  {latestMacro?.active_sip_accounts_crore != null
                    ? `${latestMacro.active_sip_accounts_crore.toFixed(2)} Cr`
                    : "—"}
                </strong>
              </span>
              <span>
                SIP AUM:{" "}
                <strong className="font-mono-num" style={{ color: "var(--ink)" }}>
                  {latestMacro?.sip_aum_lakh_crore != null
                    ? `₹${latestMacro.sip_aum_lakh_crore.toFixed(2)} Lakh Cr`
                    : "—"}
                </strong>
              </span>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
