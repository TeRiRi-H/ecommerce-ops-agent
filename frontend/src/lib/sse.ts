import { authHeaders, checkSession } from "./api";
import { ChatMessage, LlmSettings } from "./types";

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
    ...authHeaders(),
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

  checkSession(response);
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

// Both workspace views and free-form questions consume the same execution events.
export function applyEvent(msg: ChatMessage, event: SSEEvent): ChatMessage {
  const data = JSON.parse(event.data);
  switch (event.event) {
    case "skill_selected": return { ...msg, skillInfo: data };
    case "notice": return { ...msg, notice: data.message };
    case "sql_generated": return { ...msg, sql: data.sql, intent: data.intent };
    case "ast_checked": return { ...msg, guard: data };
    case "query_executed": return { ...msg, execResult: data };
    case "chart_data": return { ...msg, chartRows: data.rows };
    case "repair": return { ...msg, repair: data };
    case "evidence": return { ...msg, evidence: data };
    case "answer_delta": return { ...msg, content: msg.content + data.delta };
    case "model_usage": return { ...msg, modelCalls: (msg.modelCalls ?? 0) + 1 };
    case "tool_start": return { ...msg, tools: [...(msg.tools ?? []), data] };
    case "tool_result": return { ...msg, tools: [...(msg.tools ?? []).slice(0, -1), data] };
    case "tool_error": return { ...msg, corrections: [...(msg.corrections ?? []), data.reason] };
    case "clarification": return { ...msg, choices: data.choices };
    case "complete": return {
      ...msg, status: data.status, context: data.context, stockReview: data.stock_review,
      runId: data.run_id, stopReason: data.stop_reason,
    };
    case "error": throw new Error(data.error || "查询未完成");
    default: return msg;
  }
}
