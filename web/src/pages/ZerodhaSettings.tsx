import { useEffect, useState, type FormEvent } from "react";
import type { ZerodhaState } from "../portfolio";
import { State, Tile } from "../ui";
import {
  redirectAddress,
  removeZerodhaKey,
  saveZerodhaKey,
  sendRequestToken,
  zerodhaState,
} from "../zerodha";

const STATUS: Record<ZerodhaState, string> = {
  no_key: "No key saved.",
  off: "Key saved. Connect from the Portfolio page.",
  live: "Connected.",
  expired: "The login has ended. Connect again from the Portfolio page.",
  unavailable: "Connected, but Zerodha cannot be read right now.",
};

export default function ZerodhaSettings() {
  const [state, setState] = useState<ZerodhaState | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    zerodhaState().then(setState).catch((e: Error) => setError(e.message));
  }, []);

  async function run(change: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await change();
      setState(await zerodhaState());
      return true;
    } catch (e) {
      setError((e as Error).message);
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function submit(event: FormEvent<HTMLFormElement>, change: (form: FormData) => Promise<void>) {
    event.preventDefault();
    const element = event.currentTarget;
    const form = new FormData(element);
    if (await run(() => change(form))) element.reset();
  }

  const field = (form: FormData, name: string) => String(form.get(name)).trim();

  return (
    <Tile tone="well">
      <h2>Zerodha linking</h2>
      <p>
        Create your own Kite Connect app at Zerodha and set its redirect address to{" "}
        <code>{redirectAddress(window.location.port)}</code>. Your key and secret stay in a file on this computer.
      </p>
      {state && <p role="status">{STATUS[state]}</p>}
      <form onSubmit={(e) => void submit(e, (f) => saveZerodhaKey(field(f, "api_key"), field(f, "api_secret")))}>
        <fieldset className="portfolio-fields" disabled={busy}>
          <label>API key<input name="api_key" type="password" autoComplete="off" required /></label>
          <label>API secret<input name="api_secret" type="password" autoComplete="off" required /></label>
          <button className="btn btn-primary" type="submit">Save key</button>
        </fieldset>
      </form>
      {state && state !== "no_key" && (
        <>
          <details>
            <summary>Zerodha did not return you to this app?</summary>
            <p>Copy the request_token value from the address Zerodha sent you to, and paste it here.</p>
            <form onSubmit={(e) => void submit(e, (f) => sendRequestToken(field(f, "request_token")))}>
              <fieldset className="portfolio-fields" disabled={busy}>
                <label>Request token<input name="request_token" autoComplete="off" required /></label>
                <button className="btn" type="submit">Connect with this token</button>
              </fieldset>
            </form>
          </details>
          <button className="btn" type="button" disabled={busy} onClick={() => void run(removeZerodhaKey)}>
            Remove key
          </button>
        </>
      )}
      {error && <State kind="error">{error}</State>}
    </Tile>
  );
}
