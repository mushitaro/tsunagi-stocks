import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";

import { ApplyToPortfolioDialog, type ApplyDialogPayload } from "@/components/ApplyToPortfolioDialog";
import { api, type RecommendItem } from "@/lib/api";
import { cn } from "@/lib/cn";
import { fmtPct, fmtUSD } from "@/lib/format";
import { useLiveStore } from "@/stores/liveStore";

const RANGES: Array<"1D" | "1W" | "1M" | "3M"> = ["1D", "1W", "1M", "3M"];

export function RecommendView() {
  const fx = useLiveStore((s) => s.fxRate);
  const [range, setRange] = useState<"1D" | "1W" | "1M" | "3M">("1D");
  const [maxCodes, setMaxCodes] = useState(10);
  const [budgetJpy, setBudgetJpy] = useState(10000);
  const [reinvest, setReinvest] = useState(true);
  const [applyTarget, setApplyTarget] = useState<RecommendItem | null>(null);

  const budgetUsd = fx && fx > 0 ? budgetJpy / fx : 1000;

  const m = useMutation({
    mutationFn: () =>
      api.recommendStocks({
        range_label: range,
        max_codes: maxCodes,
        initial_capital_usd: budgetUsd,
        reinvest,
        top_n: 5,
      }),
  });

  const fmtNum = (v: number | null | undefined, digits = 2) =>
    typeof v === "number" && Number.isFinite(v) ? v.toFixed(digits) : "—";

  const simHref = (c: {
    code: string;
    suggested_take_profit_pct?: number | null;
    suggested_stop_loss_pct?: number | null;
    suggested_dip_buy_pct?: number | null;
  }) => {
    const parts = [
      `code=${encodeURIComponent(c.code)}`,
      `range=${range}`,
      `capital_jpy=${budgetJpy}`,
      `reinvest=${reinvest ? 1 : 0}`,
    ];
    if (typeof c.suggested_take_profit_pct === "number")
      parts.push(`tp=${c.suggested_take_profit_pct}`);
    if (typeof c.suggested_stop_loss_pct === "number")
      parts.push(`sl=${c.suggested_stop_loss_pct}`);
    if (typeof c.suggested_dip_buy_pct === "number")
      parts.push(`db=${c.suggested_dip_buy_pct}`);
    return `/simulation?${parts.join("&")}`;
  };

  const optimizeHref = (code: string) =>
    `/optimize?code=${encodeURIComponent(code)}&range=${range}`;

  return (
    <>
      <header className="px-6 py-4 border-b border-bg-line">
        <p className="text-[10px] uppercase tracking-tighter text-slate-500 font-mono">/// recommend</p>
        <h1 className="font-serif italic text-3xl text-balance leading-tight">レコメンド</h1>
        <p className="text-xs text-slate-400 text-pretty mt-1">
          指定期間でリターンが高い銘柄上位 5 件と、その銘柄に最適な利確 / 損切 / 買戻 パラメータを提案
        </p>
      </header>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 p-6">
        <section className="card p-4 lg:col-span-4 space-y-3">
          <div className="text-sm font-semibold">条件</div>

          <div>
            <div className="text-sm mb-1">期間</div>
            <div className="grid grid-cols-4 gap-2">
              {RANGES.map((r) => (
                <button key={r} type="button" onClick={() => setRange(r)}
                  className={cn("px-2 py-1 rounded text-sm",
                    range === r ? "bg-accent/20 text-accent" : "bg-white/5 hover:bg-white/10")}>
                  {r}
                </button>
              ))}
            </div>
          </div>

          <label className="block text-sm">
            検索銘柄数 (max)
            <input type="number" value={maxCodes}
              onChange={(e) => setMaxCodes(Math.min(50, Math.max(1, Number(e.target.value))))}
              className="mt-1 w-full rounded bg-bg-elev border border-white/10 px-3 py-2 num" />
            <div className="text-xs text-slate-400 mt-1">
              銘柄ごとに最適パラメータを探索するため、増やすほど時間がかかります（10件 推奨）。
            </div>
          </label>

          <label className="block text-sm">
            初期資金 (JPY)
            <input type="number" step="10000" min="0" value={budgetJpy}
              onChange={(e) => setBudgetJpy(Number(e.target.value))}
              className="mt-1 w-full rounded bg-bg-elev border border-white/10 px-3 py-2 font-mono" />
            <div className="text-xs text-slate-400 mt-1 font-mono">
              ≈ {fmtUSD(budgetUsd)} (USD/JPY = {fx?.toFixed(2) ?? "—"})
            </div>
          </label>

          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={reinvest} onChange={(e) => setReinvest(e.target.checked)} />
            利益を再投資する
          </label>

          <button type="button" onClick={() => m.mutate()} disabled={m.isPending}
            className="w-full px-3 py-2 rounded bg-accent/20 text-accent hover:bg-accent/30 disabled:opacity-50">
            {m.isPending ? "計算中..." : "レコメンドを生成"}
          </button>
          {m.isError && (
            <div className="text-sm text-accent-danger">{(m.error as Error)?.message}</div>
          )}
        </section>

        <section className="card p-4 lg:col-span-8">
          <div className="text-sm font-semibold mb-3">推奨銘柄（上位 5）</div>
          {m.data && m.data.length > 0 ? (
            <div className="space-y-2">
              {m.data.map((c, i) => (
                <div key={c.code} className="border border-bg-line/60 rounded p-3 space-y-2">
                  <div className="flex items-center justify-between gap-3 flex-wrap">
                    <div className="flex items-center gap-3">
                      <div className="text-2xl font-semibold text-slate-400 font-mono">#{i + 1}</div>
                      <div>
                        <div className="font-semibold">{c.code.replace("US.", "")}</div>
                        <div className="text-xs text-slate-400 font-mono">{c.code}</div>
                      </div>
                    </div>
                    <div className="grid grid-cols-4 gap-4 text-sm font-mono">
                      <Kpi label="リターン" value={fmtPct(c.return_pct)} hi={c.return_pct >= 0} />
                      <Kpi label="勝率" value={`${fmtNum(c.win_rate, 0)}%`} />
                      <Kpi label="取引回数" value={String(c.trade_count)} />
                      <Kpi label="最終資金" value={fmtUSD(c.final_capital_usd)} />
                    </div>
                    <div className="flex items-center gap-2">
                      <Link
                        to={simHref(c)}
                        className="px-3 py-1.5 rounded text-xs bg-accent/20 text-accent hover:bg-accent/30 transition-colors whitespace-nowrap"
                        title="この銘柄と推奨パラメータでシミュレーションを開く"
                      >
                        シミュレーション →
                      </Link>
                      <button
                        type="button"
                        onClick={() => setApplyTarget(c)}
                        disabled={
                          typeof c.suggested_take_profit_pct !== "number"
                          || typeof c.suggested_stop_loss_pct !== "number"
                          || typeof c.suggested_dip_buy_pct !== "number"
                        }
                        className="px-2 py-1.5 rounded text-xs bg-white/5 text-slate-200 hover:bg-white/10 transition-colors whitespace-nowrap disabled:opacity-30"
                        title="この銘柄と推奨パラメータでデモに登録"
                      >
                        デモに登録
                      </button>
                      <Link
                        to={optimizeHref(c.code)}
                        className="px-2 py-1.5 rounded text-xs text-slate-400 hover:text-slate-200 hover:bg-white/5 transition-colors whitespace-nowrap"
                        title="最適化でさらに精緻にチューニング"
                      >
                        最適化 ⤴
                      </Link>
                    </div>
                  </div>
                  <div className="flex items-center gap-3 text-xs font-mono text-slate-400 pl-12">
                    <span className="text-slate-500 uppercase tracking-tighter">推奨</span>
                    <span>利確 <span className="text-slate-200">{fmtNum(c.suggested_take_profit_pct)}%</span></span>
                    <span>損切 <span className="text-slate-200">{fmtNum(c.suggested_stop_loss_pct)}%</span></span>
                    <span>買戻 <span className="text-slate-200">{fmtNum(c.suggested_dip_buy_pct)}%</span></span>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="text-slate-500 text-sm">
              {m.isPending ? "実行中..." : "「レコメンドを生成」を押すと結果が出ます"}
            </div>
          )}
        </section>
      </div>

      <ApplyToPortfolioDialog
        open={applyTarget != null}
        onOpenChange={(o) => { if (!o) setApplyTarget(null); }}
        target="SIMULATE"
        payload={
          applyTarget &&
          typeof applyTarget.suggested_take_profit_pct === "number" &&
          typeof applyTarget.suggested_stop_loss_pct === "number" &&
          typeof applyTarget.suggested_dip_buy_pct === "number"
            ? ({
                code: applyTarget.code,
                initial_budget_jpy: budgetJpy,
                take_profit_pct: applyTarget.suggested_take_profit_pct,
                stop_loss_pct: applyTarget.suggested_stop_loss_pct,
                dip_buy_pct: applyTarget.suggested_dip_buy_pct,
              } satisfies ApplyDialogPayload)
            : null
        }
      />
    </>
  );
}

function Kpi({ label, value, hi }: { label: string; value: string; hi?: boolean }) {
  return (
    <div className="text-right">
      <div className="text-xs text-slate-500">{label}</div>
      <div className={cn(hi === true && "text-accent", hi === false && "text-accent-danger")}>{value}</div>
    </div>
  );
}
