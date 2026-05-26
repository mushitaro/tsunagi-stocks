import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { ApplyToPortfolioDialog, type ApplyDialogPayload } from "@/components/ApplyToPortfolioDialog";
import { EditStockDialog } from "@/components/EditStockDialog";
import { ManualOrderDialog } from "@/components/ManualOrderDialog";
import { PositionChart } from "@/components/PositionChart";
import { TradeHistory } from "@/components/TradeHistory";
import { AlertDialog } from "@/components/ui/AlertDialog";
import { api, type Portfolio, type StockConfig } from "@/lib/api";
import { cn } from "@/lib/cn";
import { fmtJPY, fmtPct, fmtUSD, usdToJpy } from "@/lib/format";
import { useLiveStore } from "@/stores/liveStore";

const STATE_LABEL: Record<string, string> = {
  INIT: "待機中",
  HOLDING: "保有中",
  WAITING_AFTER_PROFIT: "利確後・買戻し待ち",
  WAITING_AFTER_LOSS: "損切後・買戻し待ち",
  DISABLED: "自動売買 OFF",
  ERROR: "エラー",
};

const STATE_BADGE: Record<string, string> = {
  INIT: "bg-white/10 text-slate-200",
  HOLDING: "bg-accent/15 text-accent",
  WAITING_AFTER_PROFIT: "bg-yellow-400/15 text-yellow-300",
  WAITING_AFTER_LOSS: "bg-orange-400/15 text-orange-300",
  DISABLED: "bg-accent-danger/15 text-accent-danger ring-1 ring-accent-danger/40",
  ERROR: "bg-accent-danger/20 text-accent-danger",
};

type Props = {
  stock: StockConfig;
  /** Portfolio context: enables manual buy/sell + adapts label for real env. */
  portfolio?: Portfolio;
};

