import assert from "node:assert/strict";
import test from "node:test";
import { progressKey, readProgress, saveProgress } from "./src/progress.ts";

const values = new Map();
Object.defineProperty(globalThis, "localStorage", { value: {
  getItem: key => values.get(key), setItem: (key, value) => values.set(key, value),
  removeItem: key => values.delete(key),
}, configurable: true });
const e = { id: 1, created_at: "stamp", result: {kind: "quiz"} };
const key = progressKey("me", "note", e);
test("progress is scoped, restored and cleared", () => {
  saveProgress(key, 3, { 1: 2 });
  assert.deepEqual(readProgress(key, 3, 4), { 1: 2 });
  for (const other of [progressKey("other", "note", e), progressKey("me", "other", e),
    progressKey("me", "note", {...e, id: 2}), progressKey("me", "note", {...e, created_at: "new"})]) {
    assert.deepEqual(readProgress(other, 3, 4), {});
  }
  assert.equal(progressKey("me", "note", {...e, id: -1}), "");
  assert.deepEqual(readProgress(key, 2, 4), {});
  saveProgress(key, 3, {});
  assert.equal(values.has(key), false);
});
test("discard corrupted or out-of-range values", () => {
  values.set(key, "{");
  assert.deepEqual(readProgress(key, 3, 4), {});
  saveProgress(key, 3, {0: 0, 1: 4, 2: -1, 3: 2});
  assert.deepEqual(readProgress(key, 3, 4), {0: 0});
});
test("deck position and mastery are independent", () => {
  const deck = progressKey("me", "note", {...e, result: {kind: "flashcards"}});
  saveProgress(deck, 8, {2: 1});
  saveProgress(deck + ":position", 8, {0: 7});
  assert.deepEqual(readProgress(deck, 8, 2), {2: 1});
  assert.deepEqual(readProgress(deck + ":position", 8, 8), {0: 7});
});

import { readAnswerStream } from "./src/answerStream.ts";

function bytes(data) {
  const input = new TextEncoder().encode(data);
  return new ReadableStream({
    start(controller) {
      for (const byte of input) controller.enqueue(Uint8Array.of(byte));
      controller.close();
    }
  });
}
const failure = (message, status) => Object.assign(new Error(message), { status });
test("a heartbeat, fragmented Vietnamese and final JSON without newline", async () => {
  const seen = [];
  const stream = bytes('\n{"type":"stage","text":"Đang đọc"}\n{"type":"part","text":"Trích dẫn"}\n{"type":"done","exchange":{"id":1}}');
  assert.deepEqual(await readAnswerStream(stream, failure, event => seen.push(event.text)), {id: 1});
  assert.deepEqual(seen, ["Đang đọc", "Trích dẫn"]);
});
test("interrupted or failed streams do not synthesize a saved answer", async () => {
  await assert.rejects(readAnswerStream(bytes('{"type":"part","text":"A"}\n'), failure), {status: 502});
  await assert.rejects(readAnswerStream(bytes('{"type":"error","status":503,"text":"Hết hạn mức"}\n'), failure),
                       {status: 503, message: "Hết hạn mức"});
});
