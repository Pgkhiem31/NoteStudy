// Entries are immutable. Creation time also protects against a reused id.
export function progressKey(user: string, note: string, entry: { id: number; created_at: string; result: { kind: string } }) {
  return entry.id > 0 ? ["ns4", "v1", user, note, entry.id, entry.created_at, entry.result.kind].join(":") : "";
}

export function readProgress(key: string, size: number, choices: number): Record<number, number> {
  try {
    const data = key && JSON.parse(localStorage.getItem(key) ?? "null");
    if (!data || data.size !== size || !data.items || typeof data.items !== "object" || Array.isArray(data.items)) return {};
    const result: Record<number, number> = {};
    for (const [index, value] of Object.entries(data.items)) {
      const i = Number(index);
      if (String(i) === index && Number.isInteger(i) && i >= 0 && i < size &&
          typeof value === "number" && Number.isInteger(value) && value >= 0 && value < choices) result[i] = value;
    }
    return result;
  } catch { return {}; }
}

export function saveProgress(key: string, size: number, items: Record<number, number>) {
  if (!key) return;
  try {
    if (Object.keys(items).length) localStorage.setItem(key, JSON.stringify({ size, items }));
    else localStorage.removeItem(key);
  } catch { /* private browsing or full storage: keep working in memory */ }
}
