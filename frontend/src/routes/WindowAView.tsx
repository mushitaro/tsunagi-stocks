import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";

import { AddStockDialog } from "@/components/AddStockDialog";
import { StockCard } from "@/components/StockCard";
import { VirtualCapitalEditor } from "@/components/VirtualCapitalEditor";
import { CardSkeleton } from "@/components/ui/Skeleton";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";

export function WindowAView() {
  const qc = useQueryClient();
  const [showAdd, setShowAdd] = useState(false);

  const portfolioQ = useQuery({
    queryKey: ["portfolio-A"],
    queryFn: async () => {
      const list = await api.listPortfolios();
      return list.find((p) => p.trd_env === "SIMULATE" && p.role === "AUTO_TRADE") ?? null;
    },
  });

  const toggleAuto = useMutation({
    mutationFn: (on: boolean) => api.toggleAutoTrade(portfolioQ.data!.id, on),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["portfolio-A"] });
      qc.invalidateQueries({ queryKey: ["stock-states"] });
      qc.invalidateQueries({ queryKey: ["state"] });
    },
  });

  const stocksQ = useQuery({
    queryKey: ["stocks", portfolioQ.data?.id],
    queryFn: () => api.listStocks(portfolioQ.data!.id),
    enabled: !!portfolioQ.data,
    refetchInterval: 5000,
  });

  const statesQ = useQuery({
    queryKey: ["stock-states", portfolioQ.data?.id],
    queryFn: () => api.listStockStates(portfolioQ.data!.id),
    enabled: !!portfolioQ.data,
    refetchInterval: 5000,
  });

  if (portfolioQ.isLoading) {
    return (
      <main className="flex-1 p-6 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 content-start">
        {Array.from({ length: 4 }).map((_, i) => (
          <CardSkeleton key={i} />
        ))}
      </main>
    );
  }
  if (!portfolioQ.data) {
    return (
      <main className="flex-1 p-6">
        <div className="card p-6 max-w-2xl">
          <p className="text-[10px] uppercase tracking-tighter text-slate-500 font-mono">/// demo</p>
          <h1 className="font-serif italic text-3xl mt-1 text-balance">
            デモ用ポートフォリオが未登録です
          </h1>
          <p className="text-sm text-slate-400 text-pretty mt-3">
            設定画面で「デモ口座を自動検出して登録」を実行してください。
          </p>
          <a
            href="/settings"
            className="inline-block mt-4 px-3 py-1.5 rounded bg-accent/20 text-accent hover:bg-accent/30 text-sm"
          >
            設定へ →
          </a>
        </div>
      </main>
    );
  }

  const stocks = stocksQ.data ?? [];
  const states = statesQ.data ?? [];
  const disabledCount = states.filter((s) => s.state === "DISABLED").length;
  const onCount = states.length - disabledCount;
  const allOff = states.length > 0 && onCount === 0;
  const allOn = states.length > 0 && disabledCount === 0;
  const portfolio = portfolioQ.data;

  return (
    <>
      {stocks.length > 0 && (
        <div className="px-4 py-1.5 text-xs text-pretty border-b bg-white/5 text-slate-300 border-bg-line">
          📊 デモ自動売買 — <strong>{onCount}</strong> 銘柄が ON
          {disabledCount > 0 && <span className="ml-1">（{disabledCount} 銘柄は OFF）</span>}
          <span className="ml-2 text-slate-500">/ 全 {stocks.length} 銘柄</span>
        </div>
      )}
      <header className="px-6 py-4 flex items-center justify-between border-b border-bg-line">
        <div>
          <p className="text-[10px] uppercase tracking-tighter text-slate-500 font-mono">/// demo</p>
          <h1 className="font-serif italic text-3xl text-balance leading-tight">デモ自動売買</h1>
          <div className="text-xs text-slate-400 font-mono mt-1">
            {portfolio.name} · acc_id {portfolio.acc_id}
          </div>
        </div>
        <div className="flex items-center gap-2 flex-wrap justify-end">
          <button
            type="button"
            onClick={() => toggleAuto.mutate(true)}
            disabled={toggleAuto.isPending || stocks.length === 0 || allOn}
            className={cn(
              "px-3 py-1.5 rounded text-sm bg-accent/15 text-accent hover:bg-accent/25 disabled:opacity-30 transition-colors",
            )}
            title="登録銘柄をすべて ON にします"
          >
            全銘柄 ON
          </button>
          <button
            type="button"
            onClick={() => toggleAuto.mutate(false)}
            disabled={toggleAuto.isPending || stocks.length === 0 || allOff}
            className={cn(
              "px-3 py-1.5 rounded text-sm bg-white/10 text-slate-300 hover:bg-white/15 disabled:opacity-30 transition-colors",
            )}
            title="登録銘柄をすべて OFF にします"
          >
            全銘柄 OFF
          </button>
          <button
            type="button"
            onClick={() => setShowAdd(true)}
            disabled={stocks.length >= portfolio.max_stocks}
            className="px-3 py-1.5 rounded bg-accent/20 text-accent hover:bg-accent/30 disabled:opacity-50 transition-colors"
          >
            銘柄を追加 <span className="font-mono">({stocks.length}/{portfolio.max_stocks})</span>
          </button>
          <Link
            to="/live"
            className="px-3 py-1.5 rounded text-xs bg-white/5 hover:bg-white/10 text-slate-200 transition-colors"
            title="本番タブを開きます。各銘柄カードの「本番に反映 →」で個別にコピーできます。"
          >
            本番タブを開く →
          </Link>
        </div>
      </header>

      <section className="grid grid-cols-1 sm:max-w-xs px-6 py-4">
        <VirtualCapitalEditor portfolio={portfolio} />
      </section>

      <main className="flex-1 p-6 pt-0">
        {stocksQ.isLoading ? (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            {Array.from({ length: portfolio.max_stocks }).map((_, i) => (
              <CardSkeleton key={i} />
            ))}
          </div>
        ) : stocks.length === 0 ? (
          <div className="card p-8 max-w-md text-center space-y-3">
            <p className="text-slate-300 text-pretty">まだ銘柄が登録されていません。</p>
            <button
              type="button"
              onClick={() => setShowAdd(true)}
              className="px-4 py-2 rounded bg-accent/20 text-accent hover:bg-accent/30"
            >
              最初の銘柄を追加
            </button>
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            {stocks.map((s) => (
              <StockCard key={s.id} stock={s} portfolio={portfolio} />
            ))}
          </div>
        )}
      </main>

      <AddStockDialog
        portfolio={portfolio}
        open={showAdd}
        onOpenChange={setShowAdd}
      />
    </>
  );
}
