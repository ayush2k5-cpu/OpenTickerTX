import { describe, expect, it } from "vitest";
import { redirectAddress, zerodhaNotice } from "./zerodha";

describe("zerodhaNotice", () => {
  it("says nothing before a connection", () => {
    expect(zerodhaNotice("no_key", null)).toBe("");
    expect(zerodhaNotice("off", "connected")).toBe("");
  });

  it("explains each linked state", () => {
    expect(zerodhaNotice("live", null)).toContain("Nothing from Zerodha is saved");
    expect(zerodhaNotice("expired", null)).toContain("Connect again");
    expect(zerodhaNotice("unavailable", null)).toContain("saved holdings");
    expect(zerodhaNotice("off", "failed")).toContain("did not accept");
  });
});

describe("redirectAddress", () => {
  it("uses the loopback number and the app's port", () => {
    expect(redirectAddress("8000")).toBe("http://127.0.0.1:8000/api/zerodha/callback");
  });
});
