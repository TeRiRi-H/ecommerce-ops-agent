"use client";

import { useState, useRef, useEffect, useCallback } from "react";
import { ChatMessage, ChatMode, DialogueState, LlmSettings, StoreInfo } from "@/lib/types";
import { getChatStreamUrl } from "@/lib/api";
import { applyEvent, streamWorkbenchSSE } from "@/lib/sse";
import Investigation from "@/features/workbench/Investigation";
import TaskSummary from "@/features/workbench/TaskSummary";
import ChatInput from "./ChatInput";
import MessageBubble, { toolLabels } from "./MessageBubble";

interface Props {
  store: StoreInfo | null;
  llmSettings: LlmSettings;
  openStock: () => void;
  dashboard?: () => void;
  piAvailable: boolean;
  hasModel: boolean;
  quickPromptSignal?: { prompt: string } | null;
}

function generateId() {
  return typeof crypto !== "undefined" && crypto.randomUUID
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

const EXAMPLES = [
  "昨天的 GMV 和订单数是多少？", "近 30 天各渠道成交占比",
];

export default function ChatWindow({ openStock, store, llmSettings, quickPromptSignal,
  dashboard, piAvailable, hasModel }: Props) {
  const [engine, chooseEngine] = useState("auto");
  const pi = piAvailable && !llmSettings.forceDemo && engine === "pi";
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [chatMode, setChatMode] = useState<ChatMode>("agent");
  const [context, remember] = useState<DialogueState>();
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState("");
  const scrollRef = useRef<HTMLDivElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  useEffect(() => () => abortRef.current?.abort(), []);
  const lastSignalRef = useRef<Props["quickPromptSignal"]>(null);

  useEffect(() => {
    if (scrollRef.current) {
      const review = messages.at(-1)?.stockReview;
      const latest = scrollRef.current.querySelector("[data-current-answer]");
      if (review && latest) {
        latest.scrollIntoView({ block: "start" });
      } else {
        scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
      }
    }
  }, [messages]);

  const handleSend = useCallback(
    async (content: string, mode: ChatMode = chatMode, local = false) => {
      if (abortRef.current) return;
      const storeId = store?.store_id || "store_001";
      const userMsg: ChatMessage = {
        id: generateId(),
        role: "user",
        content,
        storeId,
      };
      const assistantId = generateId();
      const assistantMsg: ChatMessage = {
        id: assistantId,
        role: "assistant",
        content: "",
        storeId,
      };

      setMessages((prev) => [...prev, userMsg, assistantMsg]);
      setStreaming(true);
      setError("");

      const controller = new AbortController();
      abortRef.current = controller;

      const patchAssistant = (updater: (cur: ChatMessage) => ChatMessage) => {
        setMessages((prev) =>
          prev.map((m) => (m.id === assistantId ? updater(m) : m))
        );
      };

      try {
        for await (const event of streamWorkbenchSSE(
          getChatStreamUrl(),
          {
            question: content,
            store_id: storeId,
            mode,
            engine: mode === "agent" && pi && !local ? "pi" : "auto",
            context: mode === "agent" ? context : undefined,
            force_demo: local || llmSettings.forceDemo,
            model: llmSettings.model || undefined,
          },
          mode === "agent" && pi ? { ...llmSettings, apiKey: "", baseUrl: "", model: "" } : llmSettings,
          controller.signal
        )) {
          if (controller.signal.aborted) return;
          if (event.event === "complete" && mode === "agent") {
            const completed = JSON.parse(event.data);
            if (completed.context) remember(completed.context);
          }
          if (event.event === "error") throw new Error(JSON.parse(event.data).error);
          patchAssistant((current) => applyEvent(current, event));
        }
      } catch (e) {
        if (controller.signal.aborted) {
          patchAssistant(current => ({ ...current, status: "cancelled", notice: "已停止本次调查" }));
        } else {
          setError(e instanceof Error ? e.message : "请求后端接口失败");
        }
      } finally {
        if (abortRef.current === controller) {
          setStreaming(false);
          abortRef.current = null;
        }
      }
    },
    [store, llmSettings, chatMode, context, pi]
  );

  useEffect(() => {
    if (
      quickPromptSignal &&
      quickPromptSignal !== lastSignalRef.current &&
      !streaming
    ) {
      const timer = window.setTimeout(() => {
        lastSignalRef.current = quickPromptSignal;
        const diagnostic = Boolean(dashboard);
        const mode = diagnostic ? "agent" : "generate";
        setChatMode(mode);
        void handleSend(quickPromptSignal.prompt, mode, !diagnostic);
      }, 0);
      return () => window.clearTimeout(timer);
    }
  }, [quickPromptSignal, streaming, handleSend, dashboard]);

  const handleStop = () => {
    abortRef.current?.abort();
  };

  const handleNewChat = () => {
    abortRef.current?.abort();
    remember(undefined);
    setMessages([]);
    setError("");
  };

  const last = messages.at(-1);
  const suggestions = last?.context;
  const choices = last?.choices ?? (suggestions && ["sales", "members", "products", "channels"].includes(suggestions.topic ?? "")
    ? [
        ...["抖音小店", "天猫旗舰", "微信小程序", "全店"]
          .filter(channel => channel !== suggestions.channel)
          .map(channel => "那" + channel.replace("旗舰", "") + "呢？"),
        suggestions.period === "近7天" ? "那昨天呢？" : "换成近7天",
      ] : []);
  const storeName = store ? `${store.store_name} (${store.store_id})` : "store_001";

  return (
    <div className="flex flex-col h-full min-h-0">
      <div className="flex flex-wrap gap-1 items-center px-3 py-2 border-b border-slate-200 bg-white text-xs">
        {dashboard && <button type="button" className="px-2 py-2 text-blue-800" onClick={dashboard}>
          返回经营概览
        </button>}
        {(["agent", "generate"] as const).map(m => <button key={m} disabled={streaming}
          aria-pressed={chatMode === m} className={chatMode === m ? "rounded-md bg-blue-50 text-blue-800 px-3 py-2" : "px-3 py-2 text-slate-500"}
          onClick={() => { if (m !== chatMode) { handleNewChat(); setChatMode(m); } }}>
          {m === "agent" ? "经营 Agent" : "单次问数 / Text2SQL"}
        </button>)}
        <span className="hidden md:inline px-2 text-slate-500">
          {context ? ["当前条件", toolLabels[context.topic ?? ""], context.period, context.channel].filter(Boolean).join(" · ")
            : chatMode === "agent" ? "可追问日期与渠道" : "每次问数独立执行"}
        </span>
        <div className="ml-auto flex gap-2 items-center text-slate-600">
          {chatMode === "agent" && piAvailable && !llmSettings.forceDemo ?
            <select aria-label="执行引擎" disabled={streaming} value={engine}
              onChange={e => chooseEngine(e.target.value)} className="py-1">
              <option value="auto">{hasModel ? "原生模型" : "本地规则"}</option>
              <option value="pi">Pi · 服务端模型</option>
            </select> : <span>{hasModel ? "原生模型" : "本地规则"}</span>}
          {messages.length > 0 && <button disabled={streaming} className="p-2" onClick={handleNewChat}>清空对话</button>}
        </div>
      </div>

      {/* Messages area */}
      <div ref={scrollRef} className="flex-1 overflow-y-auto px-4 py-5 space-y-4 w-full max-w-5xl mx-auto">
        {messages.length === 0 && chatMode === "agent" && (
          <Investigation asOf={store?.as_of} ask={question => void handleSend(question)} />
        )}
        {messages.length === 0 && chatMode === "generate" && (
          <div className="max-w-3xl mx-auto pt-4 pb-6 space-y-5">
            <h2 className="text-2xl font-semibold">想了解店里的哪些数据？</h2>
            <p className="text-sm text-muted">配置模型后可自由生成只读 SQL。切换模式或店铺时清空对话。</p>
            <div className="flex flex-wrap gap-3">
              {EXAMPLES.map(text => (
                <button key={text} onClick={() => void handleSend(text)}
                  className="text-sm border rounded-lg bg-white border-slate-300 hover:border-blue-500 px-4 py-3">{text}</button>
              ))}
            </div>
          </div>
        )}

        {messages.map((msg) => (
          <div key={msg.id} className="space-y-2 scroll-mt-3" data-current-answer={msg === last || undefined}>
            <MessageBubble message={msg} />
            {msg.role === "assistant" && <TaskSummary message={msg} />}
          </div>
        ))}

        {!streaming && last?.status === "success" && last.stockReview?.status !== "empty"
          && (last.tools?.some(t => t.name === "inventory" && t.ok)
          || last.skillInfo?.skill_id === "inventory_alert") && <div>
          <button className="primary" onClick={openStock}>打开补货计划</button>
          <span className="text-xs text-muted ml-3">核对全店库存，继续处理本店单据</span>
        </div>}
        {!streaming && choices.length > 0 && <div className="flex flex-wrap gap-2">
          {choices.map(choice => <button key={choice} onClick={() => void handleSend(choice)}
            className="bg-white text-blue-800 text-sm px-3 py-2 rounded-lg border border-blue-200 hover:border-blue-600">
            {choice}
          </button>)}
        </div>}
        {streaming && (
          <div className="flex items-center gap-2 text-xs text-muted px-2">
            <span className="inline-flex gap-1">
              <span className="w-1.5 h-1.5 bg-accent rounded-full animate-bounce" style={{ animationDelay: "0ms" }} />
              <span className="w-1.5 h-1.5 bg-accent rounded-full animate-bounce" style={{ animationDelay: "150ms" }} />
              <span className="w-1.5 h-1.5 bg-accent rounded-full animate-bounce" style={{ animationDelay: "300ms" }} />
            </span>
            <span>正在处理经营问题…</span>
          </div>
        )}
      </div>

      {error && (
        <div className="mx-4 mb-2 px-3 py-2 rounded-lg bg-red-500/10 border border-red-500/30 text-xs text-red-400">
          {error}
        </div>
      )}

      <ChatInput
        onSend={txt => void handleSend(txt)}
        disabled={streaming}
        streaming={streaming}
        onStop={handleStop}
        storeName={storeName}
      />

      <footer className="px-4 py-2 border-t border-border/60 bg-white text-[11px] text-zinc-500 flex items-center justify-end">
        <span>全部店铺与交易数据均为脱敏模拟生成，仅用于工程能力演示</span>
      </footer>
    </div>
  );
}
