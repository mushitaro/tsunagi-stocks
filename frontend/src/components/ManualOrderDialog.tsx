import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { StockCodePicker } from "@/components/StockCodePicker";
import { Dialog } from "@/components/ui/Dialog";
import { api, type Portfolio } from "@/lib/api";
import { cn } from "@/lib/cn";
import { fmtUSD } from "@/lib/format";
import { useLiveStore } from "@/stores/liveStore";

type Props = {
  portfolio: Portfolio;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  initialCode?: string;
  initialSide?: "BUY" | "SELL";
};

export function ManualOrderDialog({
  portfolio, open, onOpenChange, initialCode = "US.", initialSide = "BUY",
}: Props) {
  const qc = useQueryClient();
  const fx = useLiveStore((s) => s.fxRate);
  const livePrice = useLiveStore((s) => s.prices[initialCode]?.price);
  const [code, setCode] = useState(initialCode);
  const [side, setSide] = useState<"BUY" | "SELL">(initialSide);
  const [amountJpy, setAmountJpy] = useState(10000);
  const [sellAll, setSellAll] = useState(false);

  // Re-fetch live price when code changes by querying snapshot once
  const priceQ = useQuery({
    queryKey: ["snapshot-price", code],
    queryFn: async () => {
      // Use stocks lookup hit to find code first; price comes from WS store
      // (already filtered if user has a card for it). Otherwise just let the
      // backend compute the qty server-side.
      return null;
    },
    enabled: false,
  });

  useEffect(() => {
    if (open) {
      setCode(initialCode);
      setSide(initialSide);
      setAmountJpy(10000);
      setSellAll(false);
    }
  }, [open, initialCode, initialSide]);

  const isReal = portfolio.trd_env === "REAL";
  const wsPrice = useLiveStore((s) => s.prices[code]?.price) ?? livePrice ?? null;
  const usdAmount = fx && fx > 0 ? amountJpy / fx : 0;
  const previewQty = wsPrice && wsPrice > 0 ? usdAmount / wsPrice : null;

  const m = useMutation({
    mutationFn: () =>
      api.manualOrder({
        portfolio_id: portfolio.id,
        code: code.toUpperCase(),
        side,
        amount_jpy: sellAll ? undefined : amountJpy,
        sell_all: sellAll && side === "SELL",
        confirmed: true,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["orders"] });
      qc.invalidateQueries({ queryKey: ["real-positions", portfolio.id] });
      qc.invalidateQueries({ queryKey: ["stocks"] });
      onOpenChange(false);
    },
  });

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={isReal ? "本番口座で手動注文" : "デモ口座で手動注文"}
      description={
        isReal
          ? "REAL 環境です。発注すると実際の資金で約定します。"
          : `${portfolio.name} · 仮想資金で発注します。`
      }
    >
      {isReal && (
        <div role="alert" className="rounded bg-accent-danger/10 text-accent-danger px-3 py-2 text-xs text-pretty">
          ⚠ 本番（実資金）注文です。OpenD GUI で <strong>Trade Unlock</strong> を実施していない場合は
          発注失敗します。事前に moomoo OpenD GUI のメニュー「Unlock Trade」で取引パスワードを入力しておいてください。
        </div>
      )}

      <label className="block text-sm">
        銘柄（コード / English / 日本語）
        <div className="mt-1">
          <StockCodePicker value={code} onChange={setCode} ariaLabel="銘柄コード" />
        </div>
      </label>

      <div>
        <div className="text-slate-400 text-xs mb-1">売買</div>
        <div className="grid grid-cols-2 gap-1.5">
          {(["BUY", "SELL"] as const).map((s) => (
            <button
              key={s}
              type="button"
              onClick={() => {
                setSide(s);
                if (s === "BUY") setSellAll(false);
              }}
              className={cn(
                "px-3 py-1.5 rounded transition-colors text-sm",
                side === s
                  ? s === "BUY"
                    ? "bg-accent/20 text-accent"
                    : "bg-accent-danger/20 text-accent-danger"
                  : "bg-white/5 hover:bg-white/10",
              )}
            >
              {s === "BUY" ? "買い" : "売り"}
            </button>
          ))}
        </div>
      </div>

      {side === "SELL" && (
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={sellAll}
            onChange={(e) => setSellAll(e.target.checked)}
          />
          全保有株を売却（金額指定を無視）
        </label>
      )}

      {!sellAll && (
        <label className="block text-sm">
          金額（JPY）
          <input
            type="number"
            min="1000"
            step="1000"
            value={amountJpy}
            onChange={(e) => setAmountJpy(Number(e.target.value))}
            className="mt-1 w-full rounded bg-bg-elev border border-bg-line px-3 py-2 font-mono"
          />
          <div className="text-xs text-slate-400 mt-1 font-mono">
            ≈ {fmtUSD(usdAmount)} (USD/JPY = {fx?.toFixed(2) ?? "—"})
            {wsPrice ? (
              <>
                <br />
                現値 ≈ {fmtUSD(wsPrice)} → 推定 <strong>{previewQty?.toFixed(4)} 株</strong>
                <span className="text-slate-500 ml-1">（少数株、moomoo Japan 対応）</span>
              </>
            ) : (
              <>
                <br />
                <span className="text-slate-500">
                  現値はサーバ側で取得して計算します（少数株として発注）。
                </span>
              </>
            )}
          </div>
        </label>
      )}

      <p className="text-xs text-slate-500 text-pretty">
        成行注文として送信されます。米国市場の RTH（9:30–16:00 ET）外では成行は受理されません。
      </p>

      {m.isError && (
        <div role="alert" className="text-sm text-accent-danger text-pretty">
          {(m.error as Error)?.message}
        </div>
      )}
      {m.isSuccess && (
        <div role="status" className="text-xs text-accent text-pretty">
          ✓ 発注しました：{m.data?.qty.toFixed(4)} 株 ≈ {fmtUSD(m.data?.estimated_usd ?? 0)}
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
          onClick={() => m.mutate()}
          disabled={
            !code.startsWith("US.") ||
            (!sellAll && amountJpy <= 0) ||
            m.isPending ||
            !!priceQ.isPending
          }
          className={cn(
            "px-3 py-1.5 rounded text-sm transition-colors disabled:opacity-50",
            side === "BUY"
              ? "bg-accent/20 text-accent hover:bg-accent/30"
              : "bg-accent-danger/20 text-accent-danger hover:bg-accent-danger/30",
          )}
        >
          {m.isPending
            ? "送信中..."
            : sellAll
              ? "全保有株を売却"
              : `${side === "BUY" ? "買い" : "売り"} 注文を送信`}
        </button>
      </div>
    </Dialog>
  );
}
