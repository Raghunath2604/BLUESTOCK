import { GitCompare, Plus, X } from "lucide-react";
import { compareFunds, formatPct, shortenSchemeName } from "../api";
import { useEffect, useState } from "react";
import type { FundCompareResponse, FundSummary } from "../types";
import { MultiFundCurveSvg } from "./SvgCharts";

interface FundComparisonSectionProps {
  funds: FundSummary[];
  compareIds: number[];
  onCompareIdsChange: (ids: number[]) => void;
  horizon: number;
  onInspectFund?: (fundId: number) => void;
}

const LINE_COLORS = ["#2147b8", "#0d826f", "#7c3aed", "#d97706"];
const COMPARE_WINDOWS = [
  { label: "1Y", months: 12 },
  { label: "3Y", months: 36 },
  { label: "5Y", months: 60 },
  { label: "MAX", months: 0 },
];

export function FundComparisonSection({
  funds,
  compareIds,
  onCompareIdsChange,
  horizon,
  onInspectFund,
}: FundComparisonSectionProps) {
  const [data, setData] = useState<FundCompareResponse | null>(null);
  const [compareMonths, setCompareMonths] = useState<number>(36);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (compareIds.length < 2) return;
    const controller = new AbortController();
    setLoading(true);
    compareFunds(compareIds, horizon, compareMonths, controller.signal)
      .then((res) => {
        if (!controller.signal.aborted) setData(res);
      })
      .catch(() => {
        // Keep last valid comparison state cleanly
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => {
      controller.abort();
    };
  }, [compareIds, horizon, compareMonths]);

  const addCandidate = (idStr: string) => {
    const id = Number(idStr);
    if (!id || compareIds.includes(id) || compareIds.length >= 4) return;
    onCompareIdsChange([...compareIds, id]);
  };

  const removeCandidate = (id: number) => {
    if (compareIds.length <= 2) return;
    onCompareIdsChange(compareIds.filter((x) => x !== id));
  };

  const availableToAdd = funds.filter((f) => !compareIds.includes(f.fund_id));
  const bestSharpe = Math.max(...(data?.funds.map((f) => f.sharpe_1y ?? -999) ?? [-999]));
  const best3y = Math.max(...(data?.funds.map((f) => f.ret_3y ?? -999) ?? [-999]));
  const lowestTer = Math.min(...(data?.funds.map((f) => f.expense_ratio ?? 999) ?? [999]));

  return (
    <section id="compare" className="bs-section" style={{ background: "#ffffff" }}>
      <div className="container-max">
        <div className="bs-section-header" style={{ marginBottom: 30 }}>
          <span className="bs-eyebrow bs-eyebrow-light">
            <GitCompare size={12} /> Multi-Fund Peer Comparator
          </span>
          <h2 className="bs-section-h2">
            Side-by-side <span className="font-serif" style={{ fontStyle: "italic", fontWeight: 500, color: "var(--cobalt)" }}>head-to-head</span> proof.
          </h2>
          <p className="bs-section-lead">
            Compare 2 to 4 mutual funds over aligned NAV horizons, inspect Sharpe/Sortino
            efficiency, and audit return correlation before allocating capital.
          </p>
        </div>

        {/* Interactive Scheme Chip Bar */}
        <div
          className="bs-card"
          style={{
            marginBottom: 18,
            display: "flex",
            flexWrap: "wrap",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 12,
          }}
        >
          <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8 }}>
            {compareIds.map((id, idx) => {
              const f = funds.find((x) => x.fund_id === id);
              const color = LINE_COLORS[idx % LINE_COLORS.length];
              return (
                <span
                  key={id}
                  className="bs-pill"
                  style={{
                    background: "#f8faff",
                    border: `1.5px solid ${color}`,
                    color: "var(--ink)",
                    padding: "6px 10px",
                    fontSize: 12,
                  }}
                >
                  <span style={{ width: 8, height: 8, borderRadius: 99, background: color }} />
                  <span>
                    {shortenSchemeName(f?.scheme_name ?? `Fund #${id}`, 24)} ({f?.plan === "Regular" ? "Reg" : "Dir"})
                  </span>
                  {compareIds.length > 2 && (
                    <button
                      type="button"
                      onClick={() => removeCandidate(id)}
                      aria-label={`Remove ${f?.scheme_name ?? id}`}
                      style={{
                        border: "none",
                        background: "transparent",
                        cursor: "pointer",
                        display: "inline-flex",
                        padding: 0,
                        color: "var(--muted)",
                      }}
                    >
                      <X size={13} />
                    </button>
                  )}
                </span>
              );
            })}
          </div>

          {compareIds.length < 4 && (
            <div style={{ display: "flex", alignItems: "center", gap: 6, maxWidth: "100%", minWidth: 0, flex: "1 1 220px", justifyContent: "flex-end" }}>
              <Plus size={14} color="#2147b8" style={{ flexShrink: 0 }} />
              <select
                id="compare-add-select"
                name="compareAddScheme"
                aria-label="Add scheme to comparison"
                value=""
                onChange={(e) => addCandidate(e.target.value)}
                className="bs-input"
                style={{ width: "min(270px, 100%)", maxWidth: "100%", minWidth: 0, fontSize: 12.5, padding: "7px 10px" }}
              >
                <option value="">+ Add scheme ({compareIds.length}/4)</option>
                {availableToAdd.map((f) => (
                  <option key={f.fund_id} value={f.fund_id}>
                    #{f.rank ?? "—"} {shortenSchemeName(f.scheme_name, 26)} [{f.plan || "Direct"}] ({f.category})
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>

        {/* Synchronized Curve + Comparative Matrix */}
        <div className="bs-card" style={{ display: "flex", flexDirection: "column", gap: 18 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10, fontSize: 12.5, color: "var(--muted)" }}>
            <strong style={{ color: "var(--ink)", fontSize: 14 }}>Synchronized Peer Growth Comparison (Index = 100)</strong>
            <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
              <div className="bs-tab-group" role="group" aria-label="Comparison timeframe">
                {COMPARE_WINDOWS.map((w) => {
                  const active = compareMonths === w.months;
                  return (
                    <button
                      key={w.label}
                      type="button"
                      onClick={() => setCompareMonths(w.months)}
                      className="bs-tab-btn"
                      style={{
                        background: active ? "var(--cobalt)" : "transparent",
                        color: active ? "#ffffff" : "#475569",
                        padding: "4px 9px",
                        fontSize: 11,
                      }}
                    >
                      {w.label}
                    </button>
                  );
                })}
              </div>
              <span>{loading ? "Aligning NAVs..." : `${data?.funds.length ?? 0} schemes aligned`}</span>
            </div>
          </div>

          {data && <MultiFundCurveSvg funds={data.funds} curves={data.curves} />}

          <div className="bs-table-scroll">
            <table className="bs-table">
              <thead>
                <tr>
                  <th>Scheme</th>
                  <th>Category</th>
                  <th>{horizon}m Rank / Prob</th>
                  <th>1Y CAGR</th>
                  <th>3Y CAGR</th>
                  <th>5Y Max DD</th>
                  <th>Sharpe 1Y</th>
                  <th>Calmar 3Y</th>
                  <th>TER</th>
                </tr>
              </thead>
              <tbody>
                {(data?.funds ?? []).map((row, idx) => (
                  <tr key={row.fund_id}>
                    <td style={{ fontWeight: 600 }}>
                      <button
                        type="button"
                        onClick={() => onInspectFund?.(row.fund_id)}
                        className="bs-inline-link-btn"
                        title="Open scheme inside Fund Explorer"
                      >
                        <span
                          style={{
                            display: "inline-block",
                            width: 8,
                            height: 8,
                            borderRadius: 99,
                            background: LINE_COLORS[idx % LINE_COLORS.length],
                            marginRight: 7,
                            flexShrink: 0,
                          }}
                        />
                        <span>
                          {shortenSchemeName(row.scheme_name, 28)}{" "}
                          <span style={{ fontSize: 10.5, color: row.plan === "Direct" ? "var(--gain)" : "var(--muted)" }}>
                            ({row.plan || "Direct"})
                          </span>
                        </span>
                      </button>
                    </td>
                    <td>{row.category}</td>
                    <td className="font-mono-num">
                      #{row.rank ?? "—"} ·{" "}
                      <strong style={{ color: "var(--cobalt)" }}>{formatPct(row.prob_outperform, 0)}</strong>
                    </td>
                    <td className="font-mono-num">{formatPct(row.ret_1y, 1, true)}</td>
                    <td
                      className="font-mono-num"
                      style={{
                        fontWeight: row.ret_3y === best3y ? 700 : 500,
                        color: row.ret_3y === best3y ? "var(--gain)" : "var(--ink)",
                      }}
                    >
                      {formatPct(row.ret_3y, 1, true)}
                    </td>
                    <td className="font-mono-num" style={{ color: "var(--loss)" }}>
                      {formatPct(row.max_dd_5y, 1)}
                    </td>
                    <td
                      className="font-mono-num"
                      style={{
                        fontWeight: row.sharpe_1y === bestSharpe ? 700 : 500,
                        color: row.sharpe_1y === bestSharpe ? "var(--cobalt)" : "var(--ink)",
                      }}
                    >
                      {row.sharpe_1y != null ? row.sharpe_1y.toFixed(2) : "—"}
                    </td>
                    <td className="font-mono-num">
                      {row.calmar_3y != null ? row.calmar_3y.toFixed(2) : "—"}
                    </td>
                    <td
                      className="font-mono-num"
                      style={{
                        fontWeight: row.expense_ratio === lowestTer ? 700 : 500,
                        color: row.expense_ratio === lowestTer ? "var(--gain)" : "var(--ink)",
                      }}
                    >
                      {row.expense_ratio != null ? `${row.expense_ratio.toFixed(2)}%` : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Pairwise Correlation Strip */}
          {data && data.correlation.length >= 2 && (
            <div style={{ paddingTop: 10, borderTop: "1px dashed var(--rule)" }}>
              <div style={{ fontSize: 12, fontWeight: 700, marginBottom: 8 }}>
                Pairwise Monthly Return Correlation Matrix (Lower = Stronger Diversification)
              </div>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                {data.funds.map((fi, i) =>
                  data.funds.slice(i + 1).map((fj, jj) => {
                    const j = i + 1 + jj;
                    const corr = data.correlation[i]?.[j];
                    if (corr === undefined) return null;
                    return (
                      <div
                        key={`${fi.fund_id}-${fj.fund_id}`}
                        className="bs-pill font-mono-num"
                        style={{
                          background: corr >= 0.85 ? "var(--amber-bg)" : "#eef3ff",
                          color: corr >= 0.85 ? "var(--amber)" : "var(--cobalt)",
                          fontSize: 11.5,
                        }}
                      >
                        <span>
                          {shortenSchemeName(fi.scheme_name, 15)} × {shortenSchemeName(fj.scheme_name, 15)}:
                        </span>
                        <strong>{corr.toFixed(2)}</strong>
                      </div>
                    );
                  })
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
