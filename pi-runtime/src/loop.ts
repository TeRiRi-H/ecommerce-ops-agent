import { createInterface } from "node:readline";
import { runAgentLoop, type AgentTool, type StreamFn } from "@earendil-works/pi-agent-core";
import { normalizeContext, createInitialSystemMessage, type Model, type Tool } from "@earendil-works/pi-ai";
import { streamSimple } from "@earendil-works/pi-ai/api/openai-completions";

const lines = createInterface({ input: process.stdin, crlfDelay: Infinity });
const input = lines[Symbol.asyncIterator]();

async function read() {
  const next = await input.next();
  if (next.done) throw new Error("closed");
  return JSON.parse(next.value);
}

type Start = {
  run_id: string; question: string; system: string; tools: Tool[];
  single?: boolean; model: string; base_url: string; api_key: string;
};

async function run(start: Start) {
  const send = (event: object) =>
    process.stdout.write(JSON.stringify({ ...event, run_id: start.run_id }) + "\n");
  async function request(kind: string, id: string, data: object = {}) {
    send({ kind, id, ...data });
    const reply = await read();
    if (reply.id !== id || reply.run_id !== start.run_id) throw new Error("protocol");
    return reply.observation;
  }
  // 保存原始提议，防止 SDK 在校验时移除多余字段后绕开服务端的严格校验。
  const raw = new Map<string, unknown>();
  const tools: AgentTool[] = start.tools.map(tool => ({
    ...tool, label: tool.name,
    async execute(id) {
      const observation = await request("tool", id, { name: tool.name, args: raw.get(id) });
      return { content: [{ type: "text", text: JSON.stringify(observation) }], details: null };
    },
  }));
  const model: Model<"openai-completions"> = {
    id: start.model, name: start.model, api: "openai-completions", provider: "xingfan",
    baseUrl: start.base_url, reasoning: false, input: ["text"],
    contextWindow: 32768, maxTokens: 1024,
    cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 },
    compat: { supportsDeveloperRole: false, supportsStore: false },
  };
  if (start.single) {
    const reply = await streamSimple(model, normalizeContext({
      systemPrompt: start.system, tools: start.tools,
      messages: [{role: "user", content: start.question, timestamp: Date.now()}],
    }), { apiKey: start.api_key, maxRetries: 0, timeoutMs: 45000, maxTokens: 512 }).result();
    const calls = reply.content.filter(c => c.type === "toolCall");
    const message = reply.errorMessage || "";
    const error = reply.stopReason === "error" || reply.stopReason === "aborted"
      ? /\b429\b|rate.limit/i.test(message) ? "rate_limit"
      : /timeout|timed out/i.test(message) ? "timeout"
      : /\b50[234]\b/.test(message) ? "unavailable" : "provider"
      : calls.length !== 1 ? "invalid" : "";
    send({error, name: calls[0]?.name, args: calls[0]?.arguments,
      tokens: reply.usage.totalTokens || null, input: reply.usage.input || null,
      output: reply.usage.output || null});
    return;
  }
  let round = 0;
  const call: StreamFn = async (_model, context, options) => {
    await request("model", String(++round));
    return streamSimple(model, context, options);
  };
  const system = createInitialSystemMessage(start.system, tools);
  await runAgentLoop(
    [{ role: "user", content: start.question, timestamp: Date.now() }],
    { messages: system ? [system] : [], tools },
    { model, apiKey: start.api_key, maxRetries: 0, timeoutMs: 45000,
      maxTokens: 512, toolExecution: "sequential", convertToLlm: messages => messages },
    event => {
      if (event.type === "tool_execution_end" && event.isError) send({ kind: "invalid" });
      if (event.type !== "message_end" || event.message.role !== "assistant") return;
      const msg = event.message;
      if (msg.stopReason !== "stop" && msg.stopReason !== "toolUse") throw new Error("provider");
      send({ kind: "usage", tokens: msg.usage?.totalTokens || null });
      for (const item of msg.content) {
        if (item.type !== "toolCall") continue;
        if (!item.id || raw.has(item.id)) throw new Error("duplicate call");
        raw.set(item.id, structuredClone(item.arguments));
      }
    }, undefined, call,
  );
  send({ kind: "done" });
}

try {
  await run(await read());
} catch {
  // SDK 的错误可能含模型返回内容，仅用退出码通知父进程。
  process.exitCode = 1;
} finally {
  lines.close();
  process.stdin.pause();
}
