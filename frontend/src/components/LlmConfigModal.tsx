"use client";

import { useState } from "react";
import { LlmSettings } from "@/lib/types";

interface Props {
  open: boolean;
  settings: LlmSettings;
  onSave: (next: LlmSettings) => void;
  onClose: () => void;
}

const PRESETS = [
  { label: "DeepSeek", baseUrl: "https://api.deepseek.com/v1", model: "deepseek-chat" },
  { label: "通义千问 (DashScope)", baseUrl: "https://dashscope.aliyuncs.com/compatible-mode/v1", model: "qwen-plus" },
  { label: "硅基流动", baseUrl: "https://api.siliconflow.cn/v1", model: "Qwen/Qwen2.5-72B-Instruct" },
  { label: "OpenAI", baseUrl: "https://api.openai.com/v1", model: "gpt-4o-mini" },
];

export default function LlmConfigModal({ open, settings, onSave, onClose }: Props) {
  const [draft, setDraft] = useState<LlmSettings>(settings);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4">
      <div className="w-full max-w-lg rounded-2xl border border-border bg-card p-5 space-y-4 shadow-2xl">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-base font-semibold text-white">
              模型 API 配置（OpenAI 兼容接口）
            </h2>
            <p className="text-xs text-muted mt-0.5">
              默认免 Key 演示模式已内置真实 SQL 校验与 DuckDB 执行；填入 Key 可切换为 Live LLM 推理
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="text-xs text-muted hover:text-white px-2 py-1 rounded bg-zinc-800"
          >
            关闭
          </button>
        </div>

        <div className="space-y-1.5">
          <span className="text-xs text-muted">快捷服务商预设</span>
          <div className="flex flex-wrap gap-1.5">
            {PRESETS.map((p) => (
              <button
                key={p.label}
                type="button"
                onClick={() =>
                  setDraft((prev) => ({
                    ...prev,
                    baseUrl: p.baseUrl,
                    model: p.model,
                    forceDemo: false,
                  }))
                }
                className="px-2.5 py-1 rounded-md border border-border bg-background text-xs text-zinc-300 hover:border-accent hover:text-white transition-colors"
              >
                {p.label}
              </button>
            ))}
          </div>
        </div>

        <div className="space-y-3">
          <div>
            <label className="block text-xs text-muted mb-1">Base URL</label>
            <input
              type="text"
              value={draft.baseUrl}
              onChange={(e) => setDraft({ ...draft, baseUrl: e.target.value })}
              placeholder="https://api.deepseek.com/v1"
              className="w-full px-3 py-2 rounded-lg bg-background border border-border text-xs font-mono focus:outline-none focus:border-accent"
            />
          </div>

          <div>
            <label className="block text-xs text-muted mb-1">Model 名称</label>
            <input
              type="text"
              value={draft.model}
              onChange={(e) => setDraft({ ...draft, model: e.target.value })}
              placeholder="deepseek-chat"
              className="w-full px-3 py-2 rounded-lg bg-background border border-border text-xs font-mono focus:outline-none focus:border-accent"
            />
          </div>

          <div>
            <label className="block text-xs text-muted mb-1">
              API Key（仅保存在当前浏览器会话内存中，不落盘）
            </label>
            <input
              type="password"
              value={draft.apiKey}
              onChange={(e) => setDraft({ ...draft, apiKey: e.target.value })}
              placeholder="留空则继续使用免 Key 演示模式"
              className="w-full px-3 py-2 rounded-lg bg-background border border-border text-xs font-mono focus:outline-none focus:border-accent"
            />
          </div>

          <label className="flex items-center gap-2 text-xs text-zinc-300 cursor-pointer">
            <input
              type="checkbox"
              checked={draft.forceDemo}
              onChange={(e) => setDraft({ ...draft, forceDemo: e.target.checked })}
              className="rounded border-border"
            />
            强制使用免 Key 演示模式（即使已配置后端 Key 也不消耗 Token）
          </label>
        </div>

        <div className="flex items-center justify-between pt-2 border-t border-border">
          <button
            type="button"
            onClick={() => {
              const reset: LlmSettings = {
                apiKey: "",
                baseUrl: "https://api.deepseek.com/v1",
                model: "deepseek-chat",
                forceDemo: true,
              };
              setDraft(reset);
              onSave(reset);
              onClose();
            }}
            className="text-xs text-muted hover:text-white"
          >
            恢复默认演示模式
          </button>

          <button
            type="button"
            onClick={() => {
              onSave(draft);
              onClose();
            }}
            className="px-4 py-2 rounded-lg bg-accent text-white text-xs font-medium hover:bg-accent/90 transition-colors"
          >
            保存配置
          </button>
        </div>
      </div>
    </div>
  );
}
