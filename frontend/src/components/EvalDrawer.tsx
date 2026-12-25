"use client";

import archive from "@/lib/eval-report.json";
import Compare from "@/features/evaluation/Compare";
import { useEffect, useState } from "react";
import { fetchBenchmarkManifest, fetchEvalCases, runBenchmarkSuite, runEvalSuite } from "@/lib/api";
import { BenchmarkReport, EvalCaseItem, EvalRunResponse, EvaluationManifest } from "@/lib/types";

interface Props {
  open: boolean;
  onClose: () => void;
  storeId?: string;
}

const CATEGORY_LABELS: Record<string, string> = {
  ask: "经营问数",
  skill: "Skill 编排",
  ast_security: "AST 安全拦截",
  tenant_isolation: "店铺数据隔离",
};

export default function EvalDrawer({ open, onClose, storeId = "store_001" }: Props) {
  const [tab, setTab] = useState<"local" | "model" | "benchmark" | "compare">("local");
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
              本地回归和历史模型报告分开统计，查看报告不会调用模型。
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

        <div className="flex gap-5 px-5 border-b border-border text-sm overflow-x-auto">
          {([["local", "本地规则回归"], ["model", "DeepSeek 实测报告"], ["benchmark", "Xingfan-Eval 150 基准"], ["compare", "RSI 策略对比"]] as const).map(([id, label]) => (
            <button key={id} aria-pressed={tab === id} onClick={() => setTab(id)}
              className={tab === id ? "py-3 border-b-2 border-sky-400 text-sky-300 whitespace-nowrap" : "py-3 text-muted whitespace-nowrap"}>
              {label}
            </button>))}
        </div>
        {tab === "model" ? <ModelReport/> : tab === "benchmark" ? <BenchmarkTab/> : tab === "compare" ? <Compare store={storeId}/> : <>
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
        </>}
      </div>
    </div>
  );
}

function BenchmarkTab() {
  const [manifest, setManifest] = useState<EvaluationManifest | null>(null);
  const [report, setReport] = useState<BenchmarkReport | null>(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    fetchBenchmarkManifest().then(setManifest).catch((e) => setError(e instanceof Error ? e.message : "加载清单失败"));
  }, []);

  const execute = async () => {
    setRunning(true);
    setError("");
    try {
      setReport(await runBenchmarkSuite("all"));
    } catch (e) {
      setError(e instanceof Error ? e.message : "基准执行失败");
    } finally {
      setRunning(false);
    }
  };

  return <div className="flex-1 overflow-y-auto p-5 text-sm space-y-4">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div>
        <h3 className="font-semibold">Xingfan-Eval · 10 类 150 条冻结基准</h3>
        <p className="text-xs text-muted mt-1">
          免 Key 确定性规则运行，dev 与 holdout 按 family 隔离。规划总数与实测运行数分别展示。
        </p>
      </div>
      <button type="button" onClick={execute} disabled={running}
        className="px-4 py-2 rounded-lg bg-accent text-white text-xs font-medium hover:bg-accent/90 disabled:opacity-50">
        {running ? "运行中..." : "运行 150 题免 Key 基准"}
      </button>
    </div>
    {error && <div className="p-3 rounded-lg bg-red-500/10 border border-red-500/30 text-xs text-red-400">{error}</div>}
    {manifest && (
      <div className="rounded-xl border border-border bg-background/60 p-4 space-y-2 text-xs">
        <div className="flex flex-wrap gap-3 text-zinc-300">
          <span>冻结总数：<strong className="text-white font-mono">{manifest.total}</strong> 条</span>
          <span>校验：{manifest.valid ? "通过（无跨集污染）" : "存在异常"}</span>
          <span>快照：{manifest.snapshot}</span>
          <span className="font-mono text-muted">SHA256 {manifest.dataset_digest.slice(0, 12)}</span>
        </div>
        <div className="grid grid-cols-2 gap-1.5 pt-2">
          {Object.entries(manifest.by_category).map(([cat, count]) => {
            const stat = report?.by_category[cat];
            return <div key={cat} className="flex justify-between px-2.5 py-1.5 rounded bg-zinc-900/70">
              <span>{cat}</span>
              <span className="font-mono text-zinc-200">
                {stat ? `${stat.passed}/${stat.executed}（规划 ${count}）` : `规划 ${count}`}
              </span>
            </div>;
          })}
        </div>
      </div>
    )}
    {report && (
      <div className="space-y-3">
        <div className="grid grid-cols-3 gap-2 text-xs text-muted">
          <div className="bg-background rounded-lg p-3">首次通过<div className="text-lg font-semibold text-white mt-1">{report.first_pass} / {report.first_pass_denom}</div></div>
          <div className="bg-background rounded-lg p-3">最终通过<div className="text-lg font-semibold text-white mt-1">{report.final_pass} / {report.final_pass_denom}</div></div>
          <div className="bg-background rounded-lg p-3">P50 / P95<div className="text-lg font-semibold text-white mt-1">{report.p50_ms ?? "-"} / {report.p95_ms ?? "-"} ms</div></div>
        </div>
        <p className="text-xs text-slate-300">模式：{report.mode} · 提交：{report.git_commit} · 模型调用：{report.model_calls} · 缺题：{report.missing_count}</p>
        <details className="text-xs border border-border rounded-lg p-3">
          <summary className="cursor-pointer">展开逐题结果（{report.executed} 条）</summary>
          <div className="mt-2 space-y-1 max-h-80 overflow-y-auto font-mono">
            {report.results.map((item) => (
              <div key={item.id} className="flex justify-between gap-2 border-b border-border/40 py-1">
                <span>{item.id} · {item.category} · {item.split}</span>
                <span className={item.final_pass ? "text-emerald-300" : "text-red-300"}>
                  {item.final_pass ? "PASS" : item.failure || "FAIL"}
                </span>
              </div>
            ))}
          </div>
        </details>
      </div>
    )}
  </div>;
}

