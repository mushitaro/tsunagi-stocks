import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { Dialog } from "@/components/ui/Dialog";
import { api, type GridResultItem } from "@/lib/api";
import { cn } from "@/lib/cn";
import { fmtUSD } from "@/lib/format";
import { useLiveStore } from "@/stores/liveStore";

type Props = {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  params: GridResultItem | null;
  /** Code from the search context (UI hint). Final code is set via picker below. */
  defaultCode: string;
};

/**
 * Apply optimized TP / SL / DB to a portfolio:
 *   - "Existing stock" mode: pick a portfolio + an already-registered stock,
 *     overwrite its parameters.
 *   - "New stock" mode: pick a portfolio + budget, register a new stock_config
 *     with the chosen parameters and the supplied code.
 */
export function ApplyParamsDialog({ open, onOpenChange, params, defaultCode }: Props) {
  const qc = useQueryClient();
  const fx = useLiveStore((s) => s.fxRate);
  const portfoliosQ = useQuery({
    queryKey: ["portfolios"],
    queryFn: api.listPortfolios,
    enabled: open,
  });
  const allStocksQ = useQuery({
    queryKey: ["stocks-all"],
    queryFn: () => api.listStocks(),
    enabled: open,
  });

  const portfolios = portfoliosQ.data ?? [];
  const stocks = allStocksQ.data ?? [];

  const [portfolioId, setPortfolioId] = useState<number | null>(null);
  const [mode, setMode] = useState<"existing" | "new">("existing");
  const [selectedStockId, setSelectedStockId] = useState<number | null>(null);
  const [budgetJpy, setBudgetJpy] = useState(150000);
  const budget = fx && fx > 0 ? budgetJpy / fx : 0;

  // Reset state when dialog opens
  useEffect(() => {
    if (!open) return;
    if (portfolios[0]) setPortfolioId(portfolios[0].id);
    setSelectedStockId(null);
    // Detect: if defaultCode already exists in any portfolio, prefer existing mode.
    const existingForCode = stocks.find((s) => s.code === defaultCode);
    if (existingForCode) {
      setMode("existing");
      setPortfolioId(existingForCode.portfolio_id);
      setSelectedStockId(existingForCode.id);
    } else {
      setMode("new");
    }
  }, [open, portfolios, stocks, defaultCode]);

  const stocksForPortfolio = stocks.filter((s) => s.portfolio_id === portfolioId);

  const updateExisting = useMutation({
    mutationFn: () => {
      if (!params || selectedStockId == null) throw new Error("missing target");
      return api.updateStock(selectedStockId, {
        take_profit_pct: params.take_profit_pct,
        stop_loss_pct: params.stop_loss_pct,
        dip_buy_pct: params.dip_buy_pct,
      });
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["stocks"] });
      qc.invalidateQueries({ queryKey: ["stocks-all"] });
      onOpenChange(false);
    },
  });

  const createNew = useMutation({
    mutationFn: () => {
      if (!params || portfolioId == null) throw new Error("missing target");
      return api.addStock({
        portfolio_id: portfolioId,
        code: defaultCode,
        initial_budget_jpy: budgetJpy,
        take_profit_pct: params.take_profit_pct,
        stop_loss_pct: params.stop_loss_pct,
        dip_buy_pct: params.dip_buy_pct,
      });
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["stocks"] });
      qc.invalidateQueries({ queryKey: ["stocks-all"] });
      onOpenChange(false);
    },
  });

  const submitting = updateExisting.isPending || createNew.isPending;
  const error = updateExisting.error || createNew.error;

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="このパラメータを銘柄に適用"
      description={
        params
          ? `TP=${params.take_profit_pct.toFixed(2)}% / SL=${params.stop_loss_pct.toFixed(2)}% / DB=${params.dip_buy_pct.toFixed(2)}%`
          : ""
      }
    >
      {!params ? null : (
        <>
          <div>
            <div className="text-sm mb-1">適用先のポートフォリオ</div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              {portfolios.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => {
                    setPortfolioId(p.id);
                    setSelectedStockId(null);
                  }}
                  className={cn(
                    "px-3 py-2 rounded text-left text-sm",
                    portfolioId === p.id ? "bg-accent/20 text-accent" : "bg-white/5 hover:bg-white/10",
                  )}
                >
                  <div>{p.name}</div>
                  <div className="text-xs text-slate-500 font-mono">
                    {p.trd_env} · {p.role}
                  </div>
                </button>
              ))}
            </div>
          </div>

          <div>
            <div className="text-sm mb-1">適用方法</div>
            <div className="grid grid-cols-2 gap-2">
              <button
                type="button"
                onClick={() => setMode("existing")}
                className={cn(
                  "px-3 py-1.5 rounded text-sm",
                  mode === "existing" ? "bg-accent/20 text-accent" : "bg-white/5 hover:bg-white/10",
                )}
              >
                既存銘柄を上書き
              </button>
              <button
                type="button"
                onClick={() => setMode("new")}
                className={cn(
                  "px-3 py-1.5 rounded text-sm",
                  mode === "new" ? "bg-accent/20 text-accent" : "bg-white/5 hover:bg-white/10",
                )}
              >
                新規銘柄として追加
              </button>
            </div>
          </div>

          {mode === "existing" ? (
            <label className="block text-sm">
              対象銘柄
              <select
                value={selectedStockId ?? ""}
                onChange={(e) => setSelectedStockId(e.target.value ? Number(e.target.value) : null)}
                className="mt-1 w-full rounded bg-bg-elev border border-bg-line px-3 py-2 font-mono"
              >
                <option value="">— 選択 —</option>
                {stocksForPortfolio.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.code} · 現在 TP={s.take_profit_pct}% SL={s.stop_loss_pct}% DB={s.dip_buy_pct}%
                  </option>
                ))}
              </select>
              {stocksForPortfolio.length === 0 && (
                <div className="text-xs text-slate-500 mt-1">
                  このポートフォリオには登録銘柄がありません。「新規追加」を選択してください。
                </div>
              )}
            </label>
          ) : (
            <>
              <div className="text-sm">
                追加銘柄: <span className="font-mono">{defaultCode}</span>
              </div>
              <label className="block text-sm">
                予算 (JPY)
                <input
                  type="number"
                  step="10000"
                  min="0"
                  value={budgetJpy}
                  onChange={(e) => setBudgetJpy(Number(e.target.value))}
                  className="mt-1 w-full rounded bg-bg-elev border border-bg-line px-3 py-2 font-mono"
                />
                <div className="text-xs text-slate-400 mt-1 font-mono">
                  ≈ {fmtUSD(budget)}
                </div>
              </label>
            </>
          )}

          {error && (
            <div role="alert" className="text-sm text-accent-danger text-pretty">
              {(error as Error)?.message}
            </div>
          )}

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={() => onOpenChange(false)}
              className="px-3 py-1.5 rounded bg-white/10 hover:bg-white/15 text-sm"
            >
              キャンセル
            </button>
            <button
              type="button"
              onClick={() => (mode === "existing" ? updateExisting.mutate() : createNew.mutate())}
              disabled={
                submitting ||
                portfolioId == null ||
                (mode === "existing" && selectedStockId == null) ||
                (mode === "new" && (!defaultCode.startsWith("US.") || budgetJpy <= 0))
              }
              className="px-3 py-1.5 rounded bg-accent/20 text-accent hover:bg-accent/30 disabled:opacity-50 text-sm"
            >
              {submitting ? "適用中..." : "適用"}
            </button>
          </div>
        </>
      )}
    </Dialog>
  );
}
