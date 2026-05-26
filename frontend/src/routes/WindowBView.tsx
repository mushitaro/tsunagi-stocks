import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";

import { AddStockDialog } from "@/components/AddStockDialog";
import { ManualOrderDialog } from "@/components/ManualOrderDialog";
import { StockCard } from "@/components/StockCard";
import { CardSkeleton } from "@/components/ui/Skeleton";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { fmtJPY, fmtUSD, usdToJpy } from "@/lib/format";
import { useLiveStore } from "@/stores/liveStore";

/**
 * 本番口座。デモ画面と同じレイアウト：
 *  - 仮想資産 + 実資産表示（ヘッダー横並び）
 *  - 既存ポジションは RealAccountObserver が自動的に stock_config に
 *    プロモートするので、表示されるカードは全て StockCard。
 *  - 自動売買フラグはポートフォリオレベルで toggle（既定 OFF）。
 */
export function WindowBView() {
  const fx = useLiveStore((s) => s.fxRate);
  const qc = useQueryClient();
  const [showManual, setShowManual] = useState(false);
  const [showAdd, setShowAdd] = useState(false);

  const portfolioQ = useQuery({
    queryKey: ["portfolio-B"],
    queryFn: async () => {
      const list = await api.listPortfolios();
      return list.find((p) => p.trd_env === "REAL") ?? null;
    },
    refetchInterval: 5000,
  });

  const accQ = useQuery({
    queryKey: ["real-account", portfolioQ.data?.id],
    queryFn: () => api.realAccountHistory(portfolioQ.data!.id, 24),
    enabled: !!portfolioQ.data,
    refetchInterval: 30000,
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

  const toggleAuto = useMutation({
    mutationFn: (on: boolean) => api.toggleAutoTrade(portfolioQ.data!.id, on),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["portfolio-B"] }),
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
          <p className="text-[10px] uppercase tracking-tighter text-slate-500 font-mono">/// live</p>
          <h1 className="font-serif italic text-3xl mt-1 text-balance">本番口座が未登録です</h1>
          <p className="text-sm text-slate-400 text-pretty mt-3">
            設定画面で「本番口座を自動検出して登録」を実行してください。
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

  const portfolio = portfolioQ.data;
  const latestAcc = accQ.data?.[accQ.data.length - 1];
  const stocks = stocksQ.data ?? [];
  const states = statesQ.data ?? [];
  const disabledCount = states.filter((s) => s.state === "DISABLED").length;
  const onCount = states.length - disabledCount;
  const allOff = states.length > 0 && onCount === 0;
  const allOn = states.length > 0 && disabledCount === 0;
  // Banner severity: any stock currently armed in the live portfolio is "danger".
  const anyArmed = onCount > 0;

  return (
    <>
      <div
        role="status"
        className={cn(
          "px-4 py-1.5 text-xs text-pretty border-b",
          anyArmed
            ? "bg-accent-danger/10 text-accent-danger border-accent-danger/30"
            : "bg-white/5 text-slate-300 border-bg-line",
        )}
      >
        {states.length === 0 ? (
          <>🔒 自動売買銘柄は未登録です。レコメンド / シミュレーション / デモから「本番に反映」で登録してください。</>
        ) : anyArmed ? (
          <>
            🔴 本番自動売買 <strong>{onCount}</strong> 銘柄が稼働中
            {disabledCount > 0 && <span className="ml-1">（{disabledCount} 銘柄は OFF）</span>}
            <span className="ml-2 text-slate-400">— State Machine が本番口座で発注します。誤動作に注意。</span>
          </>
        ) : (
          <>🔒 本番自動売買 — 全 {stocks.length} 銘柄が <strong>OFF</strong>。手動注文のみ可能です。</>
        )}
      </div>

      <header className="px-6 py-4 flex items-start justify-between gap-4 border-b border-bg-line">
        <div>
          <p className="text-[10px] uppercase tracking-tighter text-slate-500 font-mono">/// live</p>
          <h1 className="font-serif italic text-3xl text-balance leading-tight">本番自動売買</h1>
          <div className="text-xs text-slate-400 font-mono mt-1">
            {portfolio.name} · acc_id {portfolio.acc_id} · firm {portfolio.security_firm ?? "—"}
          </div>
        </div>
        <div className="flex items-center gap-2 flex-wrap justify-end">
          <button
            type="button"
            onClick={() => toggleAuto.mutate(true)}
            disabled={toggleAuto.isPending || stocks.length === 0 || allOn}
            className={cn(
              "px-3 py-1.5 rounded text-sm transition-colors",
              "bg-accent/15 text-accent hover:bg-accent/25 disabled:opacity-30",
            )}
            title="登録銘柄をすべて ON にします（個別 ON/OFF はあとから変更可）"
          >
            全銘柄 ON
          </button>
          <button
            type="button"
            onClick={() => toggleAuto.mutate(false)}
            disabled={toggleAuto.isPending || stocks.length === 0 || allOff}
            className={cn(
              "px-3 py-1.5 rounded text-sm transition-colors",
              "bg-accent-danger/15 text-accent-danger hover:bg-accent-danger/25 disabled:opacity-30",
            )}
            title="登録銘柄をすべて OFF にします"
          >
            全銘柄 OFF
          </button>
          <button
            type="button"
            onClick={() => setShowManual(true)}
            className="px-3 py-1.5 rounded text-sm bg-white/10 hover:bg-white/15 transition-colors"
          >
            手動注文
          </button>
          <button
            type="button"
            onClick={() => setShowAdd(true)}
            disabled={stocks.length >= portfolio.max_stocks}
            className="px-3 py-1.5 rounded text-sm bg-accent/20 text-accent hover:bg-accent/30 disabled:opacity-50 transition-colors"
          >
            銘柄追加 <span className="font-mono">({stocks.length}/{portfolio.max_stocks})</span>
          </button>
          <Link
            to="/optimize"
            className="px-3 py-1.5 rounded text-xs bg-white/5 hover:bg-white/10 text-slate-200 transition-colors"
            title="運用結果を最適化でチューニング"
          >
            次へ: 最適化 →
          </Link>
        </div>
      </header>

      <section className="grid grid-cols-2 md:grid-cols-4 gap-3 px-6 py-4">
        <Kpi label="実資産 (JPY)"
          value={latestAcc?.total_assets_usd != null ? fmtJPY(usdToJpy(latestAcc.total_assets_usd, fx)) : "—"} />
        <Kpi label="実資産 (USD)"
          value={latestAcc?.total_assets_usd != null ? fmtUSD(latestAcc.total_assets_usd) : "—"} small />
        <Kpi label="USD 現金"
          value={latestAcc?.us_cash_usd != null ? fmtUSD(latestAcc.us_cash_usd) : "—"} small />
        <Kpi label="銘柄数" value={String(stocks.length)} small />
      </section>

      <main className="flex-1 px-6 pb-6">
        {stocksQ.isLoading ? (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            {Array.from({ length: 4 }).map((_, i) => <CardSkeleton key={i} />)}
          </div>
        ) : stocks.length === 0 ? (
          <div className="card p-8 max-w-md text-center space-y-3">
            <p className="text-slate-300 text-pretty">
              本番口座にポジションがなく、自動売買銘柄も未登録です。
            </p>
            <p className="text-xs text-slate-500 text-pretty">
              ※ 既存ポジションは 30 秒以内に自動的に銘柄カードとして登場します。
            </p>
            <button
              type="button"
              onClick={() => setShowAdd(true)}
              className="px-4 py-2 rounded bg-accent/20 text-accent hover:bg-accent/30"
            >
              新規銘柄を追加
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

      <ManualOrderDialog
        portfolio={portfolio}
        open={showManual}
        onOpenChange={setShowManual}
      />
      <AddStockDialog portfolio={portfolio} open={showAdd} onOpenChange={setShowAdd} />
    </>
  );
}

function Kpi({ label, value, small }: { label: string; value: string; small?: boolean }) {
  return (
    <div className="card px-4 py-3">
      <div className="text-[10px] uppercase tracking-tighter text-slate-500 font-mono">{label}</div>
      <div className={small ? "font-mono text-sm mt-1" : "font-mono text-lg mt-1"}>{value}</div>
    </div>
  );
}
