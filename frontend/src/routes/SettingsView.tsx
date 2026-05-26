import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api";
import { cn } from "@/lib/cn";

/**
 * Settings is a *guided checklist* — what's done, what's missing, what's next.
 * Each step shows status (OK / 未完了 / 該当なし) and a single concrete action.
 */
export function SettingsView() {
  const qc = useQueryClient();
  const portfoliosQ = useQuery({ queryKey: ["portfolios"], queryFn: api.listPortfolios });
  const accountsQ = useQuery({
    queryKey: ["accounts"],
    queryFn: api.discoverAccounts,
    retry: false,
  });
  const summaryQ = useQuery({
    queryKey: ["system-summary"],
    queryFn: api.systemSummary,
    refetchInterval: 5000,
  });
  const dbInfoQ = useQuery({
    queryKey: ["db-info"],
    queryFn: api.dbInfo,
    refetchInterval: 10000,
  });

  const portfolios = portfoliosQ.data ?? [];
  const windowA = portfolios.find((p) => p.trd_env === "SIMULATE" && p.role === "AUTO_TRADE");
  const windowB = portfolios.find((p) => p.trd_env === "REAL");
  const opendOk = summaryQ.data?.opend.connected;
  const fxOk = !!summaryQ.data?.fx;

  const createDemo = useMutation({
    mutationFn: async () => {
      const a = accountsQ.data?.demo?.[0];
      if (!a) throw new Error("デモ口座が見つかりません");
      return api.createPortfolio({
        name: "デモ",
        trd_env: "SIMULATE",
        role: "AUTO_TRADE",
        acc_id: String(a.acc_id),
        security_firm: a.security_firm,
        max_stocks: 4,
      });
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["portfolios"] }),
  });

  const createReal = useMutation({
    mutationFn: async () => {
      const a = accountsQ.data?.real?.[0];
      if (!a) throw new Error("本番口座が見つかりません");
      return api.createPortfolio({
        name: "本番",
        trd_env: "REAL",
        role: "AUTO_TRADE",
        acc_id: String(a.acc_id),
        security_firm: a.security_firm,
        jp_acc_type: a.jp_acc_type?.[0] ?? "JP_TOKUTEI",
        max_stocks: 4,
      });
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["portfolios"] }),
  });

  const toggleAuto = useMutation({
    mutationFn: ({ id, on }: { id: number; on: boolean }) => api.toggleAutoTrade(id, on),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["portfolios"] }),
  });

  return (
    <>
      <header className="px-6 py-4 border-b border-bg-line">
        <p className="text-[10px] uppercase tracking-tighter text-slate-500 font-mono">/// settings</p>
        <h1 className="font-serif italic text-3xl text-balance leading-tight">設定 ＆ セットアップ手順</h1>
        <p className="text-xs text-slate-400 text-pretty mt-1 max-w-prose">
          このページは「自動売買アプリを使い始めるまで」のチェックリストです。
          各ステップは現状（OK / 未完了）が表示され、足りないものは1クリックで設定できます。
        </p>
      </header>

      <main className="flex-1 px-6 py-6 max-w-4xl space-y-4">
        <Step
          n={1}
          ok={opendOk === true}
          title="moomoo OpenD が起動・ログイン済み"
          body="OpenD GUI を Windows で起動し moomoo アカウントでログインしてください。アプリは port 11111 で接続します。"
        >
          {opendOk ? (
            <Status ok>OpenD: 接続済み</Status>
          ) : (
            <Status warn>OpenD: 切断 — OpenD GUI を起動してログインしてください。</Status>
          )}
        </Step>

        <Step
          n={2}
          ok={fxOk}
          title="USD/JPY 為替レート取得"
          body="moomoo の FX 市場、または frankfurter.dev から取得します。表示はすべて JPY、内部計算は USD。"
        >
          {fxOk ? (
            <Status ok>
              FX OK — USD/JPY = <span className="font-mono">{summaryQ.data?.fx?.rate.toFixed(2)}</span>
              <span className="ml-2 text-slate-500">{summaryQ.data?.fx?.source}</span>
            </Status>
          ) : (
            <Status warn>取得失敗 — エンジンログを確認してください。</Status>
          )}
        </Step>

        <Step
          n={3}
          ok={!!windowA}
          title="デモ口座を登録"
          body="デモ環境 (sim_acc_type=STOCK_AND_OPTION) をデモタブにバインドします。仮想資金で自動売買を稼働させます。"
        >
          {windowA ? (
            <div className="space-y-2">
              <Status ok>
                登録済 · {windowA.name} · acc_id <span className="font-mono">{windowA.acc_id}</span>
              </Status>
              <ToggleRow
                label="自動売買"
                on={windowA.auto_trade_enabled === 1}
                onChange={(on) => toggleAuto.mutate({ id: windowA.id, on })}
              />
            </div>
          ) : (
            <div className="space-y-2">
              <Status warn>未登録</Status>
              <p className="text-xs text-slate-500 text-pretty">
                検出されたデモ口座: {accountsQ.data?.demo?.length ?? 0} 件
              </p>
              <button
                type="button"
                onClick={() => createDemo.mutate()}
                disabled={!accountsQ.data?.demo?.length || createDemo.isPending}
                className="px-3 py-1.5 rounded bg-accent/20 text-accent hover:bg-accent/30 disabled:opacity-50 text-sm"
              >
                デモ口座を登録
              </button>
              {createDemo.isError && (
                <p role="alert" className="text-xs text-accent-danger">
                  {(createDemo.error as Error)?.message}
                </p>
              )}
            </div>
          )}
        </Step>

        <Step
          n={4}
          ok={!!windowB}
          title="本番口座を登録"
          body="本番口座（FUTUJP 等）を本番タブにバインドします。デフォルトでは自動売買は OFF（手動注文のみ）。
ON にすると state machine が本番口座でも稼働します。"
        >
          {windowB ? (
            <div className="space-y-2">
              <Status ok>
                登録済 · {windowB.name} · acc_id <span className="font-mono">{windowB.acc_id}</span>
                {windowB.security_firm && (
                  <span className="ml-2 text-slate-500">firm {windowB.security_firm}</span>
                )}
              </Status>

              {/* 口座タイプ選択 */}
              <AccTypeSelector portfolio={windowB} />

              <ToggleRow
                label="自動売買"
                on={windowB.auto_trade_enabled === 1}
                onChange={(on) => toggleAuto.mutate({ id: windowB.id, on })}
                danger
                description={
                  windowB.auto_trade_enabled === 1
                    ? "ON: state machine が本番口座で稼働します。"
                    : "OFF: 手動注文のみ受け付けます（既定）。"
                }
              />
              <p className="text-xs text-slate-500 text-pretty">
                ※ 本番で発注するには OpenD GUI で <strong>Trade Unlock</strong> が必要です（メニュー → Unlock Trade → 取引パスワード）。
              </p>
            </div>
          ) : (
            <div className="space-y-2">
              <Status warn>未登録</Status>
              <p className="text-xs text-slate-500 text-pretty">
                検出された本番口座: {accountsQ.data?.real?.length ?? 0} 件
              </p>
              <button
                type="button"
                onClick={() => createReal.mutate()}
                disabled={!accountsQ.data?.real?.length || createReal.isPending}
                className="px-3 py-1.5 rounded bg-white/10 hover:bg-white/15 disabled:opacity-50 text-sm"
              >
                本番口座を登録（自動売買は OFF で開始）
              </button>
              {createReal.isError && (
                <p role="alert" className="text-xs text-accent-danger">
                  {(createReal.error as Error)?.message}
                </p>
              )}
            </div>
          )}
        </Step>

        <Step
          n={5}
          ok={false}
          neutral
          title="銘柄を追加して取引開始"
          body="デモ / 本番のヘッダから銘柄を追加します。予算は JPY で、登録時の為替で USD ロックされます。"
        >
          <div className="flex gap-2">
            <a href="/demo" className="px-3 py-1.5 rounded bg-accent/20 text-accent hover:bg-accent/30 text-sm">
              デモを開く
            </a>
            {windowB && (
              <a href="/live" className="px-3 py-1.5 rounded bg-white/10 hover:bg-white/15 text-sm">
                本番を開く
              </a>
            )}
          </div>
        </Step>

        <section className="card p-4 mt-8 space-y-2">
          <h2 className="text-[10px] uppercase tracking-tighter text-slate-500 font-mono">/// registered portfolios</h2>
          {portfolios.length === 0 ? (
            <p className="text-sm text-slate-400">登録されたポートフォリオはありません。</p>
          ) : (
            <ul className="text-sm divide-y divide-bg-line/60">
              {portfolios.map((p) => (
                <li key={p.id} className="flex items-center justify-between py-2">
                  <div>
                    <div>{p.name}</div>
                    <div className="text-xs text-slate-500 font-mono">
                      {p.trd_env} · role={p.role} · acc_id {p.acc_id}
                      {p.security_firm && ` · ${p.security_firm}`}
                    </div>
                  </div>
                  <span
                    className={cn(
                      "badge",
                      p.auto_trade_enabled
                        ? "bg-accent/15 text-accent"
                        : "bg-white/5 text-slate-400",
                    )}
                  >
                    自動売買 {p.auto_trade_enabled ? "ON" : "OFF"}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="card p-4 mt-4 space-y-3">
          <h2 className="text-[10px] uppercase tracking-tighter text-slate-500 font-mono">/// database</h2>
          {dbInfoQ.data ? (
            <div className="space-y-2 text-sm">
              <div>
                <div className="text-xs text-slate-500">DB ファイル</div>
                <div className="font-mono text-xs break-all text-slate-200">{dbInfoQ.data.db_path}</div>
                <div className="text-xs text-slate-500 mt-0.5 font-mono">
                  {dbInfoQ.data.exists
                    ? `${(dbInfoQ.data.size_bytes / 1024).toFixed(1)} KB · 最終更新 ${dbInfoQ.data.last_modified ?? "—"}`
                    : "ファイルが存在しません"}
                </div>
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 text-xs font-mono">
                <Cnt label="ポートフォリオ" v={dbInfoQ.data.counts.portfolios} />
                <Cnt label="銘柄 (有効)" v={dbInfoQ.data.counts.stock_configs_enabled} />
                <Cnt label="銘柄 (合計)" v={dbInfoQ.data.counts.stock_configs_total} />
                <Cnt label="トレード状態" v={dbInfoQ.data.counts.trade_states} />
                <Cnt label="注文履歴" v={dbInfoQ.data.counts.orders} />
                <Cnt label="シミュレーション実行" v={dbInfoQ.data.counts.simulation_runs} />
              </div>
              <div className="text-xs text-slate-500 text-pretty">
                これらの値はアプリ再起動でも保持されます。値が消える場合は DB ファイルが想定と違う場所に作られている可能性があります（上記パスを確認してください）。
              </div>
            </div>
          ) : (
            <div className="text-sm text-slate-400">取得中...</div>
          )}
        </section>
      </main>
    </>
  );
}

function Cnt({ label, v }: { label: string; v: number }) {
  return (
    <div className="rounded bg-white/5 px-2 py-1.5">
      <div className="text-[10px] text-slate-500">{label}</div>
      <div className="text-slate-200">{v}</div>
    </div>
  );
}

function Step({
  n, ok, neutral, title, body, children,
}: {
  n: number; ok: boolean; neutral?: boolean; title: string; body: string;
  children?: React.ReactNode;
}) {
  return (
    <section
      className={cn(
        "card p-5 space-y-3",
        ok && "border-accent/30",
        !ok && !neutral && "border-accent-warn/30",
      )}
    >
      <div className="flex items-baseline gap-3">
        <span
          aria-hidden="true"
          className={cn(
            "inline-flex items-center justify-center size-7 rounded-full font-mono text-sm",
            ok
              ? "bg-accent/20 text-accent"
              : neutral
                ? "bg-white/10 text-slate-300"
                : "bg-accent-warn/15 text-accent-warn",
          )}
        >
          {ok ? "✓" : n}
        </span>
        <h3 className="font-serif italic text-xl text-balance">{title}</h3>
      </div>
      <p className="text-sm text-slate-400 text-pretty pl-10">{body}</p>
      <div className="pl-10">{children}</div>
    </section>
  );
}

function Status({
  ok, warn, children,
}: { ok?: boolean; warn?: boolean; children: React.ReactNode }) {
  return (
    <div
      className={cn(
        "inline-flex items-center gap-2 text-sm",
        ok && "text-accent",
        warn && "text-accent-warn",
      )}
    >
      <span
        aria-hidden="true"
        className={cn(
          "inline-block size-2 rounded-full",
          ok && "bg-accent",
          warn && "bg-accent-warn",
        )}
      />
      {children}
    </div>
  );
}

function ToggleRow({
  label, on, onChange, danger, description,
}: {
  label: string; on: boolean; onChange: (on: boolean) => void;
  danger?: boolean; description?: string;
}) {
  return (
    <div className="flex items-center gap-3 text-sm">
      <span className="text-slate-300">{label}:</span>
      <button
        type="button"
        role="switch"
        aria-checked={on}
        onClick={() => onChange(!on)}
        className={cn(
          "relative inline-flex h-6 w-11 items-center rounded-full transition-colors",
          on
            ? danger
              ? "bg-accent-danger/40"
              : "bg-accent/40"
            : "bg-bg-line",
        )}
      >
        <span
          className={cn(
            "inline-block size-4 rounded-full bg-slate-100 transition-transform",
            on ? "translate-x-6" : "translate-x-1",
          )}
        />
      </button>
      <span
        className={cn(
          "font-mono text-xs",
          on ? (danger ? "text-accent-danger" : "text-accent") : "text-slate-400",
        )}
      >
        {on ? "ON" : "OFF"}
      </span>
      {description && <span className="text-xs text-slate-500 text-pretty">{description}</span>}
    </div>
  );
}

const ACC_TYPES = [
  { value: "JP_TOKUTEI", label: "特定口座" },
  { value: "JP_NISA_GROWTH", label: "NISA（成長投資枠）" },
  { value: "JP_NISA_GENERAL", label: "NISA（つみたて投資枠）" },
  { value: "JP_GENERAL", label: "一般口座" },
] as const;

function AccTypeSelector({ portfolio }: { portfolio: { id: number; jp_acc_type: string | null } }) {
  const qc = useQueryClient();
  const m = useMutation({
    mutationFn: (accType: string) => api.updatePortfolio(portfolio.id, { jp_acc_type: accType }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["portfolios"] }),
  });
  const current = portfolio.jp_acc_type ?? "JP_TOKUTEI";
  return (
    <div className="flex items-center gap-3 text-sm flex-wrap">
      <span className="text-slate-300">口座タイプ:</span>
      <select
        value={current}
        onChange={(e) => m.mutate(e.target.value)}
        disabled={m.isPending}
        className="rounded bg-bg-elev border border-bg-line px-2 py-1 text-sm font-mono text-slate-200"
      >
        {ACC_TYPES.map((a) => (
          <option key={a.value} value={a.value}>
            {a.label}
          </option>
        ))}
      </select>
      {m.isPending && <span className="text-xs text-slate-500">更新中...</span>}
      {m.isError && (
        <span className="text-xs text-accent-danger">{(m.error as Error)?.message}</span>
      )}
      <span className="text-[10px] text-slate-500 text-pretty">
        注文時に使用する口座種別です。NISA上限後は特定口座に切り替えてください。
      </span>
    </div>
  );
}
