import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { ApplyToPortfolioDialog, type ApplyDialogPayload } from "@/components/ApplyToPortfolioDialog";
import { EquityCurveChart } from "@/components/EquityCurveChart";
import { StockCodePicker } from "@/components/StockCodePicker";
import { api, type SimulationRun } from "@/lib/api";
import { cn } from "@/lib/cn";
import { fmtJPY, fmtPct, fmtUSD } from "@/lib/format";
import { useLiveStore } from "@/stores/liveStore";

const RANGES: Array<"1D" | "1W" | "1M" | "3M"> = ["1D", "1W", "1M", "3M"];

const isRange = (v: string | null): v is "1D" | "1W" | "1M" | "3M" =>
  v === "1D" || v === "1W" || v === "1M" || v === "3M";

export function SimulationView() {
  const qc = useQueryClient();
  const fx = useLiveStore((s) => s.fxRate);
  const [search] = useSearchParams();
  const num = (key: string, fallback: number) => {
    const v = search.get(key);
    if (v == null || v === "") return fallback;
    const n = Number(v);
    return Number.isFinite(n) ? n : fallback;
  };
  const initialRange = isRange(search.get("range")) ? (search.get("range") as "1D" | "1W" | "1M" | "3M") : "1D";
  const [code, setCode] = useState(search.get("code") ?? "US.AAPL");
  const [mode, setMode] = useState<"RULE_BASED" | "FIXED_FREQ">("RULE_BASED");
  const [range, setRange] = useState<"1D" | "1W" | "1M" | "3M">(initialRange);
  // budget is in JPY for the UI; converted to USD for the API call.
  // Default 10,000 JPY matches the recommend page default — moomoo Japan
  // supports fractional shares so small budgets are usable end-to-end.
  const [budgetJpy, setBudgetJpy] = useState(num("capital_jpy", 10000));
  const budget = fx && fx > 0 ? budgetJpy / fx : 1000;
  const [tp, setTp] = useState(num("tp", 5));
  const [sl, setSl] = useState(num("sl", 7));
  const [db, setDb] = useState(num("db", 5));
  const [reinvest, setReinvest] = useState(search.get("reinvest") === "0" ? false : true);
  const [times, setTimes] = useState(3);
  const [period, setPeriod] = useState<"DAY" | "WEEK" | "MONTH">("WEEK");
  const [selectedRunId, setSelectedRunId] = useState<number | null>(null);
  const [showJpy, setShowJpy] = useState(true);
  const [applyOpen, setApplyOpen] = useState(false);

  const runsQ = useQuery({ queryKey: ["sim-runs"], queryFn: () => api.listSimRuns() });
  const equityQ = useQuery({
    queryKey: ["sim-equity", selectedRunId],
    queryFn: () => api.getSimEquity(selectedRunId!),
    enabled: selectedRunId != null,
  });
  const tradesQ = useQuery({
    queryKey: ["sim-trades", selectedRunId],
    queryFn: () => api.getSimTrades(selectedRunId!),
    enabled: selectedRunId != null,
  });

  const runM = useMutation({
    mutationFn: () => {
      const params: Record<string, unknown> = {
        initial_capital_usd: budget,
        reinvest,
      };
      if (mode === "RULE_BASED") {
        params.take_profit_pct = tp;
        params.stop_loss_pct = sl;
        params.dip_buy_pct = db;
      } else {
        params.times = times;
        params.period = period;
      }
      return api.runSimulation({ mode, code, range_label: range, params });
    },
    onSuccess: (run) => {
      setSelectedRunId(run.id);
      qc.invalidateQueries({ queryKey: ["sim-runs"] });
    },
  });

  return (
    <>
      <header className="px-6 py-4 border-b border-bg-line flex items-end justify-between gap-4 flex-wrap">
        <div>
          <p className="text-[10px] uppercase tracking-tighter text-slate-500 font-mono">/// simulation</p>
          <h1 className="font-serif italic text-3xl text-balance leading-tight">シミュレーション</h1>
          <p className="text-xs text-slate-400 text-pretty mt-1">
            過去株価をベースに、自動売買ルールの結果を可視化
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setApplyOpen(true)}
            disabled={mode !== "RULE_BASED" || !code.startsWith("US.")}
            className="px-3 py-1.5 rounded text-xs bg-accent/20 text-accent hover:bg-accent/30 disabled:opacity-40 transition-colors"
            title={
              mode !== "RULE_BASED"
                ? "デモへ反映できるのはルール売買モードのみ"
                : "この銘柄・予算・パラメータでデモに登録します"
            }
          >
            デモに登録 →
          </button>
          <Link
            to="/demo"
            className="px-3 py-1.5 rounded text-xs bg-white/5 hover:bg-white/10 text-slate-200 transition-colors"
            title="デモタブに移動"
          >
            デモを開く
          </Link>
        </div>
      </header>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 p-6">
        <section className="card p-4 lg:col-span-4 space-y-3">
          <div className="text-sm font-semibold">パラメータ</div>

          <label className="block text-sm">
            銘柄（コード / English / 日本語）
            <div className="mt-1">
              <StockCodePicker value={code} onChange={setCode} />
            </div>
          </label>

          <div>
            <div className="text-sm mb-1">モード</div>
            <div className="grid grid-cols-2 gap-2">
              {(["RULE_BASED", "FIXED_FREQ"] as const).map((m) => (
                <button key={m} type="button" onClick={() => setMode(m)}
                  className={cn(
                    "px-3 py-1.5 rounded text-sm",
                    mode === m ? "bg-accent/20 text-accent" : "bg-white/5 hover:bg-white/10",
                  )}>
                  {m === "RULE_BASED" ? "ルール売買" : "固定頻度"}
                </button>
              ))}
            </div>
          </div>

          <div>
            <div className="text-sm mb-1">期間</div>
            <div className="grid grid-cols-4 gap-2">
              {RANGES.map((r) => (
                <button key={r} type="button" onClick={() => setRange(r)}
                  className={cn("px-2 py-1 rounded text-sm",
                    range === r ? "bg-accent/20 text-accent" : "bg-white/5 hover:bg-white/10")}>
                  {r}
                </button>
              ))}
            </div>
          </div>

          <label className="block text-sm">
            初期資金 (JPY)
            <input
              type="number"
              step="10000"
              min="0"
              value={budgetJpy}
              onChange={(e) => setBudgetJpy(Number(e.target.value))}
              className="mt-1 w-full rounded bg-bg-elev border border-white/10 px-3 py-2 font-mono"
            />
            <div className="text-xs text-slate-400 mt-1 font-mono">
              ≈ {fmtUSD(budget)} (USD/JPY = {fx?.toFixed(2) ?? "—"})
            </div>
          </label>

          {mode === "RULE_BASED" ? (
            <div className="grid grid-cols-3 gap-2 text-sm">
              <label>利確 %
                <input type="number" step="0.01" min="0.01" max="50" value={tp}
                  onChange={(e) => setTp(Number(e.target.value))}
                  className="mt-1 w-full rounded bg-bg-elev border border-white/10 px-2 py-1 font-mono" /></label>
              <label>損切 %
                <input type="number" step="0.01" min="0.01" max="50" value={sl}
                  onChange={(e) => setSl(Number(e.target.value))}
                  className="mt-1 w-full rounded bg-bg-elev border border-white/10 px-2 py-1 font-mono" /></label>
              <label>買戻 %
                <input type="number" step="0.01" min="0.01" max="50" value={db}
                  onChange={(e) => setDb(Number(e.target.value))}
                  className="mt-1 w-full rounded bg-bg-elev border border-white/10 px-2 py-1 font-mono" /></label>
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-2 text-sm">
              <label>頻度 (1-9)
                <input type="number" min={1} max={9} value={times}
                  onChange={(e) => setTimes(Math.min(9, Math.max(1, Number(e.target.value))))}
                  className="mt-1 w-full rounded bg-bg-elev border border-white/10 px-2 py-1 num" /></label>
              <label>単位
                <select value={period} onChange={(e) => setPeriod(e.target.value as any)}
                  className="mt-1 w-full rounded bg-bg-elev border border-white/10 px-2 py-1">
                  <option value="DAY">日</option>
                  <option value="WEEK">週</option>
                  <option value="MONTH">月</option>
                </select></label>
            </div>
          )}

          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={reinvest} onChange={(e) => setReinvest(e.target.checked)} />
            利益を再投資する（オフで固定額モード）
          </label>

          <button type="button"
            onClick={() => runM.mutate()}
            disabled={runM.isPending || !code.startsWith("US.")}
            className="w-full px-3 py-2 rounded bg-accent/20 text-accent hover:bg-accent/30 disabled:opacity-50">
            {runM.isPending ? "実行中..." : "シミュレーション実行"}
          </button>
          {runM.isError && (
            <div className="text-sm text-accent-danger">
              {(runM.error as Error)?.message}
            </div>
          )}
        </section>

        <section className="card p-4 lg:col-span-8">
          <div className="flex items-center justify-between mb-3">
            <div className="text-sm font-semibold">資産推移</div>
            <div className="flex items-center gap-2">
              <button type="button" onClick={() => setShowJpy(true)}
                className={cn("px-2 py-1 text-xs rounded",
                  showJpy ? "bg-accent/20 text-accent" : "bg-white/5")}>JPY</button>
              <button type="button" onClick={() => setShowJpy(false)}
                className={cn("px-2 py-1 text-xs rounded",
                  !showJpy ? "bg-accent/20 text-accent" : "bg-white/5")}>USD</button>
            </div>
          </div>

          {selectedRunId && equityQ.data && tradesQ.data ? (
            <EquityCurveChart equity={equityQ.data} trades={tradesQ.data} showJpy={showJpy} height={320} />
          ) : (
            <div className="h-80 grid place-items-center text-slate-500 text-sm">
              シミュレーションを実行するとここにグラフが表示されます
            </div>
          )}
        </section>

        <section className="card p-4 lg:col-span-12">
          <div className="text-sm font-semibold mb-2">過去の実行</div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-slate-400 text-xs">
                <tr>
                  <th className="text-left py-1">ID</th>
                  <th className="text-left">銘柄</th>
                  <th className="text-left">モード</th>
                  <th className="text-left">期間</th>
                  <th className="text-right">最終資産 (JPY)</th>
                  <th className="text-right">最終資産 (USD)</th>
                  <th className="text-right">リターン</th>
                  <th className="text-right">勝率</th>
                  <th className="text-right">取引数</th>
                  <th className="text-left">状態</th>
                </tr>
              </thead>
              <tbody className="num">
                {runsQ.data?.map((r: SimulationRun) => (
                  <tr key={r.id}
                    onClick={() => setSelectedRunId(r.id)}
                    className={cn("border-t border-white/5 cursor-pointer hover:bg-white/5",
                      selectedRunId === r.id && "bg-accent/10")}>
                    <td className="py-1">{r.id}</td>
                    <td>{r.code}</td>
                    <td>{r.mode}</td>
                    <td>{r.range_label}</td>
                    <td className="text-right">{r.final_capital_jpy != null ? fmtJPY(r.final_capital_jpy) : "—"}</td>
                    <td className="text-right">{r.final_capital_usd != null ? fmtUSD(r.final_capital_usd) : "—"}</td>
                    <td className={cn("text-right", (r.total_return_pct ?? 0) >= 0 ? "text-accent" : "text-accent-danger")}>
                      {r.total_return_pct != null ? fmtPct(r.total_return_pct) : "—"}
                    </td>
                    <td className="text-right">{r.win_rate != null ? `${r.win_rate.toFixed(0)}%` : "—"}</td>
                    <td className="text-right">{r.trade_count ?? "—"}</td>
                    <td className={r.status === "ERROR" ? "text-accent-danger" : "text-slate-300"}>{r.status}</td>
                  </tr>
                ))}
                {runsQ.data?.length === 0 && (
                  <tr><td colSpan={10} className="py-4 text-center text-slate-500">未実行</td></tr>
                )}
              </tbody>
            </table>
          </div>
        </section>
      </div>

      <ApplyToPortfolioDialog
        open={applyOpen}
        onOpenChange={setApplyOpen}
        target="SIMULATE"
        payload={
          mode === "RULE_BASED"
            ? ({
                code,
                initial_budget_jpy: budgetJpy,
                take_profit_pct: tp,
                stop_loss_pct: sl,
                dip_buy_pct: db,
              } satisfies ApplyDialogPayload)
            : null
        }
      />
    </>
  );
}
