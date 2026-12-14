import { useEffect, useState } from "react";
import {
  DASH,
  formatStatement,
  loadStatements,
  STATEMENT_GROUPS,
  STATEMENTS_NOTE,
  type Basis,
  type StatementsResponse,
} from "../statements";
import { State } from "../ui";
import "./statements.css";

const periodLabel = new Intl.DateTimeFormat("en-IN", { month: "short", year: "numeric", timeZone: "UTC" });

export default function StockStatements({ symbol }: { symbol: string }) {
  const [data, setData] = useState<StatementsResponse | null>(null);
  const [failed, setFailed] = useState(false);
  const [basis, setBasis] = useState<Basis>("yearly");

  useEffect(() => {
    const controller = new AbortController();
    setData(null);
    setFailed(false);
    loadStatements(symbol, controller.signal)
      .then(setData)
      .catch(() => {
        if (!controller.signal.aborted) setFailed(true);
      });
    return () => controller.abort();
  }, [symbol]);

  const periods = data ? data[basis] : [];
  const currency = data?.financial_currency;

  return (
    <section className="statements-block" aria-labelledby="stock-statements-title">
      <h2 id="stock-statements-title" className="section-head">Financial statements</h2>
      {failed && <State kind="error">Could not load statements. Try again later.</State>}
      {!data && !failed && <State kind="loading">Loading statements…</State>}
      {data && (
        <>
          <div className="statements-switch" role="group" aria-label="Statement period">
            {(["yearly", "quarterly"] as const).map((value) => (
              <button
                key={value}
                type="button"
                className="btn"
                aria-pressed={basis === value}
                onClick={() => setBasis(value)}
              >
                {value === "yearly" ? "Yearly" : "Quarterly"}
              </button>
            ))}
          </div>
          {periods.length === 0 ? (
            <p className="muted">No {basis} statement lines for this stock. They cover Nifty 500 companies only.</p>
          ) : (
            <div className="table-wrap">
              <table className="data-table statements-table">
                <thead>
                  <tr>
                    <th scope="col">Line</th>
                    {periods.map((p) => (
                      <th key={p.period_end} scope="col">
                        <time dateTime={p.period_end}>{periodLabel.format(new Date(p.period_end))}</time>
                      </th>
                    ))}
                  </tr>
                </thead>
                {STATEMENT_GROUPS.map((group) => (
                  <tbody key={group.label}>
                    <tr className="statements-group">
                      <th scope="colgroup" colSpan={periods.length + 1}>{group.label}</th>
                    </tr>
                    {group.lines.map((line) => (
                      <tr key={line.key}>
                        <th scope="row">{line.label}</th>
                        {periods.map((p) => {
                          const text = formatStatement(p[line.key], line.format);
                          return (
                            <td key={p.period_end} aria-label={text === DASH ? "Not available" : undefined}>
                              {text}
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                ))}
              </table>
            </div>
          )}
          <p className="muted">{STATEMENTS_NOTE}</p>
          {currency && currency !== "INR" && (
            <p className="muted">Results are reported in {currency}, not rupees; amounts are not converted.</p>
          )}
        </>
      )}
    </section>
  );
}
