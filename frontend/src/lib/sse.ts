import { LlmSettings } from "./types";

export interface SSEEvent {
  event: string;
  data: string;
}

export async function* streamWorkbenchSSE(
  url: string,
  payload: Record<string, unknown>,
  llm: LlmSettings,
  signal?: AbortSignal
): AsyncGenerator<SSEEvent> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };
  if (llm.apiKey.trim()) headers["X-LLM-API-Key"] = llm.apiKey.trim();
  if (llm.baseUrl.trim()) headers["X-LLM-Base-URL"] = llm.baseUrl.trim();
  if (llm.model.trim()) headers["X-LLM-Model"] = llm.model.trim();

  const response = await fetch(url, {
    method: "POST",
    headers,
    body: JSON.stringify(payload),
    signal,
  });

  if (!response.ok || !response.body) {
    const errText = await response.text();
    throw new Error(errText || `流式请求失败 (${response.status})`);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const blocks = buffer.split(/\r?\n\r?\n/);
    buffer = blocks.pop() || "";

    for (const block of blocks) {
      if (!block.trim()) continue;
      let eventName = "message";
      const dataLines: string[] = [];

      for (const line of block.split(/\r?\n/)) {
        if (line.startsWith("event:")) {
          eventName = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataLines.push(line.slice(5).trim());
        }
      }

      if (dataLines.length > 0) {
        yield {
          event: eventName,
          data: dataLines.join("\n"),
        };
      }
    }
  }
}
