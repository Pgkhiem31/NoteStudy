import type { AnswerUpdate, NoteExchange } from "./api";

export async function readAnswerStream(body: NonNullable<Response["body"]>,
    failure: (message: string, status: number) => Error,
    update?: (event: AnswerUpdate) => void): Promise<NoteExchange> {
  const reader = body.pipeThrough(new TextDecoderStream()).getReader();
  let pending = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      const lines = (pending + (value ?? "")).split("\n");
      pending = done ? "" : lines.pop()!;
      for (const line of lines) {
        if (!line.trim()) continue;
        const event = JSON.parse(line);
        if (event.type === "error") throw failure(event.text, event.status);
        if (event.type === "done") return event.exchange;
        if (event.type === "stage" || event.type === "part") update?.(event);
      }
      if (done) throw failure("Kết nối bị ngắt. Hãy kiểm tra lịch sử trước khi gửi lại.", 502);
    }
  } finally {
    await reader.cancel().catch(() => {});
  }
}
