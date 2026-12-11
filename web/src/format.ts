/** "2026-11-27" reads "27 Nov 2026". */
export function formatDay(isoDay: string): string {
  const [year, month, day] = isoDay.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, day)).toLocaleDateString("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
}

export function formatAsOf(dataAsOf: string | null): string {
  return dataAsOf ? `Data as of ${formatDay(dataAsOf)}` : "No data yet";
}

export type RefreshStatus = {
  state: "idle" | "running";
  kind: "backfill" | "update" | "history" | "funds" | "gaps" | null;
  done: number;
  remaining: number;
  errors: number;
  last_success: string | null;
  last_error: string | null;
  history_start: string | null;
  price_action_check: { unchecked: number; held: number } | null;
};

export type RefreshNotice = { tone: "info" | "error"; text: string };

export function priceActionNotice(status: RefreshStatus | null): RefreshNotice | null {
  const check = status?.price_action_check;
  if (!check?.unchecked) return null;
  const { unchecked, held } = check;
  const stocks = (count: number) => `${count} ${count === 1 ? "stock" : "stocks"}`;
  const warning = `Splits and bonuses could not be checked for ${stocks(unchecked)}, so some price moves may be wrong. The next update tries again.`;
  const heldBack = held ? ` Prices for ${stocks(held)} were held back after a large move.` : "";
  return { tone: "info", text: warning + heldBack };
}

/** Progress line for the steps that run after the prices are in. */
export function finishingText({ kind, done, remaining }: RefreshStatus): string {
  const total = done + remaining;
  return kind === "gaps"
    ? `Filling missing price days: ${done} of ${total} stocks`
    : `Checking which symbols are ETFs: ${done} of ${total}`;
}

export function refreshNotice(status: RefreshStatus | null): RefreshNotice | null {
  if (!status) return null;
  if (status.state === "running") {
    const total = status.done + status.remaining;
    const pct = total ? Math.round((status.done / total) * 100) : 0;
    const what = {
      history: "Downloading older history",
      backfill: "Fetching price history",
      update: "Updating prices",
      funds: "Checking which symbols are ETFs",
      gaps: "Filling missing price days",
    }[status.kind ?? "update"];
    const errors = status.errors ? `, ${status.errors} failed` : "";
    return {
      tone: "info",
      text: `${what}: ${status.done} of ${total} steps (${pct}%)${errors}. You can keep browsing.`,
    };
  }
  if (status.last_error) {
    return {
      tone: "error",
      text: `The last data refresh failed, so some data may be old or missing. ${status.last_error}`,
    };
  }
  return null;
}
