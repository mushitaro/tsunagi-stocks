import { create } from "zustand";

type LiveStore = {
  fxRate: number | null;
  fxSource: string | null;
  fxTs: string | null;
  setFx: (rate: number, source: string, ts: string) => void;

  prices: Record<string, { price: number; ts: string }>;
  setPrice: (code: string, price: number, ts: string) => void;

  opendConnected: boolean | null;
  opendDetail: string | null;
  setOpenD: (connected: boolean, detail: string | null) => void;
};

export const useLiveStore = create<LiveStore>((set) => ({
  fxRate: null,
  fxSource: null,
  fxTs: null,
  setFx: (rate, source, ts) => set({ fxRate: rate, fxSource: source, fxTs: ts }),

  prices: {},
  setPrice: (code, price, ts) =>
    set((s) => ({ prices: { ...s.prices, [code]: { price, ts } } })),

  opendConnected: null,
  opendDetail: null,
  setOpenD: (connected, detail) => set({ opendConnected: connected, opendDetail: detail }),
}));
