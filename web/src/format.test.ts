import { describe, expect, it } from "vitest";
import { formatAsOf } from "./format";

describe("formatAsOf", () => {
  it("says so when the database is empty", () => {
    expect(formatAsOf(null)).toBe("No data yet");
  });

  it("formats an ISO date", () => {
    expect(formatAsOf("2026-11-19")).toBe("Data as of 19 Nov 2026");
  });
});
