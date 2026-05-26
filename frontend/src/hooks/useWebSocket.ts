import { useEffect } from "react";

import { openWS, type WsEvent } from "@/lib/ws";
import { useLiveStore } from "@/stores/liveStore";

export function useWebSocket(): void {
  const setFx = useLiveStore((s) => s.setFx);
  const setPrice = useLiveStore((s) => s.setPrice);
  const setOpenD = useLiveStore((s) => s.setOpenD);

  useEffect(() => {
    let ws: WebSocket | null = null;
    let retryTimer: number | null = null;
    let stopped = false;

    const connect = () => {
      ws = openWS((e: WsEvent) => {
        if (e.type === "fx" && typeof e.rate === "number") {
          setFx(e.rate, (e.source as string) ?? "?", e.ts as string);
        } else if (e.type === "price" && typeof e.price_usd === "number") {
          setPrice(e.code as string, e.price_usd, e.ts as string);
        } else if (e.type === "opend") {
          setOpenD(Boolean(e.connected), (e.detail as string | null) ?? null);
        }
      });
      ws.addEventListener("close", () => {
        if (!stopped) retryTimer = window.setTimeout(connect, 3000);
      });
    };
    connect();
    return () => {
      stopped = true;
      if (retryTimer) window.clearTimeout(retryTimer);
      ws?.close();
    };
  }, [setFx, setPrice, setOpenD]);
}
