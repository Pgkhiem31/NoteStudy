import assert from "node:assert/strict";
import test from "node:test";
import { readAnswerStream } from "./src/answerStream.ts";

const failure = (message, status) => Object.assign(new Error(message), { status });
function bytes(data) {
  return new ReadableStream({
    start(controller) {
      for (const byte of new TextEncoder().encode(data)) controller.enqueue(Uint8Array.of(byte));
      controller.close();
    }
  });
}

test("fragmented Vietnamese UTF-8, heartbeat and final exchange without newline", async () => {
  const seen = [];
  const exchange = { id: 0, question: "Hỏi", answer: { answer: "Đáp" },
    asked_at: "2026-12-13T10:30:00Z", answered_at: "2026-12-13T10:31:00Z" };
  const stream = bytes('\n{"type":"stage","text":"Đang đọc"}\r\n{"type":"part","text":"Trích dẫn"}\n' +
    JSON.stringify({ type: "done", exchange }));
  assert.deepEqual(await readAnswerStream(stream, failure, event => seen.push(event.text)), exchange);
  assert.deepEqual(seen, ["Đang đọc", "Trích dẫn"]);
});

test("interrupted, malformed and failed streams do not synthesize an exchange", async () => {
  for (const data of ['{"type":"part","text":"A"}\n', '{"type":"done"}', '{"bad"', 'null']) {
    await assert.rejects(readAnswerStream(bytes(data), failure), { status: 502 });
  }
  await assert.rejects(readAnswerStream(bytes('{"type":"error","status":503,"text":"Hết hạn mức"}'), failure),
    { status: 503, message: "Hết hạn mức" });
});

test("idle timeout cancels the underlying stream", async () => {
  let cancelled = false;
  const stream = new ReadableStream({ cancel() { cancelled = true; } });
  await assert.rejects(readAnswerStream(stream, failure, undefined, 15), { status: 504 });
  assert.ok(cancelled);
});
