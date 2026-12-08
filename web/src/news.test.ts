import { describe, expect, it } from "vitest";
import { formatPublished, inTurn } from "./news";

describe("inTurn", () => {
  it("runs one job at a time, in order", async () => {
    const log: string[] = [];
    let running = 0;
    const job = async (symbol: string) => {
      running += 1;
      expect(running).toBe(1);
      log.push(symbol);
      await Promise.resolve();
      running -= 1;
    };
    await inTurn(["A", "B", "C"], job, new AbortController().signal);
    expect(log).toEqual(["A", "B", "C"]);
  });

  it("keeps going after a failure and counts it", async () => {
    const seen: string[] = [];
    let refreshed = 0;
    const failed = await inTurn(
      ["A", "B", "C"],
      async (symbol) => {
        seen.push(symbol);
        if (symbol === "B") throw new Error("down");
      },
      new AbortController().signal,
      () => (refreshed += 1),
    );
    expect(failed).toBe(1);
    expect(seen).toEqual(["A", "B", "C"]);
    expect(refreshed).toBe(3);
  });

  it("stops when the page is left", async () => {
    const controller = new AbortController();
    const seen: string[] = [];
    await inTurn(
      ["A", "B"],
      async (symbol) => {
        seen.push(symbol);
        controller.abort();
      },
      controller.signal,
    );
    expect(seen).toEqual(["A"]);
  });
});

describe("formatPublished", () => {
  it("shows the day", () => {
    expect(formatPublished("2026-12-08T01:30:00Z")).toBe("8 Dec 2026");
  });
});
