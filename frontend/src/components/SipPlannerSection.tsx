import { useEffect, useRef, useState } from "react";
import { Calculator } from "lucide-react";
import { formatInr, planSip } from "../api";
import type { SipPlanResponse } from "../types";
import { SipStackedBarSvg } from "./SvgCharts";

export function SipPlannerSection() {
  const [goal, setGoal] = useState(10000000); // ₹1 Cr
  const [years, setYears] = useState(12);
  const [annualReturn, setAnnualReturn] = useState(0.12);
  const [stepUp, setStepUp] = useState(0.08);
  const [inflation, setInflation] = useState(0.06);
  const [goalTodayPower, setGoalTodayPower] = useState(true);
  const [plan, setPlan] = useState<SipPlanResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const hasLoadedRef = useRef(false);

  useEffect(() => {
    const controller = new AbortController();
    const delay = hasLoadedRef.current ? 140 : 0;
    hasLoadedRef.current = true;
    setLoading(true);
    const timer = window.setTimeout(() => {
      planSip(
        {
          goal,
          annual_return: annualReturn,
          years,
          step_up: stepUp,
          v0: 100000,
          inflation,
          goal_in_today_money: goalTodayPower,
        },
        controller.signal
      )
        .then((res) => {
          if (!controller.signal.aborted) {
            setPlan(res);
          }
        })
        .catch(() => {
          // Handled cleanly via existing state
        })
        .finally(() => {
          if (!controller.signal.aborted) {
            setLoading(false);
          }
        });
    }, delay);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [goal, years, annualReturn, stepUp, inflation, goalTodayPower]);

  const finalYear = plan?.schedule?.[plan.schedule.length - 1];

  return (
    <section id="sip-planner" className="bs-section" style={{ background: "#f5f7fc" }}>
      <div className="container-max">
        <div className="bs-section-header">
          <span className="bs-eyebrow bs-eyebrow-light">
            Inflation-Adjusted Target-to-SIP Solver
          </span>
          <h2 className="bs-section-h2">
            Reverse-engineer your goal. <br />
            <span className="font-serif" style={{ fontStyle: "italic", fontWeight: 500, color: "var(--cobalt)" }}>
              Account for inflation honestly.
            </span>
          </h2>
          <p className="bs-section-lead">
            Compare flat SIP commitments against an annual income step-up schedule computed
            live by <code style={{ fontSize: 13 }}>POST /api/sip/plan</code> with ₹1,00,000 initial capital.
          </p>
        </div>

        <div className="bs-sip-grid">
          {/* Controls Panel */}
          <div className="bs-card" style={{ display: "flex", flexDirection: "column", gap: 16 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 700, fontSize: 15 }}>
              <Calculator size={17} color="#2147b8" />
              <span>Goal &amp; Purchasing Power Inputs</span>
            </div>

            <div>
              <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13, marginBottom: 6 }}>
                <span>Target Corpus</span>
                <strong className="font-mono-num" style={{ color: "var(--cobalt)" }}>
                  {formatInr(goal, true)}
                </strong>
              </div>
              <input
                id="sip-goal-range"
                aria-label="Target Corpus in Rupees"
                type="range"
                min={1000000}
                max={30000000}
                step={500000}
                value={goal}
                onChange={(e) => setGoal(Number(e.target.value))}
                style={{ width: "100%" }}
              />
            </div>

            <div>
              <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13, marginBottom: 6 }}>
                <span>Horizon (Years)</span>
                <strong className="font-mono-num">{years} yrs</strong>
              </div>
              <input
                id="sip-years-range"
                aria-label="Horizon in Years"
                type="range"
                min={3}
                max={25}
                step={1}
                value={years}
                onChange={(e) => setYears(Number(e.target.value))}
                style={{ width: "100%" }}
              />
            </div>

            <div>
              <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13, marginBottom: 6 }}>
                <span>Expected Return p.a. (Assumed)</span>
                <strong className="font-mono-num">{(annualReturn * 100).toFixed(1)}%</strong>
              </div>
              <input
                id="sip-return-range"
                aria-label="Expected Return Percent Per Annum"
                type="range"
                min={0.07}
                max={0.16}
                step={0.005}
                value={annualReturn}
                onChange={(e) => setAnnualReturn(Number(e.target.value))}
                style={{ width: "100%" }}
              />
            </div>

            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
              <div>
                <label htmlFor="sip-stepup-select" style={{ display: "block", fontSize: 12, color: "var(--muted)", marginBottom: 4 }}>
                  Annual Step-Up
                </label>
                <select
                  id="sip-stepup-select"
                  value={stepUp}
                  onChange={(e) => setStepUp(Number(e.target.value))}
                  className="bs-input"
                >
                  <option value={0}>0% (Flat)</option>
                  <option value={0.05}>5% / yr</option>
                  <option value={0.08}>8% / yr</option>
                  <option value={0.1}>10% / yr</option>
                  <option value={0.15}>15% / yr</option>
                </select>
              </div>
              <div>
                <label htmlFor="sip-inflation-select" style={{ display: "block", fontSize: 12, color: "var(--muted)", marginBottom: 4 }}>
                  CPI Inflation
                </label>
                <select
                  id="sip-inflation-select"
                  value={inflation}
                  onChange={(e) => setInflation(Number(e.target.value))}
                  className="bs-input"
                >
                  <option value={0.04}>4% / yr</option>
                  <option value={0.05}>5% / yr</option>
                  <option value={0.06}>6% / yr</option>
                  <option value={0.07}>7% / yr</option>
                </select>
              </div>
            </div>

            <label
              style={{
                display: "flex",
                alignItems: "center",
                gap: 9,
                fontSize: 13,
                background: "#eef3ff",
                padding: "10px 12px",
                borderRadius: 11,
                cursor: "pointer",
              }}
            >
              <input
                id="sip-today-checkbox"
                name="goalTodayPower"
                type="checkbox"
                checked={goalTodayPower}
                onChange={(e) => setGoalTodayPower(e.target.checked)}
              />
              <span>Target specified in today&apos;s purchasing power</span>
            </label>
          </div>

          {/* Right: Live Computed Schedule */}
          <div className="bs-card" style={{ display: "flex", flexDirection: "column", gap: 16 }}>
            <div className="bs-metric-grid-3">
              <div className="bs-mini-metric" style={{ background: "#f2f6ff", borderColor: "#c5d6fb" }}>
                <div style={{ fontSize: 11.5, color: "var(--cobalt)", fontWeight: 600 }}>
                  Starting Step-Up SIP
                </div>
                <div className="font-mono-num" style={{ fontSize: 22, fontWeight: 700, color: "var(--cobalt)", marginTop: 4 }}>
                  {loading || !plan ? "..." : `${formatInr(plan.required_monthly_sip, false)}/mo`}
                </div>
              </div>

              <div className="bs-mini-metric">
                <div style={{ fontSize: 11.5, color: "var(--muted)" }}>Flat SIP Alternative</div>
                <div className="font-mono-num" style={{ fontSize: 20, fontWeight: 700, marginTop: 4 }}>
                  {plan ? `${formatInr(plan.required_flat_sip, false)}/mo` : "—"}
                </div>
              </div>

              <div className="bs-mini-metric">
                <div style={{ fontSize: 11.5, color: "var(--muted)" }}>Nominal Target Required</div>
                <div className="font-mono-num" style={{ fontSize: 20, fontWeight: 700, color: "var(--gain)", marginTop: 4 }}>
                  {plan ? formatInr(plan.target_nominal, true) : "—"}
                </div>
              </div>
            </div>

            <div>
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  fontSize: 12.5,
                  marginBottom: 4,
                }}
              >
                <span style={{ fontWeight: 700 }}>Year-by-Year Principal vs Compounded Gains</span>
                <div style={{ display: "flex", gap: 12, flexWrap: "wrap", fontSize: 11.5, color: "var(--muted)", flexShrink: 0 }}>
                  <span style={{ display: "inline-flex", alignItems: "center", gap: 5, whiteSpace: "nowrap" }}>
                    <span style={{ width: 9, height: 9, borderRadius: 2, background: "#2147b8", flexShrink: 0 }} /> Invested
                  </span>
                  <span style={{ display: "inline-flex", alignItems: "center", gap: 5, whiteSpace: "nowrap" }}>
                    <span style={{ width: 9, height: 9, borderRadius: 2, background: "#0d826f", flexShrink: 0 }} /> Market Gains
                  </span>
                </div>
              </div>

              {plan && <SipStackedBarSvg schedule={plan.schedule} />}
            </div>

            <div
              style={{
                display: "flex",
                justifyContent: "space-between",
                flexWrap: "wrap",
                gap: 10,
                paddingTop: 10,
                borderTop: "1px solid var(--rule)",
                fontSize: 12.5,
                color: "var(--muted)",
              }}
            >
              <span>
                Year {years} Invested:{" "}
                <strong className="font-mono-num" style={{ color: "var(--ink)" }}>
                  {finalYear ? formatInr(finalYear.invested, true) : "—"}
                </strong>
              </span>
              <span>
                Compounded Gains:{" "}
                <strong className="font-mono-num" style={{ color: "var(--gain)" }}>
                  {finalYear ? formatInr(finalYear.earnings, true) : "—"}
                </strong>
              </span>
              <span>
                Real Purchasing Value:{" "}
                <strong className="font-mono-num" style={{ color: "var(--cobalt)" }}>
                  {finalYear ? formatInr(finalYear.real_value, true) : "—"}
                </strong>
              </span>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
