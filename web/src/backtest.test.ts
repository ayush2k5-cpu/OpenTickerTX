import { describe, expect, it } from "vitest";
import {
  became,
  fall,
  historyIsShort,
  refusalText,
  swapRows,
  versusAverage,
  type BacktestResult,
} from "./backtest";
import type { ScreenField } from "./screener";

const summary = (rule: number, average: number): BacktestResult["summary"] => ({
  screen: { total_gain_pct: rule, worst_fall_pct: 0 },
  average: { total_gain_pct: average, worst_fall_pct: 0 },
  nifty50: { total_gain_pct: 0, worst_fall_pct: 0 },
  months_beat_average: 0,
  months_total: 6,
  median_held: 1,
});

describe("backtest wording", () => {
  it("says what 100 rupees became", () => {
    expect(became(18.4)).toBe("₹118");
    expect(became(-20.052985)).toBe("₹80");
  });

  it("rounds the worst fall to one decimal", () => {
    expect(fall(35.067751)).toBe("35.1%");
    expect(fall(0)).toBe("0%");
  });

  it("compares with the average using the figures on screen", () => {
    expect(versusAverage(summary(-20.05, 37.11))).toBe("₹57 less than picking with no rule (₹137).");
    expect(versusAverage(summary(30, 10))).toBe("₹20 more than picking with no rule (₹110).");
    expect(versusAverage(summary(10.2, 9.8))).toBe("About the same as picking with no rule (₹110).");
  });

  it("names unsupported filters by their label", () => {
    const fields = [{ id: "pe", label: "P/E" }] as ScreenField[];
    const text = refusalText(
      { code: "unsupported_fields", message: "raw", fields: ["pe", "mystery"] },
      fields,
    );
    expect(text).toContain("P/E, mystery");
    expect(refusalText({ code: "short_history", message: "Download more.", fields: [] }, fields)).toBe(
      "Download more.",
    );
  });
});

describe("swap rows", () => {
  const result: BacktestResult = {
    start: "2025-02-03",
    end: "2025-03-28",
    dates: ["2025-02-03", "2025-03-03", "2025-03-28"],
    etf_unchecked: 0,
    series: { screen: [100, 99, 66], average: [100, 112, 74], nifty50: [100, 110, 90] },
    summary: summary(0, 0),
    periods: [
      { signal_date: "2025-01-28", trade_date: "2025-02-03", end_date: "2025-03-03", complete: true, symbols: ["AAA"] },
      { signal_date: "2025-02-27", trade_date: "2025-03-03", end_date: "2025-03-28", complete: false, symbols: [] },
    ],
  };

  it("lists each swap and then the latest day", () => {
    const rows = swapRows(result);
    expect(rows.map((r) => [r.date, r.symbols, r.values.screen])).toEqual([
      ["2025-02-03", ["AAA"], 100],
      ["2025-03-03", [], 99],
      ["2025-03-28", null, 66],
    ]);
  });

  it("adds no extra row when the last swap is the latest day", () => {
    const ends = { ...result, end: "2025-03-03", dates: result.dates.slice(0, 2) };
    expect(swapRows(ends)).toHaveLength(2);
  });
});

describe("history length", () => {
  const today = new Date("2026-11-30T00:00:00Z");

  it("is short with one year or nothing", () => {
    expect(historyIsShort(null, today)).toBe(true);
    expect(historyIsShort("2025-11-21", today)).toBe(true);
  });

  it("is full within a few days of five years back", () => {
    expect(historyIsShort("2021-12-03", today)).toBe(false);
    expect(historyIsShort("2021-12-20", today)).toBe(true);
  });

  it("stops at the earliest day on offer", () => {
    expect(historyIsShort("2021-11-22", new Date("2026-01-05T00:00:00Z"))).toBe(false);
  });
});
