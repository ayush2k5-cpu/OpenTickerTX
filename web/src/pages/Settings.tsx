import HistoryDownload from "../HistoryDownload";
import UniverseSettings from "../UniverseSettings";

export default function Settings() {
  return (
    <div className="settings-page">
      <header className="page-head"><h1>Settings</h1></header>
      <HistoryDownload />
      <UniverseSettings />
    </div>
  );
}
