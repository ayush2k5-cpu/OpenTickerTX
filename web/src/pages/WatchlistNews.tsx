import { useEffect, useState } from "react";
import { Link } from "react-router";
import {
  formatPublished,
  inTurn,
  loadStockNews,
  loadWatchlistNews,
  SOURCE_NOTE,
  type WatchlistNewsResponse,
} from "../news";
import { State } from "../ui";
import "./news.css";

export default function WatchlistNews() {
  const [data, setData] = useState<WatchlistNewsResponse | null>(null);
  const [failed, setFailed] = useState(false);
  const [skipped, setSkipped] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    const reload = () =>
      loadWatchlistNews(signal)
        .then((next) => {
          if (!signal.aborted) setData(next);
          return next;
        });
    reload()
      .then((first) =>
        // The saved list shows at once; each stock is then read in turn and the list refreshed.
        inTurn(first.to_fetch, (symbol) => loadStockNews(symbol, signal), signal, () => {
          reload().catch(() => {});
        }),
      )
      .then((count) => {
        if (!signal.aborted) setSkipped(count);
      })
      .catch(() => {
        if (!signal.aborted) setFailed(true);
      });
    return () => controller.abort();
  }, []);

  return (
    <section className="news-block" aria-labelledby="watchlist-news-title">
      <h2 id="watchlist-news-title">Filings and news</h2>
      {failed && <State kind="error">Could not load filings and news. Try again later.</State>}
      {!data && !failed && <State kind="loading">Loading filings and news…</State>}
      {skipped > 0 && (
        <State kind="error">
          {skipped === 1 ? "One stock" : `${skipped} stocks`} could not be read just now. Showing what was saved.
        </State>
      )}
      {data && data.items.length === 0 && !failed && (
        <State kind="empty">
          No headlines yet. They appear for stocks on your watchlist or in your saved holdings.
        </State>
      )}
      {data && data.items.length > 0 && (
        <ul className="news-list">
          {data.items.map((item) => (
            <li key={`${item.symbol}-${item.link}`}>
              <a href={item.link} target="_blank" rel="noopener noreferrer">{item.headline}</a>
              <span className="news-meta">
                <Link to={`/stock/${encodeURIComponent(item.symbol)}`}>{item.symbol}</Link>
                {" · "}{item.kind === "filing" ? "Filing" : "News"} · {item.publisher} · {formatPublished(item.published_at)}
              </span>
            </li>
          ))}
        </ul>
      )}
      <p className="news-note">{SOURCE_NOTE}</p>
    </section>
  );
}
