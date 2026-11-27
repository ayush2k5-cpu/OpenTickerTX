import type { DisplayPrice } from "./QuoteLabel";

export type WatchlistRow = {
  symbol: string;
  name: string | null;
  last_close: number | null;
  day_change_pct: number | null;
  position_52w_pct: number | null;
  score: number | null;
  quote: DisplayPrice | null;
};

async function request(path = "", options?: RequestInit) {
  const response = await fetch(`/api/watchlist${path}`, options);
  if (!response.ok) throw new Error("Watchlist request failed");
  return response;
}

export async function loadWatchlist(signal: AbortSignal, includeQuotes = true): Promise<WatchlistRow[]> {
  return (await request(includeQuotes ? "" : "?include_quotes=false", { signal })).json();
}

export async function addToWatchlist(symbol: string) {
  await request("", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ symbol }),
  });
}

export async function removeFromWatchlist(symbol: string) {
  await request(`/${encodeURIComponent(symbol)}`, { method: "DELETE" });
}

export async function saveWatchlistOrder(symbols: string[]) {
  await request("/order", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ symbols }),
  });
}
