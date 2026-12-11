import { useEffect, useState } from "react";
import {
  formatPublished,
  loadStockNews,
  SOURCE_NOTE,
  type Headline,
  type StockNewsResponse,
} from "../news";
import { State } from "../ui";
import "./news.css";

function List({ title, items, empty, failed }: { title: string; items: Headline[]; empty: string; failed: boolean }) {
  return (
    <div>
      <h3>{title}</h3>
      {failed && <State kind="error">Could not read {title} just now. Showing what was saved.</State>}
      {items.length === 0 ? (
        !failed && <State kind="empty">{empty}</State>
      ) : (
        <ul className="news-list">
          {items.map((item) => (
            <li key={item.link}>
              <a href={item.link} target="_blank" rel="noopener noreferrer">{item.headline}</a>
              <span className="news-meta">{item.publisher} · {formatPublished(item.published_at)}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export default function StockNews({ symbol }: { symbol: string }) {
  const [data, setData] = useState<StockNewsResponse | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    setData(null);
    setFailed(false);
    loadStockNews(symbol, controller.signal)
      .then(setData)
      .catch((error) => {
        if (!controller.signal.aborted) setFailed(true);
        void error;
      });
    return () => controller.abort();
  }, [symbol]);

  return (
    <section className="news-block" aria-labelledby="stock-news-title">
      <h2 id="stock-news-title">Filings and news</h2>
      {failed && <State kind="error">Could not load filings and news. Try again later.</State>}
      {!data && !failed && <State kind="loading">Loading filings and news…</State>}
      {data && (
        <>
          <List
            title="Filings"
            items={data.filings}
            empty="No NSE filings saved for this stock yet."
            failed={data.filings_failed}
          />
          {data.news_note ? (
            <div>
              <h3>News</h3>
              <State kind="empty">{data.news_note}</State>
            </div>
          ) : (
            <List title="News" items={data.news} empty="No news found for this stock." failed={data.news_failed} />
          )}
          <p className="news-note">{SOURCE_NOTE}</p>
        </>
      )}
    </section>
  );
}
