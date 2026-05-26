import { type IChartApi, createChart, type ISeriesApi, type LineData, type Time, type SeriesMarker } from "lightweight-charts";
import { useEffect, useRef } from "react";

import type { EquityPoint, TradePoint } from "@/lib/api";

type Props = {
  equity: EquityPoint[];
  trades: TradePoint[];
  showJpy: boolean;
  height?: number;
};

export function EquityCurveChart({ equity, trades, showJpy, height = 300 }: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const seriesRef = useRef<ISeriesApi<"Line"> | null>(null);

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
      timeScale: { timeVisible: false, borderColor: "rgba(255,255,255,0.05)" },
      rightPriceScale: { borderColor: "rgba(255,255,255,0.05)" },
    });
    const series = chart.addLineSeries({
      color: "#5eead4",
      lineWidth: 2,
    });
    chartRef.current = chart;
    seriesRef.current = series;
    return () => {
      chart.remove();
      chartRef.current = null;
      seriesRef.current = null;
    };
  }, []);

  useEffect(() => {
    const series = seriesRef.current;
    if (!series) return;
    const data: LineData[] = equity.map((p) => {
      const v = showJpy
        ? p.equity_jpy ?? (p.fx_rate_usd_jpy ? p.equity_usd * p.fx_rate_usd_jpy : p.equity_usd)
        : p.equity_usd;
      return {
        time: (Math.floor(new Date(p.ts).getTime() / 1000) as unknown) as Time,
        value: v,
      };
    });
    series.setData(data);
    series.applyOptions({
      priceFormat: showJpy
        ? { type: "custom", formatter: (p: number) => `¥${Math.round(p).toLocaleString()}` }
        : { type: "custom", formatter: (p: number) => `$${p.toFixed(0)}` },
    });

    const markers: SeriesMarker<Time>[] = trades.map((t) => ({
      time: (Math.floor(new Date(t.ts).getTime() / 1000) as unknown) as Time,
      position: t.side === "BUY" ? "belowBar" : "aboveBar",
      color: t.side === "BUY" ? "#fbbf24" : "#5eead4",
      shape: t.side === "BUY" ? "arrowUp" : "arrowDown",
      text: t.reason.replace(/_/g, " "),
    }));
    series.setMarkers(markers);
  }, [equity, trades, showJpy]);

  return (
    <div className="w-full" style={{ height }}>
      <div ref={containerRef} className="w-full h-full" />
    </div>
  );
}
