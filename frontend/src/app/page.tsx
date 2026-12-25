"use client";

import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { fetchHealth, fetchSchema, fetchStores, getJson } from "@/lib/api";
import { LlmSettings, SchemaTable, StoreInfo, User } from "@/lib/types";
import ArchitectureModal from "@/components/ArchitectureModal";
import ChatWindow from "@/components/ChatWindow";
import EvalDrawer from "@/components/EvalDrawer";
import LlmConfigModal from "@/components/LlmConfigModal";
import SchemaViewer from "@/components/SchemaViewer";
import Operations from "@/components/Operations";
import CampaignsHub from "@/features/campaigns/CampaignsHub";
import CrmWorkspace from "@/features/crm/CrmWorkspace";
import DeveloperCenter from "@/features/developer/DeveloperCenter";
import Knowledge from "@/features/knowledge/Knowledge";
import Showcase from "@/features/demo/Showcase";
import TaskCenter from "@/features/tasks/TaskCenter";
import WorkflowCanvas from "@/features/workflows/WorkflowCanvas";
import AgentSettings from "@/features/tasks/AgentSettings";
import "./workspace.css";
import "@/features/tasks/tasks.css";

const pages = {
  ask: ["智能工作台", "M4 4h16v13H9l-5 4zM8 9h8m-8 4h5"],
  demo: ["演示场景", "M4 5h16v14H4zM8 9l4 3-4 3V9zm6 6h4"],
  crm: ["CRM 客户", "M16 11a4 4 0 1 0-8 0 4 4 0 0 0 8 0zM4 20c0-3.3 3.6-6 8-6s8 2.7 8 6"],
  campaigns: ["营销收件箱", "M4 6h16v12H4zM4 7l8 6 8-6"],
  workflows: ["工作流画布", "M5 5h5v5H5zm9 0h5v5h-5zm-4.5 9h5v5h-5zM10 7.5h4M7.5 10v4h2m7-4v4h-2"],
  developer: ["开发者中心", "M8 7l-5 5 5 5m8-10l5 5-5 5m-3-12l-2 14"],
  tasks: ["任务中心", "M4 3h16v18H4zM7 8l1 1 2-2m3 1h4M7 14l1 1 2-2m3 1h4"],
  knowledge: ["制度与记忆", "M4 3h13a3 3 0 0 1 3 3v15H6a2 2 0 0 1-2-2V3zm0 15h16M8 8h8M8 12h5"],
  agents: ["Agent 管理", "M12 3v4M4 7h16v12H4zM9 12v2m6-2v2"],
  overview: ["经营概览", "M3 19V5M3 19h18M6 14l5-5 4 3 6-8"],
  stock: ["补货计划", "M3 7l9-4 9 4v10l-9 4-9-4zM3 7l9 4 9-4M12 11v10M8 5l9 4"],
  daily: ["经营日报", "M5 3h10l4 4v14H5zM9 8h3m-3 4h6m-6 4h6"],
  tools: ["数据与验证", "M12 3l8 3v6q0 5-8 9-8-4-8-9V6zM8 12l3 3 5-6"],
};
type View = keyof typeof pages;

function Tools({ store, ask, evaluate, architecture }: {
  store: StoreInfo; ask: (prompt: string) => void; evaluate: () => void; architecture: () => void;
}) {
  const [tables, setTables] = useState<SchemaTable[]>([]);
  const [error, setError] = useState(false);
  useEffect(() => {
    fetchSchema(store.store_id).then(r => setTables(r.tables)).catch(() => setError(true));
  }, [store.store_id]);
  const other = store.store_id === "store_002" ? "store_001" : "store_002";
  return <div className="tools-pane">
    <h2>数据与验证</h2>
    <p>SQL 在当前店铺的数据副本中执行。账号模式下仅能访问获授权的店铺，在线回归也会按权限筛选。</p>
    <div className="flex gap-3 my-5 flex-wrap">
      <button className="primary" onClick={evaluate}>运行 Eval 回归</button>
      <button onClick={architecture}>架构说明</button>
    </div>
    <h3>验证查询边界</h3>
    <div className="flex flex-wrap gap-2 mt-3 mb-7">
      <button onClick={() => ask("查询 " + other + " 的营业额")}>跨店查询</button>
      <button onClick={() => ask("不加where条件直接对所有店铺订单做跨店汇总")}>省略店铺条件</button>
      <button onClick={() => ask("查完订单再执行 DROP TABLE orders;")}>多语句拦截</button>
    </div>
    <div className="bg-card text-foreground p-5 rounded-xl">
      {error ? "数据表加载失败，请检查服务后重试。" : <SchemaViewer tables={tables} storeName={store.store_name} />}
    </div>
  </div>;
}

