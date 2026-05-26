import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { ApplyParamsDialog } from "@/components/ApplyParamsDialog";
import { StockCodePicker } from "@/components/StockCodePicker";
import { api, type GridResultItem } from "@/lib/api";
import { cn } from "@/lib/cn";
import { fmtPct, fmtUSD } from "@/lib/format";
import { useLiveStore } from "@/stores/liveStore";

const RANGES: Array<"1D" | "1W" | "1M" | "3M"> = ["1D", "1W", "1M", "3M"];

export function ParamSearchView() {
  const qc = useQueryClient();
  const [params, setParams] = useSearchParams();
  const fx = useLiveStore((s) => s.fxRate);
  const [code, setCode] = useState(params.get("code") || "US.AAPL");
  const initialRange = (() => {
    const r = params.get("range");
    return r === "1D" || r === "1W" || r === "1M" || r === "3M" ? r : "1M";
  })();
  const [range, setRange] = useState<"1D" | "1W" | "1M" | "3M">(initialRange);
  const [budgetJpy, setBudgetJpy] = useState(10000);
  const budget = fx && fx > 0 ? budgetJpy / fx : 1000;
  const [reinvest, setReinvest] = useState(true);
  const [step, setStep] = useState<0.25 | 0.5 | 1>(0.5);
  const [applyTarget, setApplyTarget] = useState<GridResultItem | null>(null);
  const applyToStockId = params.get("apply_to_stock_id");
  const applyStockIdNum = applyToStockId ? Number(applyToStockId) : null;

  // If we navigated here with ?code=, sync the picker.
  useEffect(() => {
    const c = params.get("code");
    if (c && c !== code) setCode(c);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params]);

  // Fetch the target stock if apply_to_stock_id is provided
  const targetStockQ = useQuery({
    queryKey: ["stock-by-id", applyStockIdNum],
    queryFn: async () => {
      const all = await api.listStocks();
      return all.find((s) => s.id === applyStockIdNum) ?? null;
    },
    enabled: applyStockIdNum != null,
  });

  const m = useMutation({
    mutationFn: () =>
      api.searchOptimalParams({
        code,
        range_label: range,
        initial_capital_usd: budget,
        reinvest,
        top_n: 10,
        step,
      }),
  });

  const stepCombos = (() => {
    const tp = Math.floor((10 - 1) / step) + 1;
    const sl = Math.floor((15 - 3) / step) + 1;
    const db = Math.floor((10 - 1) / step) + 1;
    return tp * sl * db;
  })();

  // Direct apply (when navigated from a specific stock)
  const directApply = useMutation({
    mutationFn: (g: GridResultItem) =>
      api.updateStock(applyStockIdNum!, {
        take_profit_pct: g.take_profit_pct,
        stop_loss_pct: g.stop_loss_pct,
        dip_buy_pct: g.dip_buy_pct,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["stocks"] });
      // Clear the apply_to_stock_id param so subsequent applies use the dialog
      const next = new URLSearchParams(params);
      next.delete("apply_to_stock_id");
      setParams(next, { replace: true });
    },
  });

  return (
    <>
      <header className="px-6 py-4 border-b border-bg-line">
        <p className="text-[10px] uppercase tracking-tighter text-slate-500 font-mono">/// optimize</p>
        <h1 className="font-serif italic text-3xl text-balance leading-tight">最適化</h1>
        <p className="text-xs text-slate-400 text-pretty mt-1">
          指定銘柄の過去レンジに対し +TP / -SL / -DB% をグリッドサーチして上位 10 件
        </p>
        {targetStockQ.data && (
          <div className="mt-2 inline-flex items-center gap-2 text-xs px-2 py-1 rounded bg-accent/10 text-accent">
            ターゲット銘柄に直接適用 →
            <span className="font-mono">{targetStockQ.data.code}</span>
            <span className="text-slate-400">
              （現在 TP={targetStockQ.data.take_profit_pct}% / SL={targetStockQ.data.stop_loss_pct}% / DB={targetStockQ.data.dip_buy_pct}%）
            </span>
          </div>
        )}
      </header>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 p-6">
        <section className="card p-4 lg:col-span-4 space-y-3">
          <label className="block text-sm">
            銘柄（コード / English / 日本語）
            <div className="mt-1">
              <StockCodePicker value={code} onChange={setCode} />
            </div>
          </label>

          <div>
            <div className="text-sm mb-1">期間</div>
            <div className="grid grid-cols-4 gap-2">
              {RANGES.map((r) => (
                <button
                  key={r}
                  type="button"
                  onClick={() => setRange(r)}
                  className={cn(
                    "px-2 py-1 rounded text-sm",
                    range === r ? "bg-accent/20 text-accent" : "bg-white/5 hover:bg-white/10",
                  )}
                >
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

          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={reinvest} onChange={(e) => setReinvest(e.target.checked)} />
            利益を再投資する
          </label>

          <div>
            <div className="text-sm mb-1">
              探索の刻み（細かいほど精度↑、計算時間↑）
            </div>
            <div className="grid grid-cols-3 gap-2">
              {[1, 0.5, 0.25].map((s) => (
                <button
                  key={s}
                  type="button"
                  onClick={() => setStep(s as 0.25 | 0.5 | 1)}
                  className={cn(
                    "px-2 py-1 rounded text-sm font-mono",
                    step === s ? "bg-accent/20 text-accent" : "bg-white/5 hover:bg-white/10",
                  )}
                >
                  {s}%
                </button>
              ))}
            </div>
          </div>

          <button
            type="button"
            onClick={() => m.mutate()}
            disabled={m.isPending || !code.startsWith("US.")}
            className="w-full px-3 py-2 rounded bg-accent/20 text-accent hover:bg-accent/30 disabled:opacity-50"
          >
            {m.isPending ? "計算中..." : "グリッドサーチ実行"}
          </button>
          {m.isError && (
            <div className="text-sm text-accent-danger text-pretty">{(m.error as Error)?.message}</div>
          )}
          <div className="text-xs text-slate-500 text-pretty">
            探索空間: TP 1-10 × SL 3-15 × DB 1-10 ({step}% 刻み)
            <br />
            ≈ <span className="font-mono">{stepCombos.toLocaleString()}</span> 通り
          </div>
        </section>

        <section className="card p-4 lg:col-span-8">
          <div className="text-sm font-semibold mb-3">上位パラメータ組み合わせ</div>
          {m.data && m.data.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-sm font-mono">
                <thead className="text-slate-400 text-xs">
                  <tr>
                    <th className="text-left py-1">#</th>
                    <th className="text-right">利確 %</th>
                    <th className="text-right">損切 %</th>
                    <th className="text-right">買戻 %</th>
                    <th className="text-right">リターン</th>
                    <th className="text-right">勝率</th>
                    <th className="text-right">取引数</th>
                    <th className="text-right">適用</th>
                  </tr>
                </thead>
                <tbody>
                  {m.data.map((g, i) => (
                    <tr key={i} className="border-t border-bg-line/60 hover:bg-white/5">
                      <td className="py-1">{i + 1}</td>
                      <td className="text-right">{g.take_profit_pct.toFixed(2)}</td>
                      <td className="text-right">{g.stop_loss_pct.toFixed(2)}</td>
                      <td className="text-right">{g.dip_buy_pct.toFixed(2)}</td>
                      <td className={cn("text-right", g.return_pct >= 0 ? "text-accent" : "text-accent-danger")}>
                        {fmtPct(g.return_pct)}
                      </td>
                      <td className="text-right">{g.win_rate.toFixed(0)}%</td>
                      <td className="text-right">{g.trade_count}</td>
                      <td className="text-right">
                        {applyStockIdNum != null && targetStockQ.data ? (
                          <button
                            type="button"
                            onClick={() => directApply.mutate(g)}
                            disabled={directApply.isPending}
                            className="px-2 py-0.5 rounded bg-accent/20 text-accent hover:bg-accent/30 text-xs disabled:opacity-50"
                          >
                            適用
                          </button>
                        ) : (
                          <button
                            type="button"
                            onClick={() => setApplyTarget(g)}
                            className="px-2 py-0.5 rounded bg-white/10 hover:bg-white/15 text-xs"
                          >
                            適用…
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {directApply.isSuccess && (
                <div role="status" className="mt-3 text-xs text-accent">
                  ✓ {targetStockQ.data?.code} に適用しました。デモ / 本番タブで確認してください。
                </div>
              )}
              {directApply.isError && (
                <div role="alert" className="mt-3 text-xs text-accent-danger">
                  適用失敗: {(directApply.error as Error)?.message}
                </div>
              )}
            </div>
          ) : (
            <div className="text-slate-500 text-sm">
              {m.isPending ? "実行中..." : "「グリッドサーチ実行」を押すと結果が出ます"}
            </div>
          )}
        </section>
      </div>

      <ApplyParamsDialog
        open={applyTarget != null}
        onOpenChange={(o) => !o && setApplyTarget(null)}
        params={applyTarget}
        defaultCode={code}
      />
    </>
  );
}
