import type { Note } from "./api";

function normalizeName(text: string) {
  return text.toLowerCase().normalize("NFD").replace(/\p{M}/gu, "").replace(/đ/g, "d");
}

export function filterNotes(notes: Note[], query: string) {
  const terms = normalizeName(query).split(/\s+/).filter(Boolean);
  if (!terms.length) return notes;
  return notes.filter(note => {
    const name = normalizeName(note.name);
    return terms.every(term => name.includes(term));
  });
}
