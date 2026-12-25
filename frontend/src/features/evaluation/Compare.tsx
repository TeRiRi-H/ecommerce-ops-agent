"use client";

import { useEffect, useState } from "react";
import { getJson } from "@/lib/api";
import "./evaluation.css";

type Candidate = {
  candidate_id: string;
  round_no: number;
  target_type: string;
  target_id: string;
  state: string;
  base_version: number;
  content_digest: string;
  diff_text: string;
  rationale: string;
  rejection_reasons: string[];
  holdout_report?: {
    core?: { baseline_pass: number; candidate_pass: number; total: number; regressed: string[] };
    holdout?: { baseline_pass: number; candidate_pass: number; total: number; fixed: string[]; regressed: string[]; new_hard_errors: string[] };
  };
};

type Payload = {
  mode: string;
  store_id: string;
  provenance: string;
  current_version: number;
  candidates: Candidate[];
};

const STATE_LABEL: Record<string, string> = {
  draft: "草稿",
  pending_approval: "待发布人批准",
  rejected: "已拒绝",
  published: "已发布",
};

export default function Compare({ store = "store_001" }: { store?: string }) {
  const [data, setData] = useState<Payload | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    getJson<Payload>(`/api/improvement/${encodeURIComponent(store)}`)
      .then(setData)
      .catch((e) => setError(e instanceof Error ? e.message : "加载 RSI 对比失败"));
  }, [store]);

  if (error) return <p className="p-5 text-xs text-red-400">{error}</p>;
  if (!data) return <p className="p-5 text-xs text-muted">正在读取策略候选与配对报告…</p>;

  return (
    <div className="flex-1 overflow-y-auto p-5 compare-panel">
      <div>
        <h3 className="font-semibold">RSI 策略差异与配对验收 · {store}</h3>
        <p className="text-xs text-muted mt-1">
          {data.provenance} · 当前店铺版本 v{data.current_version}。仅可修改受控 Prompt/Skill 业务文本，发布需独立发布人权限且仅影响本店新任务。
        </p>
      </div>
      {data.candidates.length === 0 && <p className="text-xs text-muted">当前店铺暂无候选版本。</p>}
      {data.candidates.map((cand) => {
        const core = cand.holdout_report?.core;
        const hold = cand.holdout_report?.holdout;
        const ok = cand.state === "pending_approval" || cand.state === "published";
        return (
          <article key={cand.candidate_id} className="compare-card">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <strong>
                第 {cand.round_no} 轮 · {cand.target_id}（{cand.candidate_id}）
              </strong>
              <span className={`compare-badge ${ok ? "pass" : "fail"}`}>
                {STATE_LABEL[cand.state] || cand.state}
              </span>
            </div>
            <p className="text-xs text-zinc-300 mt-1">{cand.rationale}</p>
            <div className="compare-badges">
              <span className="compare-badge">SHA256 {cand.content_digest.slice(0, 12)}</span>
              <span className="compare-badge">基线 v{cand.base_version}</span>
              {core && (
                <span className={`compare-badge ${core.regressed.length ? "fail" : "pass"}`}>
                  旧基线 {core.candidate_pass}/{core.total}（退化 {core.regressed.length}）
                </span>
              )}
              {hold && (
                <span className={`compare-badge ${hold.new_hard_errors.length || !hold.fixed.length ? "fail" : "pass"}`}>
                  独立验收 {hold.candidate_pass}/{hold.total}（修复 {hold.fixed.length} / 新增硬错 {hold.new_hard_errors.length}）
                </span>
              )}
            </div>
            <pre className="compare-diff">{cand.diff_text}</pre>
            {cand.rejection_reasons.length > 0 && (
              <p className="text-xs text-red-300 mt-2">
                拒绝原因：{cand.rejection_reasons.join("；")}
              </p>
            )}
          </article>
        );
      })}
    </div>
  );
}
