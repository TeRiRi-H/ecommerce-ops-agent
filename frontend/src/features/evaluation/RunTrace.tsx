"use client";

import type { Detail } from "@/features/tasks/client";
import { roles } from "@/features/tasks/AgentSettings";
import "./evaluation.css";

function parseMs(value?: string): number | null {
  if (!value) return null;
  const parsed = Date.parse(value);
  return Number.isNaN(parsed) ? null : parsed;
}

function mergeActiveMs(intervals: [number, number][]): number {
  const valid = intervals.filter(([s, e]) => e > s).sort((a, b) => a[0] - b[0]);
  if (!valid.length) return 0;
  let total = 0;
  let [curS, curE] = valid[0];
  for (let i = 1; i < valid.length; i += 1) {
    const [s, e] = valid[i];
    if (s <= curE) {
      curE = Math.max(curE, e);
    } else {
      total += curE - curS;
      curS = s;
      curE = e;
    }
  }
  return total + (curE - curS);
}

export default function RunTrace({ task }: { task: Detail }) {
  const intervals: [number, number][] = [];
  for (const r of task.runs) {
    const s = parseMs(r.detail.started_at);
    const e = parseMs(r.detail.ended_at);
    if (s !== null && e !== null && e > s) {
      intervals.push([s, e]);
    } else if (s !== null && typeof r.detail.active_ms === "number" && r.detail.active_ms > 0) {
      intervals.push([s, s + r.detail.active_ms]);
    }
  }
  const activeMs = task.trace?.timing.active_ms ?? mergeActiveMs(intervals);
  const wallMs = task.trace?.timing.wall_ms ?? (
    intervals.length
      ? Math.max(...intervals.map((x) => x[1])) - Math.min(...intervals.map((x) => x[0]))
      : activeMs
  );
  const waitMs = task.trace?.timing.wait_ms ?? Math.max(0, wallMs - activeMs);
  const attempts = task.usage.attempts || [];
  const hasUnknownCost = attempts.some((a) => a.cost_micro == null || !a.price_version);
  const knownCost = attempts.reduce((sum, a) => sum + (typeof a.cost_micro === "number" ? a.cost_micro : 0), 0);
  const costLabel = task.trace
    ? task.trace.cost.status === "known" && task.trace.cost.total_cost_micro !== null
      ? `¥${(task.trace.cost.total_cost_micro / 1_000_000).toFixed(4)}`
      : "费用未知"
    : !attempts.length
      ? (task.usage.models ? "费用未知" : "¥0（规则模式）")
      : hasUnknownCost
        ? "费用未知"
        : `¥${(knownCost / 1_000_000).toFixed(4)}`;

  return (
    <details className="trace-panel" aria-label="本地运行 Trace">
      <summary>
        <span>本地脱敏 Trace 与成本证据</span>
        <span className="trace-export-tag">
          {task.trace?.export_enabled ? "外部导出已开启（脱敏）" : "仅本地记录 · 外部导出关闭"}
        </span>
      </summary>
      <div className="trace-metrics">
        <div><span>总墙钟耗时</span><strong>{wallMs} ms</strong></div>
        <div><span>主动执行（并行合并）</span><strong>{activeMs} ms</strong></div>
        <div><span>等待/审批耗时</span><strong>{waitMs} ms</strong></div>
        <div><span>成本核算</span><strong>{costLabel}</strong></div>
      </div>
      {hasUnknownCost && attempts.length > 0 && (
        <p className="trace-warn">存在缺价格版本或用量未知的模型尝试，已标记未知，绝不按 0 估算。</p>
      )}
      <ol className="trace-list">
        {task.runs.map((r) => (
          <li key={r.run_id} className={r.parent_id ? "trace-child" : ""}>
            <strong>{roles[r.role] || r.role}</strong>
            <span> · {r.state}</span>
            {r.resume_of && <span> · 恢复自 {r.resume_of.slice(0, 8)}</span>}
            {r.detail.tool && <span> · tool:{r.detail.tool}</span>}
            {r.detail.skill && <span> · skill:{r.detail.skill}</span>}
            {typeof r.detail.active_ms === "number" && <span> · {r.detail.active_ms} ms</span>}
            {r.detail.gap && <div className="trace-warn">{r.detail.gap}</div>}
          </li>
        ))}
      </ol>
      {attempts.length > 0 && (
        <ol className="trace-list">
          {attempts.map((a) => (
            <li key={`${a.attempt}-${a.actual}`}>
              第 {a.attempt} 次 · {a.engine || task.engine} · {a.requested}
              {a.switch ? ` → ${a.actual}（${a.switch}）` : ""}
              {a.failure_category ? ` · 失败分类 ${a.failure_category}` : ""}
              {a.price_version ? ` · 价表 ${a.price_version}` : " · 价表未知"}
              {a.cost_micro == null ? " · 费用未知" : ` · ¥${(a.cost_micro / 1_000_000).toFixed(4)}`}
            </li>
          ))}
        </ol>
      )}
    </details>
  );
}