export function StockCard({ stock, portfolio }: Props) {
  const qc = useQueryClient();
  const nav = useNavigate();
  const fxRate = useLiveStore((s) => s.fxRate);
  const livePrice = useLiveStore((s) => s.prices[stock.code]?.price);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [editOpen, setEditOpen] = useState(false);
  const [manualOpen, setManualOpen] = useState(false);
  const [manualSide, setManualSide] = useState<"BUY" | "SELL">("BUY");
  const [promoteOpen, setPromoteOpen] = useState(false);

  const stateQ = useQuery({
    queryKey: ["state", stock.id],
    queryFn: () => api.getStockState(stock.id),
    refetchInterval: 2000,
  });

  const disable = useMutation({
    mutationFn: () => api.disableStock(stock.id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["state", stock.id] }),
  });
  const enable = useMutation({
    mutationFn: () => api.enableStock(stock.id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["state", stock.id] }),
  });
  const remove = useMutation({
    mutationFn: () => api.deleteStock(stock.id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["stocks"] }),
  });

  const ts = stateQ.data;
  const qty = ts?.qty ?? 0;
  const positionUsd = qty * (livePrice ?? ts?.reference_price_usd ?? 0);
  const totalUsd = positionUsd + (ts?.cash_reserved_usd ?? 0);
  const initialUsd = stock.initial_budget_usd;
  const returnPct = initialUsd > 0 ? ((totalUsd - initialUsd) / initialUsd) * 100 : 0;
  const symbol = stock.code.replace("US.", "");
  const isReal = portfolio?.trd_env === "REAL";
  const qtyText = Number.isInteger(qty) ? qty.toString() : qty.toFixed(4);
  // "Not yet purchased" when no shares ever bought. We treat a stock as
  // unpurchased while qty == 0 AND last_event_at is null (no order has
  // executed) — that's a strict signal independent of state.
  const notPurchased = qty <= 0 && ts?.last_event_at == null;

  const openManual = (side: "BUY" | "SELL") => {
    setManualSide(side);
    setManualOpen(true);
  };

  return (
    <div className="card p-4 flex flex-col gap-3">
      <div className="flex items-start justify-between gap-2">
        <div>
          <div className="text-lg font-semibold text-balance">{symbol}</div>
          <div className="text-xs text-slate-400 font-mono">{stock.code}</div>
        </div>
        <span className={cn("badge", STATE_BADGE[ts?.state ?? "INIT"] ?? "bg-white/10")}>
          {ts?.state === "INIT" && notPurchased
            ? "買付待ち"
            : STATE_LABEL[ts?.state ?? "INIT"] ?? ts?.state ?? "—"}
        </span>
      </div>

      <div className="grid grid-cols-2 gap-3 text-sm">
        <div>
          <div className="text-slate-400 text-xs">現在値</div>
          <div className="font-mono">{livePrice != null ? fmtUSD(livePrice) : "—"}</div>
          <div className="font-mono text-slate-400 text-xs">
            {livePrice != null ? fmtJPY(usdToJpy(livePrice, fxRate)) : ""}
          </div>
        </div>
        <div>
          <div className="text-slate-400 text-xs">参照価格</div>
          <div className="font-mono">
            {ts?.reference_price_usd ? fmtUSD(ts.reference_price_usd) : "—"}
          </div>
        </div>

        <div>
          <div className="text-slate-400 text-xs">保有株数</div>
          <div className="font-mono">{qtyText}</div>
        </div>
        <div>
          <div className="text-slate-400 text-xs">現金残（ポケット）</div>
          <div className="font-mono">{ts ? fmtUSD(ts.cash_reserved_usd) : "—"}</div>
        </div>

        <div className="col-span-2 pt-2 border-t border-bg-line">
          {notPurchased ? (
            <>
              <div className="text-slate-400 text-xs">予算（未購入）</div>
              <div className="flex items-baseline justify-between">
                <div className="font-mono text-xl text-slate-500">
                  {fmtJPY(stock.initial_budget_jpy)}
                </div>
                <div className="font-mono text-xs text-slate-500">{fmtUSD(initialUsd)}</div>
              </div>
              <div className="font-mono text-xs text-slate-500">
                未購入 — 初期買付待ち
              </div>
            </>
          ) : (
            <>
              <div className="text-slate-400 text-xs">評価額（株 + 現金）</div>
              <div className="flex items-baseline justify-between">
                <div className="font-mono text-xl">{fmtJPY(usdToJpy(totalUsd, fxRate))}</div>
                <div className="font-mono text-xs text-slate-400">{fmtUSD(totalUsd)}</div>
              </div>
              <div
                className={cn(
                  "font-mono text-xs",
                  returnPct >= 0 ? "text-accent" : "text-accent-danger",
                )}
              >
                {fmtPct(returnPct)} 元本比
              </div>
            </>
          )}
        </div>
      </div>

      <button
        type="button"
        onClick={() => setEditOpen(true)}
        className="text-xs text-slate-400 grid grid-cols-3 gap-1 font-mono items-center hover:text-accent transition-colors text-left"
        title="TP / SL / DB / 予算 を編集"
        aria-label={`${symbol} の利確/損切/買戻 % と予算を編集`}
      >
        <span>TP: {stock.take_profit_pct.toFixed(2)}%</span>
        <span>SL: {stock.stop_loss_pct.toFixed(2)}%</span>
        <span className="flex items-center gap-1">
          DB: {stock.dip_buy_pct.toFixed(2)}%
          <span aria-hidden="true" className="ml-auto text-slate-500">✎</span>
        </span>
      </button>

      <div className="-mx-2">
        <PositionChart stockId={stock.id} hours={24} height={140} />
      </div>

      <details className="-mx-2 border-t border-bg-line/60 pt-2">
        <summary className="cursor-pointer text-[10px] uppercase tracking-tighter text-slate-500 font-mono px-2 hover:text-slate-300 select-none">
          /// trade history
        </summary>
        <div className="mt-2">
          <TradeHistory stockId={stock.id} />
        </div>
      </details>

      <div className="flex flex-wrap gap-1.5 text-xs">
        {/*
         * Per-stock ON/OFF toggle. Two adjacent buttons make the *current* state
         * visible at a glance — the highlighted side is what the stock is doing
         * right now. Tooltip on the inactive side describes what clicking would
         * do. Replaces the older "銘柄を OFF / 銘柄を ON" single-button toggle
         * which inverted its label and hid the current state.
         */}
        <div className="inline-flex items-center rounded overflow-hidden border border-bg-line/60 text-[11px]">
          <span className="px-1.5 py-1 text-slate-500 font-mono uppercase tracking-tighter">自動売買</span>
          <button
            type="button"
            onClick={() => ts?.state === "DISABLED" && enable.mutate()}
            disabled={ts?.state !== "DISABLED" || enable.isPending}
            className={cn(
              "px-2.5 py-1 transition-colors font-semibold",
              ts?.state !== "DISABLED"
                ? "bg-accent/30 text-accent cursor-default"
                : "bg-transparent text-slate-400 hover:bg-accent/10 hover:text-accent",
            )}
            title={
              ts?.state === "DISABLED"
                ? "この銘柄の自動売買を ON にします（INIT 状態に戻す）"
                : "現在 ON です（クリックで切替えるには右の OFF を押してください）"
            }
            aria-pressed={ts?.state !== "DISABLED"}
          >
            ON
          </button>
          <button
            type="button"
            onClick={() => ts?.state !== "DISABLED" && disable.mutate()}
            disabled={ts?.state === "DISABLED" || disable.isPending}
            className={cn(
              "px-2.5 py-1 transition-colors font-semibold border-l border-bg-line/60",
              ts?.state === "DISABLED"
                ? "bg-accent-danger/25 text-accent-danger cursor-default"
                : "bg-transparent text-slate-400 hover:bg-accent-danger/10 hover:text-accent-danger",
            )}
            title={
              ts?.state === "DISABLED"
                ? "現在 OFF です（クリックで切替えるには左の ON を押してください）"
                : "この銘柄だけ自動売買を OFF にします"
            }
            aria-pressed={ts?.state === "DISABLED"}
          >
            OFF
          </button>
        </div>

        {portfolio && (
          <>
            <button
              type="button"
              onClick={() => openManual("BUY")}
              className="px-2.5 py-1 rounded bg-accent/15 text-accent hover:bg-accent/25 transition-colors"
              title={isReal ? "本番口座で手動買付" : "デモ口座で手動買付"}
            >
              買い
            </button>
            <button
              type="button"
              onClick={() => openManual("SELL")}
              disabled={qty <= 0}
              className="px-2.5 py-1 rounded bg-accent-danger/15 text-accent-danger hover:bg-accent-danger/25 transition-colors disabled:opacity-30"
              title={isReal ? "本番口座で手動売却" : "デモ口座で手動売却"}
            >
              売り
            </button>
          </>
        )}

        <button
          type="button"
          onClick={() =>
            nav(
              `/optimize?code=${encodeURIComponent(stock.code)}&apply_to_stock_id=${stock.id}`,
            )
          }
          className="px-2.5 py-1 rounded bg-white/5 hover:bg-white/10 text-slate-300 transition-colors"
          title="この銘柄で最適パラメータを探索"
        >
          最適化
        </button>

        {portfolio?.trd_env === "SIMULATE" && (
          <button
            type="button"
            onClick={() => setPromoteOpen(true)}
            className="px-2.5 py-1 rounded bg-white/5 hover:bg-white/10 text-slate-300 transition-colors"
            title="この銘柄・パラメータを本番ポートフォリオに反映"
          >
            本番に反映 →
          </button>
        )}

        <button
          type="button"
          aria-label={`${symbol} の自動売買を削除`}
          onClick={() => setConfirmDelete(true)}
          className="px-2.5 py-1 rounded text-accent-danger hover:bg-accent-danger/15 ml-auto transition-colors"
        >
          削除
        </button>
      </div>

      <EditStockDialog stock={stock} open={editOpen} onOpenChange={setEditOpen} />

      {portfolio && (
        <ManualOrderDialog
          portfolio={portfolio}
          open={manualOpen}
          onOpenChange={setManualOpen}
          initialCode={stock.code}
          initialSide={manualSide}
        />
      )}

      <AlertDialog
        open={confirmDelete}
        onOpenChange={setConfirmDelete}
        title={`${symbol} を削除しますか？`}
        description={
          <>
            この銘柄の自動売買設定を解除します（保有株は売却されません）。
            <br />
            未約定オーダーがあれば、moomoo 側で個別にキャンセルしてください。
          </>
        }
        confirmLabel="削除する"
        destructive
        onConfirm={() => remove.mutate()}
      />

      {portfolio?.trd_env === "SIMULATE" && (
        <ApplyToPortfolioDialog
          open={promoteOpen}
          onOpenChange={setPromoteOpen}
          target="REAL"
          payload={{
            code: stock.code,
            initial_budget_jpy: stock.initial_budget_jpy,
            take_profit_pct: stock.take_profit_pct,
            stop_loss_pct: stock.stop_loss_pct,
            dip_buy_pct: stock.dip_buy_pct,
          } satisfies ApplyDialogPayload}
        />
      )}
    </div>
  );
}
