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
 * of each month, when that day is on or after `start`. A first stored month that begins
 * after the 7th is partial, so it is skipped. No costs, no dividends. Value is at the latest close.
 */
export function computeSip(bars: SipBar[], monthly: number, start: string): SipResult | null {
  if (!bars.length || !(monthly > 0)) return null;
  const from = start < bars[0].date ? bars[0].date : start;
  const seen = new Set<string>(Number(bars[0].date.slice(8)) > 7 ? [bars[0].date.slice(0, 7)] : []);
  let first = "";
  let months = 0;
  let units = 0;
  for (const { date, close } of bars) {
    const month = date.slice(0, 7);
    if (seen.has(month) || close == null || close <= 0) continue;
    seen.add(month);
    if (date < from) continue;
    first ||= date;
    months += 1;
    units += monthly / close;
  }
  const last = [...bars].reverse().find((bar) => bar.close != null && bar.close > 0);
  if (!months || !last?.close) return null;
  const invested = monthly * months;
  const value = units * last.close;
  return {
    start: first,
    startedLater: start < bars[0].date,
    months,
    invested,
    value,
    gain: value - invested,
    gainPct: ((value - invested) / invested) * 100,
  };
}
