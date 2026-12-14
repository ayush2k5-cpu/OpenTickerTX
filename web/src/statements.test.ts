import { describe, expect, it } from "vitest";
import { DASH, formatStatement } from "./statements";

describe("formatStatement", () => {
  it("shows crore with Indian grouping", () => {
    expect(formatStatement(1.2345e11, "crore")).toBe("12,345");
    expect(formatStatement(2.55e7, "crore")).toBe("2.55");
  });
  it("shows EPS in rupees", () => {
    expect(formatStatement(12.5, "rupee")).toBe("12.5");
  });
  it("shows a dash for missing, a real zero as 0", () => {
    expect(formatStatement(null, "crore")).toBe(DASH);
    expect(formatStatement(undefined, "rupee")).toBe(DASH);
    expect(formatStatement(0, "crore")).toBe("0");
  });
});
