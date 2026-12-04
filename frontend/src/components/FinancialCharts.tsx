import { useEffect, useMemo, useRef, useState } from "react";
import {
  AreaSeries,
  ColorType,
  CrosshairMode,
  LineSeries,
  LineStyle,
  createChart,
  type IChartApi,
  type ISeriesApi,
  type SeriesType,
  type Time,
} from "lightweight-charts";
import { RotateCcw } from "lucide-react";
import { formatInr, shortenSchemeName } from "../api";
import type { CurvePoint, FundCompareResponse } from "../types";

export type ChartScaleMode = "lumpsum" | "nav" | "index" | "drawdown";

interface PreparedPoint {
  time: string;
  value: number;
  nav: number | null;
  rebased: number;
}

function normalizeSeries(pts: CurvePoint[], mode: ChartScaleMode): PreparedPoint[] {
  const byDate = new Map<string, CurvePoint>();
  for (const pt of pts) {
    if (pt.date && Number.isFinite(pt.value)) {
      byDate.set(pt.date.slice(0, 10), pt);
    }
  }
  const sorted = [...byDate.values()].sort((a, b) => a.date.localeCompare(b.date));
  let peak = -Infinity;
  return sorted.map((p) => {
    const rawLevel = p.nav ?? p.value;
    if (rawLevel > peak) peak = rawLevel;
    let val = p.value;
    if (mode === "nav") {
      val = rawLevel;
    } else if (mode === "lumpsum") {
      val = Math.round(100000 * (p.value / 100));
    } else if (mode === "drawdown") {
      val = peak > 0 ? Number((((rawLevel / peak) - 1) * 100).toFixed(2)) : 0;
    }
    return {
      time: p.date.slice(0, 10),
      value: val,
      nav: p.nav ?? null,
      rebased: p.value,
    };
  });
}

function formatAxisVal(v: number, mode: ChartScaleMode): string {
  if (mode === "lumpsum") return formatInr(v, true);
  if (mode === "nav") return `₹${v >= 100 ? Math.round(v).toLocaleString("en-IN") : v.toFixed(2)}`;
  if (mode === "drawdown") return `${v.toFixed(1)}%`;
  return v.toFixed(1);
}

interface ExplorerTradingChartProps {
  primary: CurvePoint[];
  secondary: CurvePoint[];
  primaryLabel: string;
  secondaryLabel: string;
  mode: ChartScaleMode;
  height?: number;
}

