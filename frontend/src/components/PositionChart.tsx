import { useQuery } from "@tanstack/react-query";
import { type IChartApi, createChart, type ISeriesApi, type LineData, type Time } from "lightweight-charts";
import { useEffect, useRef } from "react";

import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { useLiveStore } from "@/stores/liveStore";

type Props = { stockId: number; hours?: number; height?: number };

const MARKET_LABEL: Record<string, { text: string; klass: string }> = {
  OPEN: { text: "市場OPEN", klass: "text-accent" },
  PRE: { text: "プリマーケット", klass: "text-yellow-300" },
  AFTER: { text: "アフターアワーズ", klass: "text-orange-300" },
  CLOSED: { text: "市場CLOSED", klass: "text-slate-500" },
  UNKNOWN: { text: "—", klass: "text-slate-500" },
};

export function PositionChart({ stockId, hours = 24, height = 180 }: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const principalSeriesRef = useRef<ISeriesApi<"Line"> | null>(null);
  const positionSeriesRef = useRef<ISeriesApi<"Line"> | null>(null);
  const fx = useLiveStore((s) => s.fxRate);

  const q = useQuery({
    queryKey: ["snapshots", stockId, hours],
    queryFn: () => api.stockSnapshots(stockId, hours),
    refetchInterval: 30000,
  });

  const marketQ = useQuery({
    queryKey: ["market-state-chart"],
    queryFn: api.marketState,
    refetchInterval: 60000,
  });
  const market = MARKET_LABEL[marketQ.data?.us_state ?? "UNKNOWN"] ?? MARKET_LABEL.UNKNOWN;

  useEffect(() => {
    if (!containerRef.current) return;
    const chart = createChart(containerRef.current, {
      autoSize: true,
      layout: {
        background: { color: "transparent" },
        textColor: "#94a3b8",
        fontFamily: "Inter, system-ui, sans-serif",
      },
      grid: {
        vertLines: { color: "rgba(255,255,255,0.04)" },
        horzLines: { color: "rgba(255,255,255,0.04)" },
      },
      timeScale: { timeVisible: true, secondsVisible: false, borderColor: "rgba(255,255,255,0.05)" },
      rightPriceScale: { borderColor: "rgba(255,255,255,0.05)" },
      crosshair: { mode: 0 },
    });
    const principal = chart.addLineSeries({
      color: "#5eead4",
      lineWidth: 2,
      priceFormat: { type: "custom", formatter: (p: number) => `¥${Math.round(p).toLocaleString()}` },
    });
    const position = chart.addLineSeries({
      color: "#94a3b8",
      lineWidth: 1,
      lineStyle: 2,
      priceFormat: { type: "custom", formatter: (p: number) => `¥${Math.round(p).toLocaleString()}` },
    });
    chartRef.current = chart;
    principalSeriesRef.current = principal;
    positionSeriesRef.current = position;
    return () => {
      chart.remove();
      chartRef.current = null;
      principalSeriesRef.current = null;
      positionSeriesRef.current = null;
    };
  }, []);

  useEffect(() => {
    const chart = chartRef.current;
    const principal = principalSeriesRef.current;
    const position = positionSeriesRef.current;
    if (!chart || !principal || !position || !q.data) return;
    const principalData: LineData[] = [];
    const positionData: LineData[] = [];
    // De-dupe by timestamp (server-side aggregation may produce duplicates after
    // engine restarts). Keep the latest value per second.
    const seen = new Set<number>();
    const sorted = [...q.data].sort(
      (a, b) => new Date(a.ts).getTime() - new Date(b.ts).getTime(),
    );
    for (const p of sorted) {
      const t = Math.floor(new Date(p.ts).getTime() / 1000);
      if (seen.has(t)) continue;
      seen.add(t);
      const fxRate = p.fx_rate_usd_jpy ?? fx ?? 0;
      principalData.push({ time: t as unknown as Time, value: p.total_principal_usd * fxRate });
      positionData.push({ time: t as unknown as Time, value: p.position_value_usd * fxRate });
    }
    principal.setData(principalData);
    position.setData(positionData);
    // Force the time axis to span the full requested window so intra-day
    // variation isn't visually compressed when prices are flat at the end.
    if (principalData.length > 0) {
      chart.timeScale().fitContent();
    }
  }, [q.data, fx]);

  return (
    <div className="w-full relative" style={{ height }}>
      <div ref={containerRef} className="w-full h-full" />
      <div
        className={cn(
          "absolute top-1 left-2 text-[10px] uppercase tracking-tighter font-mono pointer-events-none",
          market.klass,
        )}
        title={
          marketQ.data?.is_rth
            ? "米国市場は取引時間中です"
            : "米国市場は取引時間外。価格は最終値から動かないため、グラフは横ばいになります。"
        }
      >
        {market.text}
      </div>
    </div>
  );
}
