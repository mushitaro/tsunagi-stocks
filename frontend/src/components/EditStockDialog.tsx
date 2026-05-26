import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { Dialog } from "@/components/ui/Dialog";
import { api, type StockConfig } from "@/lib/api";
import { fmtUSD } from "@/lib/format";

type Props = {
  stock: StockConfig;
  open: boolean;
  onOpenChange: (open: boolean) => void;
};

export function EditStockDialog({ stock, open, onOpenChange }: Props) {
  const qc = useQueryClient();
  const [tp, setTp] = useState(stock.take_profit_pct);
  const [sl, setSl] = useState(stock.stop_loss_pct);
  const [db, setDb] = useState(stock.dip_buy_pct);
  const [budget, setBudget] = useState(stock.initial_budget_jpy);

  useEffect(() => {
    if (open) {
      setTp(stock.take_profit_pct);
      setSl(stock.stop_loss_pct);
      setDb(stock.dip_buy_pct);
      setBudget(stock.initial_budget_jpy);
    }
  }, [open, stock]);

  const save = useMutation({
    mutationFn: () =>
      api.updateStock(stock.id, {
        take_profit_pct: tp,
        stop_loss_pct: sl,
        dip_buy_pct: db,
        initial_budget_jpy: budget !== stock.initial_budget_jpy ? budget : undefined,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["stocks"] });
      qc.invalidateQueries({ queryKey: ["state", stock.id] });
      onOpenChange(false);
    },
  });

  const symbol = stock.code.replace("US.", "");
  const dirty =
    tp !== stock.take_profit_pct ||
    sl !== stock.stop_loss_pct ||
    db !== stock.dip_buy_pct ||
    budget !== stock.initial_budget_jpy;

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={`${symbol} の設定を編集`}
      description={`${stock.code} · 登録時 ${fmtUSD(stock.initial_budget_usd)} (FX ${stock.fx_rate_at_registration.toFixed(2)})`}
    >
      <div className="grid grid-cols-3 gap-2 text-sm">
        <label className="block">
          利確 %
          <input
            type="number"
            step="0.01"
            min="0.01"
            max="50"
            value={tp}
            onChange={(e) => setTp(Number(e.target.value))}
            className="mt-1 w-full rounded bg-bg-elev border border-bg-line px-2 py-1 font-mono"
          />
        </label>
        <label className="block">
          損切 %
          <input
            type="number"
            step="0.01"
            min="0.01"
            max="50"
            value={sl}
            onChange={(e) => setSl(Number(e.target.value))}
            className="mt-1 w-full rounded bg-bg-elev border border-bg-line px-2 py-1 font-mono"
          />
        </label>
        <label className="block">
          買戻 %
          <input
            type="number"
            step="0.01"
            min="0.01"
            max="50"
            value={db}
            onChange={(e) => setDb(Number(e.target.value))}
            className="mt-1 w-full rounded bg-bg-elev border border-bg-line px-2 py-1 font-mono"
          />
        </label>
      </div>

      <label className="block text-sm">
        予算（JPY）
        <input
          type="number"
          step="1000"
          min="1"
          value={budget}
          onChange={(e) => setBudget(Number(e.target.value))}
          className="mt-1 w-full rounded bg-bg-elev border border-bg-line px-3 py-2 font-mono"
        />
        <div className="text-xs text-slate-400 mt-1 text-pretty">
          ※ 予算を変更すると、現在のFXレートで USD 額もロックし直されます。
          すでに保有中の銘柄では損切後のリエントリー時のキャップが変わります。
        </div>
      </label>

      {save.isError && (
        <div role="alert" className="text-sm text-accent-danger text-pretty">
          {(save.error as Error)?.message}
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
          onClick={() => save.mutate()}
          disabled={!dirty || save.isPending}
          className="px-3 py-1.5 rounded bg-accent/20 text-accent hover:bg-accent/30 disabled:opacity-50 text-sm"
        >
          {save.isPending ? "保存中..." : "保存"}
        </button>
      </div>
    </Dialog>
  );
}