export function ExplorerTradingChart({
  primary,
  secondary,
  primaryLabel,
  secondaryLabel,
  mode,
  height = 290,
}: ExplorerTradingChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const [hoverDate, setHoverDate] = useState<string | null>(null);

  const pData = useMemo(() => normalizeSeries(primary, mode), [primary, mode]);
  const sData = useMemo(
    () => (mode === "nav" ? [] : normalizeSeries(secondary, mode)),
    [secondary, mode]
  );

  const pLookup = useMemo(() => {
    const m = new Map<string, PreparedPoint>();
    for (const pt of pData) m.set(pt.time, pt);
    return m;
  }, [pData]);

  const sLookup = useMemo(() => {
    const m = new Map<string, PreparedPoint>();
    for (const pt of sData) m.set(pt.time, pt);
    return m;
  }, [sData]);

  useEffect(() => {
    const el = containerRef.current;
    if (!el || !pData.length) return;

    const chart = createChart(el, {
      autoSize: true,
      height,
      layout: {
        background: { type: ColorType.Solid, color: "#ffffff" },
        textColor: "#475569",
        fontFamily: "'JetBrains Mono', monospace",
        fontSize: 11,
        attributionLogo: false,
      },
      grid: {
        vertLines: { color: "#eef2fa" },
        horzLines: { color: "#e6ecf7" },
      },
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: { color: "#2147b8", style: LineStyle.Dashed, labelBackgroundColor: "#0f172a" },
        horzLine: { color: "#64748b", style: LineStyle.Dashed, labelBackgroundColor: "#0f172a" },
      },
      rightPriceScale: {
        borderColor: "#dbe4f5",
      },
      timeScale: {
        borderColor: "#dbe4f5",
        timeVisible: false,
      },
      handleScroll: {
        mouseWheel: true,
        pressedMouseMove: true,
        horzTouchDrag: true,
        vertTouchDrag: false,
      },
      localization: {
        priceFormatter: (price: number) => formatAxisVal(price, mode),
      },
    });
    chartRef.current = chart;

    const areaColor = mode === "drawdown" ? "#be3b31" : "#2147b8";
    const mainSeries = chart.addSeries(AreaSeries, {
      lineColor: areaColor,
      topColor: mode === "drawdown" ? "rgba(190, 59, 49, 0.24)" : "rgba(33, 71, 184, 0.24)",
      bottomColor: mode === "drawdown" ? "rgba(190, 59, 49, 0.02)" : "rgba(33, 71, 184, 0.01)",
      lineWidth: 2,
      priceLineVisible: true,
      lastValueVisible: true,
    });
    mainSeries.setData(pData.map((pt) => ({ time: pt.time as Time, value: pt.value })));

    let secSeries: ISeriesApi<SeriesType, Time> | null = null;
    if (sData.length > 0) {
      secSeries = chart.addSeries(LineSeries, {
        color: "#64748b",
        lineWidth: 2,
        lineStyle: LineStyle.Dashed,
        priceLineVisible: false,
        lastValueVisible: true,
      });
      secSeries.setData(sData.map((pt) => ({ time: pt.time as Time, value: pt.value })));
    }

    chart.timeScale().fitContent();

    chart.subscribeCrosshairMove((param) => {
      if (!param.time || !param.point) {
        setHoverDate(null);
        return;
      }
      setHoverDate(String(param.time));
    });

    return () => {
      chartRef.current = null;
      chart.remove();
    };
  }, [pData, sData, mode, height]);

  if (!pData.length) {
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
        Loading aligned daily AMFI NAV series...
      </div>
    );
  }

  const activePrimary = (hoverDate ? pLookup.get(hoverDate) : undefined) ?? pData[pData.length - 1];
  const activeSecondary = (hoverDate ? sLookup.get(hoverDate) : undefined) ?? sData[sData.length - 1];
  const pctChange = activePrimary.rebased - 100;
  const secPct = activeSecondary ? activeSecondary.rebased - 100 : null;

  return (
    <div>
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: 10,
          marginBottom: 10,
          padding: "9px 12px",
          background: "#f4f7ff",
          border: "1px solid #dbe4fb",
          borderRadius: 10,
          fontSize: 12,
        }}
      >
        <div style={{ display: "flex", alignItems: "center", flexWrap: "wrap", gap: 12 }}>
          <span className="font-mono-num" style={{ fontWeight: 700, color: "var(--ink)" }}>
            {activePrimary.time}
          </span>
          {activePrimary.nav !== null && (
            <span className="font-mono-num" style={{ color: "#2147b8", fontWeight: 700 }}>
              NAV: ₹{activePrimary.nav.toFixed(2)}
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
              ? `₹1L -> ${formatInr(activePrimary.value, false)}`
              : `${primaryLabel}: ${formatAxisVal(activePrimary.value, mode)}`}{" "}
            {mode !== "drawdown" && `(${pctChange >= 0 ? "+" : ""}${pctChange.toFixed(1)}%)`}
          </span>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          {activeSecondary && secPct !== null && (
            <span className="font-mono-num" style={{ color: "var(--muted)", fontSize: 11.5 }}>
              {secondaryLabel}:{" "}
              <strong style={{ color: "#475569" }}>
                {formatAxisVal(activeSecondary.value, mode)}
              </strong>{" "}
              {mode !== "drawdown" && `(${secPct >= 0 ? "+" : ""}${secPct.toFixed(1)}%)`}
            </span>
          )}
          <button
            type="button"
            onClick={() => chartRef.current?.timeScale().fitContent()}
            className="bs-pill"
            style={{
              border: "1px solid #cfd9f2",
              background: "#ffffff",
              color: "#334155",
              padding: "3px 8px",
              fontSize: 11,
              cursor: "pointer",
            }}
            title="Reset chart zoom & pan"
          >
            <RotateCcw size={11} /> Fit
          </button>
        </div>
      </div>

      <div
        ref={containerRef}
        style={{
          width: "100%",
          height,
          borderRadius: 12,
          overflow: "hidden",
          border: "1px solid #e2e9f6",
        }}
        aria-label={`${primaryLabel} vs ${secondaryLabel} interactive financial chart`}
      />

      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: 8,
          marginTop: 6,
          fontSize: 11,
          color: "var(--muted)",
        }}
      >
        <span>Scroll/pinch to zoom · Drag horizontally to pan · Hover for exact historical AMFI NAV</span>
        <span className="font-mono-num">{pData.length} plotted points</span>
      </div>
    </div>
  );
}

