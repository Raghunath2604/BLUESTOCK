import { useRef, useState } from "react";
import { motion } from "framer-motion";
import type { CurvePoint, FundDriver, MacroSipPoint } from "../types";
import { formatInr } from "../api";

export type ChartScaleMode = "lumpsum" | "nav" | "index";

interface DualCurveProps {
  primary: CurvePoint[];
  secondary: CurvePoint[];
  primaryLabel: string;
  secondaryLabel: string;
  mode?: ChartScaleMode;
  height?: number;
}

export function RebasedDualCurve({
  primary,
  secondary,
  primaryLabel,
  secondaryLabel,
  mode = "lumpsum",
  height = 228,
}: DualCurveProps) {
  const width = 640;
  const padL = 56;
  const padR = 14;
  const padT = 16;
  const padB = 26;

  const svgRef = useRef<SVGSVGElement | null>(null);
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  if (!primary.length) {
    return (
      <div
        style={{
          height,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          color: "var(--muted)",
          fontSize: 13,
          background: "#f8faff",
          borderRadius: 12,
          border: "1px dashed var(--rule)",
        }}
      >
        Loading aligned NAV series...
      </div>
    );
  }

  const getMetricVal = (pt: CurvePoint) => {
    if (mode === "nav") return pt.nav ?? pt.value;
    if (mode === "lumpsum") return Math.round(100000 * (pt.value / 100));
    return pt.value;
  };

  const showSecondary = mode !== "nav" && secondary.length > 0;
  const allVals = [
    ...primary.map(getMetricVal),
    ...(showSecondary ? secondary.map(getMetricVal) : []),
  ];
  const minVal = Math.min(...allVals) * 0.96;
  const maxVal = Math.max(...allVals) * 1.03;
  const span = Math.max(maxVal - minVal, 1e-4);

  const toCoords = (pts: CurvePoint[]) => {
    const n = Math.max(pts.length - 1, 1);
    return pts.map((p, idx) => {
      const val = getMetricVal(p);
      const x = padL + (idx / n) * (width - padL - padR);
      const y = padT + (1 - (val - minVal) / span) * (height - padT - padB);
      return { x, y, date: p.date, value: val, rebased: p.value, nav: p.nav ?? null };
    });
  };

  const pCoords = toCoords(primary);
  const sCoords = showSecondary ? toCoords(secondary) : [];
  const toPath = (coords: Array<{ x: number; y: number }>) =>
    coords.map((c, idx) => `${idx === 0 ? "M" : "L"} ${c.x.toFixed(1)} ${c.y.toFixed(1)}`).join(" ");

  const pPath = toPath(pCoords);
  const sPath = toPath(sCoords);
  const areaPath =
    pCoords.length > 1
      ? `${pPath} L ${pCoords[pCoords.length - 1].x.toFixed(1)} ${(height - padB).toFixed(1)} L ${pCoords[0].x.toFixed(1)} ${(height - padB).toFixed(1)} Z`
      : "";

  const fmtTick = (v: number) => {
    if (mode === "lumpsum") return formatInr(v, true).replace("₹", "₹");
    if (mode === "nav") return `₹${v >= 100 ? Math.round(v) : v.toFixed(1)}`;
    return Math.round(v).toString();
  };

  const ticks = [0, 0.5, 1].map((t) => {
    const v = minVal + (1 - t) * span;
    const y = padT + t * (height - padT - padB);
    return { y, label: fmtTick(v) };
  });

  const firstDate = primary[0]?.date?.slice(0, 7) ?? "";
  const midDate = primary[Math.floor(primary.length / 2)]?.date?.slice(0, 7) ?? "";
  const lastDate = primary[primary.length - 1]?.date?.slice(0, 7) ?? "";

  const activeIndex = hoverIdx !== null && pCoords[hoverIdx] ? hoverIdx : pCoords.length - 1;
  const activePt = pCoords[activeIndex];
  const secMatch = sCoords.length
    ? sCoords[Math.min(Math.round((activeIndex / Math.max(pCoords.length - 1, 1)) * (sCoords.length - 1)), sCoords.length - 1)]
    : null;

  const pctChange = activePt ? activePt.rebased - 100 : 0;

  const updateHoverFromClientX = (clientX: number) => {
    const el = svgRef.current;
    if (!el || pCoords.length < 2) return;
    const rect = el.getBoundingClientRect();
    const relX = ((clientX - rect.left) / Math.max(rect.width, 1)) * width;
    const plotW = Math.max(width - padL - padR, 1);
    const ratio = Math.min(1, Math.max(0, (relX - padL) / plotW));
    setHoverIdx(Math.round(ratio * (pCoords.length - 1)));
  };

  return (
    <div>
      {/* Interactive Scrub HUD Header */}
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: 10,
          marginBottom: 10,
          padding: "8px 11px",
          background: "#f4f7ff",
          border: "1px solid #dbe4fb",
          borderRadius: 10,
          fontSize: 12,
        }}
      >
        <div style={{ display: "flex", alignItems: "center", flexWrap: "wrap", gap: 12 }}>
          <span className="font-mono-num" style={{ fontWeight: 700, color: "var(--ink)" }}>
            {activePt.date}
          </span>
          {activePt.nav !== null && (
            <span className="font-mono-num" style={{ color: "#2147b8", fontWeight: 700 }}>
              NAV: ₹{activePt.nav.toFixed(2)}
            </span>
          )}
          <span className="font-mono-num" style={{ fontWeight: 700, color: pctChange >= 0 ? "var(--gain)" : "var(--loss)" }}>
            {mode === "lumpsum"
              ? `₹1L -> ${formatInr(activePt.value, false)}`
              : `${primaryLabel}: ${fmtTick(activePt.value)}`}{" "}
            ({pctChange >= 0 ? "+" : ""}
            {pctChange.toFixed(1)}%)
          </span>
        </div>

        {showSecondary && secMatch && (
          <div className="font-mono-num" style={{ color: "var(--muted)", fontSize: 11.5 }}>
            {secondaryLabel}:{" "}
            <strong style={{ color: "#475569" }}>
              {mode === "lumpsum" ? formatInr(secMatch.value, false) : secMatch.value.toFixed(1)}
            </strong>{" "}
            ({secMatch.rebased - 100 >= 0 ? "+" : ""}
            {(secMatch.rebased - 100).toFixed(1)}%)
          </div>
        )}
      </div>

      <svg
        ref={svgRef}
        viewBox={`0 0 ${width} ${height}`}
        style={{ width: "100%", height: "auto", display: "block", cursor: "crosshair", touchAction: "pan-y" }}
        role="img"
        aria-label={`${primaryLabel} vs ${secondaryLabel} interactive AMFI growth trajectory`}
        onMouseMove={(e) => updateHoverFromClientX(e.clientX)}
        onMouseLeave={() => setHoverIdx(null)}
        onTouchMove={(e) => {
          if (e.touches[0]) updateHoverFromClientX(e.touches[0].clientX);
        }}
        onTouchEnd={() => setHoverIdx(null)}
      >
        <defs>
          <linearGradient id="bsDualArea" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#2147b8" stopOpacity="0.22" />
            <stop offset="100%" stopColor="#2147b8" stopOpacity="0.01" />
          </linearGradient>
        </defs>

        {ticks.map((tk) => (
          <g key={tk.y}>
            <line
              x1={padL}
              x2={width - padR}
              y1={tk.y}
              y2={tk.y}
              stroke="#e4eaf5"
              strokeDasharray="3 4"
              strokeWidth="1"
            />
            <text
              x={padL - 7}
              y={tk.y + 4}
              textAnchor="end"
              fontSize="10.5"
              fill="#64748b"
              fontFamily="JetBrains Mono, monospace"
            >
              {tk.label}
            </text>
          </g>
        ))}

        {areaPath && <path d={areaPath} fill="url(#bsDualArea)" />}
        {sPath && (
          <path
            d={sPath}
            fill="none"
            stroke="#94a3b8"
            strokeWidth="1.8"
            strokeDasharray="4 3"
          />
        )}
        <motion.path
          key={`${mode}-${primaryLabel}-${primary.length}-${primary[0]?.date}`}
          d={pPath}
          fill="none"
          stroke="#2147b8"
          strokeWidth="2.6"
          strokeLinecap="round"
          initial={{ opacity: 0.3 }}
          animate={{ opacity: 1 }}
          transition={{ duration: 0.35, ease: "easeOut" }}
        />

        {/* Interactive Crosshair & Marker Dots */}
        {activePt && (
          <g pointerEvents="none">
            <line
              x1={activePt.x}
              x2={activePt.x}
              y1={padT}
              y2={height - padB}
              stroke="#2147b8"
              strokeOpacity="0.4"
              strokeWidth="1.2"
              strokeDasharray="3 3"
            />
            {secMatch && (
              <circle
                cx={secMatch.x}
                cy={secMatch.y}
                r="4"
                fill="#ffffff"
                stroke="#64748b"
                strokeWidth="2"
              />
            )}
            <circle
              cx={activePt.x}
              cy={activePt.y}
              r="5.2"
              fill="#2147b8"
              stroke="#ffffff"
              strokeWidth="2"
            />
          </g>
        )}

        {[
          { x: padL, label: firstDate, anchor: "start" as const },
          { x: (padL + width - padR) / 2, label: midDate, anchor: "middle" as const },
          { x: width - padR, label: lastDate, anchor: "end" as const },
        ].map((dt) => (
          <text
            key={dt.label + dt.anchor}
            x={dt.x}
            y={height - 6}
            textAnchor={dt.anchor}
            fontSize="10.5"
            fill="#64748b"
            fontFamily="JetBrains Mono, monospace"
          >
            {dt.label}
          </text>
        ))}
      </svg>
    </div>
  );
}

