"use client";

import { useEffect, useState } from "react";
import { request } from "./client";

export const roles: Record<string, string> = {
  supervisor: "任务主管", analytics: "数据分析", product: "商品运营", inventory: "库存管理",
};

type Settings = {
  version: number;
  config: {default: string; roles: Record<string,string>; fallback: string | null};
  options: {name: string; reason: string; verified: string[]}[];
  skills: {role: string; name: string; id: string; tools: string[]; version: string}[];
};

export default function AgentSettings({store}: {store: string}) {
  const [settings, set] = useState<Settings>();
  const [notice, tell] = useState("");
  const [busy, lock] = useState(false);
  const path = "agent-settings/" + store;
  useEffect(() => {
    const controller = new AbortController();
    request<Settings>(path, controller.signal).then(set).catch(e => {
      if (!controller.signal.aborted) tell(e.message);
    });
    return () => controller.abort();
  }, [path]);
  if (!settings) return <p className="load">{notice || "正在读取角色配置…"}</p>;
  const {version, config, options, skills} = settings;
  const choices = options.map(o => <option key={o.name} value={o.name} disabled={!!o.reason}>{o.name}</option>);
  return <section className="task-page">
    <div className="page-title"><div><h2>Agent 管理</h2>
      <p>配置版本 {version} · 保存后仅对新任务生效，已有任务保留原绑定。</p></div></div>
    <form className="sheet task-card" onSubmit={async e => {
      e.preventDefault();
      const values = new FormData(e.currentTarget);
      const overrides = Object.fromEntries(Object.keys(roles).filter(k => values.get(k)).map(k => [k, values.get(k)]));
      lock(true);
      try {
        const result = await request<Pick<Settings,"config"|"version">>(path, undefined, {
          expected_version: version, roles: overrides, default: values.get("default"), fallback: values.get("fallback") || null,
        }, crypto.randomUUID());
        set({...settings, ...result});
        tell("已保存，新任务将使用版本 " + result.version);
      } catch (e) { tell((e as Error).message); } finally { lock(false); }
    }}>
      <h3>店铺模型</h3>
      {!options.length && <p>当前使用只读规则。请先在服务端配置并验证模型。</p>}
      {options.map(o => <p key={o.name}>{o.name} · {o.reason || "已验证"} · {o.verified.join(" / ")}</p>)}
      <div className="task-fields">
        <label>默认模型<select required name="default" defaultValue={config.default}>{choices}</select></label>
        <label>允许切换的备选<select name="fallback" defaultValue={config.fallback || ""}>
          <option value="">不切换</option>{choices}</select></label>
      </div>
      {Object.entries(roles).map(([k,label]) => <div className="task-role" key={k}>
        <div><strong>{label}</strong>{skills.filter(s => s.role === k).map(s =>
          <p key={s.id}>{s.name} · v{s.version}　{s.tools.join(" / ")}</p>)}</div>
        <select aria-label={label} name={k} defaultValue={config.roles[k] || ""}>
          <option value="">继承店铺默认</option>{choices}</select>
      </div>)}
      <button className="primary" disabled={busy || !options.some(o=>!o.reason)}>保存绑定</button>
      <span role="status"> {notice}</span>
    </form>
  </section>;
}
