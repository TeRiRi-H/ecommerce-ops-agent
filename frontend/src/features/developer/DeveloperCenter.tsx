"use client";

import { useEffect, useState } from "react";
import { getJson } from "@/lib/api";
import "./developer.css";

type ServiceNode = { service: string; role: string; status: string };
type LabSnapshot = {
  lab_space: string;
  backlog: number;
  retries: number;
  tool_down: boolean;
  events: { event_id: string; trace_id: string; event_type: string; state: string }[];
};

export default function DeveloperCenter({ store, readOnly }: { store: string; readOnly: boolean }) {
  const [services, setServices] = useState<ServiceNode[]>([]);
  const [lab, setLab] = useState<LabSnapshot | null>(null);
  const [mcpResult, setMcpResult] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    const c = new AbortController();
    Promise.all([
      getJson<{ services: ServiceNode[] }>("/api/developer/topology"),
      getJson<LabSnapshot>(`/api/lab/runs?lab_space=${encodeURIComponent(store)}`),
    ])
      .then(([topo, snap]) => {
        if (c.signal.aborted) return;
        setServices(topo.services);
        setLab(snap);
      })
      .catch((e) => { if (!c.signal.aborted) setError(e instanceof Error ? e.message : "加载开发者中心失败"); });
    return () => c.abort();
  }, [store]);

  const inspect = async (tool: string, targetUrl?: string) => {
    try {
      const qs = `tool=${encodeURIComponent(tool)}${targetUrl ? `&target_url=${encodeURIComponent(targetUrl)}` : ""}`;
      const res = await getJson<{ tool: string; mode: string }>(`/api/developer/mcp-inspect?${qs}`);
      setMcpResult(`允许：${res.tool}（${res.mode}）`);
    } catch (e) {
      setMcpResult(`已拦截：${e instanceof Error ? e.message : "拒绝"}`);
    }
  };

  const inject = async (fail: boolean) => {
    try {
      await getJson("/api/lab/runs", { lab_space: store, trace_id: "trace-dev-1", event_type: "order.refunded", fail });
      setLab(await getJson<LabSnapshot>(`/api/lab/runs?lab_space=${encodeURIComponent(store)}`));
    } catch (e) {
      setError(e instanceof Error ? e.message : "注入失败");
    }
  };

  return (
    <section className="dev-page" aria-label="受限开发者中心与故障实验室">
      <div>
        <h2>开发者中心与隔离故障实验室 · {store}</h2>
        <small>仅展示逻辑服务拓扑（无凭据/内部地址）；公开访客无法注入故障。</small>
      </div>
      {error && <p role="alert">{error}</p>}
      <div className="dev-grid">
        <article className="dev-card">
          <h3>逻辑服务拓扑</h3>
          {services.map((s) => (
            <div key={s.service}><strong>{s.service}</strong> · {s.role}（{s.status}）</div>
          ))}
        </article>
        <article className="dev-card">
          <h3>MCP Inspector（白名单只读）</h3>
          <div className="dev-actions">
            <button type="button" onClick={() => inspect("erp.get_in_transit")}>检查已登记工具</button>
            <button type="button" onClick={() => inspect("erp.get_in_transit", "http://127.0.0.1:9999")}>测试任意地址拦截</button>
          </div>
          {mcpResult && <p role="status">{mcpResult}</p>}
        </article>
        <article className="dev-card">
          <h3>故障实验室（空间 {lab?.lab_space || store}）</h3>
          <p>事件数：{lab?.events.length ?? 0} · 死信积压：{lab?.backlog ?? 0} · 重试：{lab?.retries ?? 0}</p>
          {!readOnly && (
            <div className="dev-actions">
              <button type="button" onClick={() => inject(false)}>注入正常事件</button>
              <button type="button" onClick={() => inject(true)}>注入失败进死信</button>
            </div>
          )}
        </article>
      </div>
    </section>
  );
}