interface FanChartProps {
  months: number[];
  p5: number[];
  p25: number[];
  p50: number[];
  p75: number[];
  p95: number[];
  invested: number[];
  height?: number;
}

export function MonteCarloFanSvg({
  months,
  p5,
  p25,
  p50,
  p75,
  p95,
  invested,
  height = 175,
}: FanChartProps) {
  const width = 320;
  const padL = 48;
  const padR = 10;
  const padT = 10;
  const padB = 22;

  if (!months.length || !p50.length) {
    return null;
  }

  const all = [...p5, ...p95, ...invested];
  const minVal = Math.min(...all, 0);
  const maxVal = Math.max(...all, 1);
  const span = Math.max(maxVal - minVal, 1);

  const mapX = (i: number) =>
    padL + (i / Math.max(months.length - 1, 1)) * (width - padL - padR);
  const mapY = (v: number) =>
    padT + (1 - (v - minVal) / span) * (height - padT - padB);

  const linePath = (arr: number[]) =>
    arr.map((v, i) => `${i === 0 ? "M" : "L"} ${mapX(i).toFixed(1)} ${mapY(v).toFixed(1)}`).join(" ");

  const bandPath = (upper: number[], lower: number[]) => {
    const top = upper.map((v, i) => `${i === 0 ? "M" : "L"} ${mapX(i).toFixed(1)} ${mapY(v).toFixed(1)}`);
    const bot = [...lower]
      .reverse()
      .map((v, ri) => {
        const idx = lower.length - 1 - ri;
        return `L ${mapX(idx).toFixed(1)} ${mapY(v).toFixed(1)}`;
      });
    return `${top.join(" ")} ${bot.join(" ")} Z`;
  };

  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      style={{ width: "100%", height: "auto", display: "block" }}
      role="img"
      aria-label="Monte Carlo wealth cone P5 to P95"
    >
      {[0.2, 0.6, 1].map((t) => {
        const val = minVal + (1 - t) * span;
        const y = padT + t * (height - padT - padB);
        return (
          <g key={t}>
            <line x1={padL} x2={width - padR} y1={y} y2={y} stroke="#e2e8f0" strokeDasharray="3 3" />
            <text
              x={padL - 5}
              y={y + 3}
              textAnchor="end"
              fontSize="9"
              fill="#64748b"
              fontFamily="JetBrains Mono, monospace"
            >
              {formatInr(val, true).replace("₹", "")}
            </text>
          </g>
        );
      })}
      <path d={bandPath(p95, p5)} fill="rgba(59, 102, 245, 0.14)" />
      <path d={bandPath(p75, p25)} fill="rgba(33, 71, 184, 0.25)" />
      <path d={linePath(invested)} fill="none" stroke="#94a3b8" strokeWidth="1.5" strokeDasharray="3 3" />
      <motion.path
        key={linePath(p50).slice(0, 24)}
        d={linePath(p50)}
        fill="none"
        stroke="#0d826f"
        strokeWidth="2.4"
        initial={{ opacity: 0.25 }}
        animate={{ opacity: 1 }}
        transition={{ duration: 0.45, ease: "easeOut" }}
      />
      <text x={padL} y={height - 5} fontSize="9.5" fill="#64748b" fontFamily="JetBrains Mono, monospace">
        M0
      </text>
      <text
        x={(padL + width - padR) / 2}
        y={height - 5}
        textAnchor="middle"
        fontSize="9.5"
        fill="#64748b"
        fontFamily="JetBrains Mono, monospace"
      >
        M{months[Math.floor(months.length / 2)]}
      </text>
      <text
        x={width - padR}
        y={height - 5}
        textAnchor="end"
        fontSize="9.5"
        fill="#64748b"
        fontFamily="JetBrains Mono, monospace"
      >
        M{months[months.length - 1]}
      </text>
    </svg>
  );
}

