"use client";

import { useState, useRef, useEffect, useCallback } from "react";
import { ChatMessage, ChatMode, LlmSettings, StoreInfo } from "@/lib/types";
import { getChatStreamUrl } from "@/lib/api";
import { applyEvent, streamWorkbenchSSE } from "@/lib/sse";
import ChatInput from "./ChatInput";
import MessageBubble from "./MessageBubble";

interface Props {
  store: StoreInfo | null;
  llmSettings: LlmSettings;
  quickPromptSignal?: { prompt: string } | null;
}

function generateId() {
  return typeof crypto !== "undefined" && crypto.randomUUID
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

const EXAMPLES = [
  "昨天的 GMV 和订单数是多少？", "近 30 天各渠道成交占比", "会员分层成交分布", "热销商品排行",
];

export default function ChatWindow({ store, llmSettings, quickPromptSignal }: Props) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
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
    async (content: string, mode: ChatMode = "generate", local = false) => {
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
            force_demo: local || llmSettings.forceDemo,
            model: llmSettings.model || undefined,
          },
          llmSettings,
          controller.signal
        )) {
          if (event.event === "error") throw new Error(JSON.parse(event.data).error);
          patchAssistant((current) => applyEvent(current, event));
        }
      } catch (e) {
        if ((e as Error).name !== "AbortError") {
          setError(e instanceof Error ? e.message : "请求后端接口失败");
        }
      } finally {
        setStreaming(false);
        abortRef.current = null;
      }
    },
    [store, llmSettings]
  );

  useEffect(() => {
    if (
      quickPromptSignal &&
      quickPromptSignal !== lastSignalRef.current &&
      !streaming
    ) {
      const timer = window.setTimeout(() => {
        lastSignalRef.current = quickPromptSignal;
        void handleSend(quickPromptSignal.prompt, "generate", true);
      }, 0);
      return () => window.clearTimeout(timer);
    }
  }, [quickPromptSignal, streaming, handleSend]);

  const handleStop = () => {
    abortRef.current?.abort();
  };

  const handleNewChat = () => {
    abortRef.current?.abort();
    setMessages([]);
    setError("");
  };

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

      {/* Messages area */}
      <div ref={scrollRef} className="flex-1 overflow-y-auto px-4 py-5 space-y-4 w-full max-w-5xl mx-auto">
        {messages.length === 0 && (
          <div className="max-w-3xl mx-auto pt-4 pb-6 space-y-5">
            <h2 className="text-2xl font-semibold">想了解店里的哪些数据？</h2>
            <p className="text-sm text-muted">本地支持经营概览、渠道、商品与会员查询。配置模型后，可用自然语言生成只读 SQL。每次问数独立执行。</p>
            <div className="flex flex-wrap gap-3">
              {EXAMPLES.map(text => (
                <button key={text} onClick={() => void handleSend(text)}
                  className="text-sm border rounded-lg bg-white border-slate-300 hover:border-blue-500 px-4 py-3">{text}</button>
              ))}
            </div>
          </div>
        )}

        {messages.map((msg) => (
          <MessageBubble key={msg.id} message={msg} />
        ))}

        {streaming && (
          <div className="flex items-center gap-2 text-xs text-muted px-2">
            <span className="inline-flex gap-1">
              <span className="w-1.5 h-1.5 bg-accent rounded-full animate-bounce" style={{ animationDelay: "0ms" }} />
              <span className="w-1.5 h-1.5 bg-accent rounded-full animate-bounce" style={{ animationDelay: "150ms" }} />
              <span className="w-1.5 h-1.5 bg-accent rounded-full animate-bounce" style={{ animationDelay: "300ms" }} />
            </span>
            <span>Agent 正在执行 Skill 编排与 AST 校验...</span>
          </div>
        )}
      </div>

      {error && (
        <div className="mx-4 mb-2 px-3 py-2 rounded-lg bg-red-500/10 border border-red-500/30 text-xs text-red-400">
          {error}
        </div>
      )}

      <ChatInput
        onSend={(txt, m) => void handleSend(txt, m)}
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
