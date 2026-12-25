"use client";

import { useEffect, useState } from "react";
import { Background, Controls, ReactFlow, useEdgesState, useNodesState, type Edge, type Node } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { getJson } from "@/lib/api";
import "./workflows.css";

type CompiledNode = {
  id: string;
  type: string;
  label: string;
  depends_on: string[];
};

type Compiled = {
  name: string;
  digest: string;
  nodes: CompiledNode[];
  edges: [string, string][];
};

type WorkflowSummary = {
  workflow_id: string;
  active_version: number;
  digest: string;
  versions: number;
  compiled: Compiled;
};

type RunSummary = {
  run_id: string;
  workflow_id: string;
  workflow_version: number;
  digest: string;
  state: string;
  dry_run: boolean;
  node_states: Record<string, string>;
};

type Listing = {
  store_id: string;
  workflows: WorkflowSummary[];
  runs: RunSummary[];
  reports: { window_key: string; version: number }[];
};

function toFlow(compiled: Compiled): { nodes: Node[]; edges: Edge[] } {
  const nodes: Node[] = compiled.nodes.map((n, idx) => ({
    id: n.id,
    position: { x: 80 + (idx % 3) * 240, y: 40 + Math.floor(idx / 3) * 120 },
    data: { label: `${n.label} (${n.type})` },
  }));
  const edges: Edge[] = compiled.edges.map(([src, dst]) => ({
    id: `${src}->${dst}`,
    source: src,
    target: dst,
    animated: true,
  }));
  return { nodes, edges };
}

export default function WorkflowCanvas({ store, readOnly }: { store: string; readOnly: boolean }) {
  const [data, setData] = useState<Listing | null>(null);
  const [nodes, setNodes, onNodesChange] = useNodesState<Node>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([]);
  const [nlPrompt, setNlPrompt] = useState("每周一上午九点分析上周销售、库存风险和流失，生成报告，异常时建待办");
  const [exported, setExported] = useState("");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  const load = () => {
    getJson<Listing>(`/api/workflows/${encodeURIComponent(store)}`)
      .then((res) => {
        setData(res);
        setError("");
        const first = res.workflows[0];
        if (first) {
          const flow = toFlow(first.compiled);
          setNodes(flow.nodes);
          setEdges(flow.edges);
        }
      })
      .catch((e) => setError(e instanceof Error ? e.message : "加载工作流失败"));
  };

  useEffect(() => {
    const c = new AbortController();
    getJson<Listing>(`/api/workflows/${encodeURIComponent(store)}`)
      .then((res) => {
        if (c.signal.aborted) return;
        setData(res);
        setError("");
        const first = res.workflows[0];
        if (first) {
          const flow = toFlow(first.compiled);
          setNodes(flow.nodes);
          setEdges(flow.edges);
        }
      })
      .catch((e) => { if (!c.signal.aborted) setError(e instanceof Error ? e.message : "加载工作流失败"); });
    return () => c.abort();
  }, [store, setEdges, setNodes]);

  const dryRun = async () => {
    setNotice("");
    try {
      const run = await getJson<RunSummary>(`/api/workflows/${store}/runs`, {
        workflow_id: "daily_report_v1",
        window_key: "dry-preview",
        dry_run: true,
      });
      setNotice(`已启动沙箱试跑 ${run.run_id}（v${run.workflow_version}，状态 ${run.state}，不写业务账本）。`);
      load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "试跑失败");
    }
  };

  const generateDraft = async () => {
    setNotice("");
    try {
      const res = await getJson<{ compiled: Compiled; cron_suggestion: string; schedule_registered: boolean }>(
        `/api/workflows/${store}/nl-draft`,
        { instruction: nlPrompt },
      );
      const flow = toFlow(res.compiled);
      setNodes(flow.nodes);
      setEdges(flow.edges);
      setExported(JSON.stringify(res.compiled, null, 2));
      setNotice(`已生成草稿（建议周期 ${res.cron_suggestion}，发布前调度已注册=${String(res.schedule_registered)}）。`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "自然语言草稿生成失败");
    }
  };

  const exportJson = () => {
    const active = data?.workflows[0]?.compiled;
    if (!active) return;
    setExported(JSON.stringify({ ...active, layout: nodes.map((n) => ({ id: n.id, position: n.position })) }, null, 2));
  };

  if (error) return <section className="wf-page"><p role="alert">{error}</p></section>;
  if (!data) return <section className="wf-page"><p>正在加载 React Flow 工作流画布…</p></section>;
  const active = data.workflows[0];

  return (
    <section className="wf-page" aria-label="可视化工作流画布">
      <div>
        <h2>可视化工作流画布（React Flow） · {store}</h2>
        <small>
          {active ? `${active.workflow_id} · 活跃版本 v${active.active_version} · 摘要 ${active.digest.slice(0, 12)}` : "暂无工作流"}
          （改变节点布局坐标不影响规范 AST 摘要）
        </small>
      </div>

      <div className="wf-toolbar">
        <button type="button" className="primary" onClick={dryRun}>沙箱试跑（不写账本）</button>
        <button type="button" onClick={exportJson}>导出 JSON（含布局）</button>
        {!readOnly && (
          <>
            <input aria-label="自然语言工作流指令" value={nlPrompt} onChange={(e) => setNlPrompt(e.target.value)} />
            <button type="button" onClick={generateDraft}>自然语言生成草稿</button>
          </>
        )}
      </div>
      {notice && <p role="status">{notice}</p>}

      <div className="wf-canvas">
        <ReactFlow nodes={nodes} edges={edges} onNodesChange={onNodesChange} onEdgesChange={onEdgesChange} fitView>
          <Background />
          <Controls />
        </ReactFlow>
      </div>

      <div className="wf-grid">
        <article className="wf-card">
          <h3>运行实例（{data.runs.length}）</h3>
          {!data.runs.length && <p>暂无试跑或正式实例。</p>}
          {data.runs.map((r) => (
            <div key={r.run_id}>
              <strong>{r.run_id}</strong> · v{r.workflow_version} · {r.state} {r.dry_run ? "（试跑）" : ""}
            </div>
          ))}
        </article>
        <article className="wf-card">
          <h3>已持久化报告（{data.reports.length}）</h3>
          {!data.reports.length && <p>沙箱试跑不写报告账本。</p>}
          {data.reports.map((rep) => (
            <div key={`${rep.window_key}-${rep.version}`}>{rep.window_key} · v{rep.version}</div>
          ))}
        </article>
      </div>
      {exported && <pre className="wf-json">{exported}</pre>}
    </section>
  );
}
