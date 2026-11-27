import { describe, expect, it } from "vitest";
import {
  countShort,
  direction,
  percent,
  percentChange,
  plain,
  rupee,
  rupeeChange,
  rupeeShort,
} from "./numbers";

describe("rupee", () => {
  it("uses Indian grouping", () => {
    expect(rupee(1234567.5)).toBe("₹12,34,567.50");
  });

  it("shows a sign on changes, none at zero", () => {
    expect(rupeeChange(12.4)).toBe("+₹12.40");
    expect(rupeeChange(-3.1)).toBe("-₹3.10");
    expect(rupeeChange(0)).toBe("₹0.00");
  });
});

describe("rupeeShort", () => {
  it("writes crore and lakh", () => {
    expect(rupeeShort(48200000)).toBe("₹4.82 Cr");
    expect(rupeeShort(320000)).toBe("₹3.20 L");
  });

  it("keeps the full figure under a lakh", () => {
    expect(rupeeShort(99999)).toBe("₹99,999.00");
  });

  it("keeps the sign on negatives", () => {
    expect(rupeeShort(-48200000)).toBe("-₹4.82 Cr");
  });
});

describe("countShort", () => {
  it("writes crore and lakh without a rupee sign", () => {
    expect(countShort(31000000)).toBe("3.10 Cr");
    expect(countShort(1240000)).toBe("12.40 L");
    expect(countShort(54321)).toBe("54,321");
  });
});

describe("percent", () => {
  it("signs a change", () => {
    expect(percentChange(1.24)).toBe("+1.24%");
    expect(percentChange(-0.5)).toBe("-0.5%");
    expect(percentChange(0)).toBe("0%");
  });

  it("does not sign a plain percent", () => {
    expect(percent(62.5)).toBe("62.5%");
  });
});

describe("direction", () => {
  it("treats null and zero as flat", () => {
    expect(direction(null)).toBe("flat");
    expect(direction(undefined)).toBe("flat");
    expect(direction(0)).toBe("flat");
    expect(direction(2)).toBe("up");
    expect(direction(-2)).toBe("down");
  });
});

describe("plain", () => {
  it("groups and trims to two decimals", () => {
    expect(plain(1234567.891)).toBe("12,34,567.89");
  });
});
