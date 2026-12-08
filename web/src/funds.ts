import { request, type HoldingAmounts } from "./portfolio";

export const MIN_SEARCH = 3;

export type FundLine = HoldingAmounts & {
  // Live broker lines have no id and cannot be changed.
  id: number;
  live?: boolean;
  account: string;
  source: "manual" | "import";
  entered_on: string;
};

export type FundRow = HoldingAmounts & {
  isin: string;
  name: string;
  invested: number;
  nav: number | null;
  nav_date: string | null;
  old: boolean;
  value: number | null;
  gain: number | null;
  gain_pct: number | null;
  day_change: number | null;
  share_pct: number | null;
  lines: FundLine[];
};

export type FundMatch = { isin: string; name: string; nav: number; nav_date: string };
export type NewFund = HoldingAmounts & { account: string; isin: string };

export type ImportFund = HoldingAmounts & {
  isin: string;
  name: string;
  change: "added" | "changed" | "same";
};

/** The text to search for, or null while it is too short to ask. */
export function fundSearchText(text: string): string | null {
  const trimmed = text.trim().replace(/\s+/g, " ");
  return trimmed.replace(/ /g, "").length >= MIN_SEARCH ? trimmed : null;
}

export async function searchFunds(q: string, signal?: AbortSignal): Promise<FundMatch[]> {
  const query = new URLSearchParams({ q });
  return (await request(`/funds/search?${query}`, "Could not search funds.", { signal })).json();
}

export type SearchState =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "done"; matches: FundMatch[] }
  | { kind: "error"; message: string };

/**
 * Search once the text is long enough. The returned function drops any answer still on its
 * way, so an older search can never replace a newer one.
 */
export function watchFundSearch(
  text: string,
  onState: (state: SearchState) => void,
  search: typeof searchFunds = searchFunds,
): () => void {
  const q = fundSearchText(text);
  if (q === null) {
    onState({ kind: "idle" });
    return () => {};
  }
  const controller = new AbortController();
  onState({ kind: "loading" });
  search(q, controller.signal).then(
    (matches) => {
      if (!controller.signal.aborted) onState({ kind: "done", matches });
    },
    (error: Error) => {
      if (!controller.signal.aborted) onState({ kind: "error", message: error.message });
    },
  );
  return () => controller.abort();
}

function json(method: "POST" | "PUT", body: NewFund | HoldingAmounts): RequestInit {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

export async function addFund(fund: NewFund): Promise<void> {
  await request("/funds", "Could not add fund.", json("POST", fund));
}

export async function editFund(id: number, amounts: HoldingAmounts): Promise<void> {
  await request(`/funds/${id}`, "Could not edit fund.", json("PUT", amounts));
}

export async function deleteFund(id: number): Promise<void> {
  await request(`/funds/${id}`, "Could not delete fund.", { method: "DELETE" });
}
