export type ScreenField = {
  id: string;
  label: string;
  group: "price" | "volume" | "technical" | "valuation" | "growth" | "profitability" | "score";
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
export type UniverseId = "all" | "nifty50" | "nifty100" | "nifty500" | "watchlist";
export type Universe = { id: UniverseId; label: string; count: number };

export type ScreenDefinition = {
  universe: UniverseId;
  conditions: Condition[];
  sort: Sort | null;
  limit: number;
};

export type Preset = {
  name: string;
  description: string;
  definition: ScreenDefinition;
};

export type SavedScreen = {
  id: number;
  name: string;
  definition: ScreenDefinition;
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

export function toDefinition(
  drafts: Draft[],
  sort: Sort | null,
  limit = 100,
  universe: UniverseId = "all",
): ScreenDefinition {
  const conditions = drafts.map(toCondition).filter((c): c is Condition => c !== null);
  return { universe, conditions, sort, limit };
}

export function definitionToDrafts(definition: ScreenDefinition): Draft[] {
  return definition.conditions.map((c, idx) => ({
    id: idx + 1,
    field: c.field,
    op: c.op,
    value: c.value !== undefined && c.value !== null ? String(c.value) : "",
    valueTo: c.value_to !== undefined && c.value_to !== null ? String(c.value_to) : "",
  }));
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

export async function loadUniverses(signal?: AbortSignal): Promise<Universe[]> {
  const response = await fetch("/api/screener/universes", { signal });
  if (!response.ok) throw new Error("Failed to load universes");
  return response.json();
}

export async function loadPresets(signal?: AbortSignal): Promise<Preset[]> {
  const response = await fetch("/api/presets", { signal });
  if (!response.ok) throw new Error("Failed to load presets");
  return response.json();
}

export async function loadSavedScreens(signal?: AbortSignal): Promise<SavedScreen[]> {
  const response = await fetch("/api/screens", { signal });
  if (!response.ok) throw new Error("Failed to load saved screens");
  return response.json();
}

export async function createSavedScreen(name: string, definition: ScreenDefinition): Promise<SavedScreen> {
  const response = await fetch("/api/screens", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, definition }),
  });
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new Error(data?.detail || "Failed to save screen");
  }
  return response.json();
}

export async function renameSavedScreen(id: number, name: string): Promise<SavedScreen> {
  const response = await fetch(`/api/screens/${id}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new Error(data?.detail || "Failed to rename screen");
  }
  return response.json();
}

export async function deleteSavedScreen(id: number): Promise<void> {
  const response = await fetch(`/api/screens/${id}`, {
    method: "DELETE",
  });
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new Error(data?.detail || "Failed to delete screen");
  }
}
