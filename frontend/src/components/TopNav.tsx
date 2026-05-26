import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, NavLink } from "react-router-dom";

import { AlertDialog } from "@/components/ui/AlertDialog";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { useLiveStore } from "@/stores/liveStore";

const SECTIONS = [
  { to: "/live", label: "本番", sub: "LIVE" },
  { to: "/recommend", label: "レコメンド", sub: "DISCOVER" },
  { to: "/simulation", label: "シミュレーション", sub: "SIMULATE" },
  { to: "/demo", label: "デモ", sub: "DEMO" },
  { to: "/optimize", label: "最適化", sub: "OPTIMIZE" },
  { to: "/settings", label: "設定", sub: "SETTINGS" },
];

const MARKET_LABEL: Record<string, { text: string; klass: string }> = {
  OPEN: { text: "OPEN", klass: "bg-accent/20 text-accent" },
  PRE: { text: "PRE", klass: "bg-yellow-400/15 text-yellow-300" },
  AFTER: { text: "AFTER", klass: "bg-orange-400/15 text-orange-300" },
  CLOSED: { text: "CLOSED", klass: "bg-white/5 text-slate-400" },
  UNKNOWN: { text: "—", klass: "bg-white/5 text-slate-400" },
};

export function TopNav() {
  const qc = useQueryClient();
  const fxFromWs = useLiveStore((s) => s.fxRate);
  const [confirmPause, setConfirmPause] = useState(false);
  const [confirmShutdown, setConfirmShutdown] = useState(false);

  const summaryQ = useQuery({
    queryKey: ["system-summary"],
    queryFn: api.systemSummary,
    refetchInterval: 5000,
  });
  const s = summaryQ.data;

  const pauseM = useMutation({
    mutationFn: api.pauseAll,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["system-summary"] }),
  });
  const resumeM = useMutation({
    mutationFn: api.resumeAll,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["system-summary"] }),
  });
  const shutdownM = useMutation({ mutationFn: api.shutdown });

  const fxRate = fxFromWs ?? s?.fx?.rate ?? null;
  const market = MARKET_LABEL[s?.market.us_state ?? "UNKNOWN"] ?? MARKET_LABEL.UNKNOWN;
  const opendOk = s?.opend.connected;
  const totalDisabled = s?.disabled_stocks ?? 0;
  const allDisabled = totalDisabled > 0 && (s?.holding_stocks ?? 0) === 0 &&
    (s?.active_stocks ?? 0) > 0 && totalDisabled >= (s?.active_stocks ?? 0);

  return (
    <header
      className="sticky top-0 z-sticky bg-bg/80 backdrop-blur-md border-b border-bg-line"
      style={{ paddingTop: "env(safe-area-inset-top)" }}
    >
      <div className="flex items-stretch gap-1 h-14 px-4">
        {/* Brand */}
        <Link
          to="/"
          className="flex items-center gap-2 pr-4 mr-2 border-r border-bg-line/60 hover:opacity-80 transition-opacity"
          aria-label="ホームへ戻る"
        >
          <span className="inline-block size-2 rounded-full bg-accent" aria-hidden="true" />
          <span className="font-serif text-xl tracking-tight">
            tsunagi<span className="text-slate-400">·</span>stock
          </span>
        </Link>

        {/* Section nav */}
        <nav className="flex items-stretch gap-0.5 flex-1 overflow-x-auto" aria-label="メインナビゲーション">
          {SECTIONS.map((sec) => (
            <NavLink
              key={sec.to}
              to={sec.to}
              className={({ isActive }) =>
                cn(
                  "px-3 flex flex-col justify-center min-w-fit text-sm transition-colors",
                  "border-b-2",
                  isActive
                    ? "border-accent text-slate-50"
                    : "border-transparent text-slate-400 hover:text-slate-200 hover:bg-white/5",
                )
              }
            >
              <span className="text-balance">{sec.label}</span>
              <span className="text-[10px] text-slate-500">{sec.sub}</span>
            </NavLink>
          ))}
        </nav>

        {/* Status pills */}
        <div className="flex items-center gap-2 pl-3 border-l border-bg-line/60">
          <Pill
            label="OpenD"
            value={opendOk == null ? "—" : opendOk ? "ON" : "OFF"}
            tone={opendOk == null ? "muted" : opendOk ? "ok" : "danger"}
            title={s?.opend.detail ?? ""}
          />
          <Pill label="US" value={market.text} klass={market.klass} />
          <Pill
            label="USD/JPY"
            value={fxRate != null ? fxRate.toFixed(2) : "—"}
            tone="muted"
            mono
          />
          <Pill
            label="Hold"
            value={`${s?.holding_stocks ?? 0}/${s?.active_stocks ?? 0}`}
            tone={s?.holding_stocks ? "ok" : "muted"}
            mono
          />
          {(s?.pending_orders ?? 0) > 0 && (
            <Pill label="Pending" value={String(s?.pending_orders)} tone="warn" mono />
          )}
        </div>

        {/* Actions */}
        <div className="flex items-center gap-1.5 pl-2">
          {allDisabled ? (
            <button
              type="button"
              onClick={() => resumeM.mutate()}
              disabled={resumeM.isPending}
              className="px-3 py-1.5 rounded text-sm bg-accent/20 text-accent hover:bg-accent/30 transition-colors disabled:opacity-50"
            >
              再開
            </button>
          ) : (
            <button
              type="button"
              onClick={() => setConfirmPause(true)}
              disabled={(s?.active_stocks ?? 0) === 0 || pauseM.isPending}
              className="px-3 py-1.5 rounded text-sm bg-accent-warn/15 text-accent-warn hover:bg-accent-warn/25 transition-colors disabled:opacity-30"
              title="全銘柄の自動売買を一時停止"
            >
              全停止
            </button>
          )}
          <button
            type="button"
            onClick={() => setConfirmShutdown(true)}
            aria-label="エンジンを停止して終了"
            className="px-3 py-1.5 rounded text-sm text-slate-400 hover:bg-accent-danger/15 hover:text-accent-danger transition-colors"
            title="エンジン終了"
          >
            ⏻
          </button>
        </div>
      </div>

      {/* Master pause banner (appears when global pause is active) */}
      {allDisabled && (
        <div className="px-4 py-1.5 text-xs bg-accent-warn/10 text-accent-warn border-t border-accent-warn/20 text-pretty">
          全自動売買が停止中です。「再開」ボタンで再評価サイクルを開始します。
        </div>
      )}

      <AlertDialog
        open={confirmPause}
        onOpenChange={setConfirmPause}
        title="全自動売買を一時停止しますか？"
        description={
          <>
            全 {s?.active_stocks ?? 0} 銘柄を <strong>DISABLED</strong> に変更し、
            新規発注を即時停止します（既に発注済みの未約定オーダーには影響しません）。
            <br />
            上部メニューの「再開」で復帰できます。
          </>
        }
        confirmLabel="全停止する"
        destructive={false}
        onConfirm={() => pauseM.mutate()}
      />
      <AlertDialog
        open={confirmShutdown}
        onOpenChange={setConfirmShutdown}
        title="エンジンを終了しますか？"
        description={
          <>
            すべてのバックグラウンド処理（PriceFeed / FillPoller / RealObserver / OrderRouter）
            を停止し、プロセスを終了します。再起動するまで自動売買は再開されません。
          </>
        }
        confirmLabel="終了する"
        destructive
        onConfirm={() => shutdownM.mutate()}
      />
    </header>
  );
}

type PillProps = {
  label: string;
  value: string;
  tone?: "ok" | "warn" | "danger" | "muted";
  klass?: string;
  mono?: boolean;
  title?: string;
};

function Pill({ label, value, tone = "muted", klass, mono, title }: PillProps) {
  const toneClass =
    klass ??
    (tone === "ok"
      ? "bg-accent/15 text-accent"
      : tone === "warn"
        ? "bg-accent-warn/15 text-accent-warn"
        : tone === "danger"
          ? "bg-accent-danger/15 text-accent-danger"
          : "bg-white/5 text-slate-300");
  return (
    <div
      title={title}
      className="hidden md:flex items-center gap-1 text-[11px] leading-none"
    >
      <span className="text-slate-500 uppercase tracking-tighter">{label}</span>
      <span
        className={cn(
          "px-1.5 py-1 rounded",
          mono && "font-mono",
          toneClass,
        )}
      >
        {value}
      </span>
    </div>
  );
}
