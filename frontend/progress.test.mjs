import assert from "node:assert/strict";
import test from "node:test";
import { progressKey, readProgress, saveProgress } from "./src/progress.ts";

const values = new Map();
Object.defineProperty(globalThis, "localStorage", { configurable: true, value: {
  getItem: key => values.get(key), setItem: (key, value) => values.set(key, value),
  removeItem: key => values.delete(key),
} });
const entry = { id: 1, created_at: "stamp", result: { kind: "quiz" } };
const key = progressKey("me", "note", entry);
const quiz = [{ options: ["a", "b"] }, { options: ["a", "b", "c"] }];
const empty = { items: {}, position: 0 };
const deck = progressKey("me", "note", { ...entry, result: { kind: "flashcards" } });

test("restore quiz by user, note, entry, time and kind", () => {
  const picked = { items: { 0: 0, 1: 2 }, position: 0 };
  saveProgress(key, 2, picked);
  assert.deepEqual(readProgress(key, 2, quiz), picked);
  for (const other of [progressKey("other", "note", entry), progressKey("me", "other", entry), deck,
    progressKey("me", "note", { ...entry, id: 2 }), progressKey("me", "note", { ...entry, created_at: "new" })]) {
    assert.deepEqual(readProgress(other, 2, quiz), empty);
  }
  assert.equal(progressKey("me", "note", { ...entry, id: -1 }), "");
  assert.deepEqual(readProgress(key, 3, quiz), empty);
  saveProgress(key, 2, empty);
  assert.equal(values.has(key), false);
});

test("discard malformed JSON and invalid indices", () => {
  values.set(key, "{");
  assert.deepEqual(readProgress(key, 2, quiz), empty);
  saveProgress(key, 2, { items: { 0: 2, 1: 2, "01": 1, 2: 0, "-1": 1 }, position: 0 });
  assert.deepEqual(readProgress(key, 2, quiz).items, { 1: 2 });
  saveProgress(deck, 3, { items: { 0: 1, 1: 0, 2: -1 }, position: 3 });
  assert.deepEqual(readProgress(deck, 3), { items: { 0: 1 }, position: 0 });
});

test("deck position and mastery survive together and are deleted together", () => {
  const progress = { items: { 2: 1 }, position: 7 };
  saveProgress(deck, 8, progress);
  assert.deepEqual(readProgress(deck, 8), progress);
  saveProgress(deck, 0);
  assert.equal(values.has(deck), false);
});

test("blocked storage or quota error does not interrupt study", () => {
  Object.defineProperty(globalThis, "localStorage", { get() { throw Error("blocked"); } });
  assert.deepEqual(readProgress(key, 2, quiz), empty);
  assert.equal(saveProgress(key, 2, { items: { 0: 1 }, position: 0 }), false);
});
