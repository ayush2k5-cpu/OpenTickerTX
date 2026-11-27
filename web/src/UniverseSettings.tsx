import { useEffect, useState } from "react";
import { State, Tile } from "./ui";

type FetchUniverses = "unset" | "on" | "off";
type Settings = { fetch_universes: FetchUniverses; load_error?: string };

async function readSettings(response: Response): Promise<Settings> {
  if (!response.ok) throw new Error();
  return response.json();
}

export default function UniverseSettings({ prompt = false }: { prompt?: boolean }) {
  const [choice, setChoice] = useState<FetchUniverses | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/settings", { signal: controller.signal })
      .then(readSettings)
      .then((settings) => setChoice(settings.fetch_universes))
      .catch(() => {
        if (!controller.signal.aborted) setError("Could not load settings.");
      });
    return () => controller.abort();
  }, []);

  async function save(value: "on" | "off") {
    setSaving(true);
    setError(null);
    try {
      const settings = await readSettings(await fetch("/api/settings", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ fetch_universes: value }),
      }));
      setChoice(settings.fetch_universes);
      setError(settings.load_error ?? null);
    } catch {
      setError("Could not save settings. Try again.");
    } finally {
      setSaving(false);
    }
  }

  if (prompt && choice !== "unset") {
    return error && choice !== null ? <State kind="error">{error}</State> : null;
  }

  return (
    <Tile tone="well" className="universe-settings">
      <h2>Automatic Nifty index list downloads</h2>
      <p id="nifty-fetch-terms">
        The Nifty Indices site terms bar automated fetching without written consent.{" "}
        <a href="https://www.niftyindices.com/terms-of-use">Read the Nifty Indices terms</a>.
      </p>
      {prompt ? (
        <div className="universe-settings-actions">
          <button className="btn btn-primary" type="button" disabled={saving} onClick={() => void save("on")}>
            Turn on
          </button>
          <button className="btn" type="button" disabled={saving} onClick={() => void save("off")}>
            Not now
          </button>
        </div>
      ) : (
        <>
          <button
            className="btn"
            type="button"
            role="switch"
            aria-label="Automatic Nifty index list downloads"
            aria-describedby="nifty-fetch-terms"
            aria-checked={choice === "on"}
            disabled={choice === null || saving}
            onClick={() => void save(choice === "on" ? "off" : "on")}
          >
            {choice === "on" ? "On" : "Off"}
          </button>
          <p>
            To load lists manually, leave downloads off and put <code>ind_nifty50list.csv</code>,{" "}
            <code>ind_nifty100list.csv</code>, or <code>ind_nifty500list.csv</code> in your data folder.
            Restart the app or run <code>opentickertx update</code>.
          </p>
        </>
      )}
      {saving && <State kind="loading">{prompt ? "Saving your choice…" : "Updating settings…"}</State>}
      {error && <State kind="error">{error}</State>}
    </Tile>
  );
}
