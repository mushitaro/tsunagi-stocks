import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api";
import { cn } from "@/lib/cn";

export function OpenDStatusBanner() {
  const q = useQuery({
    queryKey: ["opend-status"],
    queryFn: api.opendStatus,
    refetchInterval: 5000,
  });
  const connected = q.data?.connected ?? null;
  const detail = q.data?.detail;

  const label =
    connected === null ? "確認中" : connected ? "接続済み" : "切断";

  return (
    <div
      role="status"
      aria-live="polite"
      className={cn(
        "px-3 py-2 text-sm flex items-center gap-2 border-b border-white/5",
        "pt-[max(0.5rem,env(safe-area-inset-top))]",
        connected === false
          ? "bg-accent-danger/15 text-accent-danger"
          : connected === true
            ? "bg-accent/10 text-accent"
            : "bg-white/5 text-slate-300",
      )}
    >
      <span
        aria-hidden="true"
        className={cn(
          "inline-block size-2 rounded-full",
          connected === true
            ? "bg-accent"
            : connected === false
              ? "bg-accent-danger"
              : "bg-slate-400",
        )}
      />
      <span className="text-pretty">
        OpenD: {label}
        {detail ? ` — ${detail}` : ""}
      </span>
    </div>
  );
}
