export const CHART_RANGES = [
  { label: "1M", months: 1 },
  { label: "3M", months: 3 },
  { label: "6M", months: 6 },
  { label: "1Y", months: 12 },
  { label: "3Y", months: 36 },
  { label: "5Y", months: 60 },
  { label: "Max", months: null },
] as const;
export type ChartRange = (typeof CHART_RANGES)[number]["label"];

// A range may start a few days before the first stored bar (weekends, holidays).
const SLACK_DAYS = 5;

const iso = (time: number) => new Date(time).toISOString().slice(0, 10);

/** The date `months` calendar months before `date` (YYYY-MM-DD), day clamped to month end. */
export function monthsBefore(date: string, months: number): string {
  const [year, month, day] = date.split("-").map(Number);
  const lastDay = new Date(Date.UTC(year, month - 1 - months + 1, 0)).getUTCDate();
  return iso(Date.UTC(year, month - 1 - months, Math.min(day, lastDay)));
}

function covers(bars: { date: string }[], months: number): boolean {
  const [year, month, day] = monthsBefore(bars[bars.length - 1].date, months).split("-").map(Number);
  return bars[0].date <= iso(Date.UTC(year, month - 1, day + SLACK_DAYS));
}

/** Bars inside a range, ending at the latest stored bar. */
export function sliceBars<T extends { date: string }>(bars: T[], months: number | null): T[] {
  if (months == null || !bars.length) return bars;
  const start = monthsBefore(bars[bars.length - 1].date, months);
  return bars.filter((bar) => bar.date >= start);
}

/** Why a range button is off, or null when stored history reaches back far enough. */
export function rangeDisabledReason(bars: { date: string }[], months: number | null): string | null {
  if (!bars.length) return "No prices stored yet.";
  if (months == null || covers(bars, months)) return null;
  return `Stored history starts ${bars[0].date}, so it does not reach back this far.`;
}
