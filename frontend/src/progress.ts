import type { StudyEntry } from "./api";

export function progressKey(user: string, note: string, entry: StudyEntry) {
  return entry.id > 0 ? ["ns4", "v1", user, note, entry.id, entry.created_at, entry.result.kind].join(":") : "";
}

type Progress = { items: Record<number, number>; position: number };

export function readProgress(key: string, size: number, quiz?: StudyEntry["result"]["quiz"]): Progress {
  const result: Progress = { items: {}, position: 0 };
  try {
    const data = key && JSON.parse(localStorage.getItem(key) ?? "null");
    if (data?.size !== size || !data.items || typeof data.items !== "object" || Array.isArray(data.items)) return result;
    if (!quiz && Number.isInteger(data.position) && data.position >= 0 && data.position < size) {
      result.position = data.position;
    }
    for (const [index, value] of Object.entries(data.items)) {
      const i = Number(index);
      if (String(i) !== index || !Number.isInteger(i) || i < 0 || i >= size ||
          typeof value !== "number" || !Number.isInteger(value)) continue;
      if (quiz ? value >= 0 && value < quiz[i].options.length : value === 1) result.items[i] = value;
    }
  } catch { /* Storage may be unavailable or contain malformed JSON. */ }
  return result;
}

export function saveProgress(key: string, size: number, progress?: Progress) {
  if (!key) return true;
  try {
    if (progress && (progress.position || Object.keys(progress.items).length)) {
      localStorage.setItem(key, JSON.stringify({ size, items: progress.items, position: progress.position }));
    } else localStorage.removeItem(key);
    return true;
  } catch { return false; }
}
