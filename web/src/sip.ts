import { monthsBefore } from "./chartRange";

export const SIP_DEFAULT_YEARS = 3;

export type SipBar = { date: string; close: number | null };

export type SipResult = {
  start: string;
  startedLater: boolean;
  months: number;
  invested: number;
  value: number;
  gain: number;
  gainPct: number;
};

/** Default start: three years before the latest bar, never before stored history. */
export function defaultSipStart(bars: SipBar[]): string {
  if (!bars.length) return "";
  const wanted = monthsBefore(bars[bars.length - 1].date, SIP_DEFAULT_YEARS * 12);
  return wanted < bars[0].date ? bars[0].date : wanted;
}

/**
 * Buy `monthly` rupees (fractional units) at the close of the first trading day
 * of each month, from `start` on. No costs, no dividends. Value is at the latest close.
 */
export function computeSip(bars: SipBar[], monthly: number, start: string): SipResult | null {
  if (!bars.length || !(monthly > 0)) return null;
  const from = start < bars[0].date ? bars[0].date : start;
  const bought = new Set<string>();
  let units = 0;
  for (const { date, close } of bars) {
    const month = date.slice(0, 7);
    if (date < from || bought.has(month) || close == null || close <= 0) continue;
    bought.add(month);
    units += monthly / close;
  }
  const last = [...bars].reverse().find((bar) => bar.close != null && bar.close > 0);
  if (!bought.size || !last?.close) return null;
  const invested = monthly * bought.size;
  const value = units * last.close;
  return {
    start: from,
    startedLater: from !== start,
    months: bought.size,
    invested,
    value,
    gain: value - invested,
    gainPct: ((value - invested) / invested) * 100,
  };
}
