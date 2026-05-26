import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { fmtJPY, fmtUSD } from "@/lib/format";
import { useLiveStore } from "@/stores/liveStore";

const STATUS_LABEL: Record<string, string> = {
  SUBMITTING: "送信中",
  SUBMITTED: "発注済",
  PARTIAL: "一部約定",
  FILLED: "約定",
  CANCELLED: "取消",
  FAILED: "失敗",
};

const STATUS_TONE: Record<string, string> = {
  SUBMITTING: "text-slate-300",
  SUBMITTED: "text-yellow-300",
  PARTIAL: "text-yellow-300",
  FILLED: "text-accent",
  CANCELLED: "text-slate-500",
  FAILED: "text-accent-danger",
};

const REASON_LABEL: Record<string, string> = {
  INITIAL: "初期",
  TAKE_PROFIT: "利確",
  STOP_LOSS: "損切",
  DIP_BUY: "買戻",
};

type Props = { stockId: number };

export function TradeHistory({ stockId }: Props) {
  const fx = useLiveStore((s) => s.fxRate);
  const q = useQuery({
    queryKey: ["stock-history", stockId],
    queryFn: () => api.stockHistory(stockId, 30),
    refetchInterval: 5000,
  });

  if (q.isLoading) {
    return (
      <div className="text-xs text-slate-500 px-2 py-3">履歴を読み込み中...</div>
    );
  }
  const rows = q.data ?? [];
  if (rows.length === 0) {
    return (
      <div className="text-xs text-slate-500 px-2 py-3 text-pretty">
        まだ売買履歴はありません。
      </div>
    );
  }

  return (
    <div className="overflow-x-auto -mx-4">
      <table className="w-full text-xs">
        <thead className="text-slate-500 text-[10px] uppercase tracking-tighter border-b border-bg-line">
          <tr>
            <th className="text-left px-2 py-1">日時</th>
            <th className="text-left px-2 py-1">売買</th>
            <th className="text-right px-2 py-1">株数</th>
            <th className="text-right px-2 py-1">価格</th>
            <th className="text-right px-2 py-1">JPY</th>
            <th className="text-right px-2 py-1">損益</th>
            <th className="text-left px-2 py-1">理由</th>
            <th className="text-left px-2 py-1">状態</th>
          </tr>
        </thead>
        <tbody className="font-mono">
          {rows.map((r) => {
            const ts = r.filled_at ?? r.submitted_at ?? r.created_at;
            const date = new Date(ts);
            const dateStr =
              `${date.getMonth() + 1}/${date.getDate()} ` +
              `${String(date.getHours()).padStart(2, "0")}:${String(date.getMinutes()).padStart(2, "0")}`;
            const fillJpy =
              r.fill_jpy ??
              (r.fill_price_usd && fx ? r.fill_price_usd * r.qty * fx : null);
            const sideTone =
              r.side === "BUY" ? "text-accent" : "text-accent-danger";
            const pnlTone =
              r.pnl_usd != null
                ? r.pnl_usd >= 0
                  ? "text-accent"
                  : "text-accent-danger"
                : "text-slate-500";
            return (
              <tr key={r.order_id} className="border-b border-bg-line/40 hover:bg-white/5">
                <td className="px-2 py-1 text-slate-400">{dateStr}</td>
                <td className={cn("px-2 py-1", sideTone)}>
                  {r.side === "BUY" ? "買" : "売"}
                </td>
                <td className="px-2 py-1 text-right">
                  {Number.isInteger(r.qty) ? r.qty : r.qty.toFixed(4)}
                </td>
                <td className="px-2 py-1 text-right">
                  {r.fill_price_usd != null ? fmtUSD(r.fill_price_usd) : "—"}
                </td>
                <td className="px-2 py-1 text-right">
                  {fillJpy != null ? fmtJPY(fillJpy) : "—"}
                </td>
                <td className={cn("px-2 py-1 text-right", pnlTone)}>
                  {r.pnl_usd != null ? fmtUSD(r.pnl_usd) : "—"}
                </td>
                <td className="px-2 py-1 text-slate-400">
                  {REASON_LABEL[r.trigger_reason] ?? r.trigger_reason}
                </td>
                <td className={cn("px-2 py-1", STATUS_TONE[r.status] ?? "")}>
                  {STATUS_LABEL[r.status] ?? r.status}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