export function DivergingDriverBars({ drivers }: { drivers: FundDriver[] }) {
  if (!drivers.length) {
    return (
      <div style={{ color: "var(--muted)", fontSize: 13 }}>
        No out-of-median feature drivers computed yet.
      </div>
    );
  }
  const maxAbs = Math.max(...drivers.map((d) => Math.abs(d.impact_pts)), 1);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 9 }}>
      {drivers.slice(0, 6).map((d) => {
        const pos = d.impact_pts >= 0;
        const pctWidth = Math.min(Math.abs(d.impact_pts) / maxAbs, 1) * 100;
        return (
          <div key={d.feature}>
            <div
              style={{
                display: "flex",
                justifyContent: "space-between",
                fontSize: 12.5,
                marginBottom: 4,
              }}
            >
              <span style={{ color: "#1e293b", fontWeight: 500 }}>{d.label}</span>
              <span
                className="font-mono-num"
                style={{
                  fontWeight: 600,
                  color: pos ? "var(--gain)" : "var(--loss)",
                }}
              >
                {pos ? "+" : ""}
                {d.impact_pts.toFixed(1)} pts
              </span>
            </div>
            <div
              style={{
                height: 7,
                background: "#eef2fb",
                borderRadius: 999,
                overflow: "hidden",
              }}
            >
              <motion.div
                initial={{ width: 0 }}
                whileInView={{ width: `${Math.max(pctWidth, 5)}%` }}
                viewport={{ once: true }}
                transition={{ duration: 0.45, ease: "easeOut" }}
                style={{
                  height: "100%",
                  borderRadius: 999,
                  background: pos
                    ? "linear-gradient(90deg, #0d826f 0%, #20a891 100%)"
                    : "linear-gradient(90deg, #dc5247 0%, #be3b31 100%)",
                }}
              />
            </div>
          </div>
        );
      })}
    </div>
  );
}

