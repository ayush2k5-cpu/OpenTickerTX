import { useContext, useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import {
  became,
  fall,
  historyIsShort,
  LINES,
  refusalText,
  runBacktest,
  swapRows,
  versusAverage,
  type BacktestReply,
  type BacktestResult,
} from "./backtest";
import BacktestChart from "./BacktestChart";
import { formatDay } from "./format";
import HistoryDownload from "./HistoryDownload";
import { plain } from "./numbers";
import { RefreshContext } from "./refresh";
import type { ScreenDefinition, ScreenField } from "./screener";
import { State, Tile } from "./ui";

const SHOWN_SYMBOLS = 8;

const WARNINGS = [
  "Companies that left the market or an index are missing, so results look better than real life.",
  "ETFs and other funds are left out.",
  "Dividends are not counted.",
  "A cost of 0.25% on every buy and sell is counted. Tax on profit is not.",
  "A company that splits into two businesses (a demerger) can look like a sudden crash.",
  "Past results do not promise future results.",
  "Not investment advice. Not SEBI registered.",
];

/** Mount with a key made from the filters and universe, so a change drops the old result and request. */
export default function BacktestPanel({
  definition,
  fields,
  unfinished,
}: {
  definition: ScreenDefinition;
  fields: ScreenField[];
  unfinished: number;
}) {
  const { status } = useContext(RefreshContext);
  const [reply, setReply] = useState<BacktestReply | null>(null);
  const [running, setRunning] = useState(false);
  const [failed, setFailed] = useState(false);
  const request = useRef<AbortController | null>(null);

  useEffect(() => () => request.current?.abort(), []);

  async function run() {
    const controller = new AbortController();
    request.current = controller;
    setRunning(true);
    setFailed(false);
    setReply(null);
    try {
      const next = await runBacktest(definition, controller.signal);
      if (!controller.signal.aborted) setReply(next);
    } catch {
      if (!controller.signal.aborted) setFailed(true);
    } finally {
      if (!controller.signal.aborted) setRunning(false);
    }
  }

  const refusal = reply && "refusal" in reply ? reply.refusal : null;
  const result = reply && "result" in reply ? reply.result : null;
  const offerHistory =
    refusal?.code === "short_history" ||
    (result !== null && status !== null && historyIsShort(status.history_start, new Date()));

  return (
    <section className="backtest" aria-label="Backtest">
      <div className="backtest-start">
        <button className="btn btn-primary" type="button" disabled={running} onClick={() => void run()}>
          Backtest this screen
        </button>
        <p className="muted">
          See how buying every match, and swapping once a month, would have gone. No real money.
        </p>
      </div>
      {unfinished > 0 && (
        <p className="muted">
          {unfinished === 1 ? "1 unfinished filter is" : `${unfinished} unfinished filters are`} left out of the test.
        </p>
      )}
      {running && <State kind="loading">Replaying past prices. This can take up to half a minute…</State>}
      {failed && (
        <State kind="error">Could not run the backtest. Check that the app is running, then try again.</State>
      )}
      {refusal && <State kind="error">{refusalText(refusal, fields)}</State>}
      {reply && "busy" in reply && <State kind="error">{reply.busy}</State>}
      {result && <Result result={result} />}
      {offerHistory && <HistoryDownload />}
    </section>
  );
}

function Result({ result }: { result: BacktestResult }) {
  const { summary } = result;
  return (
    <>
      <div className="backtest-top">
        <Tile tone="deep" className="backtest-hero">
          <h2 className="tile-head">₹100 following your rule became</h2>
          <p className="backtest-number">{became(summary.screen.total_gain_pct)}</p>
          <p>{versusAverage(summary)}</p>
          <p>
            Beat the average stock in <strong>{summary.months_beat_average}</strong> of{" "}
            <strong>{summary.months_total}</strong> months. Usually held{" "}
            <strong>{plain(summary.median_held)}</strong> {summary.median_held === 1 ? "stock" : "stocks"}.
          </p>
          <p>
            {formatDay(result.start)} to {formatDay(result.end)}
          </p>
        </Tile>
        <div className="backtest-compare">
          <div className="table-wrap">
            <table className="data-table" aria-label="Backtest comparison">
              <thead>
                <tr>
                  <th scope="col">Line</th>
                  <th scope="col">₹100 became</th>
                  <th scope="col">Worst fall</th>
                </tr>
              </thead>
              <tbody>
                {LINES.map(({ key, label }) => (
                  <tr key={key}>
                    <th scope="row">{label}</th>
                    <td>{became(summary[key].total_gain_pct)}</td>
                    <td>{fall(summary[key].worst_fall_pct)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="muted">
            Average stock means buying every stock the test could pick, with no rule. Worst fall is the biggest
            drop from an earlier high.
          </p>
          <p className="muted">
            Swaps happen once a month, at the next trading day's close, in equal amounts. Stocks trading under
            ₹1 crore a day are skipped.
          </p>
        </div>
      </div>

      <section className="backtest-warnings" aria-label="What this test leaves out">
        <h2>What this test leaves out</h2>
        <ul>
          {WARNINGS.map((warning) => (
            <li key={warning}>{warning}</li>
          ))}
          {result.etf_unchecked > 0 && (
            <li>
              {plain(result.etf_unchecked)} symbols are not yet checked for ETFs, so some may be ETFs. Run a data
              update to check them.
            </li>
          )}
        </ul>
      </section>

      <BacktestChart result={result} />

      <details className="backtest-months">
        <summary>Month by month: what was bought</summary>
        <div className="table-wrap">
          <table className="data-table" aria-label="Backtest month by month">
            <thead>
              <tr>
                <th scope="col">Date</th>
                {LINES.map(({ key, label }) => (
                  <th key={key} scope="col">{label}</th>
                ))}
                <th scope="col">Stocks bought</th>
              </tr>
            </thead>
            <tbody>
              {swapRows(result).map((row) => (
                <tr key={row.date}>
                  <th scope="row">{formatDay(row.date)}</th>
                  {LINES.map(({ key }) => (
                    <td key={key}>₹{plain(Math.round(row.values[key]))}</td>
                  ))}
                  <td>
                    <Bought symbols={row.symbols} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </>
  );
}

function Bought({ symbols }: { symbols: string[] | null }) {
  if (symbols === null) return <span className="muted">Latest prices</span>;
  if (symbols.length === 0) return <span className="muted">None: held as cash</span>;
  const extra = symbols.length - SHOWN_SYMBOLS;
  return (
    <>
      <strong>{plain(symbols.length)}</strong>:{" "}
      {symbols.slice(0, SHOWN_SYMBOLS).map((symbol, i) => (
        <span key={symbol}>
          {i > 0 && ", "}
          <Link to={`/stock/${encodeURIComponent(symbol)}`}>{symbol}</Link>
        </span>
      ))}
      {extra > 0 && ` and ${plain(extra)} more`}
    </>
  );
}
