import { ArrowUpRight, Download } from "lucide-react";
import { downloadFundsCsv } from "../api";
import type { FundSummary } from "../types";

const isLocalHost =
  typeof window !== "undefined" &&
  (window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1");

const TERMINAL_URL = import.meta.env.VITE_STREAMLIT_URL || (isLocalHost ? "http://localhost:8501" : "");

export function DisclosuresFooter({
  maxNavDate,
  funds,
  horizon,
}: {
  maxNavDate?: string | null;
  funds: FundSummary[];
  horizon: number;
}) {
  const apiDocsUrl = `${import.meta.env.VITE_API_BASE || ""}/api/docs`;
  return (
    <footer
      style={{
        background: "#071129",
        color: "#cbd5e1",
        padding: "54px 0 42px 0",
        borderTop: "1px solid rgba(148, 163, 184, 0.16)",
      }}
    >
      <div className="container-max">
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "flex-start",
            flexWrap: "wrap",
            gap: 28,
            paddingBottom: 28,
            borderBottom: "1px solid rgba(148, 163, 184, 0.16)",
          }}
        >
          <div style={{ maxWidth: 480 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 9, color: "#ffffff", fontWeight: 700, fontSize: 17 }}>
              <span
                style={{
                  width: 26,
                  height: 26,
                  borderRadius: 8,
                  background: "linear-gradient(135deg, #2147b8 0%, #3b82f6 100%)",
                  display: "inline-flex",
                  alignItems: "center",
                  justifyContent: "center",
                  color: "#ffffff",
                  fontSize: 13,
                }}
              >
                B
              </span>
              <span>Bluestock Analytics &amp; Portfolio Intelligence</span>
            </div>
            <p style={{ margin: "10px 0 0 0", fontSize: 13, lineHeight: 1.65, color: "#94a3b8" }}>
              Quantitative research platform built strictly over official AMFI daily NAV
              records, MFAPI histories, NSE TRI benchmarks, and AMFI Macro SIP disclosures.
              Every metric on this page distinguishes verified historical facts from model
              signals and scenario assumptions.
            </p>
          </div>

          <div style={{ display: "flex", flexWrap: "wrap", gap: 12 }}>
            <button
              type="button"
              onClick={() => downloadFundsCsv(funds, horizon)}
              disabled={!funds.length}
              className="bs-btn-secondary"
              style={{ background: "rgba(255,255,255,0.08)", color: "#ffffff", borderColor: "rgba(255,255,255,0.2)" }}
            >
              <Download size={14} />
              <span>Export CSV</span>
            </button>
            <a
              href={apiDocsUrl}
              target="_blank"
              rel="noreferrer"
              className="bs-btn-secondary"
              style={{ background: "rgba(255,255,255,0.08)", color: "#ffffff", borderColor: "rgba(255,255,255,0.2)" }}
            >
              <span>API Docs</span>
              <ArrowUpRight size={14} />
            </a>
            {TERMINAL_URL && (
              <a
                href={TERMINAL_URL}
                target="_blank"
                rel="noreferrer"
                className="bs-btn-primary"
              >
                <span>Launch Full Terminal</span>
                <ArrowUpRight size={14} />
              </a>
            )}
          </div>
        </div>

        <div
          style={{
            marginTop: 22,
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))",
            gap: 14,
            fontSize: 12,
            lineHeight: 1.55,
            color: "#94a3b8",
          }}
        >
          <div>
            <strong style={{ color: "#e2e8f0" }}>Historical Facts:</strong> Trailing CAGR,
            realized drawdown, volatility, beta, and historical SIP XIRR computed over
            contiguously aligned daily AMFI NAV observations (latest NAV:{" "}
            <span className="font-mono-num">{maxNavDate ?? "live"}</span>).
          </div>
          <div>
            <strong style={{ color: "#e2e8f0" }}>Model Signals:</strong> Walk-forward calibrated
            probabilities indicate relative historical statistical tendencies — not guaranteed
            future performance or personalized investment advice.
          </div>
          <div>
            <strong style={{ color: "#e2e8f0" }}>Market Risk Disclosure:</strong> Mutual fund
            investments are subject to market risks. Read all scheme-related documents carefully
            before allocating capital.
          </div>
        </div>
      </div>
    </footer>
  );
}
