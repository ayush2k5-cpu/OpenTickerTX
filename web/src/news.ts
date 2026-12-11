import { formatDay } from "./format";

export type Headline = {
  symbol: string;
  kind: "filing" | "news";
  headline: string;
  publisher: string;
  link: string;
  published_at: string;
};

export type StockNewsResponse = {
  filings: Headline[];
  news: Headline[];
  filings_failed: boolean;
  news_failed: boolean;
  news_note: string | null;
};

export type WatchlistNewsResponse = { to_fetch: string[]; items: Headline[] };

export type UpcomingEvent = {
  symbol: string;
  name: string | null;
  kind: "dividend" | "bonus" | "split" | "other";
  ex_date: string;
  purpose: string;
};

export const SOURCE_NOTE =
  "Headlines come from NSE and Google News. OpenTickerTX does not write or check them.";
export const EVENTS_NOTE =
  "NSE announces these a few days ahead, and the app only knows what it has seen.";

async function getJson<T>(path: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(path, { signal });
  if (!response.ok) throw new Error("Request failed");
  return response.json();
}

export const loadStockNews = (symbol: string, signal: AbortSignal) =>
  getJson<StockNewsResponse>(`/api/news/stock/${encodeURIComponent(symbol)}`, signal);

export const loadWatchlistNews = (signal: AbortSignal) =>
  getJson<WatchlistNewsResponse>("/api/news/watchlist", signal);

export const loadUpcomingEvents = (signal: AbortSignal) =>
  getJson<{ events: UpcomingEvent[]; failed: boolean }>("/api/upcoming-events", signal);

/** "2026-12-08T01:30:00Z" reads "8 Dec 2026". */
export function formatPublished(timestamp: string): string {
  return formatDay(timestamp.slice(0, 10));
}

/** Runs the job for each symbol one after another. A failure is counted and the next one still runs. */
export async function inTurn(
  symbols: string[],
  job: (symbol: string) => Promise<unknown>,
  signal: AbortSignal,
  onEach: () => void = () => {},
): Promise<number> {
  let failed = 0;
  for (const symbol of symbols) {
    if (signal.aborted) break;
    try {
      await job(symbol);
    } catch {
      failed += 1;
    }
    if (!signal.aborted) onEach();
  }
  return failed;
}
