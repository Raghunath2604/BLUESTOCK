export interface CurvePoint {
  date: string;
  value: number;
  nav?: number | null;
}

export interface FundSummary {
  fund_id: number;
  scheme_code?: string | null;
  scheme_name: string;
  amc?: string | null;
  category: string;
  plan: string;
  benchmark: string;
  rank: number | null;
  prob_outperform: number | null;
  prob_low?: number | null;
  prob_high?: number | null;
  confidence_label?: string | null;
  ret_1y_ann: number | null;
  ret_3y_ann: number | null;
  ret_5y_ann: number | null;
  worst_fall_5y: number | null;
  sharpe_12m: number | null;
  calmar_3y: number | null;
  expense_ratio: number | null;
  aum_cr: number | null;
  history_years?: number | null;
  short_history?: boolean;
}

export interface BenchmarkCard {
  name: string;
  cagr_1y: number | null;
  cagr_3y: number | null;
  vol_1y: number | null;
  max_dd_5y: number | null;
  series_3y: CurvePoint[];
}

export interface ModelRowComparison {
  model: string;
  balanced_acc: number;
  auc: number;
  pr_auc?: number;
  f1?: number;
  precision_top_decile?: number;
  ece?: number;
  brier?: number;
}

export interface HorizonModelMeta {
  version: string;
  champion_version?: string | null;
  model_family: string;
  metrics: {
    balanced_acc: number;
    balanced_acc_se?: number;
    auc: number;
    pr_auc?: number;
    f1?: number;
    precision_top_decile?: number;
    ece?: number;
    brier?: number;
    baseline_acc?: number;
  };
  holdout_metrics?: {
    fold?: number;
    balanced_acc?: number;
    auc?: number;
    precision_top_decile?: number;
  };
  usefulness_assessment?: {
    verdict?: string;
    summary?: string;
    top_decile_lift?: number;
    calibration_status?: string;
    limitations?: string[];
  };
  model_comparison?: ModelRowComparison[];
  feature_importances?: Array<{ feature: string; importance: number; std: number }>;
}

export interface MacroSipPoint {
  month: string;
  sip_inflow_crore: number;
  active_sip_accounts_crore?: number | null;
  new_sip_accounts_lakh?: number | null;
  sip_aum_lakh_crore?: number | null;
  yoy_growth_pct?: number | null;
}

export interface OverviewResponse {
  horizon: number;
  max_nav_date: string | null;
  dq: {
    active_funds: number;
    total_funds: number;
    fresh_pct: number;
    metadata_completeness_pct: number;
    stale_funds: number;
    held_out_funds: number;
    rejects_total: number;
    flags_total: number;
    fk_violations: number;
    nav_rows: number;
    benchmark_rows: number;
    macro_sip_months: number;
  };
  default_portfolio_ids: number[];
  top_picks: FundSummary[];
  benchmarks: BenchmarkCard[];
  models: Record<string, HorizonModelMeta>;
  macro_sip: MacroSipPoint[];
}

export interface FundDriver {
  feature: string;
  label: string;
  impact_pts: number;
}

export interface FundExplanation {
  historical_facts: Record<string, number | string | null>;
  benchmark_comparison: {
    benchmark_name: string;
    fund_cagr_3y: number | null;
    bm_cagr_3y: number | null;
    excess_cagr_3y: number | null;
    beta_1y: number | null;
    alpha_1y: number | null;
    narrative: string;
  };
  model_signals: {
    prob_outperform: number | null;
    prob_low: number | null;
    prob_high: number | null;
    confidence_label: string | null;
    rank: number | null;
    model_family: string;
    positive_drivers: FundDriver[];
    negative_drivers: FundDriver[];
    narrative: string;
    disclaimer: string;
  };
  risk_factors: Array<{ severity: string; factor: string; detail: string }>;
  assumptions: string[];
}

export interface DailyNavRow {
  date: string;
  nav: number | null;
  daily_pct: number | null;
  bm_close: number | null;
}

