import type { NoteExchange } from "./api";

export type AnswerUpdate = { type: "stage" | "part"; text: string };

export async function readAnswerStream(body: NonNullable<Response["body"]>,
  failure: (message: string, status: number) => Error,
  update?: (event: AnswerUpdate) => void, idleMs = 45_000): Promise<NoteExchange> {
  const reader = body.pipeThrough(new TextDecoderStream("utf-8", { fatal: true })).getReader();
  const interrupted = () => failure("Kết nối bị ngắt. Hãy kiểm tra lịch sử trước khi gửi lại.", 502);
  let pending = "";
  let timedOut = false;
  try {
    while (true) {
      // Blank heartbeat lines also reset the idle timeout during a slow local generation.
      const timer = setTimeout(() => {
        timedOut = true;
        void reader.cancel().catch(() => {});
      }, idleMs);
      const { value, done } = await reader.read().catch(() => { throw interrupted(); }).finally(() => clearTimeout(timer));
      if (timedOut) throw failure("Đã hết thời gian chờ phản hồi. Hãy kiểm tra lịch sử trước khi gửi lại.", 504);
      const lines = (pending + (value ?? "")).split("\n");
      pending = done ? "" : lines.pop()!;
      for (const line of lines) {
        if (!line.trim()) continue;
        let event;
        try { event = JSON.parse(line); } catch { throw interrupted(); }
        if (event?.type === "done") {
          const exchange = event.exchange;
          if (!Number.isInteger(exchange?.id) || typeof exchange.answer?.answer !== "string" ||
              typeof exchange.question !== "string" || !Number.isFinite(Date.parse(exchange.answered_at)) ||
              !Number.isFinite(Date.parse(exchange.asked_at))) throw interrupted();
          return exchange;
        }
        if (typeof event?.text !== "string") throw interrupted();
        if (event.type === "error") throw failure(event.text, event.status);
        if (event.type === "stage" || event.type === "part") update?.(event);
      }
      if (done) throw interrupted();
    }
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}
