import { useContext, useState } from "react";
import { historyIsShort } from "./backtest";
import { formatDay } from "./format";
import { RefreshContext, startHistoryDownload } from "./refresh";
import { State, Tile } from "./ui";

const YEARS = 5;

export default function HistoryDownload() {
  const { status, report } = useContext(RefreshContext);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function start() {
    setStarting(true);
    setError(null);
    try {
      const reply = await startHistoryDownload(YEARS);
      report(reply);
      if (!reply.started) setError("Another update is running. Try again when it finishes.");
    } catch {
      setError("Could not start the download. Check that the app is running, then try again.");
    } finally {
      setStarting(false);
    }
  }

  const running = status?.state === "running";
  const downloading = running && status?.kind === "history";
  const finishing = running && (status?.kind === "funds" || status?.kind === "gaps");
  const short = status ? historyIsShort(status.history_start, new Date()) : false;

  return (
    <Tile tone="well" className="history-download">
      <h2>Price history</h2>
      {!status && <State kind="loading">Checking your price history…</State>}
      {status && (
        <p>
          {status.history_start
            ? `Your prices go back to ${formatDay(status.history_start)}.`
            : "No price history yet."}
        </p>
      )}
      {downloading && status && (
        <>
          <progress max={status.done + status.remaining || 1} value={status.done} aria-label="Download progress" />
          <p role="status">
            Downloading older history: {status.done} of {status.done + status.remaining} steps
            {status.errors ? `, ${status.errors} failed` : ""}. Keep the app open.
          </p>
        </>
      )}
      {finishing && status && (
        <p role="status">
          {status.kind === "gaps" ? "Filling missing price days" : "Checking which symbols are ETFs"}: {status.done} of {status.done + status.remaining}. Keep the app open.
        </p>
      )}
      {running && !downloading && !finishing && (
        <p role="status">Another update is running. You can download after it finishes.</p>
      )}
      {status && !running && (short || status.last_error) && (
        <>
          <button className="btn btn-primary" type="button" disabled={starting} onClick={() => void start()}>
            Download older history
          </button>
          <p className="history-note">
            Gets up to {YEARS} years of prices. Takes about 40 minutes and about 120 MB, plus about 10 minutes the first time to spot ETFs. Keep the app open. If it
            stops, press the button again: finished stocks are kept.
          </p>
        </>
      )}
      {status && !running && !short && !status.last_error && <p>You have the full five years.</p>}
      {status && !running && status.last_error && (
        <State kind="error">The last data refresh failed. Press the button to try again.</State>
      )}
      {error && <State kind="error">{error}</State>}
    </Tile>
  );
}