export interface FundDetailResponse {
  fund_id: number;
  scheme_code?: string | null;
  nav_stats?: {
    latest_nav: number | null;
    latest_date: string | null;
    window_start_nav: number | null;
    window_start_date: string | null;
    total_daily_rows: number;
    window_return_pct: number | null;
    bm_window_return_pct: number | null;
  };
  recent_daily_navs?: DailyNavRow[];
  risk_summary: {
    ret_1y: number | null;
    ret_3y: number | null;
    ret_5y: number | null;
    ret_since_launch: number | null;
    bm_ret_3y: number | null;
    vol_1y: number | null;
    max_dd_1y: number | null;
    max_dd_5y: number | null;
    sharpe_1y: number | null;
    sortino_1y: number | null;
    calmar_3y: number | null;
    beta_1y: number | null;
    alpha_1y: number | null;
    tracking_error_1y: number | null;
    information_ratio_1y: number | null;
  };
  fund_curve: CurvePoint[];
  benchmark_curve: CurvePoint[];
  historical_sip_backtest: Array<{
    horizon_y: number;
    months: number;
    invested: number;
    current_value: number;
    gain: number;
    xirr: number | null;
  }>;
  drivers: FundDriver[];
  explanation: FundExplanation;
}

export interface PortfolioAllocation {
  fund_id: number;
  scheme_name: string;
  plan?: string;
  category: string;
  weight: number;
  equal_weight: number;
  risk_share: number;
}

export interface PortfolioOptimizeResponse {
  solved: boolean;
  n_obs_months: number;
  allocations: PortfolioAllocation[];
  metrics: {
    suggested: { ret: number; vol: number; sharpe: number; max_dd: number };
    risk_parity: { ret: number; vol: number; sharpe: number; max_dd: number };
    equal_weight: { ret: number; vol: number; sharpe: number; max_dd: number };
    benchmark?: { bm_ret: number; bm_vol: number; bm_sharpe: number; bm_max_dd: number; corr: number; beta: number; tracking_error: number } | null;
  };
  diversification: {
    hhi: number;
    effective_n: number;
    diversification_ratio: number;
    avg_pairwise_corr: number;
  };
  cost_analysis: {
    one_way_turnover: number;
    target_ter_pct: number | null;
    current_ter_pct: number | null;
    ter_delta_pct: number | null;
    estimated_exit_load_pct: number | null;
  };
  explanation: {
    diversification_summary: { grade: string; narrative: string };
    weaknesses: Array<{ severity: string; issue: string; detail: string; remedy: string }>;
    stress_tests: Array<{ regime: string; kind: string; estimated_return: number; note: string }>;
    assumptions: string[];
  };
  underwater: Array<{ date: string; portfolio_dd: number }>;
  simulation: {
    used_method: string;
    warning?: string | null;
    months: number;
    curve_months: number[];
    invested_total: number;
    terminal_median: number;
    real_terminal_median: number;
    prob_goal: number;
    prob_real_goal: number;
    prob_loss: number;
    var95: number;
    cvar95: number;
    max_dd_median: number;
    max_dd_p95: number;
    p5: number[];
    p25: number[];
    p50: number[];
    p75: number[];
    p95: number[];
    invested_curve: number[];
    scenarios: Array<{
      scenario: string;
      label: string;
      median: number;
      real_median: number;
      p5: number;
      p95: number;
      prob_goal: number | null;
      prob_loss: number;
      max_dd_p95: number;
    }>;
  };
}

export interface SipPlanResponse {
  required_monthly_sip: number;
  required_flat_sip: number;
  target_nominal: number;
  schedule: Array<{
    year: number;
    monthly_sip: number;
    invested: number;
    earnings: number;
    nominal_value: number;
    real_value: number;
  }>;
}

export interface CompareFundRow {
  fund_id: number;
  scheme_name: string;
  plan?: string;
  category: string;
  rank: number | null;
  prob_outperform: number | null;
  expense_ratio: number | null;
  ret_1y: number | null;
  ret_3y: number | null;
  ret_5y: number | null;
  sharpe_1y: number | null;
  sortino_1y: number | null;
  calmar_3y: number | null;
  alpha_1y: number | null;
  max_dd_5y: number | null;
}

export interface FundCompareResponse {
  funds: CompareFundRow[];
  curves: Record<string, CurvePoint[]>;
  correlation: number[][];
  horizon: number;
}

export interface AiMetricPill {
  label: string;
  value: string;
  tag: "Fact" | "Signal" | "Assumption" | string;
}

export interface AiAnswerResponse {
  intent: string;
  ai_engine?: string;
  ai_mode?: "live-gemini" | "quant-fallback" | string;
  gemini_configured?: boolean;
  headline: string;
  summary: string;
  key_metrics: AiMetricPill[];
  bullets: string[];
  follow_ups: string[];
  disclaimer: string;
}
