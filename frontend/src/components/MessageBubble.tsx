"use client";

import { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { ChatMessage, SqlGuardResult } from "@/lib/types";

export const toolLabels: Record<string, string> = {
  sales: "成交概览", channels: "渠道占比", products: "热销商品", members: "会员分层",
  diagnose: "GMV 诊断", inventory: "补货排查", daily: "经营日报",
};

interface Props {
  message: ChatMessage;
}

function SqlBlock({ sql, intent }: { sql: string; intent?: string }) {
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(sql);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      // ignore clipboard restrictions
    }
  };

  return (
    <div className="my-2 rounded-xl border border-border bg-zinc-950/80 overflow-hidden">
      <div className="flex items-center justify-between px-3 py-2 bg-zinc-900/90 border-b border-border/70">
        <button
          type="button"
          onClick={() => setOpen(!open)}
          className="flex items-center gap-2 text-xs text-zinc-300 hover:text-white transition-colors"
        >
          <span className="font-mono text-sky-400">SQL</span>
          {intent && (
            <span className="text-[11px] text-muted">· {intent}</span>
          )}
          <span className="text-[11px] text-zinc-500">{open ? "收起" : "展开"}</span>
        </button>
        <button
          type="button"
          onClick={handleCopy}
          className="text-[11px] text-muted hover:text-white px-2 py-0.5 rounded bg-zinc-800/80 transition-colors"
        >
          {copied ? "已复制" : "复制 SQL"}
        </button>
      </div>
      {open && (
        <pre className="p-3 text-xs font-mono overflow-x-auto text-sky-100/90 leading-relaxed">
          {sql}
        </pre>
      )}
    </div>
  );
}

