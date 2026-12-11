import type { FundRow, ImportFund } from "./funds";

export type HoldingAmounts = {
  quantity: number;
  average_price: number;
};

export type ImportLine = HoldingAmounts & { symbol: string };
export type NewHolding = ImportLine & { account: string };

export type HoldingLine = HoldingAmounts & {
  // Live broker lines have no id and cannot be changed.
  id: number;
  live?: boolean;
  account: string;
  source: "manual" | "import";
  entered_on: string;
  adjustment: {
    factor: number;
    new_quantity: number;
    new_average_price: number;
  } | null;
};

export type PortfolioRow = HoldingAmounts & {
  symbol: string;
  name: string | null;
  invested: number;
  price: number | null;
  value: number | null;
  gain: number | null;
  gain_pct: number | null;
  day_change: number | null;
  share_pct: number | null;
  score: number | null;
  lines: HoldingLine[];
};

export type ZerodhaState = "no_key" | "off" | "live" | "expired" | "unavailable";

export type PortfolioData = {
  zerodha: ZerodhaState;
  totals: {
    invested: number | null;
    value: number | null;
    gain: number | null;
    gain_pct: number | null;
    day_change: number | null;
    day_change_pct: number | null;
    unpriced: number;
    funds_without_day_change: number;
  };
  accounts: string[];
  rows: PortfolioRow[];
  funds: FundRow[];
  insights: {
    sector_split: { sector: string; share_pct: number }[];
    concentration_notices: string[];
    weighted_score: number | null;
    score_coverage_pct: number | null;
  };
};

export type ColumnMapping = {
  symbol_column: string;
  quantity_column: string;
  average_column: string;
};

export type ImportPreview = {
  format: "zerodha" | "other";
  needs_mapping: boolean;
  columns: string[];
  as_of: string | null;
  lines: (ImportLine & { change: "added" | "changed" | "same" })[];
  removed: string[];
  funds: ImportFund[] | null;
  removed_funds: string[];
  not_imported: { label: string; reason: string }[];
};

export type ImportCommit = {
  account: string;
  as_of: string | null;
  lines: ImportLine[];
  // A list, even empty, replaces the account's funds; left out keeps them.
  funds?: (HoldingAmounts & { isin: string })[];
};

export function holdingAmounts(quantity: string, averagePrice: string): HoldingAmounts | null {
  const amounts = { quantity: Number(quantity), average_price: Number(averagePrice) };
  return Object.values(amounts).every((value) => Number.isFinite(value) && value > 0)
    ? amounts
    : null;
}

export function holdingAccount(value: string): string | null {
  const account = value.trim();
  return account && [...account].length <= 40 ? account : null;
}

export function importFileError(file: Pick<File, "name" | "size">): string | null {
  if (!/\.(csv|xlsx)$/i.test(file.name)) return "Choose a CSV or XLSX file.";
  if (file.size > 2 * 1024 * 1024) return "Choose a file no larger than 2 MB.";
  return null;
}

export function importCommit(account: string, preview: ImportPreview): ImportCommit | null {
  if (preview.needs_mapping || (!preview.lines.length && !preview.funds?.length)) return null;
  return {
    account,
    as_of: preview.as_of,
    lines: preview.lines.map(({ symbol, quantity, average_price }) => ({
      symbol, quantity, average_price,
    })),
    funds: preview.funds?.map(({ isin, quantity, average_price }) => ({
      isin, quantity, average_price,
    })),
  };
}

export async function request(path: string, fallback: string, options?: RequestInit) {
  let response: Response;
  try {
    response = await fetch(`/api/portfolio${path}`, options);
  } catch {
    throw new Error(fallback);
  }
  if (response.ok) return response;

  const contentType = response.headers.get("Content-Type") ?? "";
  let detail: unknown;
  if (contentType.includes("application/json")) {
    const body = await response.json().catch(() => null);
    detail = typeof body === "string" ? body : body?.detail;
  } else if (contentType.includes("text/plain")) {
    detail = await response.text();
  }
  throw new Error(typeof detail === "string" && detail.trim() ? detail : fallback);
}

function json(method: "POST" | "PUT", body: NewHolding | HoldingAmounts | ImportCommit): RequestInit {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

export async function loadPortfolio(signal?: AbortSignal): Promise<PortfolioData> {
  return (await request("", "Could not load portfolio.", { signal })).json();
}

export async function addHolding(holding: NewHolding): Promise<void> {
  await request("/holdings", "Could not add holding.", json("POST", holding));
}

export async function editHolding(id: number, amounts: HoldingAmounts): Promise<void> {
  await request(`/holdings/${id}`, "Could not edit holding.", json("PUT", amounts));
}

export async function applyHoldingAdjustment(id: number): Promise<void> {
  await request(`/holdings/${id}/apply-adjustment`, "Could not apply adjustment.", { method: "POST" });
}

export async function deleteHolding(id: number): Promise<void> {
  await request(`/holdings/${id}`, "Could not delete holding.", { method: "DELETE" });
}

export async function deletePortfolio(): Promise<void> {
  await request("", "Could not delete holdings.", { method: "DELETE" });
}

export async function previewPortfolioImport(
  file: File,
  account: string,
  mapping?: ColumnMapping,
): Promise<ImportPreview> {
  const query = new URLSearchParams({ filename: file.name, account, ...mapping });
  return (await request(`/import/preview?${query}`, "Could not preview file.", {
    method: "POST",
    body: file,
  })).json();
}

export async function commitPortfolioImport(body: ImportCommit): Promise<void> {
  await request("/import/commit", "Could not save import.", json("POST", body));
}
