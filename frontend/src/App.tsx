import { useEffect, useState } from "react";
import { MotionConfig, motion, useScroll } from "framer-motion";
import { AlertCircle, RefreshCw } from "lucide-react";
import {
  askAiCopilot,
  fetchFundDetail,
  fetchFunds,
  fetchOverview,
  optimizePortfolio,
} from "./api";
import type {
  FundDetailResponse,
  FundSummary,
  OverviewResponse,
  PortfolioOptimizeResponse,
} from "./types";
import { Navbar } from "./components/Navbar";
import { HeroSection } from "./components/HeroSection";
import { LaptopExplorerSection } from "./components/LaptopExplorerSection";
import { FundComparisonSection } from "./components/FundComparisonSection";
import { ExplainableBentoSection } from "./components/ExplainableBentoSection";
import { OptimizerAndMobileSection } from "./components/OptimizerAndMobileSection";
import { SipPlannerSection } from "./components/SipPlannerSection";
import { UpdatedFramesGallery } from "./components/UpdatedFramesGallery";
import { DisclosuresFooter } from "./components/DisclosuresFooter";
import { ResponsiveAiDrawer, type ChatTurn } from "./components/ResponsiveAiDrawer";

export function App() {
  const { scrollYProgress } = useScroll();

  const [horizon, setHorizon] = useState<number>(36);
  const [chartMonths, setChartMonths] = useState<number>(36);
  const [overview, setOverview] = useState<OverviewResponse | null>(null);
  const [funds, setFunds] = useState<FundSummary[]>([]);
  const [categories, setCategories] = useState<string[]>([]);
  const [selectedFundId, setSelectedFundId] = useState<number | null>(null);
  const [fundDetail, setFundDetail] = useState<FundDetailResponse | null>(null);
  const [compareIds, setCompareIds] = useState<number[]>([]);
  const [portfolioIds, setPortfolioIds] = useState<number[]>([]);

  const [objective, setObjective] = useState<string>("max_sharpe");
  const [scenario, setScenario] = useState<string>("base");
  const [stepUp, setStepUp] = useState<number>(0);
  const [monthlySip, setMonthlySip] = useState<number>(25000);
  const [goal, setGoal] = useState<number>(2000000);
  const [portfolio, setPortfolio] = useState<PortfolioOptimizeResponse | null>(null);

  const [aiOpen, setAiOpen] = useState<boolean>(false);
  const [aiThinking, setAiThinking] = useState<boolean>(false);
  const [aiTurns, setAiTurns] = useState<ChatTurn[]>([]);

  const [loadingOverview, setLoadingOverview] = useState<boolean>(true);
  const [loadingDetail, setLoadingDetail] = useState<boolean>(false);
  const [loadingPortfolio, setLoadingPortfolio] = useState<boolean>(false);
  const [apiError, setApiError] = useState<string | null>(null);
  const [retryTick, setRetryTick] = useState<number>(0);

  // 1. Fetch live overview + full ranked fund list whenever horizon changes
  useEffect(() => {
    let active = true;
    setLoadingOverview(true);
    setApiError(null);

    Promise.all([fetchOverview(horizon), fetchFunds(horizon)])
      .then(([ov, listRes]) => {
        if (!active) return;
        setOverview(ov);
        setFunds(listRes.funds);
        setCategories(listRes.categories);
        setSelectedFundId((prev) => {
          if (prev && listRes.funds.some((f) => f.fund_id === prev)) {
            return prev;
          }
          return ov.top_picks[0]?.fund_id ?? listRes.funds[0]?.fund_id ?? null;
        });
        setCompareIds((prev) => {
          if (prev.length >= 2) return prev;
          return ov.top_picks.slice(0, 3).map((f) => f.fund_id);
        });
        setPortfolioIds((prev) => {
          if (prev.length >= 2) return prev;
          return ov.default_portfolio_ids;
        });
      })
      .catch((err: unknown) => {
        if (!active) return;
        const msg = err instanceof Error ? err.message : "Backend API unreachable";
        setApiError(msg);
      })
      .finally(() => {
        if (active) setLoadingOverview(false);
      });

    return () => {
      active = false;
    };
  }, [horizon, retryTick]);

  // 2. Fetch selected fund deep-dive, dual curve, SIP XIRR, and Explainable AI drivers
  useEffect(() => {
    if (!selectedFundId) return;
    const controller = new AbortController();
    setLoadingDetail(true);

    fetchFundDetail(selectedFundId, horizon, chartMonths, controller.signal)
      .then((res) => {
        if (!controller.signal.aborted) setFundDetail(res);
      })
      .catch(() => {
        // Ignore aborted or transient per-fund fetch error
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoadingDetail(false);
      });

    return () => {
      controller.abort();
    };
  }, [selectedFundId, horizon, chartMonths]);

  // 3. Re-optimize custom or default portfolio basket & run Monte Carlo simulation live
  const portfolioIdsKey = portfolioIds.join(",");

  useEffect(() => {
    if (portfolioIds.length < 2) return;
    const controller = new AbortController();
    setLoadingPortfolio(true);
    const delay = portfolio === null ? 0 : 110;
    const timer = window.setTimeout(() => {
      optimizePortfolio(
        {
          fund_ids: portfolioIds,
          objective,
          w_min: 0.05,
          w_max: portfolioIds.length === 2 ? 0.85 : 0.45,
          max_category_weight: portfolioIds.length <= 2 ? 1.0 : 0.65,
          lookback_y: 3,
          v0: 100000,
          sip: monthlySip,
          step_up: stepUp,
          months: 60,
          scenario,
          inflation: 0.06,
          goal,
        },
        controller.signal
      )
        .then((res) => {
          if (!controller.signal.aborted) setPortfolio(res);
        })
        .catch(() => {
          // Ignore cancelled/stale error
        })
        .finally(() => {
          if (!controller.signal.aborted) setLoadingPortfolio(false);
        });
    }, delay);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [portfolioIdsKey, objective, scenario, stepUp, monthlySip, goal]);

  const handleAskAi = (question?: string) => {
    setAiOpen(true);
    const cleanQ = (question || "").trim();
    if (!cleanQ) return;

    const uid = `u-${Date.now()}`;
    setAiTurns((prev) => [...prev, { id: uid, role: "user", text: cleanQ }]);
    setAiThinking(true);

    askAiCopilot({
      question: cleanQ,
      horizon,
      selected_fund_id: selectedFundId,
      portfolio_result: portfolio,
    })
      .then((ans) => {
        setAiTurns((prev) => [...prev, { id: `a-${Date.now()}`, role: "assistant", answer: ans }]);
      })
      .catch(() => {
        setAiTurns((prev) => [
          ...prev,
          {
            id: `a-${Date.now()}`,
            role: "assistant",
            answer: {
              intent: "error",
              headline: "Unable to reach Bluestock AI API",
              summary: "Please ensure the FastAPI analytics endpoint is reachable and retry.",
              key_metrics: [],
              bullets: [],
              follow_ups: ["Show top ranked funds right now"],
              disclaimer: "No fabricated figures displayed when offline.",
            },
          },
        ]);
      })
      .finally(() => setAiThinking(false));
  };

  const handleAddToCompare = (fid: number) => {
    setCompareIds((prev) => {
      if (prev.includes(fid)) return prev;
      if (prev.length >= 4) return [...prev.slice(1), fid];
      return [...prev, fid];
    });
  };

  const handleInspectFund = (fid: number) => {
    setSelectedFundId(fid);
    const el = document.getElementById("explorer");
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  };

  const selectedFund =
    funds.find((f) => f.fund_id === selectedFundId) ?? overview?.top_picks?.[0] ?? null;

  return (
    <MotionConfig reducedMotion="user">
      <div style={{ position: "relative", maxWidth: "100%", overflowX: "clip" }}>
        <motion.div className="bs-scroll-progress" style={{ scaleX: scrollYProgress }} />

        <Navbar
          activeFunds={overview?.dq.active_funds}
          maxNavDate={overview?.max_nav_date}
          apiOnline={!apiError && overview !== null}
          onOpenAi={() => setAiOpen(true)}
        />

        {apiError && (
          <div
            style={{
              position: "fixed",
              bottom: 78,
              right: 18,
              zIndex: 90,
              maxWidth: 420,
              background: "#fff4f2",
              border: "1px solid #f4c7c3",
              color: "#8b241b",
              borderRadius: 14,
              padding: "12px 14px",
              boxShadow: "0 18px 40px rgba(15, 23, 42, 0.2)",
              display: "flex",
              alignItems: "center",
              gap: 10,
              fontSize: 13,
            }}
          >
            <AlertCircle size={18} style={{ flexShrink: 0 }} />
            <div style={{ flex: 1 }}>
              <strong>Analytics API Offline:</strong> Retrying live data connection.
            </div>
            <button
              type="button"
              onClick={() => setRetryTick((t) => t + 1)}
              style={{
                border: "none",
                background: "#be3b31",
                color: "#ffffff",
                borderRadius: 8,
                padding: "6px 10px",
                fontSize: 12,
                fontWeight: 600,
                cursor: "pointer",
                display: "inline-flex",
                alignItems: "center",
                gap: 4,
              }}
            >
              <RefreshCw size={12} /> Retry
            </button>
          </div>
        )}

        <main style={{ position: "relative" }}>
          <HeroSection
            overview={overview}
            horizon={horizon}
            onHorizonChange={setHorizon}
            loadingOverview={loadingOverview}
            onAskAi={handleAskAi}
            onSelectFund={handleInspectFund}
          />

          <LaptopExplorerSection
            funds={funds}
            categories={categories}
            selectedFundId={selectedFundId}
            onSelectFund={setSelectedFundId}
            onAddToCompare={handleAddToCompare}
            onAskAiAboutFund={(nm) => handleAskAi(`Why does ${nm} rank here and what are its key drivers?`)}
            fundDetail={fundDetail}
            loadingDetail={loadingDetail}
            horizon={horizon}
            chartMonths={chartMonths}
            onChartMonthsChange={setChartMonths}
          />

          <FundComparisonSection
            funds={funds}
            compareIds={compareIds}
            onCompareIdsChange={setCompareIds}
            horizon={horizon}
            onInspectFund={handleInspectFund}
          />

          <ExplainableBentoSection
            overview={overview}
            selectedFund={selectedFund}
            fundDetail={fundDetail}
            horizon={horizon}
          />

          <OptimizerAndMobileSection
            funds={funds}
            portfolioIds={portfolioIds}
            onPortfolioIdsChange={setPortfolioIds}
            objective={objective}
            onObjectiveChange={setObjective}
            scenario={scenario}
            onScenarioChange={setScenario}
            stepUp={stepUp}
            onStepUpChange={setStepUp}
            monthlySip={monthlySip}
            onMonthlySipChange={setMonthlySip}
            goal={goal}
            onGoalChange={setGoal}
            portfolio={portfolio}
            loadingPortfolio={loadingPortfolio}
            onAskAiPortfolio={() => handleAskAi("How does my active portfolio perform under Crash stress and diversification checks?")}
            onInspectFund={handleInspectFund}
          />

          <SipPlannerSection />

          <UpdatedFramesGallery
            overview={overview}
            funds={funds}
            selectedFund={selectedFund}
            fundDetail={fundDetail}
            portfolio={portfolio}
            horizon={horizon}
          />
        </main>

        <DisclosuresFooter
          maxNavDate={overview?.max_nav_date}
          funds={funds}
          horizon={horizon}
        />

        <ResponsiveAiDrawer
          open={aiOpen}
          onClose={() => setAiOpen(false)}
          onOpen={() => setAiOpen(true)}
          onClear={() => setAiTurns([])}
          turns={aiTurns}
          thinking={aiThinking}
          onSend={handleAskAi}
          selectedFund={selectedFund}
          horizon={horizon}
        />
      </div>
    </MotionConfig>
  );
}

export default App;
