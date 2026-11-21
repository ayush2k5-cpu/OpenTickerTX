import { useEffect, useState } from "react";
import { Link } from "react-router";
import { QuoteLabel } from "../QuoteLabel";
import {
  loadWatchlist,
  removeFromWatchlist,
  saveWatchlistOrder,
  type WatchlistRow,
} from "../watchlist";

const columns = [
  { field: "symbol", label: "Symbol" },
  { field: "name", label: "Company" },
  { field: "price", label: "Price" },
  { field: "change_pct", label: "Day change" },
  { field: "position_52w_pct", label: "52-week position" },
] as const;
type Field = (typeof columns)[number]["field"];
type Sort = { field: Field; ascending: boolean };

const currency = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" });
const changePercent = new Intl.NumberFormat("en-IN", {
  style: "percent",
  maximumFractionDigits: 2,
  signDisplay: "exceptZero",
});
const rangePercent = new Intl.NumberFormat("en-IN", { style: "percent", maximumFractionDigits: 1 });

function sortValue(row: WatchlistRow, field: Field) {
  return field === "price" || field === "change_pct" ? row.quote?.[field] : row[field];
}

function compareRows(a: WatchlistRow, b: WatchlistRow, sort: Sort) {
  const left = sortValue(a, sort.field);
  const right = sortValue(b, sort.field);
  if (left == null) return right == null ? 0 : 1;
  if (right == null) return -1;
  const comparison = typeof left === "number" && typeof right === "number"
    ? left - right
    : String(left).localeCompare(String(right));
  return sort.ascending ? comparison : -comparison;
}

export default function Watchlist() {
  const [rows, setRows] = useState<WatchlistRow[] | null>(null);
  const [sort, setSort] = useState<Sort | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    loadWatchlist(controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) setRows(data);
      })
      .catch(() => {
        if (!controller.signal.aborted) setError("Watchlist is unavailable.");
      });
    return () => controller.abort();
  }, []);

  async function save(nextRows: WatchlistRow[], change: () => Promise<void>) {
    setSaving(true);
    setError(null);
    try {
      await change();
      setRows(nextRows);
    } catch {
      setError("Could not update the watchlist.");
    } finally {
      setSaving(false);
    }
  }

  function move(index: number, offset: number) {
    if (!rows) return;
    const nextRows = [...rows];
    const [row] = nextRows.splice(index, 1);
    nextRows.splice(index + offset, 0, row);
    void save(nextRows, () => saveWatchlistOrder(nextRows.map(({ symbol }) => symbol)));
  }

  const visibleRows = rows && sort ? [...rows].sort((a, b) => compareRows(a, b, sort)) : rows ?? [];

  return (
    <section className="watchlist-page">
      <h1>Watchlist</h1>
      {error && <p role="alert">{error}</p>}
      {!rows && !error && <p role="status">Loading watchlist…</p>}
      {rows?.length === 0 && <p className="muted">Search for a stock to add it from its stock page.</p>}
      {rows && visibleRows && visibleRows.length > 0 && (
        <>
          {sort && (
            <button className="watchlist-button" type="button" onClick={() => setSort(null)}>
              Show saved order
            </button>
          )}
          <div className="watchlist-panel">
            <table className="watchlist-table" aria-label="Watched stocks">
              <thead>
                <tr>
                  {columns.map(({ field, label }) => (
                    <th
                      key={field}
                      scope="col"
                      aria-sort={sort?.field === field ? (sort.ascending ? "ascending" : "descending") : undefined}
                    >
                      <button
                        className="watchlist-button"
                        type="button"
                        onClick={() => setSort({ field, ascending: sort?.field !== field || !sort.ascending })}
                      >
                        {label}
                        {sort?.field === field && <span aria-hidden="true"> {sort.ascending ? "↑" : "↓"}</span>}
                      </button>
                    </th>
                  ))}
                  <th scope="col">Actions</th>
                </tr>
              </thead>
              <tbody>
                {visibleRows.map((row, index) => {
                  const quote = row.quote;
                  const change = quote?.change_pct;
                  return (
                    <tr key={row.symbol}>
                      <th scope="row"><Link to={`/stock/${encodeURIComponent(row.symbol)}`}>{row.symbol}</Link></th>
                      <td>{row.name ?? "—"}</td>
                      <td>
                        {quote?.price == null ? "—" : currency.format(quote.price)}
                        {quote?.price != null && <div className="muted"><QuoteLabel quote={quote} /></div>}
                      </td>
                      <td className={change ? (change > 0 ? "stock-up" : "stock-down") : undefined}>
                        {change == null ? "—" : changePercent.format(change / 100)}
                      </td>
                      <td>{row.position_52w_pct == null ? "—" : rangePercent.format(row.position_52w_pct / 100)}</td>
                      <td>
                        <div className="watchlist-actions">
                          {!sort && (
                            <>
                              <button
                                className="watchlist-button"
                                type="button"
                                aria-label={`Move ${row.symbol} up`}
                                disabled={saving || index === 0}
                                onClick={() => move(index, -1)}
                              >
                                ↑
                              </button>
                              <button
                                className="watchlist-button"
                                type="button"
                                aria-label={`Move ${row.symbol} down`}
                                disabled={saving || index === visibleRows.length - 1}
                                onClick={() => move(index, 1)}
                              >
                                ↓
                              </button>
                            </>
                          )}
                          <button
                            className="watchlist-button"
                            type="button"
                            aria-label={`Remove ${row.symbol}`}
                            disabled={saving}
                            onClick={() => void save(
                              rows.filter(({ symbol }) => symbol !== row.symbol),
                              () => removeFromWatchlist(row.symbol),
                            )}
                          >
                            Remove
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}
