import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { StockCodePicker } from "@/components/StockCodePicker";
import { Dialog } from "@/components/ui/Dialog";
import { api, type Portfolio } from "@/lib/api";
import { fmtUSD } from "@/lib/format";

type Props = {
  portfolio: Portfolio;
  open: boolean;
  onOpenChange: (open: boolean) => void;
};

export function AddStockDialog({ portfolio, open, onOpenChange }: Props) {
  const qc = useQueryClient();
  const fxQ = useQuery({ queryKey: ["fx"], queryFn: api.fxRate });
  const [code, setCode] = useState("US.");
  const [budgetJpy, setBudgetJpy] = useState(10000);
  const [tp, setTp] = useState(5);
  const [sl, setSl] = useState(7);
  const [db, setDb] = useState(5);
  const [initialBuy, setInitialBuy] = useState(true);

  const fx = fxQ.data?.rate ?? 0;
  const previewUsd = fx > 0 ? budgetJpy / fx : 0;

  const addM = useMutation({
    mutationFn: () =>
      api.addStock({
        portfolio_id: portfolio.id,
        code,
        initial_budget_jpy: budgetJpy,
        take_profit_pct: tp,
        stop_loss_pct: sl,
        dip_buy_pct: db,
        initial_buy: initialBuy,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["stocks"] });
      onOpenChange(false);
    },
  });

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="銘柄を追加"
      description={`${portfolio.name}（${portfolio.trd_env}）`}
    >
      <label className="block text-sm">
        銘柄（コード / English / 日本語で検索）
        <div className="mt-1">
          <StockCodePicker
            value={code}
            onChange={setCode}
            ariaLabel="銘柄コード"
          />
        </div>
      </label>

      <label className="block text-sm">
        予算（JPY）
        <input
          type="number"
          value={budgetJpy}
          onChange={(e) => setBudgetJpy(Number(e.target.value))}
          className="mt-1 w-full rounded bg-bg-elev border border-white/10 px-3 py-2 num"
        />
        <div className="text-xs text-slate-400 mt-1 num">
          ≈ {fmtUSD(previewUsd)} (USD/JPY = {fx.toFixed(2)})
        </div>
      </label>

      <div className="grid grid-cols-3 gap-2 text-sm">
        <label>
          利確 %
          <input
            type="number"
            value={tp}
            onChange={(e) => setTp(Number(e.target.value))}
            step="0.01"
            min="0.01"
            max="50"
            className="mt-1 w-full rounded bg-bg-elev border border-white/10 px-2 py-1 num"
          />
        </label>
        <label>
          損切 %
          <input
            type="number"
            value={sl}
            onChange={(e) => setSl(Number(e.target.value))}
            step="0.01"
            min="0.01"
            max="50"
            className="mt-1 w-full rounded bg-bg-elev border border-white/10 px-2 py-1 num"
          />
        </label>
        <label>
          買戻 %
          <input
            type="number"
            value={db}
            onChange={(e) => setDb(Number(e.target.value))}
            step="0.01"
            min="0.01"
            max="50"
            className="mt-1 w-full rounded bg-bg-elev border border-white/10 px-2 py-1 num"
          />
        </label>
      </div>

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

      {addM.isError && (
        <div role="alert" className="text-sm text-accent-danger text-pretty">
          {(addM.error as Error)?.message}
        </div>
      )}

      <div className="flex justify-end gap-2 pt-2">
        <button
          type="button"
          onClick={() => onOpenChange(false)}
          className="px-3 py-1.5 rounded bg-white/10 hover:bg-white/15"
        >
          キャンセル
        </button>
        <button
          type="button"
          onClick={() => addM.mutate()}
          disabled={!fx || !code.startsWith("US.") || budgetJpy <= 0 || addM.isPending}
          className="px-3 py-1.5 rounded bg-accent/20 text-accent hover:bg-accent/30 disabled:opacity-50"
        >
          {addM.isPending ? "追加中..." : initialBuy ? "追加して取引開始" : "登録のみ (買付なし)"}
        </button>
      </div>
    </Dialog>
  );
}