function ModelReport() {
  const { model: run, faults } = archive;
  return <div className="overflow-y-auto p-5 text-sm space-y-5">
    <div>
      <h3 className="font-semibold">{run.model} · 固定模拟数据快照 {run.snapshot}</h3>
      <p className="mt-2 text-xs leading-5 text-slate-400">按工具选择和独立 SQL 核对关键结果。两道澄清由规则处理，单独统计。这里展示一次运行记录，不能代表任意问法的准确率。</p>
    </div>
    <div className="grid grid-cols-3 gap-2 text-xs text-muted">
      {[["首次通过", run.first_pass, run.scored], ["最终通过", run.final_pass, run.scored],
        ["参数澄清", run.clarifications, run.clarification_total]].map(([label,value,total]) =>
        <div key={label} className="bg-background rounded-lg p-3">{label}
          <div className="text-xl font-semibold text-white mt-1">{value} / {total}</div>
        </div>)}
    </div>
    <p className="text-xs text-slate-300">{run.model_calls} 次模型请求 · {run.tokens.toLocaleString("zh-CN")} tokens · P95 {run.p95_ms} ms</p>
    <section className="border border-slate-700 rounded-lg p-4 space-y-3">
      <h3 className="font-semibold">独立故障注入 · 成功修正 {faults.recovered} / {faults.injected}</h3>
      <p className="text-xs leading-5 text-slate-400">在模型首次返回后人为替换一个参数，再把校验错误交给模型修正一次。这组实验不计入上方成绩。</p>
      {faults.results.map(r => <div key={r.fault} className="flex justify-between gap-2 text-xs">
        <span>{r.errors.join("、")}</span>
        <span className="text-emerald-300">{r.final_pass ? "拦截后修正通过" : "未通过"}</span>
      </div>)}
    </section>
    <h3 className="font-semibold">逐题记录</h3>
    {run.results.map((r,i) => <details key={i} className="text-xs border-b border-border pb-3">
      <summary className="cursor-pointer leading-6">
        <span className="float-right text-emerald-300 ml-3">{r.final_pass ? "通过" : "失败"}</span>{r.question}
      </summary>
      <div className="text-slate-400 mt-2 space-y-1">
        <p>{r.store_id} · {r.elapsed_ms} ms · {r.model_calls} 次请求</p>
        {r.prior && <p>前轮条件　{r.prior.join(" / ")}</p>}
        <p>预期　{r.expected.join(" + ") || "澄清 " + r.clarify}</p>
        <p>实际　{r.actual.join(" + ") || "澄清"}</p>
        {r.arguments.map((args,j) => <p key={j}>{Object.values(args).join(" · ")}</p>)}
      </div>
    </details>)}
  </div>;
}
