import { percent } from "./numbers";
import type { ScreenDefinition, ScreenField } from "./screener";

export type LineKey = "screen" | "average" | "nifty50";

export const LINES: { key: LineKey; label: string }[] = [
  { key: "screen", label: "Your rule" },
  { key: "average", label: "Average stock" },
  { key: "nifty50", label: "Nifty 50" },
];

export type Period = {
  signal_date: string;
  trade_date: string;
  end_date: string;
  complete: boolean;
  symbols: string[];
};

export type BacktestResult = {
  start: string;
  end: string;
  dates: string[];
  /** Symbols not yet told apart from ETFs, so the test may hold some ETFs. */
  etf_unchecked: number;
  series: Record<LineKey, number[]>;
  summary: Record<LineKey, { total_gain_pct: number; worst_fall_pct: number }> & {
    months_beat_average: number;
    months_total: number;
    median_held: number;
  };
  periods: Period[];
};

export type Refusal = { code: string; message: string; fields: string[] };

export type BacktestReply = { result: BacktestResult } | { refusal: Refusal } | { busy: string };

export async function runBacktest(definition: ScreenDefinition, signal: AbortSignal): Promise<BacktestReply> {
  const response = await fetch("/api/backtest", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(definition),
    signal,
  });
  if (response.ok) return { result: await response.json() };
  if (response.status === 409) {
    const detail = (await response.json())?.detail;
    if (typeof detail === "string") return { busy: detail };
  }
  const detail = response.status === 422 ? (await response.json())?.detail : null;
  if (detail && typeof detail.code === "string") return { refusal: detail };
  throw new Error("Backtest request failed");
}

/** What 100 rupees became, in whole rupees: a gain of 18.4 percent reads ₹118. */
export const became = (totalGainPct: number) => `₹${Math.round(100 + totalGainPct)}`;

export const fall = (worstFallPct: number) => percent(Math.round(worstFallPct * 10) / 10);

/** One plain sentence comparing the rule with picking no rule at all, on the rounded figures shown. */
export function versusAverage(summary: BacktestResult["summary"]): string {
  const rule = Math.round(100 + summary.screen.total_gain_pct);
  const average = Math.round(100 + summary.average.total_gain_pct);
  if (rule === average) return `About the same as picking with no rule (₹${average}).`;
  const gap = Math.abs(rule - average);
  return `₹${gap} ${rule > average ? "more" : "less"} than picking with no rule (₹${average}).`;
}

export function refusalText(refusal: Refusal, fields: ScreenField[]): string {
  if (refusal.code !== "unsupported_fields") return refusal.message;
  const names = refusal.fields.map((id) => fields.find((f) => f.id === id)?.label ?? id);
  return `These filters cannot be tested yet: ${names.join(", ")}. Only price, volume and technical filters have past data. Remove them and try again.`;
}

export type SwapRow = {
  date: string;
  /** null on the closing row, which holds no new swap. */
  symbols: string[] | null;
  values: Record<LineKey, number>;
};

/** Each swap day with what was bought and where each line stood, then the latest day. */
export function swapRows(result: BacktestResult): SwapRow[] {
  const at = new Map(result.dates.map((date, i) => [date, i]));
  const row = (date: string, symbols: string[] | null): SwapRow => {
    const i = at.get(date)!;
    return {
      date,
      symbols,
      values: {
        screen: result.series.screen[i],
        average: result.series.average[i],
        nifty50: result.series.nifty50[i],
      },
    };
  };
  const rows = result.periods.map((p) => row(p.trade_date, p.symbols));
  if (rows.at(-1)?.date !== result.end) rows.push(row(result.end, null));
  return rows;
}

const SOURCE_FLOOR = "2021-11-22";
const DAY = 86_400_000;

/** True while the stored prices start later than five years back (or the earliest day on offer). */
export function historyIsShort(historyStart: string | null, today: Date): boolean {
  if (!historyStart) return true;
  const fiveYearsBack = new Date(today.getTime() - 5 * 365 * DAY).toISOString().slice(0, 10);
  const target = fiveYearsBack > SOURCE_FLOOR ? fiveYearsBack : SOURCE_FLOOR;
  // Ten days of slack covers weekends and holidays at the start.
  return Date.parse(historyStart) > Date.parse(target) + 10 * DAY;
}
