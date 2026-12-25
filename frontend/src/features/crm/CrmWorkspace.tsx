"use client";

import { useEffect, useState } from "react";
import { getJson } from "@/lib/api";
import "./crm.css";

type Customer = {
  customer_id: string;
  name: string;
  channel: string;
  tier: string;
  points: number;
  growth: number;
  marketing_opt_in: boolean;
  tags: { value: string; source: string }[];
  rfm: {
    recency_days: number | null;
    frequency: number;
    monetary_cents: number;
    lifecycle: string;
    high_value_dormant?: boolean;
  };
};

type Segment = { segment_id: string; name: string; count: number; as_of: string };

type Overview = {
  store_id: string;
  as_of: string;
  simulation_generation: number;
  simulation_digest: string;
  customer_count: number;
  dormant_high_value: number;
  customers: Customer[];
  segments: Segment[];
};

export default function CrmWorkspace({ store, readOnly }: { store: string; readOnly: boolean }) {
  const [data, setData] = useState<Overview | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [draft, setDraft] = useState<string>("");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  const load = () => {
    getJson<Overview>(`/api/crm/${encodeURIComponent(store)}/overview`)
      .then((res) => {
        setData(res);
        setError("");
      })
      .catch((e) => setError(e instanceof Error ? e.message : "加载 CRM 失败"));
  };

  useEffect(() => {
    const c = new AbortController();
    getJson<Overview>(`/api/crm/${encodeURIComponent(store)}/overview`)
      .then((res) => {
        if (!c.signal.aborted) {
          setData(res);
          setSelected([]);
          setDraft("");
        }
      })
      .catch((e) => {
        if (!c.signal.aborted) setError(e instanceof Error ? e.message : "加载 CRM 失败");
      });
    return () => c.abort();
  }, [store]);

  const freezeHighValue = async () => {
    setNotice("");
    try {
      const seg = await getJson<{ segment_id: string; count: number }>(`/api/crm/${store}/segments`, {
        name: "高价值沉睡(>=60d,>1000元)",
        as_of: "2026-12-25",
        min_recency_days: 60,
        min_monetary_cents: 100000,
        require_opt_in: true,
      });
      setNotice(`已冻结客群快照 ${seg.segment_id}，命中 ${seg.count} 人（改标签不影响已冻结名单）。`);
      load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "冻结失败");
    }
  };

  const generateAiDraft = async () => {
    if (!selected.length) {
      setNotice("请先勾选至少 1 位客户。");
      return;
    }
    setNotice("");
    try {
      const res = await getJson<{ copy_draft: string; recommended_tags: string[]; persisted: boolean }>(
        `/api/multi-agent/${encodeURIComponent(store)}/drafts`,
        { customer_ids: selected, goal: "沉睡会员召回草案" },
      );
      setDraft(`${res.copy_draft}\n推荐标签（仅建议，未落库）：${res.recommended_tags.join("、")}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "生成草案失败");
    }
  };

  if (error) return <section className="crm-page"><p role="alert">{error}</p></section>;
  if (!data) return <section className="crm-page"><p>正在加载 CRM 档案…</p></section>;

  return (
    <section className="crm-page" aria-label="CRM 客户工作台">
      <header className="crm-head">
        <div>
          <h2>CRM 客户与模拟交易 · {data.store_id}</h2>
          <small>业务日 {data.as_of} · 模拟代次 gen={data.simulation_generation} · 摘要 {data.simulation_digest.slice(0, 12)}</small>
        </div>
        {!readOnly && (
          <div className="crm-actions">
            <button type="button" onClick={freezeHighValue}>冻结沉睡客群</button>
            <button type="button" className="primary" onClick={generateAiDraft}>选中客群生成 AI 草案</button>
          </div>
        )}
      </header>

      {notice && <p role="status">{notice}</p>}
      {draft && (
        <article className="crm-card">
          <strong>AI 营销草案（仅草案，未写入标签/发券回执）</strong>
          <pre style={{ whiteSpace: "pre-wrap", margin: 0 }}>{draft}</pre>
          <button type="button" onClick={() => setDraft("")}>取消建议</button>
        </article>
      )}

      <div className="crm-kpis">
        <div><span>客户总数</span><strong>{data.customer_count}</strong></div>
        <div><span>高价值沉睡候选</span><strong>{data.dormant_high_value}</strong></div>
        <div><span>已冻结分群快照</span><strong>{data.segments.length}</strong></div>
        <div><span>模拟代次</span><strong>gen-{data.simulation_generation}</strong></div>
      </div>

      <div className="crm-card">
        <h3>360° 客户档案与 RFM（R / F / M）</h3>
        <table className="crm-table">
          <thead>
            <tr><th>选择</th><th>客户</th><th>渠道</th><th>等级 / 积分</th><th>R（天）</th><th>F</th><th>M（元）</th><th>状态</th></tr>
          </thead>
          <tbody>
            {data.customers.map((c) => (
              <tr key={c.customer_id}>
                <td>
                  <input
                    type="checkbox"
                    aria-label={`选择 ${c.name}`}
                    checked={selected.includes(c.customer_id)}
                    onChange={(e) => setSelected((prev) => e.target.checked ? [...prev, c.customer_id] : prev.filter((x) => x !== c.customer_id))}
                  />
                </td>
                <td>{c.name}</td>
                <td>{c.channel}</td>
                <td>{c.tier} · {c.points}</td>
                <td>{c.rfm.recency_days ?? "-"}</td>
                <td>{c.rfm.frequency}</td>
                <td>{(c.rfm.monetary_cents / 100).toFixed(2)}</td>
                <td>{c.marketing_opt_in ? c.rfm.lifecycle : "已退订"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
