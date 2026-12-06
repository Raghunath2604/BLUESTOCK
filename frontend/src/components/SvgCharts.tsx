import { useMemo, useRef, useState } from "react";
import { motion } from "framer-motion";
import type { CurvePoint, FundCompareResponse, FundDriver, MacroSipPoint } from "../types";
import { formatInr, shortenSchemeName } from "../api";

export type ChartScaleMode = "lumpsum" | "nav" | "index" | "drawdown";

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

  const geometry = useMemo(() => {
    if (!primary.length) return null;

    const withDrawdown = (pts: CurvePoint[]) => {
      let peak = -Infinity;
      return pts.map((p) => {
        const raw = p.nav ?? p.value;
        if (raw > peak) peak = raw;
        const dd = peak > 0 ? (raw / peak - 1) * 100 : 0;
        return { ...p, dd };
      });
    };

    const pEnriched = withDrawdown(primary);
    const sEnriched = withDrawdown(secondary);

    const getMetricVal = (pt: CurvePoint & { dd: number }) => {
      if (mode === "nav") return pt.nav ?? pt.value;
      if (mode === "lumpsum") return Math.round(100000 * (pt.value / 100));
      if (mode === "drawdown") return Number(pt.dd.toFixed(2));
      return pt.value;
    };

    const showSecondary = mode !== "nav" && sEnriched.length > 0;
    const allVals = [
      ...pEnriched.map(getMetricVal),
      ...(showSecondary ? sEnriched.map(getMetricVal) : []),
    ];
    const minRaw = Math.min(...allVals);
    const maxRaw = Math.max(...allVals);
    const minVal = mode === "drawdown" ? minRaw * 1.08 - 0.5 : minRaw * 0.96;
    const maxVal = mode === "drawdown" ? 0.5 : maxRaw * 1.03;
    const span = Math.max(maxVal - minVal, 1e-4);

    const toCoords = (pts: Array<CurvePoint & { dd: number }>) => {
      const n = Math.max(pts.length - 1, 1);
      return pts.map((p, idx) => {
        const val = getMetricVal(p);
        const x = padL + (idx / n) * (width - padL - padR);
        const y = padT + (1 - (val - minVal) / span) * (height - padT - padB);
        return { x, y, date: p.date, value: val, rebased: p.value, nav: p.nav ?? null };
      });
    };

    const pCoords = toCoords(pEnriched);
    const sCoords = showSecondary ? toCoords(sEnriched) : [];
    const toPath = (coords: Array<{ x: number; y: number }>) =>
      coords.map((c, idx) => `${idx === 0 ? "M" : "L"} ${c.x.toFixed(1)} ${c.y.toFixed(1)}`).join(" ");

    const pPath = toPath(pCoords);
    const sPath = toPath(sCoords);
    const areaPath =
      pCoords.length > 1
        ? `${pPath} L ${pCoords[pCoords.length - 1].x.toFixed(1)} ${(height - padB).toFixed(1)} L ${pCoords[0].x.toFixed(1)} ${(height - padB).toFixed(1)} Z`
        : "";

    const fmtTick = (v: number) => {
      if (mode === "lumpsum") {
        if (maxRaw >= 150000) return `₹${(v / 1e5).toFixed(1)} L`;
        return formatInr(v, true);
      }
      if (mode === "nav") return `₹${v >= 100 ? Math.round(v) : v.toFixed(1)}`;
      if (mode === "drawdown") return `${v.toFixed(1)}%`;
      return Math.round(v).toString();
    };

    const ticks = [0, 0.33, 0.67, 1].map((t) => {
      const v = minVal + (1 - t) * span;
      const y = padT + t * (height - padT - padB);
      return { y, label: fmtTick(v) };
    });

    const dateMarks = [0, 0.25, 0.5, 0.75, 1].map((frac, idx, arr) => {
      const pIdx = Math.min(primary.length - 1, Math.round(frac * Math.max(primary.length - 1, 0)));
      const x = padL + frac * (width - padL - padR);
      const anchor = idx === 0 ? ("start" as const) : idx === arr.length - 1 ? ("end" as const) : ("middle" as const);
      return { x, label: primary[pIdx]?.date?.slice(0, 7) ?? "", anchor, key: `${idx}-${pIdx}` };
    });

    return { pCoords, sCoords, pPath, sPath, areaPath, ticks, dateMarks, showSecondary, fmtTick };
  }, [primary, secondary, mode, height]);

  if (!geometry) {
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

  const { pCoords, sCoords, pPath, sPath, areaPath, ticks, dateMarks, showSecondary, fmtTick } = geometry;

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
          <span
            className="font-mono-num"
            style={{
              fontWeight: 700,
              color:
                mode === "drawdown"
                  ? "var(--loss)"
                  : pctChange >= 0
                  ? "var(--gain)"
                  : "var(--loss)",
            }}
          >
            {mode === "lumpsum"
              ? `₹1L -> ${formatInr(activePt.value, false)}`
              : `${primaryLabel}: ${fmtTick(activePt.value)}`}{" "}
            {mode !== "drawdown" && `(${pctChange >= 0 ? "+" : ""}${pctChange.toFixed(1)}%)`}
          </span>
        </div>

        {showSecondary && secMatch && (
          <div className="font-mono-num" style={{ color: "var(--muted)", fontSize: 11.5 }}>
            {secondaryLabel}:{" "}
            <strong style={{ color: "#475569" }}>
              {mode === "lumpsum" ? formatInr(secMatch.value, false) : fmtTick(secMatch.value)}
            </strong>{" "}
            {mode !== "drawdown" && `(${secMatch.rebased - 100 >= 0 ? "+" : ""}${(secMatch.rebased - 100).toFixed(1)}%)`}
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
            <stop offset="0%" stopColor={mode === "drawdown" ? "#be3b31" : "#2147b8"} stopOpacity="0.22" />
            <stop offset="100%" stopColor={mode === "drawdown" ? "#be3b31" : "#2147b8"} stopOpacity="0.01" />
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
          stroke={mode === "drawdown" ? "#be3b31" : "#2147b8"}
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
              stroke={mode === "drawdown" ? "#be3b31" : "#2147b8"}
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
              fill={mode === "drawdown" ? "#be3b31" : "#2147b8"}
              stroke="#ffffff"
              strokeWidth="2"
            />
          </g>
        )}

        {dateMarks.map((dt) => (
          <text
            key={dt.key}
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

const COMPARE_LINE_COLORS = ["#2147b8", "#0d826f", "#7c3aed", "#d97706"];

export function MultiFundCurveSvg({
  funds,
  curves,
}: {
  funds: FundCompareResponse["funds"];
  curves: Record<string, CurvePoint[]>;
}) {
  const width = 760;
  const height = 235;
  const padL = 48;
  const padR = 14;
  const padT = 14;
  const padB = 26;
  const svgRef = useRef<SVGSVGElement | null>(null);
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  const chartData = useMemo(() => {
    const seriesList = funds
      .map((f, idx) => ({
        fund: f,
        color: COMPARE_LINE_COLORS[idx % COMPARE_LINE_COLORS.length],
        pts: curves[String(f.fund_id)] ?? [],
      }))
      .filter((s) => s.pts.length >= 2);

    if (!seriesList.length) return null;

    const allVals = seriesList.flatMap((s) => s.pts.map((p) => p.value));
    const minVal = Math.min(...allVals) * 0.96;
    const maxVal = Math.max(...allVals) * 1.03;
    const span = Math.max(maxVal - minVal, 1);

    const toCoords = (pts: CurvePoint[]) => {
      const n = Math.max(pts.length - 1, 1);
      return pts.map((p, i) => ({
        x: padL + (i / n) * (width - padL - padR),
        y: padT + (1 - (p.value - minVal) / span) * (height - padT - padB),
        date: p.date,
        value: p.value,
      }));
    };

    const buildPath = (coords: Array<{ x: number; y: number }>) =>
      coords.map((c, i) => `${i === 0 ? "M" : "L"} ${c.x.toFixed(1)} ${c.y.toFixed(1)}`).join(" ");

    const coordSeries = seriesList.map((s) => {
      const coords = toCoords(s.pts);
      return { ...s, coords, path: buildPath(coords) };
    });

    const basePts = seriesList[0].pts;
    const dateMarks = [0, 0.33, 0.67, 1].map((frac, idx, arr) => {
      const pIdx = Math.min(basePts.length - 1, Math.round(frac * Math.max(basePts.length - 1, 0)));
      return {
        key: `${idx}-${pIdx}`,
        x: padL + frac * (width - padL - padR),
        label: basePts[pIdx]?.date?.slice(0, 7) ?? "",
        anchor: idx === 0 ? ("start" as const) : idx === arr.length - 1 ? ("end" as const) : ("middle" as const),
      };
    });

    const yTicks = [0, 0.33, 0.67, 1].map((t) => ({
      t,
      val: minVal + (1 - t) * span,
      y: padT + t * (height - padT - padB),
    }));

    return { coordSeries, basePts, dateMarks, yTicks };
  }, [funds, curves]);

  if (!chartData) {
    return (
      <div style={{ padding: 28, textAlign: "center", color: "var(--muted)", fontSize: 13 }}>
        Select 2–4 schemes to plot aligned cumulative trajectories.
      </div>
    );
  }

  const { coordSeries, basePts, dateMarks, yTicks } = chartData;
  const activeIdx = hoverIdx !== null && basePts[hoverIdx] ? hoverIdx : basePts.length - 1;
  const activeDate = basePts[activeIdx]?.date ?? "";
  const activeX = coordSeries[0].coords[Math.min(activeIdx, coordSeries[0].coords.length - 1)]?.x ?? width - padR;

  const updateHover = (clientX: number) => {
    const el = svgRef.current;
    if (!el || basePts.length < 2) return;
    const rect = el.getBoundingClientRect();
    const relX = ((clientX - rect.left) / Math.max(rect.width, 1)) * width;
    const plotW = Math.max(width - padL - padR, 1);
    const ratio = Math.min(1, Math.max(0, (relX - padL) / plotW));
    setHoverIdx(Math.round(ratio * (basePts.length - 1)));
  };

  return (
    <div>
      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          justifyContent: "space-between",
          alignItems: "center",
          gap: 10,
          marginBottom: 10,
          padding: "8px 11px",
          background: "#f4f7ff",
          border: "1px solid #dbe4fb",
          borderRadius: 10,
        }}
      >
        <div style={{ display: "flex", flexWrap: "wrap", gap: 14 }}>
          {coordSeries.map((s) => {
            const matchIdx = Math.min(
              Math.round((activeIdx / Math.max(basePts.length - 1, 1)) * (s.coords.length - 1)),
              s.coords.length - 1
            );
            const ptVal = s.coords[matchIdx]?.value;
            return (
              <span
                key={s.fund.fund_id}
                style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 12.5, fontWeight: 600 }}
              >
                <span style={{ width: 12, height: 3, borderRadius: 2, background: s.color }} />
                <span>{shortenSchemeName(s.fund.scheme_name, 24)}</span>
                {ptVal !== undefined && (
                  <span className="font-mono-num" style={{ color: s.color }}>
                    {ptVal.toFixed(1)}
                  </span>
                )}
              </span>
            );
          })}
        </div>
        {activeDate && (
          <span className="font-mono-num" style={{ fontSize: 11.5, fontWeight: 700, color: "var(--muted)" }}>
            {activeDate}
          </span>
        )}
      </div>

      <svg
        ref={svgRef}
        viewBox={`0 0 ${width} ${height}`}
        style={{ width: "100%", height: "auto", display: "block", cursor: "crosshair", touchAction: "pan-y" }}
        onMouseMove={(e) => updateHover(e.clientX)}
        onMouseLeave={() => setHoverIdx(null)}
        onTouchMove={(e) => {
          if (e.touches[0]) updateHover(e.touches[0].clientX);
        }}
        onTouchEnd={() => setHoverIdx(null)}
      >
        {yTicks.map(({ t, val, y }) => (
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
        ))}
        {coordSeries.map((s) => (
          <path
            key={s.fund.fund_id}
            d={s.path}
            fill="none"
            stroke={s.color}
            strokeWidth="2.4"
            strokeLinecap="round"
          />
        ))}
        <g pointerEvents="none">
          <line x1={activeX} x2={activeX} y1={padT} y2={height - padB} stroke="#2147b8" strokeOpacity="0.35" strokeDasharray="3 3" />
          {coordSeries.map((s) => {
            const matchIdx = Math.min(
              Math.round((activeIdx / Math.max(basePts.length - 1, 1)) * (s.coords.length - 1)),
              s.coords.length - 1
            );
            const pt = s.coords[matchIdx];
            return pt ? <circle key={s.fund.fund_id} cx={pt.x} cy={pt.y} r="4.2" fill={s.color} stroke="#ffffff" strokeWidth="1.8" /> : null;
          })}
        </g>
        {dateMarks.map((dm) => (
          <text
            key={dm.key}
            x={dm.x}
            y={height - 6}
            textAnchor={dm.anchor}
            fontSize="10.5"
            fill="#64748b"
            fontFamily="JetBrains Mono, monospace"
          >
            {dm.label}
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
  const svgRef = useRef<SVGSVGElement | null>(null);
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  const fanGeometry = useMemo(() => {
    if (!months.length || !p50.length) return null;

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

    const p50Path = linePath(p50);
    return {
      minVal,
      span,
      outerBand: bandPath(p95, p5),
      innerBand: bandPath(p75, p25),
      investedPath: linePath(invested),
      p50Path,
      p50Key: p50Path.slice(0, 24),
      yTicks: [0.2, 0.6, 1].map((t) => ({
        t,
        val: minVal + (1 - t) * span,
        y: padT + t * (height - padT - padB),
      })),
    };
  }, [months, p5, p25, p50, p75, p95, invested, height]);

  if (!fanGeometry) {
    return null;
  }

  const mapX = (i: number) =>
    padL + (i / Math.max(months.length - 1, 1)) * (width - padL - padR);
  const mapY = (v: number) =>
    padT + (1 - (v - fanGeometry.minVal) / fanGeometry.span) * (height - padT - padB);

  const activeIdx = hoverIdx !== null && p50[hoverIdx] !== undefined ? hoverIdx : months.length - 1;
  const updateHover = (clientX: number) => {
    const el = svgRef.current;
    if (!el || months.length < 2) return;
    const rect = el.getBoundingClientRect();
    const relX = ((clientX - rect.left) / Math.max(rect.width, 1)) * width;
    const plotW = Math.max(width - padL - padR, 1);
    const ratio = Math.min(1, Math.max(0, (relX - padL) / plotW));
    setHoverIdx(Math.round(ratio * (months.length - 1)));
  };

  return (
    <div>
      <div
        className="font-mono-num"
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          fontSize: 10,
          color: "var(--muted)",
          background: "#f4f7ff",
          borderRadius: 7,
          padding: "4px 8px",
          marginBottom: 4,
          gap: 6,
        }}
      >
        <span style={{ fontWeight: 700, color: "var(--ink)" }}>
          M{months[activeIdx]} · Med {formatInr(p50[activeIdx], true)}
        </span>
        <span>
          P5–P95: {formatInr(p5[activeIdx], true)}–{formatInr(p95[activeIdx], true)}
        </span>
      </div>
      <svg
        ref={svgRef}
        viewBox={`0 0 ${width} ${height}`}
        style={{ width: "100%", height: "auto", display: "block", cursor: "crosshair", touchAction: "pan-y" }}
        role="img"
        aria-label="Monte Carlo wealth cone P5 to P95"
        onMouseMove={(e) => updateHover(e.clientX)}
        onMouseLeave={() => setHoverIdx(null)}
        onTouchMove={(e) => {
          if (e.touches[0]) updateHover(e.touches[0].clientX);
        }}
        onTouchEnd={() => setHoverIdx(null)}
      >
        {fanGeometry.yTicks.map(({ t, val, y }) => (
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
        ))}
        <path d={fanGeometry.outerBand} fill="rgba(59, 102, 245, 0.14)" />
        <path d={fanGeometry.innerBand} fill="rgba(33, 71, 184, 0.25)" />
        <path d={fanGeometry.investedPath} fill="none" stroke="#94a3b8" strokeWidth="1.5" strokeDasharray="3 3" />
        <motion.path
          key={fanGeometry.p50Key}
          d={fanGeometry.p50Path}
          fill="none"
          stroke="#0d826f"
          strokeWidth="2.4"
          initial={{ opacity: 0.25 }}
          animate={{ opacity: 1 }}
          transition={{ duration: 0.45, ease: "easeOut" }}
        />
        <g pointerEvents="none">
          <line
            x1={mapX(activeIdx)}
            x2={mapX(activeIdx)}
            y1={padT}
            y2={height - padB}
            stroke="#0d826f"
            strokeOpacity="0.4"
            strokeDasharray="3 3"
          />
          <circle
            cx={mapX(activeIdx)}
            cy={mapY(p50[activeIdx])}
            r="4.2"
            fill="#0d826f"
            stroke="#ffffff"
            strokeWidth="1.6"
          />
        </g>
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
    </div>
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
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);
  if (!slice.length) {
    return null;
  }
  const maxInflow = Math.max(...slice.map((d) => d.sip_inflow_crore), 1);
  const activeIdx = hoverIdx !== null && slice[hoverIdx] ? hoverIdx : slice.length - 1;
  const activePt = slice[activeIdx];

  return (
    <div>
      <div
        className="font-mono-num"
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          fontSize: 11,
          color: "var(--muted)",
          background: "#f4f7ff",
          borderRadius: 8,
          padding: "5px 9px",
          marginBottom: 6,
          gap: 8,
        }}
      >
        <strong style={{ color: "var(--cobalt)" }}>{activePt.month}</strong>
        <span>
          ₹{activePt.sip_inflow_crore.toLocaleString("en-IN")} Cr
          {activePt.yoy_growth_pct != null ? ` (+${activePt.yoy_growth_pct.toFixed(1)}% YoY)` : ""}
        </span>
      </div>
      <div style={{ display: "flex", alignItems: "flex-end", gap: 6, height: 112, paddingTop: 6 }}>
        {slice.map((d, idx) => {
          const hPct = Math.max((d.sip_inflow_crore / maxInflow) * 100, 8);
          const isActive = idx === activeIdx;
          return (
            <button
              key={d.month}
              type="button"
              onMouseEnter={() => setHoverIdx(idx)}
              onFocus={() => setHoverIdx(idx)}
              onClick={() => setHoverIdx(idx)}
              style={{
                flex: 1,
                border: "none",
                background: "transparent",
                padding: 0,
                cursor: "pointer",
                display: "flex",
                flexDirection: "column",
                alignItems: "center",
                height: "100%",
                justifyContent: "flex-end",
                gap: 5,
              }}
              aria-label={`${d.month}: ₹${d.sip_inflow_crore.toLocaleString("en-IN")} Cr`}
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
                  background: isActive
                    ? "linear-gradient(180deg, #2147b8 0%, #3b66f5 100%)"
                    : "#cbd9fa",
                }}
              />
              <span
                className="font-mono-num"
                style={{
                  fontSize: 9.5,
                  color: isActive ? "var(--cobalt)" : "var(--muted)",
                  fontWeight: isActive ? 700 : 500,
                }}
              >
                {d.month.slice(2)}
              </span>
            </button>
          );
        })}
      </div>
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
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);
  if (!schedule.length) {
    return null;
  }
  const maxNom = Math.max(...schedule.map((s) => s.nominal_value), 1);
  const compact = schedule.length > 14;
  const activeIdx = hoverIdx !== null && schedule[hoverIdx] ? hoverIdx : schedule.length - 1;
  const activeRow = schedule[activeIdx];

  return (
    <div>
      <div
        className="font-mono-num"
        style={{
          display: "flex",
          justifyContent: "space-between",
          flexWrap: "wrap",
          gap: 8,
          fontSize: 11,
          background: "#f4f7ff",
          border: "1px solid #dbe4fb",
          borderRadius: 8,
          padding: "5px 9px",
          marginBottom: 6,
          color: "var(--muted)",
        }}
      >
        <strong style={{ color: "var(--cobalt)" }}>Year {activeRow.year}</strong>
        <span>
          Invested {formatInr(activeRow.invested, true)} + Gains {formatInr(activeRow.earnings, true)} ={" "}
          <strong style={{ color: "var(--ink)" }}>{formatInr(activeRow.nominal_value, true)}</strong>
        </span>
      </div>
      <div style={{ display: "flex", alignItems: "flex-end", gap: compact ? 3 : 6, height: 170, paddingTop: 6 }}>
        {schedule.map((s, idx) => {
          const invH = (s.invested / maxNom) * 100;
          const earnH = (Math.max(s.earnings, 0) / maxNom) * 100;
          const isActive = idx === activeIdx;
          const showLabel =
            !compact ||
            s.year === 1 ||
            s.year === schedule.length ||
            (s.year % 4 === 0 && s.year <= schedule.length - 3);
          return (
            <button
              key={s.year}
              type="button"
              onMouseEnter={() => setHoverIdx(idx)}
              onFocus={() => setHoverIdx(idx)}
              onClick={() => setHoverIdx(idx)}
              style={{
                flex: 1,
                border: "none",
                background: "transparent",
                padding: 0,
                cursor: "pointer",
                height: "100%",
                display: "flex",
                flexDirection: "column",
                justifyContent: "flex-end",
                alignItems: "center",
                gap: 4,
                minWidth: 0,
                opacity: hoverIdx === null || isActive ? 1 : 0.72,
              }}
              aria-label={`Year ${s.year}: Invested ${formatInr(s.invested)}, Corpus ${formatInr(s.nominal_value)}`}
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
                  outline: isActive && hoverIdx !== null ? "2px solid #071129" : "none",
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
                  color: isActive ? "var(--cobalt)" : "var(--muted)",
                  fontWeight: isActive ? 700 : 500,
                  height: 12,
                  lineHeight: "12px",
                  whiteSpace: "nowrap",
                }}
              >
                {showLabel ? `Y${s.year}` : ""}
              </span>
            </button>
          );
        })}
      </div>
    </div>
  );
}
