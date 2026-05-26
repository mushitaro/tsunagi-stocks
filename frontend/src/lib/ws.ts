export type WsEvent =
  | { type: "price"; code: string; price_usd: number; ts: string }
  | { type: "fx"; pair: string; rate: number; source?: string; ts: string }
  | { type: "state"; stock_config_id: number; state: string; ts: string }
  | { type: "order"; ts: string; [k: string]: unknown }
  | { type: "opend"; connected: boolean; detail: string | null; ts: string }
  | { type: string; [k: string]: unknown };

export function openWS(onMessage: (e: WsEvent) => void): WebSocket {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const url = `${proto}://${location.host}/ws/stream`;
  const ws = new WebSocket(url);
  ws.addEventListener("message", (m) => {
    try {
      onMessage(JSON.parse(m.data) as WsEvent);
    } catch {
      /* ignore */
    }
  });
  return ws;
}
