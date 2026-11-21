import { describe, expect, it } from "vitest";
import {
  addDraft,
  definitionToDrafts,
  nextSort,
  removeDraft,
  toDefinition,
  updateDraft,
  type Draft,
  type ScreenDefinition,
  type ScreenField,
} from "./screener";

const rsi: ScreenField = {
  id: "rsi_14",
  label: "RSI (14)",
  group: "technical",
  type: "number",
  unit: "0-100",
  description: "",
};
const golden: ScreenField = { ...rsi, id: "golden_cross", type: "boolean" };

describe("filter builder", () => {
  it("adds drafts with unique ids and a default operator per field type", () => {
    let drafts = addDraft([], rsi);
    drafts = addDraft(drafts, golden);
    drafts = removeDraft(drafts, 1);
    drafts = addDraft(drafts, rsi);

    expect(drafts.map((d) => [d.id, d.field, d.op])).toEqual([
      [2, "golden_cross", "is_true"],
      [3, "rsi_14", "gt"],
    ]);
  });

  it("sends only complete conditions", () => {
    let drafts = addDraft(addDraft(addDraft([], rsi), rsi), golden);
    expect(toDefinition(drafts, null).conditions).toEqual([{ field: "golden_cross", op: "is_true" }]);

    drafts = updateDraft(drafts, 1, { value: "30", op: "lt" });
    drafts = updateDraft(drafts, 2, { op: "between", value: "40", valueTo: "70" });
    expect(toDefinition(drafts, null).conditions).toEqual([
      { field: "rsi_14", op: "lt", value: 30 },
      { field: "rsi_14", op: "between", value: 40, value_to: 70 },
      { field: "golden_cross", op: "is_true" },
    ]);
  });

  it("drops bad numbers and reversed ranges", () => {
    const base: Draft = { id: 1, field: "rsi_14", op: "gt", value: "abc", valueTo: "" };
    expect(toDefinition([base], null).conditions).toEqual([]);
    expect(toDefinition([{ ...base, op: "between", value: "70", valueTo: "40" }], null).conditions).toEqual([]);
    expect(toDefinition([{ ...base, op: "between", value: "40" }], null).conditions).toEqual([]);
  });

  it("carries the chosen universe into the definition", () => {
    expect(toDefinition([], null).universe).toBe("all");
    expect(toDefinition([], null, 100, "nifty50").universe).toBe("nifty50");
  });

  it("toggles sort direction on repeat clicks and resets on a new field", () => {
    const first = nextSort(null, "rsi_14");
    expect(first).toEqual({ field: "rsi_14", ascending: true });
    const second = nextSort(first, "rsi_14");
    expect(second.ascending).toBe(false);
    expect(nextSort(second, "last_close")).toEqual({ field: "last_close", ascending: true });
  });

  it("converts a screen definition back into editable drafts", () => {
    const definition: ScreenDefinition = {
      universe: "all",
      conditions: [
        { field: "return_3m", op: "gt", value: 20 },
        { field: "rsi_14", op: "between", value: 30, value_to: 70 },
        { field: "golden_cross", op: "is_true" },
      ],
      sort: null,
      limit: 100,
    };

    const drafts = definitionToDrafts(definition);
    expect(drafts).toEqual([
      { id: 1, field: "return_3m", op: "gt", value: "20", valueTo: "" },
      { id: 2, field: "rsi_14", op: "between", value: "30", valueTo: "70" },
      { id: 3, field: "golden_cross", op: "is_true", value: "", valueTo: "" },
    ]);

    expect(toDefinition(drafts, null).conditions).toEqual(definition.conditions);
  });
});
