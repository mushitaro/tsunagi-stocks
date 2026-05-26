const BASE = "/api";

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`${BASE}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!r.ok) {
    const text = await r.text().catch(() => "");
    throw new Error(`${r.status} ${r.statusText}: ${text}`);
  }
  return r.json() as Promise<T>;
}

export type OpenDStatus = { host: string; port: number; connected: boolean; detail: string | null };
export type FxQuote = { pair: string; rate: number; source: string; ts: string };
export type MarketState = { us_state: string; is_rth: boolean };
export type Portfolio = {
  id: number; name: string; trd_env: "SIMULATE" | "REAL"; role: "AUTO_TRADE" | "OBSERVE";
  acc_id: string; security_firm: string | null; jp_acc_type: string | null;
  max_stocks: number; virtual_capital_jpy: number;
  auto_trade_enabled: number; enabled: number; created_at: string;
};
export type StockHint = {
  code: string; symbol: string; name_en: string; name_ja: string;
};
export type StockConfig = {
  id: number; portfolio_id: number; code: string;
  initial_budget_jpy: number; initial_budget_usd: number; fx_rate_at_registration: number;
  take_profit_pct: number; stop_loss_pct: number; dip_buy_pct: number;
  enabled: number; created_at: string;
};
export type TradeState = {
  state: string; reference_price_usd: number | null; qty: number;
  cash_reserved_usd: number; last_event_at: string | null; last_error: string | null;
};
export type StockStateSummary = {
  stock_id: number; code: string; state: string;
};
export type RealPosition = {
  code: string; qty: number; average_cost_usd: number | null;
  market_val_usd: number | null; nominal_price_usd: number | null;
  unrealized_pl_usd: number | null; pl_ratio_avg_cost: number | null; fetched_at: string;
};
export type SnapshotPoint = {
  ts: string; market_price_usd: number; position_value_usd: number;
  cash_reserved_usd: number; total_principal_usd: number; fx_rate_usd_jpy: number | null;
};
export type TradeHistoryRow = {
  order_id: number; moomoo_order_id: string | null;
  side: "BUY" | "SELL"; qty: number;
  fill_price_usd: number | null; fill_jpy: number | null;
  status: string; trigger_reason: string;
  pnl_usd: number | null;
  submitted_at: string | null; filled_at: string | null; created_at: string;
};
export type OrderRow = {
  id: number; local_order_id: string; moomoo_order_id: string | null;
  stock_config_id: number; trd_env: string; code: string;
  side: "BUY" | "SELL"; qty: number; status: string;
  trigger_reason: string; reason_detail: string | null; failure_reason: string | null;
  submitted_at: string | null; filled_at: string | null; created_at: string;
};
export type SystemSummary = {
  opend: { connected: boolean; detail: string | null };
  market: { us_state: string; is_rth: boolean };
  fx: { rate: number; source: string; ts: string } | null;
  active_stocks: number;
  holding_stocks: number;
  disabled_stocks: number;
  pending_orders: number;
};
export type DbInfo = {
  db_path: string;
  exists: boolean;
  size_bytes: number;
  last_modified: string | null;
  counts: {
    portfolios: number;
    stock_configs_total: number;
    stock_configs_enabled: number;
    trade_states: number;
    orders: number;
    simulation_runs: number;
  };
};

export const api = {
  health: () => req<{ ok: boolean }>("/system/health"),
  opendStatus: () => req<OpenDStatus>("/system/opend"),
  fxRate: () => req<FxQuote>("/system/fx"),
  marketState: () => req<MarketState>("/system/market"),
  systemSummary: () => req<SystemSummary>("/system/summary"),
  dbInfo: () => req<DbInfo>("/system/db-info"),
  pauseAll: () => req<{ ok: boolean; disabled_count: number }>("/system/pause-all", { method: "POST" }),
  resumeAll: () => req<{ ok: boolean; resumed_count: number }>("/system/resume-all", { method: "POST" }),
  shutdown: () => req<{ ok: boolean }>("/system/shutdown", { method: "POST" }),

  listPortfolios: () => req<Portfolio[]>("/portfolios"),
  discoverAccounts: () => req<{ demo: any[]; real: any[] }>("/portfolios/discover"),
  createPortfolio: (body: Partial<Portfolio>) =>
    req<Portfolio>("/portfolios", { method: "POST", body: JSON.stringify(body) }),
  toggleAutoTrade: (id: number, on: boolean) =>
    req<Portfolio>(`/portfolios/${id}/auto-trade`, {
      method: "POST",
      body: JSON.stringify({ auto_trade_enabled: on }),
    }),
  updatePortfolio: (id: number, body: { virtual_capital_jpy?: number; jp_acc_type?: string }) =>
    req<Portfolio>(`/portfolios/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  lookupStocks: (q: string, limit = 12) =>
    req<{ results: StockHint[] }>(`/stocks/lookup?q=${encodeURIComponent(q)}&limit=${limit}`),

  listStocks: (portfolioId?: number) =>
    req<StockConfig[]>(portfolioId != null ? `/stocks?portfolio_id=${portfolioId}` : "/stocks"),
  listStockStates: (portfolioId?: number) =>
    req<StockStateSummary[]>(
      portfolioId != null ? `/stocks/states?portfolio_id=${portfolioId}` : "/stocks/states",
    ),
  addStock: (body: { portfolio_id: number; code: string; initial_budget_jpy: number;
    take_profit_pct?: number; stop_loss_pct?: number; dip_buy_pct?: number;
    /** false にすると登録のみ・買付なし (state=DISABLED で作成) */
    initial_buy?: boolean }) =>
    req<StockConfig>("/stocks", { method: "POST", body: JSON.stringify(body) }),
  updateStock: (id: number, body: Partial<{
    take_profit_pct: number; stop_loss_pct: number; dip_buy_pct: number; initial_budget_jpy: number;
  }>) =>
    req<StockConfig>(`/stocks/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  deleteStock: (id: number) => req<{ ok: boolean }>(`/stocks/${id}`, { method: "DELETE" }),
  getStockState: (id: number) => req<TradeState>(`/stocks/${id}/state`),
  disableStock: (id: number) => req<{ ok: boolean }>(`/stocks/${id}/disable`, { method: "POST" }),
  enableStock: (id: number) => req<{ ok: boolean }>(`/stocks/${id}/enable`, { method: "POST" }),

  manualOrder: (body: {
    portfolio_id: number; code: string; side: "BUY" | "SELL";
    amount_jpy?: number; sell_all?: boolean; confirmed: boolean;
  }) => req<{
    ok: boolean; local_order_id: string; trd_env: string;
    qty: number; price_usd: number; fx_rate: number; estimated_usd: number;
  }>("/orders/manual", { method: "POST", body: JSON.stringify(body) }),
  listOrders: (portfolioId?: number, limit = 50) =>
    req<OrderRow[]>(`/orders?limit=${limit}${portfolioId != null ? `&portfolio_id=${portfolioId}` : ""}`),

  listRealPositions: (portfolioId: number) =>
    req<RealPosition[]>(`/real/portfolios/${portfolioId}/positions`),
  realAccountHistory: (portfolioId: number, hours = 24) =>
    req<any[]>(`/real/portfolios/${portfolioId}/account?hours=${hours}`),

  stockSnapshots: (stockId: number, hours = 24) =>
    req<SnapshotPoint[]>(`/snapshots/stocks/${stockId}?hours=${hours}`),
  stockHistory: (stockId: number, limit = 50) =>
    req<TradeHistoryRow[]>(`/stocks/${stockId}/history?limit=${limit}`),

  injectPrice: (code: string, price: number) =>
    req<{ ok: boolean }>(`/dev/inject_price?code=${encodeURIComponent(code)}&price=${price}`, { method: "POST" }),
  testRealGuard: () => req<unknown>("/dev/test_real_guard", { method: "POST" }),

  runSimulation: (body: {
    mode: "RULE_BASED" | "FIXED_FREQ";
    code: string;
    range_label: "1D" | "1W" | "1M" | "3M";
    params: Record<string, unknown>;
  }) => req<SimulationRun>("/simulation/run", { method: "POST", body: JSON.stringify(body) }),
  listSimRuns: (code?: string, limit = 30) =>
    req<SimulationRun[]>(
      `/simulation/runs?limit=${limit}${code ? `&code=${encodeURIComponent(code)}` : ""}`,
    ),
  getSimRun: (id: number) => req<SimulationRun>(`/simulation/runs/${id}`),
  getSimEquity: (id: number) =>
    req<EquityPoint[]>(`/simulation/runs/${id}/equity`),
  getSimTrades: (id: number) =>
    req<TradePoint[]>(`/simulation/runs/${id}/trades`),

  recommendStocks: (body: {
    range_label: "1D" | "1W" | "1M" | "3M";
    universe?: string[]; max_codes?: number;
    initial_capital_usd?: number; reinvest?: boolean; top_n?: number;
  }) =>
    req<RecommendItem[]>("/recommend/stocks", {
      method: "POST", body: JSON.stringify(body),
    }),

  searchOptimalParams: (body: {
    code: string; range_label: "1D" | "1W" | "1M" | "3M";
    initial_capital_usd?: number; reinvest?: boolean; top_n?: number;
    step?: number;
  }) =>
    req<GridResultItem[]>("/recommend/params", {
      method: "POST", body: JSON.stringify(body),
    }),
};

export type SimulationRun = {
  id: number; run_uuid: string; mode: string; code: string; range_label: string;
  initial_capital_usd: number; final_capital_usd: number | null; final_capital_jpy: number | null;
  total_return_pct: number | null; win_rate: number | null; trade_count: number | null;
  status: string; error: string | null; created_at: string; finished_at: string | null;
};
export type EquityPoint = {
  ts: string; equity_usd: number; equity_jpy: number | null;
  position_qty: number; state: string; fx_rate_usd_jpy: number | null;
};
export type TradePoint = {
  ts: string; side: string; price_usd: number; qty: number;
  reason: string; pnl_usd: number | null;
};
export type RecommendItem = {
  code: string; return_pct: number; win_rate: number;
  trade_count: number; score: number; final_capital_usd: number;
  // Optional: backend may be running an older build that doesn't supply these.
  suggested_take_profit_pct?: number;
  suggested_stop_loss_pct?: number;
  suggested_dip_buy_pct?: number;
};
export type GridResultItem = {
  take_profit_pct: number; stop_loss_pct: number; dip_buy_pct: number;
  return_pct: number; win_rate: number; trade_count: number;
};
