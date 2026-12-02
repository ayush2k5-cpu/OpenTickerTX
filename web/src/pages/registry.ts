import type { ComponentType } from "react";
import Market from "./Market";
import Portfolio from "./Portfolio";
import Screener from "./Screener";
import Settings from "./Settings";
import Stock from "./Stock";
import Watchlist from "./Watchlist";

export type PageEntry = {
  path: string;
  component: ComponentType;
  // Pages with a nav label appear in the top bar; the rest are reachable by link only.
  navLabel?: string;
};

// One line per page; a new page adds a file under pages/ and an entry here.
export const PAGES: PageEntry[] = [
  { path: "/", component: Market, navLabel: "Market" },
  { path: "/screener", component: Screener, navLabel: "Screener" },
  { path: "/watchlist", component: Watchlist, navLabel: "Watchlist" },
  { path: "/portfolio", component: Portfolio, navLabel: "Portfolio" },
  { path: "/settings", component: Settings, navLabel: "Settings" },
  { path: "/stock/:symbol", component: Stock },
];
