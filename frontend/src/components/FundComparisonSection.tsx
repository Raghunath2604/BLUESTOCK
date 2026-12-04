import { GitCompare, Plus, X } from "lucide-react";
import { compareFunds, formatPct, shortenSchemeName } from "../api";
import { useEffect, useState } from "react";
import type { CurvePoint, FundCompareResponse, FundSummary } from "../types";

interface FundComparisonSectionProps {
  funds: FundSummary[];
  compareIds: number[];
  onCompareIdsChange: (ids: number[]) => void;
  horizon: number;
}

const LINE_COLORS = ["#2147b8", "#0d826f", "#7c3aed", "#d97706"];

function MultiFundCurveSvg({
  funds,
  curves,
}: {
  funds: FundCompareResponse["funds"];
  curves: Record<string, CurvePoint[]>;
}) {
  const width = 760;
  const height = 225;
  const padL = 44;
  const padR = 14;
  const padT = 14;
  const padB = 26;

  const seriesList = funds
    .map((f, idx) => ({
      fund: f,
      color: LINE_COLORS[idx % LINE_COLORS.length],
      pts: curves[String(f.fund_id)] ?? [],
    }))
    .filter((s) => s.pts.length >= 2);

  if (!seriesList.length) {
    return (
      <div style={{ padding: 28, textAlign: "center", color: "var(--muted)", fontSize: 13 }}>
        Select 2–4 schemes to plot aligned cumulative trajectories.
      </div>
    );
  }

  const allVals = seriesList.flatMap((s) => s.pts.map((p) => p.value));
  const minVal = Math.min(...allVals) * 0.96;
  const maxVal = Math.max(...allVals) * 1.03;
  const span = Math.max(maxVal - minVal, 1);

  const buildPath = (pts: CurvePoint[]) => {
    const n = Math.max(pts.length - 1, 1);
    return pts
      .map((p, i) => {
        const x = padL + (i / n) * (width - padL - padR);
        const y = padT + (1 - (p.value - minVal) / span) * (height - padT - padB);
        return `${i === 0 ? "M" : "L"} ${x.toFixed(1)} ${y.toFixed(1)}`;
      })
      .join(" ");
  };

  const basePts = seriesList[0].pts;
  const firstDate = basePts[0]?.date?.slice(0, 7) ?? "";
  const midDate = basePts[Math.floor(basePts.length / 2)]?.date?.slice(0, 7) ?? "";
  const lastDate = basePts[basePts.length - 1]?.date?.slice(0, 7) ?? "";

  return (
    <div>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 14, marginBottom: 10 }}>
        {seriesList.map((s) => {
          const lastVal = s.pts[s.pts.length - 1]?.value;
          return (
            <span
              key={s.fund.fund_id}
              style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 12.5, fontWeight: 600 }}
            >
              <span style={{ width: 12, height: 3, borderRadius: 2, background: s.color }} />
              <span>{shortenSchemeName(s.fund.scheme_name, 26)}</span>
              {lastVal !== undefined && (
                <span className="font-mono-num" style={{ color: s.color }}>
                  ({lastVal.toFixed(1)})
                </span>
              )}
            </span>
          );
        })}
      </div>

      <svg viewBox={`0 0 ${width} ${height}`} style={{ width: "100%", height: "auto", display: "block" }}>
        {[0, 0.5, 1].map((t) => {
          const val = minVal + (1 - t) * span;
          const y = padT + t * (height - padT - padB);
          return (
            <g key={t}>
              <line x1={padL} x2={width - padR} y1={y} y2={y} stroke="#e2e8f0" strokeDasharray="3 4" />
              <text
                x={padL - 7}
                y={y + 4}
                textAnchor="end"
                fontSize="10.5"
                fill="#64748b"
                fontFamily="JetBrains Mono, monospace"
              >
                {Math.round(val)}
              </text>
            </g>
          );
        })}
        {seriesList.map((s) => (
          <path
            key={s.fund.fund_id}
            d={buildPath(s.pts)}
            fill="none"
            stroke={s.color}
            strokeWidth="2.4"
            strokeLinecap="round"
          />
        ))}
        <text x={padL} y={height - 6} fontSize="10.5" fill="#64748b" fontFamily="JetBrains Mono, monospace">
          {firstDate}
        </text>
        <text
          x={(padL + width - padR) / 2}
          y={height - 6}
          textAnchor="middle"
          fontSize="10.5"
          fill="#64748b"
          fontFamily="JetBrains Mono, monospace"
        >
          {midDate}
        </text>
        <text
          x={width - padR}
          y={height - 6}
          textAnchor="end"
          fontSize="10.5"
          fill="#64748b"
          fontFamily="JetBrains Mono, monospace"
        >
          {lastDate}
        </text>
      </svg>
    </div>
  );
}

export function FundComparisonSection({
  funds,
  compareIds,
  onCompareIdsChange,
  horizon,
}: FundComparisonSectionProps) {
  const [data, setData] = useState<FundCompareResponse | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (compareIds.length < 2) return;
    let active = true;
    setLoading(true);
    compareFunds(compareIds, horizon, 36)
      .then((res) => {
        if (active) setData(res);
      })
      .catch(() => {
        // Keep last valid comparison state cleanly
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [compareIds, horizon]);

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
                  <span>{shortenSchemeName(f?.scheme_name ?? `Fund #${id}`, 28)}</span>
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
                aria-label="Add scheme to comparison"
                value=""
                onChange={(e) => addCandidate(e.target.value)}
                className="bs-input"
                style={{ width: "min(270px, 100%)", maxWidth: "100%", minWidth: 0, fontSize: 12.5, padding: "7px 10px" }}
              >
                <option value="">+ Add scheme ({compareIds.length}/4)</option>
                {availableToAdd.slice(0, 60).map((f) => (
                  <option key={f.fund_id} value={f.fund_id}>
                    #{f.rank ?? "—"} {shortenSchemeName(f.scheme_name, 30)} ({f.category})
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>

        {/* Synchronized Curve + Comparative Matrix */}
        <div className="bs-card" style={{ display: "flex", flexDirection: "column", gap: 18 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: 12.5, color: "var(--muted)" }}>
            <strong style={{ color: "var(--ink)", fontSize: 14 }}>Aligned Cumulative NAV Comparison (Base = 100)</strong>
            <span>{loading ? "Aligning overlapping NAVs..." : `${data?.funds.length ?? 0} schemes aligned`}</span>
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
                      <span
                        style={{
                          display: "inline-block",
                          width: 8,
                          height: 8,
                          borderRadius: 99,
                          background: LINE_COLORS[idx % LINE_COLORS.length],
                          marginRight: 7,
                        }}
                      />
                      {shortenSchemeName(row.scheme_name, 32)}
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
