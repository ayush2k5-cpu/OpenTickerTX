import { describe, expect, it } from "vitest";
import { currencyNote, freshness, fundamentalsGroups, NOT_AVAILABLE, type Fundamentals } from "./fundamentals";

const base: Fundamentals = {
  fetched_at: "2026-11-28T10:00:00",
  latest_period: "2026-03-31",
  financial_currency: "INR",
  market_cap: 5e10,
  pe: 18.04,
  pb: 2,
  ev_ebitda: null,
  dividend_yield: 0.0182,
  revenue_growth_1y: 0.1,
  revenue_cagr_3y: -0.05,
  eps_growth_1y: null,
  eps_cagr_3y: 0.2593,
  net_profit_growth_1y: 0,
  roe: 0.2,
  roce: null,
  net_margin: 0.15,
  operating_margin: null,
  debt_to_equity: 0.5,
};

const value = (f: Fundamentals, key: string) =>
  fundamentalsGroups(f).flatMap((g) => g.rows).find((r) => r.key === key)?.value;

describe("fundamentalsGroups", () => {
  it("groups fields into valuation, growth and profitability", () => {
    expect(fundamentalsGroups(base).map((g) => g.label)).toEqual(["Valuation", "Growth", "Profitability"]);
    expect(fundamentalsGroups(base).every((g) => g.rows.length === 5)).toBe(true);
  });

  it("turns fractions into percents", () => {
    expect(value(base, "roe")).toBe("20%");
    expect(value(base, "dividend_yield")).toBe("1.8%");
    expect(value(base, "revenue_growth_1y")).toBe("+10%");
    expect(value(base, "revenue_cagr_3y")).toBe("-5%");
    expect(value(base, "eps_cagr_3y")).toBe("+25.9%");
  });

  it("shows multiples and crore", () => {
    expect(value(base, "pe")).toBe("18.04×");
    expect(value(base, "market_cap")).toBe("₹5,000 Cr");
    expect(value({ ...base, market_cap: 9.3075297e12 }, "market_cap")).toBe("₹9,30,753 Cr");
  });

  it("never shows a missing field as zero", () => {
    expect(value(base, "ev_ebitda")).toBe(NOT_AVAILABLE);
    expect(value(base, "roce")).toBe(NOT_AVAILABLE);
    expect(value(base, "net_profit_growth_1y")).toBe("0%");
  });

  it("formats sector averages with the metric's unit and stock count", () => {
    const [valuation] = fundamentalsGroups({
      ...base,
      sector_averages: {
        pe: { average: 15, count: 4 },
        dividend_yield: { average: 0, count: 3 },
      },
    });
    const average = (key: string) => valuation.rows.find((row) => row.key === key)?.sectorAverage;
    expect(average("pe")).toBe("Sector avg. 15× (4 stocks)");
    expect(average("pb")).toBeUndefined();
    expect(average("dividend_yield")).toBe("Sector avg. 0% (3 stocks)");
  });
});

describe("freshness and currency", () => {
  it("names the period and the fetch date", () => {
    expect(freshness(base)).toBe("Year ended 31 Mar 2026 · fetched 28 Nov 2026");
  });

  it("flags statements in another currency", () => {
    expect(currencyNote(base)).toBeNull();
    expect(currencyNote({ ...base, financial_currency: "USD" })).toContain("USD");
  });
});
