export function formatAsOf(dataAsOf: string | null): string {
  if (!dataAsOf) return "No data yet";
  const [year, month, day] = dataAsOf.split("-").map(Number);
  const label = new Date(Date.UTC(year, month - 1, day)).toLocaleDateString("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
  return `Data as of ${label}`;
}

export type RefreshStatus = {
  state: "idle" | "running";
  kind: "backfill" | "update" | null;
  done: number;
  remaining: number;
  errors: number;
  last_success: string | null;
  last_error: string | null;
};

export type RefreshNotice = { tone: "info" | "error"; text: string };

export function refreshNotice(status: RefreshStatus | null): RefreshNotice | null {
  if (!status) return null;
  if (status.state === "running") {
    const total = status.done + status.remaining;
    const pct = total ? Math.round((status.done / total) * 100) : 0;
    const what = status.kind === "backfill" ? "Fetching price history" : "Updating prices";
    const errors = status.errors ? `, ${status.errors} failed` : "";
    return {
      tone: "info",
      text: `${what}: ${status.done} of ${total} steps (${pct}%)${errors}. You can keep browsing.`,
    };
  }
  if (status.last_error) {
    return {
      tone: "error",
      text: `The last refresh failed, so you are seeing older data. ${status.last_error}`,
    };
  }
  return null;
}
