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

  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const handleSubmit = () => {
    const trimmed = text.trim();
    if (!trimmed || disabled) return;
    onSend(trimmed, "generate");
    setText("");
    if (textareaRef.current) {
      textareaRef.current.style.height = "auto";
    }
  };

  return (
    <div className="border-t border-border bg-white px-4 py-3">
      <div className="text-xs text-muted mb-2">{storeName}</div>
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
            if (!e.nativeEvent.isComposing && e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              handleSubmit();
            }
          }}
          placeholder="例如，近 7 天各渠道的成交占比是多少？"
          disabled={disabled && !streaming}
          rows={1}
          className="min-w-0 flex-1 resize-none px-3.5 py-2.5 rounded-xl bg-slate-50 border border-border text-sm placeholder:text-zinc-500 focus:outline-none focus:border-accent disabled:opacity-50"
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
