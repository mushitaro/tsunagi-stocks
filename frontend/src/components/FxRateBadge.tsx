import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api";
import { useLiveStore } from "@/stores/liveStore";

export function FxRateBadge() {
  const q = useQuery({ queryKey: ["fx"], queryFn: api.fxRate, refetchInterval: 60000 });
  const wsRate = useLiveStore((s) => s.fxRate);
  const wsSource = useLiveStore((s) => s.fxSource);

  const rate = wsRate ?? q.data?.rate ?? null;
  const source = wsSource ?? q.data?.source ?? null;

  return (
    <div className="badge bg-white/5 text-slate-200 num">
      USD/JPY {rate != null ? rate.toFixed(2) : "—"}
      <span className="ml-2 text-slate-400 text-[10px]">{source ?? ""}</span>
    </div>
  );
}
