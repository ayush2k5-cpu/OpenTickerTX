export type ScreenField = {
  id: string;
  label: string;
  group: "price" | "volume" | "technical";
  type: "number" | "boolean";
  unit: string;
  description: string;
};

export type Op = "gt" | "lt" | "between" | "is_true";

export const OP_LABELS: Record<Op, string> = {
  gt: "is above",
  lt: "is below",
  between: "is between",
  is_true: "is true",
};

export function opsFor(field: ScreenField): Op[] {
  return field.type === "boolean" ? ["is_true"] : ["gt", "lt", "between"];
}

// Draft values stay as text so a half-typed number is not lost; only complete drafts are sent.
export type Draft = { id: number; field: string; op: Op; value: string; valueTo: string };
export type Sort = { field: string; ascending: boolean };

export type Condition = { field: string; op: Op; value?: number; value_to?: number };
export type ScreenDefinition = {
  universe: "all";
  conditions: Condition[];
  sort: Sort | null;
  limit: number;
};

export function addDraft(drafts: Draft[], field: ScreenField): Draft[] {
  const id = drafts.reduce((max, d) => Math.max(max, d.id), 0) + 1;
  return [...drafts, { id, field: field.id, op: opsFor(field)[0], value: "", valueTo: "" }];
}

export function removeDraft(drafts: Draft[], id: number): Draft[] {
  return drafts.filter((d) => d.id !== id);
}

export function updateDraft(drafts: Draft[], id: number, change: Partial<Omit<Draft, "id">>): Draft[] {
  return drafts.map((d) => (d.id === id ? { ...d, ...change } : d));
}

function toNumber(text: string): number | null {
  if (text.trim() === "") return null;
  const n = Number(text);
  return Number.isFinite(n) ? n : null;
}

export function toCondition(draft: Draft): Condition | null {
  if (draft.op === "is_true") return { field: draft.field, op: "is_true" };
  const value = toNumber(draft.value);
  if (value === null) return null;
  if (draft.op !== "between") return { field: draft.field, op: draft.op, value };
  const valueTo = toNumber(draft.valueTo);
  if (valueTo === null || value > valueTo) return null;
  return { field: draft.field, op: "between", value, value_to: valueTo };
}

export function toDefinition(drafts: Draft[], sort: Sort | null, limit = 100): ScreenDefinition {
  const conditions = drafts.map(toCondition).filter((c): c is Condition => c !== null);
  return { universe: "all", conditions, sort, limit };
}

export function nextSort(current: Sort | null, field: string): Sort {
  return { field, ascending: current?.field !== field || !current.ascending };
}

export type ScreenResult = {
  count: number;
  columns: string[];
  rows: ({ symbol: string; name: string | null } & Record<string, number | boolean | string | null>)[];
};

export async function runScreen(definition: ScreenDefinition, signal: AbortSignal): Promise<ScreenResult> {
  const response = await fetch("/api/screener/run", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(definition),
    signal,
  });
  if (!response.ok) throw new Error("Screener request failed");
  return response.json();
}

export async function loadFields(signal: AbortSignal): Promise<ScreenField[]> {
  const response = await fetch("/api/screener/fields", { signal });
  if (!response.ok) throw new Error("Screener fields request failed");
  return response.json();
}