function AstGuardCard({ guard }: { guard: SqlGuardResult }) {
  const [showChecks, setShowChecks] = useState(!guard.passed);

  return (
    <div
      className={`my-2 rounded-xl border px-3.5 py-2.5 text-xs ${
        guard.passed
          ? "border-emerald-500/30 bg-emerald-500/5"
          : "border-red-500/40 bg-red-500/10"
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span
            className={`inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-medium ${
              guard.passed
                ? "bg-emerald-500/20 text-emerald-300"
                : "bg-red-500/20 text-red-300"
            }`}
          >
            {guard.passed ? "AST 安全校验通过" : "AST 安全护栏拦截"}
          </span>
          <span className="font-mono text-[11px] text-zinc-400">
            类型: {guard.statement_type}
          </span>
          <span className="font-mono text-[11px] text-zinc-400">
            租户范围: {guard.tenant_scope}
          </span>
          {guard.limit_enforced && (
            <span className="font-mono text-[11px] text-zinc-400">
              LIMIT {guard.limit_enforced}
            </span>
          )}
        </div>
        <button
          type="button"
          onClick={() => setShowChecks(!showChecks)}
          className="text-[11px] text-muted hover:text-foreground underline-offset-2 hover:underline"
        >
          {showChecks ? "隐藏" : "查看"} {guard.checks.length} 项明细
        </button>
      </div>

      {guard.blocked_reason && (
        <p className="mt-2 text-xs text-red-300 font-medium">
          拦截原因：{guard.blocked_reason}
        </p>
      )}

      {showChecks && guard.checks.length > 0 && (
        <div className="mt-2.5 pt-2 border-t border-border/60 space-y-1">
          {guard.checks.map((item, idx) => (
            <div key={idx} className="flex items-start gap-2 text-[11px]">
              <span
                className={`mt-0.5 shrink-0 font-bold ${
                  item.passed ? "text-emerald-400" : "text-red-400"
                }`}
              >
                {item.passed ? "✓" : "✕"}
              </span>
              <span className="text-zinc-300 font-medium shrink-0">{item.name}：</span>
              <span className="text-zinc-400">{item.detail}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function ResultsTable({
  rows,
  elapsedMs,
}: {
  rows: Record<string, unknown>[];
  elapsedMs: number;
}) {
  if (!rows.length) return null;
  const cols = Object.keys(rows[0]);

  return (
    <div className="my-2 overflow-hidden rounded-xl border border-border bg-zinc-950/50">
      <div className="flex items-center justify-between px-3 py-1.5 bg-zinc-900/70 border-b border-border text-[11px] text-muted">
        <span>查询结果（{rows.length} 行）</span>
        <span className="font-mono">{elapsedMs} ms</span>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-xs">
          <thead>
            <tr className="bg-zinc-900/50">
              {cols.map((c) => (
                <th
                  key={c}
                  className="px-3 py-2 text-left font-medium text-muted whitespace-nowrap"
                >
                  {c}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.slice(0, 15).map((row, i) => (
              <tr
                key={i}
                className="border-t border-border/60 hover:bg-zinc-900/40"
              >
                {cols.map((c) => (
                  <td
                    key={c}
                    className="px-3 py-1.5 whitespace-nowrap text-zinc-200 font-mono text-[11px]"
                  >
                    {String(row[c] ?? "")}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length > 15 && (
        <p className="px-3 py-1.5 text-[11px] text-muted border-t border-border/60">
          已展示前 15 行，共 {rows.length} 行
        </p>
      )}
    </div>
  );
}

function MiniBarChart({ rows }: { rows: Record<string, unknown>[] }) {
  if (!rows.length) return null;
  const keys = Object.keys(rows[0]);
  if (keys.length < 2) return null;

  const labelKey = keys[0];
  const numericKey = keys.find((k) => {
    const val = Number(rows[0][k]);
    return k !== labelKey && !Number.isNaN(val);
  });
  if (!numericKey) return null;

  const items = rows.slice(0, 7).map((r) => ({
    label: String(r[labelKey] ?? "-"),
    value: Number(r[numericKey] ?? 0) || 0,
  }));
  const maxVal = Math.max(...items.map((x) => x.value), 1);

  return (
    <div className="my-2 rounded-xl border border-border bg-zinc-950/60 p-3">
      <div className="flex items-center justify-between mb-2">
        <span className="text-[11px] font-medium text-zinc-300">
          指标分布对比（{numericKey}）
        </span>
        <span className="text-[10px] text-muted">基于真实 SQL 结果渲染</span>
      </div>
      <div className="space-y-2">
        {items.map((item, idx) => {
          const pct = Math.max(4, Math.round((item.value / maxVal) * 100));
          return (
            <div key={idx} className="space-y-0.5">
              <div className="flex justify-between text-[11px]">
                <span className="text-zinc-300 truncate max-w-[60%]">{item.label}</span>
                <span className="font-mono text-sky-300">
                  {item.value.toLocaleString("zh-CN")}
                </span>
              </div>
              <div className="h-2 rounded-full bg-zinc-800 overflow-hidden">
                <div
                  className="h-full rounded-full bg-gradient-to-r from-blue-500 to-cyan-400"
                  style={{ width: `${pct}%` }}
                />
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

export default function MessageBubble({ message }: Props) {
  if (message.role === "user") {
    return (
      <div className="flex justify-end">
        <div className="max-w-[82%] px-4 py-2.5 rounded-2xl rounded-br-sm bg-accent text-white text-sm leading-relaxed shadow-sm">
          {message.content}
        </div>
      </div>
    );
  }

  return (
    <div className="flex justify-start">
      <div className="w-full min-w-0 max-w-full space-y-2 rounded-2xl border border-border/80 bg-white px-4 py-3.5">
        {message.skillInfo && (
          <div className="flex flex-wrap items-center gap-2 text-[11px]">
            <span className="px-2 py-0.5 rounded-md bg-accent/15 text-blue-700 border border-accent/25 font-medium">
              Skill · {message.skillInfo.skill_name}
            </span>
            <span className="px-2 py-0.5 rounded-md bg-zinc-800 text-zinc-300 font-mono">
              {message.skillInfo.runtime_mode === "pi" ? "Pi · " + message.skillInfo.model
                : message.skillInfo.runtime_mode === "live_llm"
                ? `Live LLM: ${message.skillInfo.model}`
                : "免 Key 演示引擎"}
            </span>
            <span className="text-muted font-mono">
              店铺上下文: {message.skillInfo.trusted_store_id}
            </span>
          </div>
        )}

        {message.notice && (
          <div className="px-3 py-1.5 rounded-lg bg-amber-500/10 border border-amber-500/30 text-xs text-amber-900">
            {message.notice}
          </div>
        )}

        {message.tools?.length ? (
          <div className="flex flex-wrap gap-2 items-center py-1" aria-label="工具执行记录">
            {message.tools.map((tool, index) => (
              <span key={index} className="rounded-md bg-slate-100 text-slate-700 text-xs px-3 py-2">
                {tool.ok === undefined ? (message.status ? "中止" : "执行中") : tool.ok ? "✓" : "未完成"}
                {" "}{[toolLabels[tool.name], tool.args.period, tool.args.channel].filter(Boolean).join(" · ")}
              </span>
            ))}
            {!!message.modelCalls && <span className="text-xs text-slate-500">模型请求 {message.modelCalls} 次</span>}
          </div>
        ) : null}
        {message.corrections?.map((reason, i) => (
          <p key={i} className="text-xs text-amber-800">工具调用校验 · {reason}</p>
        ))}
        {message.content && (
          <div className="prose prose-sm max-w-none text-sm leading-relaxed text-slate-800 pt-1">
            <ReactMarkdown
              remarkPlugins={[remarkGfm]}
              components={{
                h3: ({ children, ...props }) => (
                  <h3 className="text-base font-semibold text-slate-900 mt-2 mb-2" {...props}>
                    {children}
                  </h3>
                ),
                ul: ({ children, ...props }) => (
                  <ul className="list-disc pl-5 space-y-1 my-1.5" {...props}>
                    {children}
                  </ul>
                ),
                li: ({ children, ...props }) => (
                  <li className="text-slate-800" {...props}>
                    {children}
                  </li>
                ),
                blockquote: ({ children, ...props }) => (
                  <blockquote
                    className="border-l-2 border-accent/60 pl-3 py-0.5 text-xs text-muted my-2"
                    {...props}
                  >
                    {children}
                  </blockquote>
                ),
                table: ({ children, ...props }) => (
                  <div className="overflow-x-auto my-2 rounded-lg border border-border">
                    <table className="w-full text-xs" {...props}>
                      {children}
                    </table>
                  </div>
                ),
                th: ({ children, ...props }) => (
                  <th
                    className="px-3 py-2 text-left font-medium text-muted bg-zinc-900 whitespace-nowrap"
                    {...props}
                  >
                    {children}
                  </th>
                ),
                td: ({ children, ...props }) => (
                  <td
                    className="px-3 py-1.5 border-t border-border whitespace-nowrap text-zinc-300"
                    {...props}
                  >
                    {children}
                  </td>
                ),
                code: ({ children, className, ...props }) => {
                  const isBlock = className?.includes("language-");
                  if (isBlock) {
                    return (
                      <pre className="p-3 rounded-lg bg-zinc-950 overflow-x-auto text-xs">
                        <code className="text-zinc-300" {...props}>
                          {children}
                        </code>
                      </pre>
                    );
                  }
                  return (
                    <code
                      className="px-1.5 py-0.5 rounded bg-zinc-800 text-sky-300 text-xs font-mono"
                      {...props}
                    >
                      {children}
                    </code>
                  );
                },
              }}
            >
              {message.content}
            </ReactMarkdown>
          </div>
        )}
        {message.chartRows && message.chartRows.length > 1 && <MiniBarChart rows={message.chartRows} />}
        {message.repair && <p className="text-amber-300 text-xs">字段绑定失败，已尝试修正一次。可展开查看两次执行记录。</p>}
        <Audit message={message} expanded={message.skillInfo?.skill_id === "adhoc_query"} />
      </div>
    </div>
  );
}

export function Audit({ message, expanded = false }: { message: ChatMessage; expanded?: boolean }) {
  const steps = message.tools?.flatMap(tool => tool.trace ?? []) ?? [];
  if (message.guard && message.execResult) {
    if (message.repair) steps.push(message.repair);
    steps.push({ ...message.execResult, name: message.intent ?? "经营查询", guard: message.guard },
      ...(message.evidence?.trace ?? []));
  }
  if (!steps.length) return null;
  return (
    <details open={expanded || steps.some(step => !step.ok)} className="mt-4 rounded-xl bg-card p-3 text-foreground text-xs">
      <summary className="cursor-pointer">查看取数依据 · {steps.length} 次查询 · SQL、校验与结果</summary>
      {steps.map((step, index) => (
        <div key={index} className="pt-2">
          <SqlBlock sql={step.guard.rewritten_sql || step.guard.original_sql} intent={step.name} />
          <AstGuardCard guard={step.guard} />
          {!step.ok && <p className="text-red-300 break-words">{step.message}</p>}
          <ResultsTable rows={step.rows} elapsedMs={step.elapsed_ms} />
        </div>
      ))}
    </details>
  );
}
