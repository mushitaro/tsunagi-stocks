import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { Dialog } from "@/components/ui/Dialog";
import { api, type Portfolio, type StockConfig } from "@/lib/api";
import { cn } from "@/lib/cn";
import { fmtUSD } from "@/lib/format";
import { useLiveStore } from "@/stores/liveStore";

export type ApplyDialogPayload = {
  /** 銘柄コード (例: "US.AAPL") */
  code: string;
  /** 予算 (JPY)。新規登録時に使用。 */
  initial_budget_jpy: number;
  take_profit_pct: number;
  stop_loss_pct: number;
  dip_buy_pct: number;
};

type Props = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** 適用先 trd_env. SIMULATE = デモ, REAL = 本番. */
  target: "SIMULATE" | "REAL";
  payload: ApplyDialogPayload | null;
  /** 任意 — 完了時にトーストや遷移を行う場合のフック */
  onApplied?: (kind: "created" | "updated" | "replaced", stock: StockConfig) => void;
};

/**
 * Apply a (code, budget, TP/SL/DB) payload to a target portfolio (demo / live).
 *
 * Behavior matrix:
 *
 *   - 同 code が無い         → 新規登録 (POST /api/stocks)
 *   - 同 code (enabled=1)    → ①パラメータのみ上書き(PATCH) / ②削除して再登録(DELETE+POST) / ③キャンセル
 *   - 同 code (enabled=0)    → 「再登録」ボタン (DELETE は冪等、POST 経路を再実行)
 *   - max_stocks 到達        → 「枠を空けてください」と既存一覧を表示し新規ボタンを無効化
 *   - 本番 (REAL) 対象        → 自動売買 OFF のままになる旨をバナーで明示
 */