export function MacroSipBarSvg({ data }: { data: MacroSipPoint[] }) {
  const slice = data.slice(-12);
  if (!slice.length) {
    return null;
  }
  const maxInflow = Math.max(...slice.map((d) => d.sip_inflow_crore), 1);

  return (
    <div style={{ display: "flex", alignItems: "flex-end", gap: 6, height: 120, paddingTop: 12 }}>
      {slice.map((d, idx) => {
        const hPct = Math.max((d.sip_inflow_crore / maxInflow) * 100, 8);
        const isLast = idx === slice.length - 1;
        return (
          <div
            key={d.month}
            style={{
              flex: 1,
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              height: "100%",
              justifyContent: "flex-end",
              gap: 5,
            }}
            title={`${d.month}: ₹${d.sip_inflow_crore.toLocaleString("en-IN")} Cr`}
          >
            <motion.div
              initial={{ height: 0 }}
              whileInView={{ height: `${hPct}%` }}
              viewport={{ once: true }}
              transition={{ duration: 0.4, delay: idx * 0.025 }}
              style={{
                width: "100%",
                borderRadius: "6px 6px 2px 2px",
                background: isLast
                  ? "linear-gradient(180deg, #2147b8 0%, #3b66f5 100%)"
                  : "#cbd9fa",
              }}
            />
            <span
              className="font-mono-num"
              style={{
                fontSize: 9.5,
                color: isLast ? "var(--cobalt)" : "var(--muted)",
                fontWeight: isLast ? 700 : 500,
              }}
            >
              {d.month.slice(2)}
            </span>
          </div>
        );
      })}
    </div>
  );
}

