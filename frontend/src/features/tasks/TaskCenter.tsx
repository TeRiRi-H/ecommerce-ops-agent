"use client";

import { useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import Review from "@/features/supply/Review";
import RunTrace from "@/features/evaluation/RunTrace";
import SupplyImport, { commandKey } from "@/features/supply/SupplyImport";
import { roles } from "./AgentSettings";
import { Detail, Item, follow, request, RequestError } from "./client";

const states: Record<string,string> = {
  waiting_supply:"等待采购资料",waiting_submit:"等待运营送审",waiting_approval:"等待主管审批",
  queued: "排队中", running: "执行中", waiting_input: "等待补充", completed: "已完成",
  failed: "失败", partial: "部分完成", cancelled: "已取消", interrupted: "已中断",
};
const labels: Record<string,string> = {cancel:"取消任务", retry:"重试调查", inputs:"补充并继续"};
const samples = [
  {task_id:"team", goal:"抖音热销与库存风险", description:"成交、商品和库存联合调查"},
  {task_id:"simple", goal:"抖音成交概览", description:"单次取数，无需委派"},
];

function RunView({task}: {task: Detail}) {
  const {usage, limits, runs} = task;
  const items = task.result.stock_review?.items;
  return <>
    <div className="task-heading"><span className={"task-badge " + task.state}>{states[task.state]}</span>
      <span>{task.context.channel} · {task.context.period || "时间待确认"}</span>
      <span>{task.engine === "pi" ? "Pi · 绑定 v" + task.binding_version : "只读规则"}</span></div>
    <h2>{task.goal}</h2>
    {task.retry_of && <p>重试自 {task.retry_of.slice(0,8)} · 沿用原任务预算</p>}
    {task.result.gap && <p className="task-warning">{task.result.gap}</p>}
    {task.result.answer && <div className="task-answer"><ReactMarkdown>{task.result.answer}</ReactMarkdown></div>}
    {items && items.length > 0 && <details className="task-stock"><summary>查看 {items.length} 款商品的库存依据</summary>
      {items.map(i => <div key={i.id}><span>{i.id}　{i.name}</span><strong className={i.alert?"loss":""}>
        库存 {i.stock} / 安全线 {i.threshold}</strong></div>)}</details>}
    <h3>执行记录</h3>
    {!runs.length && <p>{task.state === "waiting_input" ? "补充条件后继续调查。" : "暂无执行记录"}</p>}
    <ol aria-label="父子运行记录">{runs.map(r => <li key={r.run_id} className={r.parent_id?"task-child":""}>
      <span className="run-dot"/><div><strong>{roles[r.role]}</strong>
        <p>{r.resume_of && "断点恢复 · "}{r.detail.gap || r.detail.label || "正在核验"}
          {r.detail.rows !== undefined && " · " + r.detail.rows + " 行"}
          {r.detail.version && " · v" + r.detail.version}</p></div>
      <span>{states[r.state]}</span></li>)}</ol>
    <h3>共享预算</h3>
    <div className="task-meters">{([["children","子任务"],["tools","工具"],["models","模型"]] as const).map(([key,label]) =>
      <div key={key}><span>{label}</span><strong>{usage[key] || 0} / {limits[key]}</strong></div>)}</div>
    {!!usage.models && <p>Token 已用及预留 {usage.tokens} / {limits.tokens} · 用量未知 {usage.unknown || 0} 次</p>}
    {usage.attempts?.map(a => <div className="task-attempt" key={a.attempt}>
      第 {a.attempt} 次 · {roles[a.role]} · {a.switch ? a.requested + " → " : ""}{a.actual}
      {a.switch && " · 切换原因 " + a.switch}{a.error && " · 失败 " + a.error}
      {a.ms !== undefined && " · " + a.ms + " ms · " + (a.cost_micro == null ? "费用未知" : "约 ¥" + a.cost_micro / 1000000)}
    </div>)}
    <RunTrace task={task}/>
  </>;
}

export default function TaskCenter({store, full, canCreate, operator}: {store:string; full:boolean; canCreate:boolean; operator:boolean}) {
  const [list, setList] = useState<Item[]>([]);
  const [id, select] = useState(() => (full ? new URLSearchParams(location.search).get("task") || "" : "team"));
  const [task, update] = useState<Detail>();
  const [error, fail] = useState("");
  const [busy, lock] = useState(false);
  const [revision, refresh] = useState(0);
  const [cursor, next] = useState<number | null>(null);
  const [page, offset] = useState(0);
  const pending = useRef({body:"", key:""});
  const active = useRef(true);

  useEffect(() => {
    active.current = true;
    return () => { active.current = false; };
  }, []);
  useEffect(() => {
    if (!full) return;
    const c = new AbortController();
    request<{tasks:Item[];cursor:number|null}>("tasks?store_id="+store+"&cursor="+page, c.signal)
      .then(data => { if (!c.signal.aborted) { setList(data.tasks); next(data.cursor); } })
      .catch(e => { if (!c.signal.aborted) fail(e.message); });
    return () => c.abort();
  }, [store, full, revision, page, task?.state]);

  useEffect(() => {
    if (!id) return;
    const c = new AbortController();
    const show = (value: Detail) => {
      if (!c.signal.aborted && value.store_id === store) update(value);
      else if (!c.signal.aborted) fail("请切换至该任务所属店铺");
    };
    const load = full ? follow(id, c.signal, show) :
      request<Detail>("task-preview/"+store+"?scenario="+id, c.signal).then(show);
    load.catch(e => {
      if (!c.signal.aborted) {
        update(undefined);
        fail(e instanceof RequestError && e.status === 403 ? "当前账号无权查看此任务" : e.message);
      }
    });
    return () => c.abort();
  }, [store, full, id, revision]);

  function open(value: string) {
    fail(""); update(undefined); select(value); refresh(v=>v+1);
    if (full) window.history.replaceState(null, "", "?view=tasks&store="+store+"&task="+encodeURIComponent(value));
  }

  async function submit(path: string, body: object) {
    lock(true); fail("");
    const signature = path + JSON.stringify(body);
    if (signature !== pending.current.body) pending.current = {body:signature, key:commandKey()};
    try {
      const data = await request<Item>(path, undefined, body, pending.current.key);
      if (!active.current) return;
      pending.current.body = "";
      offset(0); open(data.task_id);
    } catch (e) {
      fail((e as Error).message);
    } finally { lock(false); }
  }

  return <section className="task-page">
    <div className="page-title"><div><h2>任务中心</h2>
      <p>{full ? "查看本店调查进度、执行依据与用量。" : "模拟店铺 · 只读演示，使用当前数据计算，不保存个人历史。"}</p></div>
      <button onClick={()=>open(id)}>刷新</button></div>
    {canCreate && <SupplyImport store={store} reload={()=>refresh(v=>v+1)}/>}
    {canCreate && <form className="task-create sheet" onSubmit={e=>{
      e.preventDefault();
      const data=new FormData(e.currentTarget);
      const mode=data.get("mode") || "read_only";
      const skus=String(data.get("skus")||"").trim().split(/[，, ]+/).filter(Boolean);
      void submit("tasks", {store_id:store, goal:data.get("goal"),mode,skus,
        requested_actions:mode==="read_only"?["investigate"]:["investigate","create_draft"]});
    }}><input required aria-label="调查目标" name="goal" maxLength={256} placeholder="例如，查近7天抖音成交、热销与库存"/>
      {operator && <><select aria-label="执行模式" name="mode" defaultValue="read_only">
        <option value="read_only">只读调查</option><option value="collaborative">协作建草稿</option>
        <option value="authorized">建草稿后确认授权</option></select>
        <input name="skus" aria-label="限定商品" placeholder="可选 SKU，如 P103"/>
        <small>补货委托需填写库存目标。默认人工送审，授权须另行确认，最终由主管审批。</small></>}
      <button disabled={busy} className="primary">发起调查</button></form>}
    {error && <p className="task-warning" role="alert">{error}</p>}
    <div className="task-grid">
      <div className="sheet task-list">
        <h3>{full ? "本店调查" : "示例调查"}</h3>
        {(full ? list : samples).map(t => <button key={t.task_id} aria-pressed={id === t.task_id}
          onClick={()=>open(t.task_id)}>{t.goal}<span>{"description" in t ? t.description :
            states[t.state]+" · "+t.task_id.slice(0,8)}</span></button>)}
        {full && !list.length && <p>暂无任务</p>}
        {!!page && <button onClick={()=>offset(page-30)}>上一页</button>}
        {cursor != null && <button onClick={()=>offset(cursor)}>下一页</button>}
      </div>
      <article className="sheet task-card" aria-label="任务详情">
        {task ? <><RunView task={task}/>
          <Review key={task.task_id+task.version} task={task} busy={busy} send={submit}/>
          <div className="task-fields">{task.actions.filter(a=>a!=="supply").map(a => <form key={a} onSubmit={e=>{
            e.preventDefault();
            void submit("tasks/"+task.task_id+"/"+a, {expected_version:task.version,...Object.fromEntries(new FormData(e.currentTarget))});
          }}>{a==="inputs" && <select aria-label="补充条件" name={task.context.pending}>
            {(task.context.pending==="channel"?["抖音小店","天猫旗舰","微信小程序","全店"]:
              ["近7天","今天","昨天","近30天"]).map(v=><option key={v}>{v}</option>)}</select>}
            <button disabled={busy}>{labels[a]}</button></form>)}</div>
        </> : <p>{id && !error ? "正在读取调查…" : "请选择一项调查"}</p>}
      </article>
    </div>
  </section>;
}
