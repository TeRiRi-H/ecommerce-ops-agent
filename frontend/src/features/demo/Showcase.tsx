"use client";

import { useEffect, useState } from "react";
import { getJson } from "@/lib/api";
import "./demo.css";

type ScenarioStep = {
  title: string;
  role: string;
  status: string;
  detail: string;
};

type P103Params = {
  sku: string;
  name: string;
  stock: number;
  safety: number;
  sales_7d: number;
  lead_days: number;
  incoming: number;
  moq: number;
  pack: number;
  earliest_eta_days: number;
};

type Scenario = {
  id: "investigation" | "restock" | "recovery" | "rsi" | "overstock_a" | "recall_b";
  title: string;
  subtitle: string;
  provenance: "本地规则实时计算" | "合成流程回放";
  data_date: string;
  version: string;
  summary: string;
  note: string;
  steps: ScenarioStep[];
  restock?: P103Params;
  metrics?: Record<string, string | number | null>;
};

type Payload = {
  store_id: string;
  data_date: string;
  version: string;
  paid_calls: number;
  shared_writes: number;
  scenarios: Scenario[];
};

export default function Showcase({ store }: { store: string }) {
  const [data, setData] = useState<Payload | null>(null);
  const [active, setActive] = useState<Scenario["id"]>("investigation");
  const [error, setError] = useState("");
  const [incoming, setIncoming] = useState(8);
  const [pack, setPack] = useState(12);

  useEffect(() => {
    const controller = new AbortController();
    getJson<Payload>(`/api/demo/scenarios?store_id=${encodeURIComponent(store)}`)
      .then((res) => {
        if (controller.signal.aborted) return;
        setData(res);
        setError("");
        const p103 = res.scenarios.find((s) => s.id === "restock")?.restock;
        if (p103) {
          setIncoming(p103.incoming);
          setPack(p103.pack);
        }
      })
      .catch((e) => {
        if (!controller.signal.aborted) {
          setError(e instanceof Error ? e.message : "加载演示场景失败");
        }
      });
    return () => controller.abort();
  }, [store]);

  const reset = () => {
    const p103 = data?.scenarios.find((s) => s.id === "restock")?.restock;
    setIncoming(p103?.incoming ?? 8);
    setPack(p103?.pack ?? 12);
    setActive("investigation");
  };

  if (error) return <section className="demo-showcase"><p role="alert">{error}</p></section>;
  if (!data) return <section className="demo-showcase"><p>正在载入四场景演示…</p></section>;

  const scenario = data.scenarios.find((s) => s.id === active) ?? data.scenarios[0];
  const base = scenario.restock;
  const safePack = Math.max(1, Number.isFinite(pack) ? pack : 1);
  const safeIncoming = Math.max(0, Number.isFinite(incoming) ? incoming : 0);
  const forecast = base ? Math.ceil((base.sales_7d * base.lead_days) / 7) : 0;
  const net = base ? Math.max(0, Math.max(0, base.safety - base.stock) + forecast - safeIncoming) : 0;
  const boxes = base && net > 0 ? Math.ceil(Math.max(net, base.moq) / safePack) : 0;
  const suggested = boxes * safePack;
  const cover = base && base.sales_7d > 0 ? ((base.stock * 7) / base.sales_7d).toFixed(1) : null;
  const risk = base ? base.sales_7d > 0 && base.stock * 7 < base.earliest_eta_days * base.sales_7d : false;

  return (
    <section className="demo-showcase" aria-label="公开四场景演示">
      <header className="demo-header">
        <div>
          <small>免登录 · 免 Key · 零付费调用 · 零共享写入 · 快照 {data.data_date} · {data.version}</small>
          <h2>星帆四场景交互演示</h2>
        </div>
        <button type="button" onClick={reset}>重置场景</button>
      </header>

      <div className="demo-tabs">
        {data.scenarios.map((item) => (
          <button
            key={item.id}
            type="button"
            className="demo-tab"
            aria-pressed={scenario.id === item.id}
            onClick={() => setActive(item.id)}
          >
            <strong>{item.title}</strong>
            <small>{item.provenance} · {item.subtitle}</small>
          </button>
        ))}
      </div>

      <article className="demo-card">
        <div className="demo-meta">
          <span className={`demo-pill ${scenario.provenance === "本地规则实时计算" ? "live-rule" : "replay"}`}>
            {scenario.provenance}
          </span>
          <span className="demo-pill">店铺 {data.store_id}</span>
          <span className="demo-pill">数据日期 {scenario.data_date}</span>
          <span className="demo-pill">版本 {scenario.version}</span>
          <span className="demo-pill">付费模型调用 {data.paid_calls}</span>
        </div>

        <h3>{scenario.title}</h3>
        <p>{scenario.summary}</p>
        <small>{scenario.note}</small>

        {scenario.id === "restock" && base && (
          <>
            <div className="demo-sim">
              <label>
                期内确认在途（件，仅本地试算）
                <input
                  type="number"
                  min={0}
                  max={9999}
                  aria-label="试算在途件数"
                  value={incoming}
                  onChange={(e) => setIncoming(Math.max(0, Number(e.target.value) || 0))}
                />
              </label>
              <label>
                箱规（件 / 箱，仅本地试算）
                <input
                  type="number"
                  min={1}
                  max={9999}
                  aria-label="试算箱规"
                  value={pack}
                  onChange={(e) => setPack(Math.max(1, Number(e.target.value) || 1))}
                />
              </label>
            </div>
            <div className="demo-kpi">
              <div><span>现货 / 安全线</span><strong>{base.stock} / {base.safety}</strong></div>
              <div><span>7 日销量 / 预测</span><strong>{base.sales_7d} / {forecast}</strong></div>
              <div><span>净需求</span><strong>{net} 件</strong></div>
              <div><span>整箱建议</span><strong>{suggested} 件（{boxes} 箱）</strong></div>
              <div><span>当前可售</span><strong>{cover ? `约 ${cover} 天` : "无销量"}</strong></div>
            </div>
            {risk && (
              <p className="demo-risk">
                到货前风险：预计最早 {base.earliest_eta_days} 天后到货，低于当前可售 {cover} 天。此试算仅保存在当前浏览器，不会写入任何单据或发起采购。
              </p>
            )}
          </>
        )}

        {scenario.metrics && (
          <div className="demo-kpi">
            {Object.entries(scenario.metrics).map(([label, val]) => (
              <div key={label}><span>{label}</span><strong>{val ?? "待核验"}</strong></div>
            ))}
          </div>
        )}

        <ol className="demo-steps">
          {scenario.steps.map((step) => (
            <li key={step.title}>
              <strong>{step.title}</strong> · <small>{step.role} · {step.status}</small>
              <p>{step.detail}</p>
            </li>
          ))}
        </ol>
      </article>
    </section>
  );
}
