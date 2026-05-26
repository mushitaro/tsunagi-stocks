export const fmtUSD = (v: number, places = 2) =>
  `$${v.toLocaleString(undefined, { minimumFractionDigits: places, maximumFractionDigits: places })}`;

export const fmtJPY = (v: number) =>
  `¥${Math.round(v).toLocaleString()}`;

export const fmtPct = (v: number, places = 2) =>
  `${v >= 0 ? "+" : ""}${v.toFixed(places)}%`;

export const usdToJpy = (usd: number, fxRate: number | null | undefined) =>
  fxRate && fxRate > 0 ? usd * fxRate : 0;