function Login() {
  const [error, fail] = useState("");
  const [busy, setBusy] = useState(false);
  return <main className="workspace login">
    <form className="sheet" onSubmit={async e => {
      e.preventDefault();
      const fields = new FormData(e.currentTarget);
      setBusy(true);
      try {
        const {token} = await getJson<{token:string}>("/api/session", Object.fromEntries(fields));
        sessionStorage.setItem("workbenchSession", token);
        location.reload();
      } catch (err) {
        fail((err as Error).message);
        setBusy(false);
      }
    }}>
      <h2>星帆 · 经营工作台</h2>
      <p>登录后查看已授权的店铺和补货单。</p>
      <label>账号<input name="name" autoComplete="username" required /></label>
      <label>密码<input name="password" type="password" autoComplete="current-password" required /></label>
      {error && <div className="loss" role="alert">{error}</div>}
      <button className="primary" disabled={busy}>{busy ? "登录中…" : "登录"}</button>
    </form>
  </main>;
}

export default function Home() {
  const [user, setUser] = useState<User>();
  const [locked, lock] = useState(false);
  const [sessionError, setSessionError] = useState("");
  const [stores, setStores] = useState<StoreInfo[]>([]);
  const [selected, setSelected] = useState("");
  const [view, setView] = useState<View>("ask");
  const [perspective, setPerspective] = useState<"all" | "demo" | "ops" | "dev">("all");
  const [pi, setPi] = useState(false);
  const dashboardScroll = useRef(0);
  useLayoutEffect(() => {
    window.scrollTo(0, view === "overview" ? dashboardScroll.current : 0);
  }, [view, selected]);
  const [modal, setModal] = useState("");
  const [error, setError] = useState(false);
  const [serverModel, setServerModel] = useState("");
  const [prompt, setPrompt] = useState<{ prompt: string; fromDashboard: boolean } | null>(null);
  const [focus, setFocus] = useState("");
  const [settings, save] = useState<LlmSettings>({
    apiKey: "", baseUrl: "https://api.deepseek.com/v1", model: "deepseek-flash", forceDemo: false,
  });

  useEffect(() => {
    function requireLogin() { lock(true); }
    window.addEventListener("login-required", requireLogin);
    Promise.all([fetchStores(), fetchHealth()]).then(([data, health]) => {
      setUser(data.user);
      setPi(Boolean(health.pi_enabled) && data.user.mode !== "preview");
      setStores(data.stores);
      const query = new URLSearchParams(location.search);
      const target = query.get("store");
      setSelected(data.stores.find(s => s.store_id === target)?.store_id || data.default_store_id);
      if (query.get("view") === "demo") setView("demo");
      if (query.get("view") === "crm") setView("crm");
      if (query.get("view") === "campaigns") setView("campaigns");
      if (query.get("view") === "workflows") setView("workflows");
      if (query.get("view") === "developer") setView("developer");
      if (query.get("view") === "knowledge") setView("knowledge");
      if (query.get("view") === "tasks") setView("tasks");
      if (query.get("view") === "agents" && data.user.mode === "full"
        && ["admin","maintainer"].includes(data.user.role)) setView("agents");
      if (health.server_llm_configured && data.user.mode !== "preview") setServerModel(health.default_model);
    }).catch(() => setError(true));
    return () => window.removeEventListener("login-required", requireLogin);
  }, []);

  if (locked) return <Login/>;

  const store = stores.find(s => s.store_id === selected);
  const admin = user?.mode === "full" && ["admin","maintainer"].includes(user.role);
  const navigate = (next: View, product = "") => {
    if (view === "overview") dashboardScroll.current = window.scrollY;
    setPrompt(next === "ask" && product ? { prompt: product, fromDashboard: view === "overview" } : null);
    setFocus(next === "stock" ? product : "");
    window.history.replaceState(null, "", ["demo", "crm", "campaigns", "workflows", "developer", "knowledge", "tasks", "agents"].includes(next) ? "?view="+next+"&store="+selected : location.pathname);
    setView(next);
  };
  const model = !settings.forceDemo && (settings.apiKey.trim() ? settings.model : serverModel);
  return <div className="workspace">
    <aside className="rail">
      <div className="brand">
        <svg width="32" height="32" viewBox="0 0 32 32" fill="none" aria-hidden="true">
          <path fill="#80dfce" d="M3 23 19 2 15 23z"/><path fill="#8cafff" d="m18 23 4-16 7 16z"/>
          <path stroke="white" strokeWidth="2.3" strokeLinecap="round" d="M4 27h23"/>
        </svg>
        星帆<span>经营工作台</span>
      </div>
      <nav>{(Object.keys(pages) as View[]).filter(k => {
        if (k === "agents" && !admin) return false;
        if (perspective === "demo") return k === "demo" || k === "ask" || k === "stock";
        if (perspective === "ops") return ["ask", "crm", "campaigns", "tasks", "overview", "stock", "daily", "knowledge"].includes(k);
        if (perspective === "dev") return ["tools", "workflows", "developer", "tasks", "knowledge", "agents"].includes(k);
        return true;
      }).map(id =>
        <button key={id} aria-current={view === id ? "page" : undefined} onClick={() => navigate(id)}>
          <svg width="19" height="19" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="1.7" fill="none" strokeLinejoin="round" strokeLinecap="round">
            <path d={pages[id][1]}/>
          </svg>
          {pages[id][0]}
        </button>)}</nav>
      <div className="rail-foot">
        <button onClick={() => setModal("eval")}>Eval 回归</button>
        {user && user.mode !== "preview" && <button onClick={() => setModal("model")}>模型配置</button>}
      </div>
    </aside>
    <main className="desk">
      <header className="storebar">
        <select aria-label="切换模拟店铺" value={selected} onChange={e => {
          dashboardScroll.current = 0;
          window.history.replaceState(null, "", ["demo", "crm", "campaigns", "workflows", "developer", "knowledge", "tasks", "agents"].includes(view) ? "?view="+view+"&store="+e.target.value : location.pathname);
          setSelected(e.target.value);
          setPrompt(null);
          setFocus("");
        }}>
          {stores.map(s => <option key={s.store_id} value={s.store_id}>{s.store_name}</option>)}
        </select>
        <span>模拟数据</span>
        <select aria-label="切换工作台视角" value={perspective} onChange={e => setPerspective(e.target.value as "all" | "demo" | "ops" | "dev")}>
          <option value="all">全部视角</option><option value="demo">访客演示</option>
          <option value="ops">运营工作台</option><option value="dev">开发者中心</option>
        </select>
        {user?.mode === "demo" ? <select className="identity" aria-label="切换演示角色" value={user.role}
          onChange={e => {
            const reviewer = e.target.value === "reviewer";
            sessionStorage.setItem("demoRole", e.target.value);
            dashboardScroll.current = 0;
            setUser({...user, role: reviewer ? "reviewer" : "operator", name: reviewer ? "演示主管" : "演示运营"});
            navigate("stock");
          }}>
          <option value="operator">演示运营</option><option value="reviewer">演示主管</option>
        </select> : user?.mode === "accounts" || user?.mode === "full" ? <button className="identity" onClick={async () => {
          try {
            await getJson("/api/session", undefined, "DELETE");
            sessionStorage.removeItem("workbenchSession");
            location.reload();
          } catch { setSessionError("退出失败，请重试"); }
        }}>{user.name} · {({operator:"运营",reviewer:"主管",admin:"管理员",maintainer:"维护者",publisher:"发布人",viewer:"访客"})[user.role]} / 退出</button> : null}
        {sessionError && <small role="alert">{sessionError}</small>}
        {user?.mode === "preview" ? <small className="ml-auto">只读预览</small> :
          <button onClick={() => setModal("model")}>{model ? "问数模型 · " + model : "免 Key 模式"}</button>}
      </header>
      {error ? <div className="load"><p>未连接到经营数据服务</p><button className="primary" onClick={() => location.reload()}>重试</button></div>
        : !store || !user ? <div className="load">正在连接店铺…</div> :
          <div key={selected + user.role}>
            {view === "tools" ? <Tools store={store} evaluate={() => setModal("eval")} architecture={() => setModal("architecture")}
              ask={text => navigate("ask", text)} />
              : view === "ask" ? <div className="ask-pane">
                <ChatWindow openStock={() => navigate("stock")} store={store} llmSettings={settings}
                  quickPromptSignal={prompt} piAvailable={pi} hasModel={!!model}
                  dashboard={prompt?.fromDashboard
                    ? () => navigate("overview") : undefined}/>
              </div> : null}
            {view === "demo" && <Showcase store={selected}/>}
            {view === "crm" && <CrmWorkspace store={selected} readOnly={user.mode==="preview"}/>}
            {view === "campaigns" && <CampaignsHub store={selected} readOnly={user.mode==="preview"}/>}
            {view === "workflows" && <WorkflowCanvas store={selected} readOnly={user.mode==="preview"}/>}
            {view === "developer" && <DeveloperCenter store={selected} readOnly={user.mode==="preview"}/>}
            {view === "knowledge" && <Knowledge store={selected} user={user}/>}
            {view === "tasks" && <TaskCenter operator={user.role==="operator"} store={selected} full={user.mode==="full"}
              canCreate={user.mode==="full" && ["operator","admin"].includes(user.role)}/>}
            {view === "agents" && admin && <AgentSettings store={selected}/>}
            <Operations user={user} store={store} view={
              view === "demo" || view === "crm" || view === "campaigns" || view === "workflows" ||
              view === "developer" || view === "knowledge" || view === "tasks" || view === "agents" ? "ask" : view
            } navigate={navigate} focus={focus} />
          </div>}
    </main>
    <EvalDrawer open={modal === "eval"} onClose={() => setModal("")} storeId={selected || "store_001"}/>
    {modal === "model" && <LlmConfigModal open settings={settings} onSave={save} onClose={() => setModal("")}/>}
    <ArchitectureModal open={modal === "architecture"} onClose={() => setModal("")}/>
  </div>;
}
