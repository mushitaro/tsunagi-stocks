import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { Dialog } from "@/components/ui/Dialog";
import { api, type Portfolio } from "@/lib/api";
import { fmtJPY, fmtUSD } from "@/lib/format";
import { useLiveStore } from "@/stores/liveStore";

type Props = { portfolio: Portfolio };

/**
 * Demo-only virtual capital. Used as a mental budget benchmark for the demo
 * portfolio (sum of per-stock budgets, target). NOT shown for real accounts —
 * real has actual balance from accinfo_query.
 */
export function VirtualCapitalEditor({ portfolio }: Props) {
  const qc = useQueryClient();
  const fx = useLiveStore((s) => s.fxRate);
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState(portfolio.virtual_capital_jpy);

  const m = useMutation({
    mutationFn: () =>
      api.updatePortfolio(portfolio.id, { virtual_capital_jpy: draft }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["portfolios"] });
      qc.invalidateQueries({ queryKey: ["portfolio-A"] });
      setOpen(false);
    },
  });

  const usd = fx && fx > 0 ? portfolio.virtual_capital_jpy / fx : 0;

  return (
    <>
      <button
        type="button"
        onClick={() => {
          setDraft(portfolio.virtual_capital_jpy);
          setOpen(true);
        }}
        className="card px-4 py-3 text-left hover:border-accent/40 transition-colors"
        aria-label="仮想資産を編集"
      >
        <div className="text-[10px] uppercase tracking-tighter text-slate-500 font-mono">
          仮想資産（デモ運用予算）
        </div>
        <div className="font-mono text-lg mt-1">{fmtJPY(portfolio.virtual_capital_jpy)}</div>
        <div className="font-mono text-xs text-slate-400">
          ≈ {fmtUSD(usd)} <span className="ml-1 text-slate-500">クリックで編集</span>
        </div>
      </button>

      <Dialog
        open={open}
        onOpenChange={setOpen}
        title="仮想資産を変更"
        description="デモ運用のメンタル予算です。各銘柄ごとの予算は別途設定できます。"
      >
        <label className="block text-sm">
          仮想資産（JPY）
          <input
            type="number"
            step="10000"
            min="0"
            value={draft}
            onChange={(e) => setDraft(Number(e.target.value))}
            className="mt-1 w-full rounded bg-bg-elev border border-bg-line px-3 py-2 font-mono"
          />
          <div className="text-xs text-slate-400 mt-1 font-mono">
            ≈ {fmtUSD(fx && fx > 0 ? draft / fx : 0)} (USD/JPY = {fx?.toFixed(2) ?? "—"})
          </div>
        </label>

        {m.isError && (
          <div role="alert" className="text-sm text-accent-danger text-pretty">
            {(m.error as Error)?.message}
          </div>
        )}

        <div className="flex justify-end gap-2 pt-2">
          <button
            type="button"
            onClick={() => setOpen(false)}
            className="px-3 py-1.5 rounded bg-white/10 hover:bg-white/15 text-sm"
          >
            キャンセル
          </button>
          <button
            type="button"
            onClick={() => m.mutate()}
            disabled={draft < 0 || m.isPending || draft === portfolio.virtual_capital_jpy}
            className="px-3 py-1.5 rounded bg-accent/20 text-accent hover:bg-accent/30 disabled:opacity-50 text-sm"
          >
            {m.isPending ? "保存中..." : "保存"}
          </button>
        </div>
      </Dialog>
    </>
  );
}
