import { afterEach, describe, expect, it, vi } from "vitest";
import {
  addHolding,
  applyHoldingAdjustment,
  commitPortfolioImport,
  deleteHolding,
  deletePortfolio,
  editHolding,
  holdingAccount,
  holdingAmounts,
  importCommit,
  importFileError,
  loadPortfolio,
  previewPortfolioImport,
  type ImportPreview,
} from "./portfolio";

const preview: ImportPreview = {
  format: "zerodha",
  needs_mapping: false,
  columns: ["Symbol", "ISIN"],
  as_of: "2026-12-02",
  lines: [{ symbol: "INFY", quantity: 15, average_price: 1450, change: "added" }],
  removed: ["TCS"],
  funds: null,
  removed_funds: [],
  not_imported: [{ label: "ABC-X", reason: "Unknown symbol" }],
};

afterEach(() => vi.unstubAllGlobals());

describe("holding inputs", () => {
  it("accepts a trimmed account within the length limit", () => {
    expect(holdingAccount("  Zerodha ")).toBe("Zerodha");
    expect(holdingAccount("x".repeat(40))).toBe("x".repeat(40));
    expect(holdingAccount("x".repeat(41))).toBeNull();
    expect(holdingAccount("  ")).toBeNull();
  });

  it("accepts fractional positive amounts and rejects missing or invalid ones", () => {
    expect(holdingAmounts("1.25", "99.50")).toEqual({ quantity: 1.25, average_price: 99.5 });
    for (const invalid of ["", " ", "0", "-1", "Infinity", "2abc"]) {
      expect(holdingAmounts(invalid, "1")).toBeNull();
      expect(holdingAmounts("1", invalid)).toBeNull();
    }
  });
});

describe("portfolio import", () => {
  it("accepts CSV and XLSX up to the file size limit", () => {
    expect(importFileError({ name: "holdings.CSV", size: 2 * 1024 * 1024 })).toBeNull();
    expect(importFileError({ name: "holdings.xlsx", size: 10 })).toBeNull();
    expect(importFileError({ name: "holdings.xls", size: 10 })).toMatch(/CSV or XLSX/);
    expect(importFileError({ name: "holdings.csv", size: 2 * 1024 * 1024 + 1 })).toMatch(/2 MB/);
  });

  it("commits only accepted lines with their date and account", () => {
    expect(importCommit("Zerodha", preview)).toEqual({
      account: "Zerodha",
      as_of: "2026-12-02",
      lines: [{ symbol: "INFY", quantity: 15, average_price: 1450 }],
    });
    expect(importCommit("Zerodha", { ...preview, as_of: null })?.as_of).toBeNull();
    expect(importCommit("Zerodha", { ...preview, needs_mapping: true })).toBeNull();
    expect(importCommit("Zerodha", { ...preview, lines: [] })).toBeNull();
  });

  it("uploads the file as the raw body and sends the account and mapping in the query", async () => {
    const fetch = vi.fn<typeof globalThis.fetch>().mockImplementation(async () => Response.json(preview));
    vi.stubGlobal("fetch", fetch);
    const file = new File(["Stock,Units,Average price"], "holdings & funds.csv");
    await expect(previewPortfolioImport(file, "Home + work")).resolves.toEqual(preview);
    await previewPortfolioImport(file, "Home + work", {
      symbol_column: "Stock", quantity_column: "Units", average_column: "Average price",
    });

    const requests = fetch.mock.calls.map(([path, options]) => ({
      url: new URL(String(path), "http://localhost"),
      options,
    }));
    for (const { url, options } of requests) {
      expect(url.pathname).toBe("/api/portfolio/import/preview");
      expect(url.searchParams.get("filename")).toBe(file.name);
      expect(url.searchParams.get("account")).toBe("Home + work");
      expect(options?.method).toBe("POST");
      expect(options?.body).toBe(file);
    }
    expect(requests[0].url.searchParams.has("symbol_column")).toBe(false);
    expect(Object.fromEntries(requests[1].url.searchParams)).toMatchObject({
      symbol_column: "Stock", quantity_column: "Units", average_column: "Average price",
    });
  });

  it("preserves plain server errors from an unreadable file", async () => {
    const fetch = vi.fn<typeof globalThis.fetch>()
      .mockResolvedValueOnce(new Response("Missing header row", { status: 422 }))
      .mockResolvedValueOnce(Response.json({ detail: "Unsupported file" }, { status: 422 }));
    vi.stubGlobal("fetch", fetch);
    const file = new File([], "holdings.csv");
    await expect(previewPortfolioImport(file, "Home")).rejects.toThrow("Missing header row");
    await expect(previewPortfolioImport(file, "Home")).rejects.toThrow("Unsupported file");
  });
});

describe("portfolio client", () => {
  it("loads the portfolio with a cancellation signal", async () => {
    const data = {
      totals: { invested: 0, value: 0, gain: 0, gain_pct: 0, day_change: 0, day_change_pct: 0, unpriced: 0, funds_without_day_change: 0 },
      rows: [],
      funds: [],
      accounts: [],
    };
    const fetch = vi.fn<typeof globalThis.fetch>().mockResolvedValue(Response.json(data));
    vi.stubGlobal("fetch", fetch);
    const { signal } = new AbortController();
    await expect(loadPortfolio(signal)).resolves.toEqual(data);
    expect(fetch).toHaveBeenCalledWith("/api/portfolio", { signal });
  });

  it("uses the specified methods and request bodies for changes", async () => {
    const fetch = vi.fn<typeof globalThis.fetch>().mockImplementation(async () => new Response(null, { status: 204 }));
    fetch.mockResolvedValueOnce(new Response(null, { status: 201 }));
    vi.stubGlobal("fetch", fetch);
    const amounts = { quantity: 15, average_price: 1450 };
    const holding = { account: "Zerodha", symbol: "INFY", ...amounts };
    const commit = importCommit("Zerodha", preview)!;
    await addHolding(holding);
    await editHolding(1, amounts);
    await applyHoldingAdjustment(1);
    await deleteHolding(1);
    await deletePortfolio();
    await commitPortfolioImport(commit);

    const json = (method: string, body: unknown) => ({
      method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    expect(fetch.mock.calls).toEqual([
      ["/api/portfolio/holdings", json("POST", holding)],
      ["/api/portfolio/holdings/1", json("PUT", amounts)],
      ["/api/portfolio/holdings/1/apply-adjustment", { method: "POST" }],
      ["/api/portfolio/holdings/1", { method: "DELETE" }],
      ["/api/portfolio", { method: "DELETE" }],
      ["/api/portfolio/import/commit", json("POST", commit)],
    ]);
  });
});
