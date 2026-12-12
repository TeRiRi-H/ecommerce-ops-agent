"use client";

import { useEffect, useState } from "react";
import { fetchEvalCases, runEvalSuite } from "@/lib/api";
import { EvalCaseItem, EvalRunResponse } from "@/lib/types";

interface Props {
  open: boolean;
  onClose: () => void;
}

const CATEGORY_LABELS: Record<string, string> = {
  ask: "经营问数",
  skill: "Skill 编排",
  ast_security: "AST 安全拦截",
  tenant_isolation: "店铺数据隔离",
};

export default function EvalDrawer({ open, onClose }: Props) {
  const [cases, setCases] = useState<EvalCaseItem[]>([]);
  const [running, setRunning] = useState(false);
  const [report, setReport] = useState<EvalRunResponse | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!open || cases.length > 0) return;
    fetchEvalCases()
      .then((res) => setCases(res.cases))
      .catch((e) => setError(e instanceof Error ? e.message : "加载评测用例失败"));
  }, [open, cases.length]);

  if (!open) return null;

  const handleRun = async () => {
    setRunning(true);
    setError("");
    try {
      const res = await runEvalSuite();
      setReport(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : "评测执行失败");
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/60 backdrop-blur-xs">
      <div className="w-full max-w-2xl bg-card border-l border-border h-full flex flex-col shadow-2xl">
        <div className="px-5 py-4 border-b border-border flex items-center justify-between">
          <div>
            <h2 className="text-base font-semibold text-white">
              Agent 评测与回归套件（Eval）
            </h2>
            <p className="text-xs text-muted mt-0.5">
              覆盖单店问数、经营日报/库存 Skill、AST 注入拦截与跨店隔离回归验证
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="text-xs text-muted hover:text-white px-2.5 py-1.5 rounded-lg bg-zinc-800/80"
          >
            关闭
          </button>
        </div>

        <div className="px-5 py-3 border-b border-border bg-background/50 flex flex-wrap items-center justify-between gap-3">
          <div className="text-xs text-muted">
            已注册评测样例：<span className="text-white font-mono">{cases.length || "…"}</span> 条
          </div>
          <button
            type="button"
            onClick={handleRun}
            disabled={running}
            className="px-4 py-2 rounded-lg bg-accent text-white text-xs font-medium hover:bg-accent/90 disabled:opacity-50 transition-colors"
          >
            {running ? "正在执行回归评测..." : "一键运行全部回归用例"}
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5 space-y-4">
          {error && (
            <div className="p-3 rounded-lg bg-red-500/10 border border-red-500/30 text-xs text-red-400">
              {error}
            </div>
          )}

          {report && (
            <div className="rounded-xl border border-border bg-background/60 p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-3">
                  <span
                    className={`text-2xl font-bold font-mono ${
                      report.pass_rate === 100 ? "text-emerald-400" : "text-amber-400"
                    }`}
                  >
                    {report.pass_rate}%
                  </span>
                  <div className="text-xs text-muted">
                    <div>
                      通过 <span className="text-emerald-400 font-mono">{report.passed}</span> / {report.total} 条
                    </div>
                    <div>总耗时 {report.duration_ms} ms</div>
                  </div>
                </div>

                <div className="flex flex-wrap gap-1.5">
                  {Object.entries(report.by_category).map(([cat, stat]) => (
                    <span
                      key={cat}
                      className="px-2 py-1 rounded-md bg-zinc-900 border border-border text-[11px] text-zinc-300"
                    >
                      {CATEGORY_LABELS[cat] || cat}:{" "}
                      <span className="font-mono text-emerald-400">
                        {stat.passed}/{stat.total}
                      </span>
                    </span>
                  ))}
                </div>
              </div>
            </div>
          )}

          <div className="space-y-2.5">
            {(report ? report.results : cases).map((item) => {
              const hasResult = "passed" in item;
              return (
                <div
                  key={item.case_id}
                  className="rounded-xl border border-border bg-background/40 p-3.5 space-y-2"
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2 min-w-0">
                      <span className="font-mono text-[11px] text-muted">{item.case_id}</span>
                      <span className="text-sm font-medium text-zinc-100 truncate">
                        {item.title}
                      </span>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      <span className="px-2 py-0.5 rounded bg-zinc-800 text-[11px] text-zinc-300">
                        {CATEGORY_LABELS[item.category] || item.category}
                      </span>
                      {hasResult && (
                        <span
                          className={`px-2 py-0.5 rounded text-[11px] font-medium ${
                            item.passed
                              ? "bg-emerald-500/20 text-emerald-300"
                              : "bg-red-500/20 text-red-300"
                          }`}
                        >
                          {item.passed ? "PASS" : "FAIL"}
                        </span>
                      )}
                    </div>
                  </div>

                  <p className="text-xs text-muted">{item.description}</p>

                  <div className="text-[11px] text-zinc-300 bg-zinc-900/70 px-2.5 py-1.5 rounded-lg">
                    输入：<span className="text-sky-300">{item.prompt}</span>{" "}
                    <span className="text-zinc-500 font-mono">({item.trusted_store_id})</span>
                  </div>

                  {hasResult && (
                    <div className="space-y-1.5 pt-1">
                      <div className="flex flex-wrap gap-2 text-[11px] font-mono text-muted">
                        <span>Skill: {item.matched_skill}</span>
                        <span>AST: {item.ast_passed ? "放行" : "拦截"}</span>
                        <span>Rows: {item.row_count}</span>
                        <span>耗时: {item.elapsed_ms}ms</span>
                      </div>
                      <pre className="p-2 rounded bg-zinc-950 text-[11px] font-mono text-zinc-300 overflow-x-auto">
                        {item.generated_sql}
                      </pre>
                      {item.blocked_reason && (
                        <p className="text-[11px] text-amber-300">
                          拦截详情：{item.blocked_reason}
                        </p>
                      )}
                      {item.failure_reasons.length > 0 && (
                        <p className="text-[11px] text-red-400">
                          失败原因：{item.failure_reasons.join("；")}
                        </p>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
}
