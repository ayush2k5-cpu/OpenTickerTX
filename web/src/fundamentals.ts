// Fundamentals rows for the stock page. The API sends ratios as fractions (0.15 is 15%).
import { CRORE, percent, percentChange, plain } from "./numbers";

export type Fundamentals = {
  fetched_at: string | null;
  latest_period: string | null;
  financial_currency: string | null;
  market_cap: number | null;
  pe: number | null;
  pb: number | null;
  ev_ebitda: number | null;
  dividend_yield: number | null;
  revenue_growth_1y: number | null;
  revenue_cagr_3y: number | null;
  eps_growth_1y: number | null;
  eps_cagr_3y: number | null;
  net_profit_growth_1y: number | null;
  roe: number | null;
  roce: number | null;
  net_margin: number | null;
  operating_margin: number | null;
  debt_to_equity: number | null;
};

type Key = Exclude<keyof Fundamentals, "fetched_at" | "latest_period" | "financial_currency">;
export type FundamentalsRow = { key: Key; label: string; value: string };
export type FundamentalsGroup = { label: string; rows: FundamentalsRow[] };

const times = (v: number) => `${plain(v)}×`;
/** Market cap in whole crore with Indian grouping: ₹9,30,753 Cr */
const crore = (v: number) => `₹${plain(Math.round(v / CRORE))} Cr`;
const share = (v: number) => percent(Math.round(v * 1000) / 10);
const growth = (v: number) => percentChange(Math.round(v * 1000) / 10);

const GROUPS: [string, [Key, string, (v: number) => string][]][] = [
  [
    "Valuation",
    [
      ["market_cap", "Market cap", crore],
      ["pe", "P/E", times],
      ["pb", "P/B", times],
      ["ev_ebitda", "EV/EBITDA", times],
      ["dividend_yield", "Dividend yield", share],
    ],
  ],
  [
    "Growth",
    [
      ["revenue_growth_1y", "Revenue growth (1y)", growth],
      ["revenue_cagr_3y", "Revenue growth (3y, a year)", growth],
      ["eps_growth_1y", "EPS growth (1y)", growth],
      ["eps_cagr_3y", "EPS growth (3y, a year)", growth],
      ["net_profit_growth_1y", "Profit growth (1y)", growth],
    ],
  ],
  [
    "Profitability",
    [
      ["roe", "ROE", share],
      ["roce", "ROCE", share],
      ["net_margin", "Net margin", share],
      ["operating_margin", "Operating margin", share],
      ["debt_to_equity", "Debt to equity", times],
    ],
  ],
];

export const NOT_AVAILABLE = "Not available";

/** Grouped display rows; a missing field reads "Not available", never 0. */
export function fundamentalsGroups(f: Fundamentals): FundamentalsGroup[] {
  return GROUPS.map(([label, rows]) => ({
    label,
    rows: rows.map(([key, rowLabel, format]) => {
      const value = f[key];
      return { key, label: rowLabel, value: value == null ? NOT_AVAILABLE : format(value) };
    }),
  }));
}

const day = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeZone: "UTC" });

/** "Year ended 31 Mar 2026 · fetched 28 Nov 2026" */
export function freshness(f: Fundamentals): string {
  const parts = [];
  if (f.latest_period) parts.push(`Year ended ${day.format(new Date(f.latest_period))}`);
  if (f.fetched_at) parts.push(`fetched ${day.format(new Date(f.fetched_at))}`);
  return parts.join(" · ");
}

/** A note when statements are in another currency than the price. */
export function currencyNote(f: Fundamentals): string | null {
  const c = f.financial_currency;
  return c && c !== "INR" ? `Results are reported in ${c}; the ratios above are not affected.` : null;
}
