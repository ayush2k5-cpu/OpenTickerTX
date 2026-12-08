import { useEffect, useState } from "react";
import { Link } from "react-router";
import { formatDay } from "../format";
import { EVENTS_NOTE, loadUpcomingEvents, type UpcomingEvent } from "../news";
import { State } from "../ui";
import "./news.css";

const KIND: Record<UpcomingEvent["kind"], string> = {
  dividend: "Dividend",
  bonus: "Bonus",
  split: "Split",
  other: "Other",
};

export default function UpcomingEvents() {
  const [events, setEvents] = useState<UpcomingEvent[] | null>(null);
  const [readFailed, setReadFailed] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    loadUpcomingEvents(controller.signal)
      .then((body) => {
        setEvents(body.events);
        setReadFailed(body.failed);
      })
      .catch(() => {
        if (!controller.signal.aborted) setFailed(true);
      });
    return () => controller.abort();
  }, []);

  return (
    <section className="news-block" aria-labelledby="upcoming-events-title">
      <h2 id="upcoming-events-title">Coming soon</h2>
      {failed && <State kind="error">Could not load upcoming events. Try again later.</State>}
      {!events && !failed && <State kind="loading">Loading upcoming events…</State>}
      {readFailed && <State kind="error">Could not read NSE just now. Showing what was saved.</State>}
      {events && events.length === 0 && (
        <State kind="empty">No upcoming dividends, bonuses or splits seen for your stocks.</State>
      )}
      {events && events.length > 0 && (
        <ul className="news-list">
          {events.map((event) => (
            <li key={`${event.symbol}-${event.ex_date}-${event.purpose}`}>
              <span>
                <Link to={`/stock/${encodeURIComponent(event.symbol)}`}>{event.symbol}</Link>
                {" · "}{KIND[event.kind]} · ex-date {formatDay(event.ex_date)}
              </span>
              <span className="news-meta">{event.purpose}</span>
            </li>
          ))}
        </ul>
      )}
      <p className="news-note">{EVENTS_NOTE}</p>
    </section>
  );
}
