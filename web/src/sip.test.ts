import { describe, expect, it } from "vitest";
import { CHART_RANGES, monthsBefore, rangeDisabledReason, sliceBars } from "./chartRange";
import { computeSip, defaultSipStart } from "./sip";

const bars = [
  { date: "2024-01-02", close: 100 },
  { date: "2024-01-03", close: 50 },
  { date: "2024-02-01", close: 200 },
  { date: "2024-02-02", close: 10 },
  { date: "2024-03-01", close: null },
  { date: "2024-03-04", close: 400 },
];

describe("computeSip", () => {
  it("buys at the first trading day close of each month", () => {
    // 1000/100 + 1000/200 + 1000/400 = 17.5 units, worth 7000 at 400
    const result = computeSip(bars, 1000, "2024-01-02");
    expect(result).toMatchObject({ months: 3, invested: 3000, value: 7000, gain: 4000, startedLater: false });
    expect(result?.gainPct).toBeCloseTo(133.33, 2);
  });

  it("waits for the next month when the start is after the first trading day", () => {
    // Feb 5 units + Mar 2.5 units = 7.5
    const result = computeSip(bars, 1000, "2024-01-03");
    expect(result).toMatchObject({ start: "2024-02-01", months: 2, invested: 2000, value: 3000 });
  });

  it("skips a first stored month that begins part way through", () => {
    const late = [{ date: "2024-01-20", close: 100 }, { date: "2024-02-01", close: 100 }];
    expect(computeSip(late, 1000, "2019-01-01")).toMatchObject({ start: "2024-02-01", months: 1 });
  });

  it("never starts before stored history", () => {
    const result = computeSip(bars, 1000, "2019-06-15");
    expect(result).toMatchObject({ start: "2024-01-02", startedLater: true, months: 3, invested: 3000 });
  });

  it("returns null with no usable input", () => {
    expect(computeSip([], 1000, "2024-01-01")).toBeNull();
    expect(computeSip(bars, 0, "2024-01-01")).toBeNull();
    expect(computeSip(bars, 1000, "2030-01-01")).toBeNull();
  });
});

describe("defaultSipStart", () => {
  it("is three years back, held at the first bar", () => {
    expect(defaultSipStart(bars)).toBe("2024-01-02");
    const long = [{ date: "2015-01-01", close: 1 }, { date: "2026-03-31", close: 2 }];
    expect(defaultSipStart(long)).toBe("2023-03-31");
    expect(defaultSipStart([])).toBe("");
  });
});

describe("chart ranges", () => {
  it("clamps month ends", () => {
    expect(monthsBefore("2024-03-31", 1)).toBe("2024-02-29");
    expect(monthsBefore("2026-01-15", 3)).toBe("2025-10-15");
  });

  it("slices to the latest bar", () => {
    expect(sliceBars(bars, 1).map((bar) => bar.date)).toEqual(["2024-03-01", "2024-03-04"]);
    expect(sliceBars(bars, null)).toBe(bars);
  });

  it("greys out ranges longer than the history, with a reason", () => {
    const reasons = Object.fromEntries(CHART_RANGES.map((r) => [r.label, rangeDisabledReason(bars, r.months)]));
    expect(reasons["1M"]).toBeNull();
    expect(reasons["3M"]).toContain("2024-01-02");
    expect(reasons["1Y"]).not.toBeNull();
    expect(reasons.Max).toBeNull();
    expect(rangeDisabledReason([], null)).not.toBeNull();
  });
});
