import { describe, expect, it } from "vitest";
import { finishingText, formatAsOf, priceActionNotice, refreshNotice, type RefreshStatus } from "./format";

describe("formatAsOf", () => {
  it("says so when the database is empty", () => {
    expect(formatAsOf(null)).toBe("No data yet");
  });

  it("formats an ISO date", () => {
    expect(formatAsOf("2026-11-19")).toBe("Data as of 19 Nov 2026");
  });
});

const idle: RefreshStatus = {
  state: "idle",
  kind: null,
  done: 0,
  remaining: 0,
  errors: 0,
  last_success: null,
  last_error: null,
  history_start: null,
  price_action_check: null,
};

describe("refreshNotice", () => {
  it("shows nothing when idle and healthy", () => {
    expect(refreshNotice(idle)).toBeNull();
    expect(refreshNotice(null)).toBeNull();
  });

  it("shows backfill progress with a percentage", () => {
    const n = refreshNotice({ ...idle, state: "running", kind: "backfill", done: 25, remaining: 75 });
    expect(n?.tone).toBe("info");
    expect(n?.text).toContain("Fetching price history: 25 of 100 steps (25%)");
  });

  it("mentions failed steps while running", () => {
    const n = refreshNotice({ ...idle, state: "running", kind: "update", done: 1, remaining: 1, errors: 2 });
    expect(n?.text).toContain("2 failed");
  });

  it("says the gap fill counts stocks, not days", () => {
    const status: RefreshStatus = { ...idle, state: "running", kind: "gaps", done: 3, remaining: 7 };
    expect(finishingText(status)).toBe("Filling missing price days: 3 of 10 stocks");
    expect(finishingText({ ...status, kind: "funds" })).toBe("Checking which symbols are ETFs: 3 of 10");
  });

  it("shows a clear message after a failed refresh", () => {
    const history = refreshNotice({ ...idle, state: "running", kind: "history", done: 1, remaining: 3 });
    expect(history?.text).toContain("Downloading older history: 1 of 4 steps (25%)");
    const funds = refreshNotice({ ...idle, state: "running", kind: "funds", done: 2, remaining: 2 });
    expect(funds?.text).toContain("Checking which symbols are ETFs: 2 of 4 steps (50%)");
    const gaps = refreshNotice({ ...idle, state: "running", kind: "gaps", done: 1, remaining: 3 });
    expect(gaps?.text).toContain("Filling missing price days: 1 of 4 steps (25%)");
    const n = refreshNotice({ ...idle, last_error: "1 of 9 steps failed" });
    expect(n?.tone).toBe("error");
    expect(n?.text).toContain("old or missing");
    expect(n?.text).toContain("1 of 9 steps failed");
  });
});

describe("priceActionNotice", () => {
  it("shows nothing when there is no recorded warning", () => {
    expect(priceActionNotice(null)).toBeNull();
    expect(priceActionNotice(idle)).toBeNull();
  });

  it.each([
    [3, 0, "3 stocks", ""],
    [3, 2, "3 stocks", " Prices for 2 stocks were held back after a large move."],
    [1, 1, "1 stock", " Prices for 1 stock were held back after a large move."],
  ])("formats %i unchecked and %i held", (unchecked, held, stocks, heldBack) => {
    expect(priceActionNotice({ ...idle, price_action_check: { unchecked, held } })?.text).toBe(
      `Splits and bonuses could not be checked for ${stocks}, so some price moves may be wrong. The next update tries again.${heldBack}`,
    );
  });
});