const COMPARE_COLORS = ["#2147b8", "#0d826f", "#7c3aed", "#d97706"];

interface CompareTradingChartProps {
  funds: FundCompareResponse["funds"];
  curves: Record<string, CurvePoint[]>;
  height?: number;
}

export function CompareTradingChart({ funds, curves, height = 265 }: CompareTradingChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const [hoverDate, setHoverDate] = useState<string | null>(null);

  const seriesMeta = useMemo(
    () =>
      funds
        .map((f, idx) => {
          const pts = normalizeSeries(curves[String(f.fund_id)] ?? [], "index");
          const lookup = new Map<string, PreparedPoint>();
          for (const p of pts) lookup.set(p.time, p);
          return {
            fund: f,
            color: COMPARE_COLORS[idx % COMPARE_COLORS.length],
            pts,
            lookup,
          };
        })
        .filter((s) => s.pts.length >= 2),
    [funds, curves]
  );

  useEffect(() => {
    const el = containerRef.current;
    if (!el || !seriesMeta.length) return;

    const chart = createChart(el, {
      autoSize: true,
      height,
      layout: {
        background: { type: ColorType.Solid, color: "#ffffff" },
        textColor: "#475569",
        fontFamily: "'JetBrains Mono', monospace",
        fontSize: 11,
        attributionLogo: false,
      },
      grid: {
        vertLines: { color: "#eef2fa" },
        horzLines: { color: "#e6ecf7" },
      },
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: { color: "#2147b8", style: LineStyle.Dashed, labelBackgroundColor: "#0f172a" },
        horzLine: { color: "#64748b", style: LineStyle.Dashed, labelBackgroundColor: "#0f172a" },
      },
      rightPriceScale: { borderColor: "#dbe4f5" },
      timeScale: { borderColor: "#dbe4f5", timeVisible: false },
      handleScroll: {
        mouseWheel: true,
        pressedMouseMove: true,
        horzTouchDrag: true,
        vertTouchDrag: false,
      },
    });
    chartRef.current = chart;

    for (const item of seriesMeta) {
      const line = chart.addSeries(LineSeries, {
        color: item.color,
        lineWidth: 2,
        priceLineVisible: false,
        lastValueVisible: true,
      });
      line.setData(item.pts.map((pt) => ({ time: pt.time as Time, value: pt.value })));
    }

    chart.timeScale().fitContent();
    chart.subscribeCrosshairMove((param) => {
      if (!param.time || !param.point) {
        setHoverDate(null);
        return;
      }
      setHoverDate(String(param.time));
    });

    return () => {
      chartRef.current = null;
      chart.remove();
    };
  }, [seriesMeta, height]);

  if (!seriesMeta.length) {
    return (
      <div style={{ padding: 28, textAlign: "center", color: "var(--muted)", fontSize: 13 }}>
        Select 2–4 schemes to plot synchronized AMFI peer trajectories.
      </div>
    );
  }

  return (
    <div>
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: 10,
          marginBottom: 10,
        }}
      >
        <div style={{ display: "flex", flexWrap: "wrap", gap: 14 }}>
          {seriesMeta.map((s) => {
            const pt = (hoverDate ? s.lookup.get(hoverDate) : undefined) ?? s.pts[s.pts.length - 1];
            return (
              <span
                key={s.fund.fund_id}
                style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 12.5, fontWeight: 600 }}
              >
                <span style={{ width: 12, height: 3, borderRadius: 2, background: s.color }} />
                <span>{shortenSchemeName(s.fund.scheme_name, 26)}</span>
                {pt && (
                  <span className="font-mono-num" style={{ color: s.color }}>
                    {pt.value.toFixed(1)}
                  </span>
                )}
              </span>
            );
          })}
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          {hoverDate && (
            <span className="font-mono-num" style={{ fontSize: 11.5, color: "var(--muted)" }}>
              {hoverDate}
            </span>
          )}
          <button
            type="button"
            onClick={() => chartRef.current?.timeScale().fitContent()}
            className="bs-pill"
            style={{
              border: "1px solid #cfd9f2",
              background: "#f8faff",
              color: "#334155",
              padding: "3px 8px",
              fontSize: 11,
              cursor: "pointer",
            }}
          >
            <RotateCcw size={11} /> Fit
          </button>
        </div>
      </div>

      <div
        ref={containerRef}
        style={{
          width: "100%",
          height,
          borderRadius: 12,
          overflow: "hidden",
          border: "1px solid #e2e9f6",
        }}
      />
    </div>
  );
}