interface SipScheduleBarProps {
  schedule: Array<{
    year: number;
    invested: number;
    earnings: number;
    nominal_value: number;
    real_value: number;
  }>;
}

export function SipStackedBarSvg({ schedule }: SipScheduleBarProps) {
  if (!schedule.length) {
    return null;
  }
  const maxNom = Math.max(...schedule.map((s) => s.nominal_value), 1);

  const compact = schedule.length > 14;
  return (
    <div style={{ display: "flex", alignItems: "flex-end", gap: compact ? 3 : 6, height: 180, paddingTop: 14 }}>
      {schedule.map((s) => {
        const invH = (s.invested / maxNom) * 100;
        const earnH = Math.max(s.earnings, 0) / maxNom * 100;
        const showLabel = !compact || s.year === 1 || s.year === schedule.length || (s.year % 4 === 0 && s.year <= schedule.length - 3);
        return (
          <div
            key={s.year}
            style={{
              flex: 1,
              height: "100%",
              display: "flex",
              flexDirection: "column",
              justifyContent: "flex-end",
              alignItems: "center",
              gap: 4,
              minWidth: 0,
            }}
            title={`Year ${s.year}: Invested ${formatInr(s.invested)}, Corpus ${formatInr(s.nominal_value)} (Real ${formatInr(s.real_value)})`}
          >
            <div
              style={{
                width: "100%",
                height: `${Math.max(invH + earnH, 4)}%`,
                display: "flex",
                flexDirection: "column",
                borderRadius: "6px 6px 2px 2px",
                overflow: "hidden",
              }}
            >
              <div
                style={{
                  flex: Math.max(earnH, 0.5),
                  background: "linear-gradient(180deg, #0d826f 0%, #21a690 100%)",
                }}
              />
              <div
                style={{
                  flex: Math.max(invH, 0.5),
                  background: "#2147b8",
                }}
              />
            </div>
            <span
              className="font-mono-num"
              style={{
                fontSize: compact ? 9 : 10,
                color: "var(--muted)",
                height: 12,
                lineHeight: "12px",
                whiteSpace: "nowrap",
              }}
            >
              {showLabel ? `Y${s.year}` : ""}
            </span>
          </div>
        );
      })}
    </div>
  );
}
