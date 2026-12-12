"use client";

import { useState, useRef, useEffect, useCallback } from "react";
import { ChatMessage, ChatMode, DialogueState, LlmSettings, StoreInfo } from "@/lib/types";
import { getChatStreamUrl } from "@/lib/api";
import { applyEvent, streamWorkbenchSSE } from "@/lib/sse";
import ChatInput from "./ChatInput";
import MessageBubble, { toolLabels } from "./MessageBubble";

interface Props {
  store: StoreInfo | null;
  llmSettings: LlmSettings;
  openStock: () => void;
  quickPromptSignal?: { prompt: string } | null;
}

function generateId() {
  return typeof crypto !== "undefined" && crypto.randomUUID
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

const EXAMPLES = [
  "昨天的 GMV 和订单数是多少？", "近 30 天各渠道成交占比", "查看抖音小店的成交额",
  "先查近7天热销商品，再看哪些商品需要补货。", "近7天GMV波动归因",
];

export default function ChatWindow({ openStock, store, llmSettings, quickPromptSignal }: Props) {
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
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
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
            context: mode === "agent" ? context : undefined,
            force_demo: local || llmSettings.forceDemo,
            model: llmSettings.model || undefined,
          },
          llmSettings,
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
        if ((e as Error).name !== "AbortError") {
          setError(e instanceof Error ? e.message : "请求后端接口失败");
        }
      } finally {
        if (abortRef.current === controller) {
          setStreaming(false);
          abortRef.current = null;
        }
      }
    },
    [store, llmSettings, chatMode, context]
  );

  useEffect(() => {
    if (
      quickPromptSignal &&
      quickPromptSignal !== lastSignalRef.current &&
      !streaming
    ) {
      const timer = window.setTimeout(() => {
        lastSignalRef.current = quickPromptSignal;
        const diagnostic = quickPromptSignal.prompt.includes("量还是客单价");
        const mode = diagnostic ? "agent" : "generate";
        setChatMode(mode);
        void handleSend(quickPromptSignal.prompt, mode, !diagnostic);
      }, 0);
      return () => window.clearTimeout(timer);
    }
  }, [quickPromptSignal, streaming, handleSend]);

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
      {/* Sub-header */}
      <div className="flex items-center justify-between px-4 py-2.5 border-b border-border bg-white">
        <div className="flex items-center gap-2 text-xs">
          <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
          <span className="font-semibold">
            智能问数
          </span>
          <span className="hidden sm:inline text-muted">
            · 模拟店铺：<span className="font-mono text-slate-600">{storeName}</span>
          </span>
        </div>
        {messages.length > 0 && (
          <button
            type="button"
            onClick={handleNewChat}
            className="text-xs text-muted hover:text-foreground px-2 py-1 rounded-md hover:bg-slate-100 transition-colors"
          >
            清空对话
          </button>
        )}
      </div>

      <div className="flex flex-wrap gap-2 items-center px-4 py-3 border-b border-slate-200 bg-white text-xs">
        {(["agent", "generate"] as const).map(m => <button key={m} disabled={streaming}
          aria-pressed={chatMode === m} className={chatMode === m ? "rounded-md bg-blue-50 text-blue-800 px-3 py-2" : "px-3 py-2 text-slate-500"}
          onClick={() => { if (m !== chatMode) { handleNewChat(); setChatMode(m); } }}>
          {m === "agent" ? "经营 Agent" : "单次问数 / Text2SQL"}
        </button>)}
        <span className="text-slate-500">
          {context ? ["当前条件", toolLabels[context.topic ?? ""], context.period, context.channel].filter(Boolean).join(" · ")
            : chatMode === "agent" ? "可追问日期与渠道" : "每次问数独立执行"}
        </span>
      </div>

      {/* Messages area */}
      <div ref={scrollRef} className="flex-1 overflow-y-auto px-4 py-5 space-y-4 w-full max-w-5xl mx-auto">
        {messages.length === 0 && (
          <div className="max-w-3xl mx-auto pt-4 pb-6 space-y-5">
            <h2 className="text-2xl font-semibold">想了解店里的哪些数据？</h2>
            <p className="text-sm text-muted">{chatMode === "agent"
              ? "试试先查抖音小店成交额，选择时间后再问“那天猫呢？”。免 Key 使用规则，配置模型后由模型选择工具。"
              : "配置模型后可自由生成只读 SQL。切换模式或店铺时清空对话。"}</p>
            <div className="flex flex-wrap gap-3">
              {(chatMode === "agent" ? EXAMPLES : EXAMPLES.slice(0, 2)).map(text => (
                <button key={text} onClick={() => void handleSend(text)}
                  className="text-sm border rounded-lg bg-white border-slate-300 hover:border-blue-500 px-4 py-3">{text}</button>
              ))}
            </div>
          </div>
        )}

        {messages.map((msg) => (
          <MessageBubble key={msg.id} message={msg} />
        ))}

        {!streaming && last?.status === "success" && (last.tools?.some(t => t.name === "inventory" && t.ok)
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
