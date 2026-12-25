"use client";

import { useEffect, useState } from "react";
import { getJson } from "@/lib/api";
import "./campaigns.css";

type Campaign = {
  campaign_id: string;
  name: string;
  state: string;
  coupon_cents: number;
  worst_cost_cents: number;
  violations: string[];
  customer_ids: string[];
};

type InboxItem = {
  item_id: string;
  kind: string;
  source: string;
  priority: string;
  status: string;
  reason: string;
};

type Overview = {
  store_id: string;
  inbox: InboxItem[];
  campaigns: Campaign[];
  external_sent_count: number;
};

export default function CampaignsHub({ store, readOnly }: { store: string; readOnly: boolean }) {
  const [data, setData] = useState<Overview | null>(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  const load = () => {
    getJson<Overview>(`/api/campaigns/${encodeURIComponent(store)}`)
      .then((res) => { setData(res); setError(""); })
      .catch((e) => setError(e instanceof Error ? e.message : "加载营销收件箱失败"));
  };

  useEffect(() => {
    const c = new AbortController();
    getJson<Overview>(`/api/campaigns/${encodeURIComponent(store)}`)
      .then((res) => { if (!c.signal.aborted) { setData(res); setError(""); } })
      .catch((e) => { if (!c.signal.aborted) setError(e instanceof Error ? e.message : "加载营销收件箱失败"); });
    return () => c.abort();
  }, [store]);

  const runA = async (couponCents: number, customerCount: number) => {
    setNotice("");
    try {
      const res = await getJson<Campaign>(`/api/campaigns/${store}/scenario-a`, {
        coupon_cents: couponCents,
        customer_count: customerCount,
      });
      setNotice(res.violations.length ? `已拦截：${res.violations.join("；")}` : `已生成合规草案 ${res.campaign_id}（待主管审批）。`);
      load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "执行失败");
    }
  };

  const runB = async () => {
    setNotice("");
    try {
      await getJson(`/api/campaigns/${store}/scenario-b`, {});
      setNotice("已触发场景 B 定时沉睡召回扫描（同窗去重，外部发送 0）。");
      load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "执行失败");
    }
  };

  if (error) return <section className="cmp-page"><p role="alert">{error}</p></section>;
  if (!data) return <section className="cmp-page"><p>正在加载主动运营收件箱…</p></section>;

  return (
    <section className="cmp-page" aria-label="营销与主动收件箱">
      <div>
        <h2>主动任务收件箱与营销闭环（A / B） · {data.store_id}</h2>
        <small>全部发放仅写入模拟账本，真实外部发送数：{data.external_sent_count}</small>
      </div>
      {!readOnly && (
        <div className="cmp-row">
          <button type="button" className="primary" onClick={() => runA(2000, 100)}>生成场景 A（20 元券 / 100 人）</button>
          <button type="button" onClick={() => runA(2100, 100)}>测试反例（21 元券）</button>
          <button type="button" onClick={() => runA(2000, 101)}>测试反例（101 人超库存）</button>
          <button type="button" onClick={runB}>触发场景 B（沉睡召回扫描）</button>
        </div>
      )}
      {notice && <p role="status">{notice}</p>}
      <div className="cmp-card">
        <h3>主动任务收件箱（{data.inbox.length}）</h3>
        {!data.inbox.length && <p>暂无待处理主动任务。</p>}
        {data.inbox.map((i) => (
          <div key={i.item_id}><strong>{i.kind}</strong> · {i.source} · {i.priority} · {i.status} — {i.reason}</div>
        ))}
      </div>
      <div className="cmp-card">
        <h3>活动修订与审批账本（{data.campaigns.length}）</h3>
        {!data.campaigns.length && <p>暂无活动记录。</p>}
        {data.campaigns.map((c) => (
          <div key={c.campaign_id}>
            <strong>{c.name}</strong>（{c.state} · {c.customer_ids.length} 人 · 券 ¥{(c.coupon_cents / 100).toFixed(0)} · 最坏成本 ¥{(c.worst_cost_cents / 100).toFixed(0)}）
            {c.violations.length > 0 && <div style={{ color: "#b91c1c" }}>拦截：{c.violations.join("；")}</div>}
          </div>
        ))}
      </div>
    </section>
  );
}
