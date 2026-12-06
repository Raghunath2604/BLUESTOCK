import type {
  AiAnswerResponse,
  FundCompareResponse,
  FundDetailResponse,
  FundSummary,
  OverviewResponse,
  PortfolioOptimizeResponse,
  SipPlanResponse,
} from "./types";

const API_BASE = import.meta.env.VITE_API_BASE || "";

async function apiFetch<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${url}`, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export function fetchOverview(horizon = 36, signal?: AbortSignal): Promise<OverviewResponse> {
  return apiFetch<OverviewResponse>(`/api/overview?horizon=${horizon}`, { signal });
}

export function fetchFunds(
  horizon = 36,
  search = "",
  signal?: AbortSignal
): Promise<{ funds: FundSummary[]; categories: string[]; total: number }> {
  const params = new URLSearchParams({ horizon: String(horizon), limit: "250" });
  if (search) params.set("search", search);
  return apiFetch(`/api/funds?${params.toString()}`, { signal });
}

export function compareFunds(ids: number[], horizon = 36, months = 36, signal?: AbortSignal): Promise<FundCompareResponse> {
  return apiFetch<FundCompareResponse>(`/api/compare?ids=${ids.join(",")}&horizon=${horizon}&months=${months}`, { signal });
}

export function askAiCopilot(payload: {
  question: string;
  horizon: number;
  selected_fund_id?: number | null;
  portfolio_result?: PortfolioOptimizeResponse | null;
}): Promise<AiAnswerResponse> {
  return apiFetch<AiAnswerResponse>("/api/ai/ask", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function downloadFundsCsv(funds: FundSummary[], horizon: number): void {
  const cols = [
    "rank",
    "fund_id",
    "scheme_name",
    "category",
    "benchmark",
    "prob_outperform",
    "ret_1y_ann",
    "ret_3y_ann",
    "ret_5y_ann",
    "worst_fall_5y",
    "sharpe_12m",
    "calmar_3y",
    "expense_ratio",
  ] as const;
  const header = cols.join(",");
  const rows = funds.map((f) =>
    cols
      .map((c) => {
        const val = f[c];
        if (val === null || val === undefined) return "";
        const s = String(val).replace(/"/g, '""');
        return s.includes(",") ? `"${s}"` : s;
      })
      .join(",")
  );
  const blob = new Blob([[header, ...rows].join("\n")], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `bluestock_funds_h${horizon}m.csv`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

export function fetchFundDetail(fundId: number, horizon = 36, months = 36, signal?: AbortSignal): Promise<FundDetailResponse> {
  return apiFetch<FundDetailResponse>(`/api/funds/${fundId}?horizon=${horizon}&months=${months}`, { signal });
}

export function optimizePortfolio(
  payload: {
    fund_ids: number[];
    objective: string;
    w_min?: number;
    w_max?: number;
    max_category_weight?: number;
    lookback_y?: number;
    v0?: number;
    sip?: number;
    step_up?: number;
    months?: number;
    scenario?: string;
    inflation?: number;
    goal?: number;
  },
  signal?: AbortSignal
): Promise<PortfolioOptimizeResponse> {
  return apiFetch<PortfolioOptimizeResponse>("/api/portfolio/optimize", {
    method: "POST",
    body: JSON.stringify(payload),
    signal,
  });
}

export function planSip(
  payload: {
    goal: number;
    annual_return: number;
    years: number;
    step_up: number;
    v0: number;
    inflation: number;
    goal_in_today_money: boolean;
  },
  signal?: AbortSignal
): Promise<SipPlanResponse> {
  return apiFetch<SipPlanResponse>("/api/sip/plan", {
    method: "POST",
    body: JSON.stringify(payload),
    signal,
  });
}

export function formatInr(amount: number | null | undefined, short = true, signed = false): string {
  if (amount === null || amount === undefined || Number.isNaN(amount)) return "-";
  const prefix = signed && amount > 0 ? "+" : amount < 0 ? "-" : "";
  const absVal = Math.abs(amount);
  if (!short) {
    return `${prefix}₹${Math.round(absVal).toLocaleString("en-IN")}`;
  }
  if (absVal >= 1e7) return `${prefix}₹${(absVal / 1e7).toFixed(2)} Cr`;
  if (absVal >= 1e5) return `${prefix}₹${(absVal / 1e5).toFixed(1)} L`;
  return `${prefix}₹${Math.round(absVal).toLocaleString("en-IN")}`;
}

export function formatPct(val: number | null | undefined, decimals = 1, signed = false): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "-";
  const pct = val * 100;
  if (signed) {
    if (pct > 0) return `+${pct.toFixed(decimals)}%`;
    if (pct < 0) return `-${Math.abs(pct).toFixed(decimals)}%`;
  }
  return `${pct.toFixed(decimals)}%`;
}

export function shortenSchemeName(name: string | null | undefined, maxLen = 36): string {
  const cleaned = String(name || "").replace(/\s*\(erstwhile[^)]*\)/gi, "").replace(/\s{2,}/g, " ").trim();
  if (cleaned.length <= maxLen) return cleaned;
  const cut = cleaned.slice(0, maxLen - 1);
  const idx = cut.lastIndexOf(" ");
  return (idx > 12 ? cut.slice(0, idx) : cut).replace(/[ -]+$/, "") + "…";
}
