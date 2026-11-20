import { describe, expect, it } from "vitest";
import { PAGES } from "./registry";

describe("page registry", () => {
  it("has the four routes with unique paths", () => {
    const paths = PAGES.map((p) => p.path);
    expect(paths).toEqual(["/", "/screener", "/watchlist", "/stock/:symbol"]);
    expect(new Set(paths).size).toBe(paths.length);
  });

  it("puts Market, Screener and Watchlist in the nav, in order", () => {
    expect(PAGES.filter((p) => p.navLabel).map((p) => p.navLabel)).toEqual([
      "Market",
      "Screener",
      "Watchlist",
    ]);
  });

  it("gives every page a component", () => {
    for (const p of PAGES) expect(typeof p.component).toBe("function");
  });
});
