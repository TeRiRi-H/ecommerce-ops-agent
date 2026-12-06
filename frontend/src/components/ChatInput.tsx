"use client";

import { useState, useRef } from "react";
import { ChatMode } from "@/lib/types";

interface Props {
  onSend: (content: string, mode: ChatMode) => void;
  disabled: boolean;
  streaming: boolean;
  onStop: () => void;
  storeName: string;
}

export default function ChatInput({ onSend, disabled, streaming, onStop, storeName }: Props) {
  const [text, setText] = useState("");
  const [mode, setMode] = useState<ChatMode>("generate");
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const handleSubmit = () => {
    const trimmed = text.trim();
    if (!trimmed || disabled) return;
    onSend(trimmed, mode);
    setText("");
    if (textareaRef.current) {
      textareaRef.current.style.height = "auto";
    }
  };

  const modeBtnCls = (m: ChatMode, label: string) => (
    <button
      key={m}
      type="button"
      className={`px-2.5 py-1 rounded-md text-xs font-medium transition-colors ${
        mode === m
          ? "bg-accent/15 text-accent border border-accent/30"
          : "text-muted hover:text-foreground border border-transparent"
      }`}
      onClick={() => setMode(m)}
    >
      {label}
    </button>
  );

  return (
    <div className="border-t border-border bg-card/90 px-4 py-3">
      <div className="flex items-center justify-between gap-2 mb-2">
        <div className="flex gap-1">
          {modeBtnCls("generate", "经营问数 / Skill")}
          {modeBtnCls("explain", "SQL 口径解读")}
          {modeBtnCls("optimize", "SQL 优化建议")}
        </div>
        <span className="hidden sm:inline text-[11px] text-muted">
          当前租户上下文：<span className="text-emerald-400 font-medium">{storeName}</span>
        </span>
      </div>

      <div className="flex gap-2 items-end">
        <textarea
          ref={textareaRef}
          value={text}
          onChange={(e) => {
            setText(e.target.value);
            e.target.style.height = "auto";
            e.target.style.height = Math.min(e.target.scrollHeight, 160) + "px";
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              handleSubmit();
            }
          }}
          placeholder="输入经营问题（如：生成今日经营日报、排查低库存商品、或测试越权查询 store_002）..."
          disabled={disabled && !streaming}
          rows={1}
          className="flex-1 resize-none px-3.5 py-2.5 rounded-xl bg-background border border-border text-sm placeholder:text-zinc-500 focus:outline-none focus:border-accent disabled:opacity-50"
        />

        {streaming ? (
          <button
            type="button"
            onClick={onStop}
            className="shrink-0 px-4 py-2.5 rounded-xl bg-red-500/20 border border-red-500/30 text-red-400 text-sm font-medium hover:bg-red-500/30 transition-colors"
          >
            停止生成
          </button>
        ) : (
          <button
            type="button"
            onClick={handleSubmit}
            disabled={disabled || !text.trim()}
            className="shrink-0 px-5 py-2.5 rounded-xl bg-accent text-white text-sm font-medium hover:bg-accent/90 disabled:opacity-35 transition-colors"
          >
            发送
          </button>
        )}
      </div>
    </div>
  );
}
