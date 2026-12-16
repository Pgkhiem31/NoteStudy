import assert from "node:assert/strict";
import test from "node:test";
import { filterNotes } from "./src/noteSearch.ts";

const notes = ["Lịch sử Việt Nam", "Đại số", "Lịch sử thế giới"].map(name => ({ name }));

test("matches all name fragments regardless of order, case or Vietnamese accents", () => {
  assert.deepEqual(filterNotes(notes, "  NAM   lich "), [notes[0]]);
  assert.deepEqual(filterNotes(notes, "dai s"), [notes[1]]);
  assert.deepEqual(filterNotes(notes, "LỊCH".normalize("NFD")), [notes[0], notes[2]]);
  assert.deepEqual(filterNotes(notes, "lich dai"), []);
});

test("empty and cleared searches restore the original list in order", () => {
  assert.deepEqual(filterNotes(notes, ".*"), []);
  assert.deepEqual(filterNotes(notes, "  "), notes);
  assert.deepEqual(filterNotes(notes, ""), notes);
});
