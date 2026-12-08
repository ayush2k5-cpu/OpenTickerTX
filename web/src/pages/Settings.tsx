import HistoryDownload from "../HistoryDownload";
import UniverseSettings from "../UniverseSettings";
import ZerodhaSettings from "./ZerodhaSettings";

export default function Settings() {
  return (
    <div className="settings-page">
      <header className="page-head"><h1>Settings</h1></header>
      <HistoryDownload />
      <UniverseSettings />
      <ZerodhaSettings />
    </div>
  );
}