export function ApplyToPortfolioDialog({
  open,
  onOpenChange,
  target,
  payload,
  onApplied,
}: Props) {
  const qc = useQueryClient();
  const fx = useLiveStore((s) => s.fxRate);

  const portfoliosQ = useQuery({
    queryKey: ["portfolios"],
    queryFn: api.listPortfolios,
    enabled: open,
  });
  const portfolio: Portfolio | null =
    portfoliosQ.data?.find((p) => p.trd_env === target) ?? null;

  const stocksQ = useQuery({
    queryKey: ["stocks", portfolio?.id],
    queryFn: () => api.listStocks(portfolio!.id),
    enabled: open && !!portfolio,
  });
  const stocks = stocksQ.data ?? [];

  const existing = payload ? stocks.find((s) => s.code === payload.code) : null;
  const enabledCount = stocks.filter((s) => s.enabled === 1).length;
  const atCapacity =
    portfolio != null && enabledCount >= portfolio.max_stocks && !existing;

  const [budgetJpy, setBudgetJpy] = useState<number>(payload?.initial_budget_jpy ?? 10000);
  const [initialBuy, setInitialBuy] = useState<boolean>(true);

  // Reset budget + initial_buy default when payload changes / dialog opens
  useEffect(() => {
    if (open && payload) {
      setBudgetJpy(payload.initial_budget_jpy);
      setInitialBuy(true); // default Yes for both demo and live per user request
    }
  }, [open, payload]);

  const updateExisting = useMutation({
    mutationFn: () => {
      if (!payload || !existing) throw new Error("missing target");
      return api.updateStock(existing.id, {
        take_profit_pct: payload.take_profit_pct,
        stop_loss_pct: payload.stop_loss_pct,
        dip_buy_pct: payload.dip_buy_pct,
      });
    },
    onSuccess: (s) => {
      qc.invalidateQueries({ queryKey: ["stocks"] });
      qc.invalidateQueries({ queryKey: ["stock-states"] });
      onApplied?.("updated", s);
      onOpenChange(false);
    },
  });

  const replaceExisting = useMutation({
    mutationFn: async () => {
      if (!payload || !existing || !portfolio) throw new Error("missing target");
      await api.deleteStock(existing.id);
      return api.addStock({
        portfolio_id: portfolio.id,
        code: payload.code,
        initial_budget_jpy: budgetJpy,
        take_profit_pct: payload.take_profit_pct,
        stop_loss_pct: payload.stop_loss_pct,
        dip_buy_pct: payload.dip_buy_pct,
        initial_buy: initialBuy,
      });
    },
    onSuccess: (s) => {
      qc.invalidateQueries({ queryKey: ["stocks"] });
      qc.invalidateQueries({ queryKey: ["stock-states"] });
      onApplied?.("replaced", s);
      onOpenChange(false);
    },
  });

  const createNew = useMutation({
    mutationFn: () => {
      if (!payload || !portfolio) throw new Error("missing target");
      return api.addStock({
        portfolio_id: portfolio.id,
        code: payload.code,
        initial_budget_jpy: budgetJpy,
        take_profit_pct: payload.take_profit_pct,
        stop_loss_pct: payload.stop_loss_pct,
        dip_buy_pct: payload.dip_buy_pct,
        initial_buy: initialBuy,
      });
    },
    onSuccess: (s) => {
      qc.invalidateQueries({ queryKey: ["stocks"] });
      qc.invalidateQueries({ queryKey: ["stock-states"] });
      onApplied?.("created", s);
      onOpenChange(false);
    },
  });

  const submitting =
    updateExisting.isPending || replaceExisting.isPending || createNew.isPending;
  const error =
    updateExisting.error || replaceExisting.error || createNew.error;

  const targetLabel = target === "SIMULATE" ? "デモ" : "本番";
  const budgetUsd = fx && fx > 0 ? budgetJpy / fx : 0;

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={`${targetLabel}に登録 / 反映`}
      description={
        payload
          ? `${payload.code} · TP=${payload.take_profit_pct.toFixed(2)}% / SL=${payload.stop_loss_pct.toFixed(2)}% / DB=${payload.dip_buy_pct.toFixed(2)}%`
          : ""
      }
    >
      {!payload ? null : !portfolio ? (
        <div className="text-sm text-accent-warn">
          {targetLabel}用ポートフォリオが未登録です。設定画面で登録してください。
        </div>
      ) : (
        <>
          {/* Live 警告: 本番では auto_trade が OFF のまま登録される */}
          {target === "REAL" && portfolio.auto_trade_enabled === 0 && (
            <div className="text-xs px-2 py-1.5 rounded bg-accent-warn/10 text-accent-warn border border-accent-warn/20">
              本番ポートフォリオの自動売買は <strong>OFF</strong> です。登録後も自動売買は動きません。本番タブで ON にしてください。
            </div>
          )}

          {/* 既存銘柄あり: 上書き / 再登録 / キャンセル */}
          {existing ? (
            <>
              <div className="space-y-1.5 text-sm">
                <div className="text-slate-300 font-semibold">既に登録済みです</div>
                <div className="grid grid-cols-2 gap-2 p-3 rounded border border-bg-line/60 bg-bg-elev/40 font-mono text-xs">
                  <div>
                    <div className="text-slate-500">現在の値</div>
                    <div>TP {existing.take_profit_pct.toFixed(2)}%</div>
                    <div>SL {existing.stop_loss_pct.toFixed(2)}%</div>
                    <div>DB {existing.dip_buy_pct.toFixed(2)}%</div>
                    <div className="text-slate-500 mt-1">
                      予算 ¥{existing.initial_budget_jpy.toLocaleString()}
                    </div>
                    <div className="text-slate-500">
                      enabled={existing.enabled}
                    </div>
                  </div>
                  <div>
                    <div className="text-slate-500">新しい値</div>
                    <div className="text-accent">TP {payload.take_profit_pct.toFixed(2)}%</div>
                    <div className="text-accent">SL {payload.stop_loss_pct.toFixed(2)}%</div>
                    <div className="text-accent">DB {payload.dip_buy_pct.toFixed(2)}%</div>
                    <div className="text-slate-500 mt-1">
                      予算 ¥{budgetJpy.toLocaleString()} (再登録時)
                    </div>
                  </div>
                </div>
              </div>

              <label className="block text-sm">
                予算 (JPY) <span className="text-slate-500 text-xs">— 再登録時のみ使用</span>
                <input
                  type="number"
                  step={1000}
                  min={0}
                  value={budgetJpy}
                  onChange={(e) => setBudgetJpy(Number(e.target.value))}
                  className="mt-1 w-full rounded bg-bg-elev border border-bg-line px-3 py-2 font-mono"
                />
                <div className="text-xs text-slate-400 mt-1 font-mono">≈ {fmtUSD(budgetUsd)}</div>
              </label>

              <label className="flex items-start gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={initialBuy}
                  onChange={(e) => setInitialBuy(e.target.checked)}
                  className="mt-0.5"
                />
                <span>
                  再登録と同時に <strong>初期買付を実行する</strong>
                  <span className="block text-xs text-slate-400 mt-0.5">
                    オフの場合は登録のみ。銘柄カードで「銘柄を ON」を押すまで売買は走りません。
                  </span>
                </span>
              </label>

              {error && (
                <div role="alert" className="text-sm text-accent-danger text-pretty">
                  {(error as Error)?.message}
                </div>
              )}

              <div className="flex flex-col gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => updateExisting.mutate()}
                  disabled={submitting}
                  className="px-3 py-2 rounded bg-accent/20 text-accent hover:bg-accent/30 disabled:opacity-50 text-sm"
                >
                  ① パラメータのみ上書き <span className="text-xs text-slate-300">(予算・ポジションは保持)</span>
                </button>
                <button
                  type="button"
                  onClick={() => replaceExisting.mutate()}
                  disabled={submitting}
                  className="px-3 py-2 rounded bg-accent-warn/15 text-accent-warn hover:bg-accent-warn/25 disabled:opacity-50 text-sm"
                  title="既存を削除して新しい予算・パラメータで再登録します"
                >
                  ② 削除して再登録 <span className="text-xs text-slate-300">(予算もリセット)</span>
                </button>
                <button
                  type="button"
                  onClick={() => onOpenChange(false)}
                  className="px-3 py-2 rounded bg-white/10 hover:bg-white/15 text-sm"
                >
                  ③ キャンセル
                </button>
              </div>
            </>
          ) : (
            <>
              {/* 新規登録 */}
              <div className="text-sm space-y-1.5">
                <div className="text-slate-300">
                  <span className="font-mono">{payload.code}</span> を{targetLabel}に新規登録します。
                </div>
                <div className="text-xs text-slate-500">
                  枠: {enabledCount} / {portfolio.max_stocks}
                </div>
              </div>

              <label className="block text-sm">
                予算 (JPY)
                <input
                  type="number"
                  step={1000}
                  min={0}
                  value={budgetJpy}
                  onChange={(e) => setBudgetJpy(Number(e.target.value))}
                  className="mt-1 w-full rounded bg-bg-elev border border-bg-line px-3 py-2 font-mono"
                />
                <div className="text-xs text-slate-400 mt-1 font-mono">≈ {fmtUSD(budgetUsd)}</div>
              </label>

              <label className="flex items-start gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={initialBuy}
                  onChange={(e) => setInitialBuy(e.target.checked)}
                  className="mt-0.5"
                />
                <span>
                  登録と同時に <strong>初期買付を実行する</strong>
                  <span className="block text-xs text-slate-400 mt-0.5">
                    オフの場合は登録のみ。銘柄カードで「銘柄を ON」を押すまで売買は走りません。
                  </span>
                </span>
              </label>

              {atCapacity && (
                <div className="text-xs text-accent-danger">
                  ポートフォリオの枠が満杯です。既存銘柄を削除してから再度お試しください。
                </div>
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
                  onClick={() => createNew.mutate()}
                  disabled={
                    submitting ||
                    atCapacity ||
                    !payload.code.startsWith("US.") ||
                    budgetJpy <= 0
                  }
                  className={cn(
                    "px-3 py-1.5 rounded text-sm",
                    "bg-accent/20 text-accent hover:bg-accent/30 disabled:opacity-50",
                  )}
                >
                  {submitting ? "登録中..." : "新規登録"}
                </button>
              </div>
            </>
          )}
        </>
      )}
    </Dialog>
  );
}
