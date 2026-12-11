import { afterEach, describe, expect, it, vi } from "vitest";
import {
  addFund,
  deleteFund,
  editFund,
  fundSearchText,
  searchFunds,
  watchFundSearch,
  type FundMatch,
  type SearchState,
} from "./funds";
import { importCommit, type ImportPreview } from "./portfolio";

afterEach(() => vi.unstubAllGlobals());

const match = (name: string): FundMatch => ({ isin: "INF000000001", name, nav: 10, nav_date: "2026-12-04" });

describe("fund search", () => {
  it("waits for three characters", () => {
    expect(fundSearchText("ab")).toBeNull();
    expect(fundSearchText("  a b ")).toBeNull();
    expect(fundSearchText(" large  cap ")).toBe("large cap");
  });

  it("does not ask the server for short text", () => {
    const search = vi.fn();
    const states: SearchState[] = [];
    watchFundSearch("ab", (state) => states.push(state), search);
    expect(search).not.toHaveBeenCalled();
    expect(states).toEqual([{ kind: "idle" }]);
  });

  it("ignores an older answer that arrives after a newer search", async () => {
    const answers: ((matches: FundMatch[]) => void)[] = [];
    const search = vi.fn(() => new Promise<FundMatch[]>((resolve) => answers.push(resolve)));
    const states: SearchState[] = [];
    const onState = (state: SearchState) => states.push(state);

    const cancelOld = watchFundSearch("larg", onState, search);
    cancelOld();
    watchFundSearch("large", onState, search);
    answers[1]([match("Large Fund")]);
    await Promise.resolve();
    answers[0]([match("Stale Fund")]);
    await Promise.resolve();

    expect(states).toEqual([
      { kind: "loading" },
      { kind: "loading" },
      { kind: "done", matches: [match("Large Fund")] },
    ]);
    expect((search.mock.calls[0] as unknown[])[1]).toHaveProperty("aborted", true);
  });

  it("reports a failed search", async () => {
    const states: SearchState[] = [];
    watchFundSearch("large", (state) => states.push(state), async () => {
      throw new Error("AMFI is down");
    });
    await Promise.resolve();
    await Promise.resolve();
    expect(states.at(-1)).toEqual({ kind: "error", message: "AMFI is down" });
  });

  it("sends the text as a query with a cancellation signal", async () => {
    const fetch = vi.fn<typeof globalThis.fetch>().mockResolvedValue(Response.json([]));
    vi.stubGlobal("fetch", fetch);
    const { signal } = new AbortController();
    await searchFunds("large & cap", signal);
    expect(fetch).toHaveBeenCalledWith("/api/portfolio/funds/search?q=large+%26+cap", { signal });
  });
});

describe("fund changes", () => {
  it("uses the specified methods and bodies", async () => {
    const fetch = vi.fn<typeof globalThis.fetch>().mockImplementation(async () => new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetch);
    const amounts = { quantity: 12.5, average_price: 100 };
    const fund = { account: "Zerodha", isin: "INF000000001", ...amounts };
    await addFund(fund);
    await editFund(3, amounts);
    await deleteFund(3);

    const json = (method: string, body: unknown) => ({
      method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    expect(fetch.mock.calls).toEqual([
      ["/api/portfolio/funds", json("POST", fund)],
      ["/api/portfolio/funds/3", json("PUT", amounts)],
      ["/api/portfolio/funds/3", { method: "DELETE" }],
    ]);
  });

  it("turns a server error into its message", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ detail: "Fund not found" }, { status: 404 })));
    await expect(addFund({ account: "Z", isin: "X", quantity: 1, average_price: 1 })).rejects.toThrow("Fund not found");
  });
});

describe("import with funds", () => {
  const base: ImportPreview = {
    format: "zerodha",
    needs_mapping: false,
    columns: [],
    as_of: "2026-12-02",
    lines: [],
    removed: [],
    funds: [{ isin: "INF000000001", name: "Example Fund", quantity: 4, average_price: 10, change: "added" }],
    removed_funds: [],
    not_imported: [],
  };

  it("commits a funds-only file with the fund lines", () => {
    expect(importCommit("Zerodha", base)).toEqual({
      account: "Zerodha",
      as_of: "2026-12-02",
      lines: [],
      funds: [{ isin: "INF000000001", quantity: 4, average_price: 10 }],
    });
  });

  it("has nothing to save without shares or funds, and leaves funds out when the file has none", () => {
    expect(importCommit("Zerodha", { ...base, funds: [] })).toBeNull();
    expect(importCommit("Zerodha", { ...base, funds: null })).toBeNull();
    const withShare = { ...base, funds: null, lines: [{ symbol: "A", quantity: 1, average_price: 1, change: "added" as const }] };
    expect(JSON.parse(JSON.stringify(importCommit("Zerodha", withShare)))).not.toHaveProperty("funds");
  });
});
