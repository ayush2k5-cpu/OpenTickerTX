// Statement lines for the stock page. The API sends rupees; the table shows crore.
import { CRORE, plain } from "./numbers";

export type Line =
  | "revenue" | "gross_profit" | "operating_income" | "ebit" | "net_income" | "eps"
  | "total_assets" | "total_debt" | "current_assets" | "current_liabilities" | "equity" | "shares"
  | "operating_cash_flow";

export type StatementPeriod = { period_end: string } & Record<Line, number | null>;
export type StatementsResponse = {
  financial_currency: string | null;
  yearly: StatementPeriod[];
  quarterly: StatementPeriod[];
};
export type Basis = "yearly" | "quarterly";

export type Format = "crore" | "rupee";
export type StatementGroup = { label: string; lines: { key: Line; label: string; format: Format }[] };

export const STATEMENT_GROUPS: StatementGroup[] = [
  {
    label: "Income",
    lines: [
      { key: "revenue", label: "Revenue (₹ Cr)", format: "crore" },
      { key: "gross_profit", label: "Gross profit (₹ Cr)", format: "crore" },
      { key: "operating_income", label: "Operating income (₹ Cr)", format: "crore" },
      { key: "ebit", label: "EBIT (₹ Cr)", format: "crore" },
      { key: "net_income", label: "Net income (₹ Cr)", format: "crore" },
      { key: "eps", label: "EPS (₹)", format: "rupee" },
    ],
  },
  {
    label: "Balance sheet",
    lines: [
      { key: "total_assets", label: "Total assets (₹ Cr)", format: "crore" },
      { key: "total_debt", label: "Total debt (₹ Cr)", format: "crore" },
      { key: "current_assets", label: "Current assets (₹ Cr)", format: "crore" },
      { key: "current_liabilities", label: "Current liabilities (₹ Cr)", format: "crore" },
      { key: "equity", label: "Equity (₹ Cr)", format: "crore" },
      { key: "shares", label: "Shares (Cr)", format: "crore" },
    ],
  },
  { label: "Cash flow", lines: [{ key: "operating_cash_flow", label: "Operating cash flow (₹ Cr)", format: "crore" }] },
];

export const DASH = "–";
export const STATEMENTS_NOTE =
  "Covers Nifty 500 stocks and only the lines the data source gives, not the full statements.";

/** Crore with Indian grouping, EPS in rupees, a dash for a missing value (never 0). */
export function formatStatement(value: number | null | undefined, format: Format): string {
  if (value == null) return DASH;
  if (format === "rupee") return plain(value);
  return plain(Math.round((value / CRORE) * 100) / 100);
}

export async function loadStatements(symbol: string, signal: AbortSignal): Promise<StatementsResponse> {
  const response = await fetch(`/api/stocks/${encodeURIComponent(symbol)}/statements`, { signal });
  if (!response.ok) throw new Error("Request failed");
  return response.json();
}
