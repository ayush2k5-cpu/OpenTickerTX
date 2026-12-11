import { Link } from "react-router";
import type { ZerodhaState } from "../portfolio";
import { disconnectZerodha, zerodhaNotice } from "../zerodha";
import type { Save } from "./Portfolio";

export default function ZerodhaConnect({ state, disabled, save }: {
  state: ZerodhaState;
  disabled: boolean;
  save: Save;
}) {
  const notice = zerodhaNotice(state, new URLSearchParams(window.location.search).get("zerodha"));
  const linked = state === "live" || state === "unavailable";
  return (
    <div className="portfolio-actions">
      {notice && <p role="status">{notice}</p>}
      {state === "no_key" && <Link to="/settings">Link Zerodha with your own API key</Link>}
      {(state === "off" || state === "expired") && <a className="btn" href="/api/zerodha/login">Connect Zerodha</a>}
      {linked && (
        <button
          className="btn"
          type="button"
          disabled={disabled}
          onClick={() => void save("zerodha", "Disconnected Zerodha.", disconnectZerodha)}
        >
          Disconnect Zerodha
        </button>
      )}
    </div>
  );
}
