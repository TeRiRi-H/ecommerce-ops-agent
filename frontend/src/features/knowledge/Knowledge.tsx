"use client";

import {useEffect, useState} from "react";
import {API_ROOT,authHeaders,checkSession} from "@/lib/api";
import type {User} from "@/lib/types";
import {request} from "@/features/tasks/client";
import {Review,states,type Memory} from "./Review";
import Demo from "./Demo";
import "./knowledge.css";

type Doc = {version:string; filename:string; author:string; state:string; expires:string; expired:boolean; parts:number};
type Citation = Pick<Doc,"version"|"filename"> & {content:string; part:number; page:number};
type Evidence = {goal:string;task_id:string;state:string;steps?:string[]};
type Result = {mode:string; citations:Citation[]; advice:Memory[]; conflicts:Memory[]; working?:Evidence; history:Evidence[]};
type Delivery = {event_id:string; consumer:string; state:string; attempts:number; traceparent:string; fault?:string;ref:string};
type Overview = {documents:Doc[];memory:Memory[];deliveries:Delivery[]};
type Props={store:string;user:User};
const key=()=>Array.from(crypto.getRandomValues(new Uint32Array(4))).join("-");

async function raw(path:string,data?:FormData) {
  const res=await fetch(API_ROOT+"/api/"+path,{method:data?"POST":"GET",body:data,cache:"no-store",
    headers:{...authHeaders(),"Idempotency-Key":key()}});
  checkSession(res);
  if(!res.ok) {
    const problem=await res.json().catch(()=>null);
    throw new Error(typeof problem?.detail==="string"?problem.detail:"无法读取文件，请检查格式与权限");
  }
  return res;
}

export default function Knowledge(props:Props) {
  return props.user.mode==="full"?<Library {...props}/>:<Demo store={props.store}/>;
}

function Library({store,user}:Props) {
  const root="knowledge/"+encodeURIComponent(store);
  const [data,setData]=useState<Overview>();
  const [query,setQuery]=useState("箱规");
  const [result,setResult]=useState<Result>();
  const [source,setSource]=useState<Citation>();
  const [task,setTask]=useState("");
  const [message,setMessage]=useState("");
  const [file,setFile]=useState("");
  const [busy,setBusy]=useState(false);
  const create=["operator","admin"].includes(user.role);
  const approve=["reviewer","admin"].includes(user.role);
  useEffect(()=>{
    const ctrl=new AbortController();
    request<Overview>(root,ctrl.signal).then(setData).catch(e=>{if(!ctrl.signal.aborted)setMessage(e.message)});
    return ()=>ctrl.abort();
  },[root]);

  async function run(work:()=>Promise<void>) {
    setBusy(true);setMessage("");
    try { await work() }
    catch(e){setMessage(e instanceof Error?e.message:"操作失败，请重试")}
    finally{setBusy(false)}
  }
  async function refresh(){
    setSource(undefined);setResult(undefined);setFile("");
    setData(await request<Overview>(root));
  }
  const save=(path:string,body:object)=>run(async()=>{
    await request(root+"/"+path,undefined,body,key());
    await refresh();setMessage("已保存，请重新检索核对生效依据。");
  });
  return <div className="kb">
    <header><div><small>店铺工作区　/　Full</small><h1>制度与记忆</h1></div>
      <button disabled={busy} onClick={()=>run(refresh)}>刷新状态</button></header>
    {message && <p role="status">{message}</p>}
    {busy && <small>处理中…</small>}
    <fieldset disabled={busy} className="kb-grid">
      <section>
        <h2>查找制度依据</h2>
        <form onSubmit={e=>{e.preventDefault();run(async()=>{
          setResult(undefined);setSource(undefined);
          setResult(await request<Result>(root+"/search?"+new URLSearchParams({q:query,task_id:task})));
        })}}>
          <input aria-label="检索制度" required maxLength={120} value={query} onChange={e=>setQuery(e.target.value)}/>
          <input aria-label="当前任务编号" placeholder="选填任务编号，查看当前检查点" value={task} onChange={e=>setTask(e.target.value)}/>
          <button className="kb-go">检索本店</button>
        </form>
        {result && <>
          <small>{result.mode} · {result.citations.length} 条有效引用</small>
          {!result.citations.length && <p>没有匹配的有效段落</p>}
          {result.citations.map(c=><article key={c.version+c.part}>
            <b>{c.filename}</b><small>{c.version.slice(0,8)}　/　第 {c.page} 页 · 段落 {c.part}</small>
            <p>{c.content}</p>
            {create && <button onClick={()=>setSource(c)}>提议记忆</button>}
          </article>)}
          {result.advice.map(m=><p key={m.id}>已确认参考 · {m.text_value}</p>)}
          {result.conflicts.map(m=><p key={m.id}><strong>需复核 · {m.sku} 箱规与采购记录冲突，未采用 {m.pack} 件。</strong></p>)}
          {result.working && <p>当前任务 · {result.working.goal}　{result.working.steps?.join(" / ")}</p>}
          <details><summary>历史调查 · 仅作经验参考</summary>
            {result.history.map(t=><p key={t.task_id}>{t.goal} · {t.state}<small>{t.task_id}</small></p>)}
          </details>
        </>}
        {source && <form key={source.version+source.part} onSubmit={e=>{
          e.preventDefault();const form=new FormData(e.currentTarget);
          save("review",{action:"propose",version:source.version,part:source.part,note:form.get("note"),
            sku:form.get("sku"),pack:Number(form.get("pack"))||null,days:Number(form.get("days")),replaces:form.get("replace")});
        }}>
          <h2>候选记忆 · 段落 {source.part}</h2>
          <textarea aria-label="记忆内容" name="note" defaultValue={source.content} required maxLength={600}/>
          <div className="kb-actions"><input name="sku" placeholder="可选 SKU"/><input type="number" name="pack" min={1} placeholder="对应箱规（件）"/></div>
          <label>有效天数<input type="number" name="days" required min={1} max={365} defaultValue={30}/></label>
          <select name="replace" aria-label="替换记忆"><option value="">新增记忆</option>
            {data?.memory.filter(m=>m.state==="confirmed").map(m=><option key={m.id} value={m.id}>替换 · {m.text_value.slice(0,30)}</option>)}</select>
          <button className="kb-go">提交主管审核</button>
        </form>}
        <h2>记忆复查</h2>
        {data && !data.memory.length && <p>从检索段落提议记忆，由主管确认后生效。</p>}
        {data?.memory.map(m=><Review key={m.id+m.revision} row={m} user={user}
          act={(action,note)=>save("review",{action,id:m.id,revision:m.revision,note:note||""})}
          audit={()=>request(root+"/history/"+m.id)}/>)}
      </section>
      <section><h2>制度版本</h2>
        {create && <form onSubmit={e=>{e.preventDefault();const body=new FormData(e.currentTarget);
          run(async()=>{await raw(root+"/preview",body);await refresh();setMessage("已提交索引。刷新状态后由主管核对原文并启用。")})}}>
          <input type="file" name="file" aria-label="制度文件" accept=".md,.txt" required/>
          <small>UTF-8 TXT 或 Markdown · 上限 256 KB</small>
          <label>自上传起有效天数<input type="number" name="days" defaultValue={30} min={1} max={365} required/></label>
          <button>上传并建立索引</button>
        </form>}
        {data && !data.documents.length && <p>尚未上传制度文件</p>}
        {data?.documents.map(d=><article key={d.version}><b>{d.filename}</b> · {d.expired?"已到期":states[d.state]}
          <small>{d.version.slice(0,8)} · {d.parts} 段 · {d.author} · 截止 {new Date(d.expires).toLocaleDateString()}</small>
          <div className="kb-actions">
          {!d.expired && ["ready","active"].includes(d.state) &&
            <button onClick={()=>run(async()=>setFile(await (await raw(root+"/file/"+d.version)).text()))}>查看原文</button>}
          {approve && !d.expired && d.state==="ready" && <button onClick={()=>save("activate",{
            version:d.version,previous:data.documents.find(old=>old.filename===d.filename && old.state==="active")?.version||""
          })}>启用此版</button>}</div>
        </article>)}
        {file && <article><button onClick={()=>setFile("")}>关闭原文</button><p>{file}</p></article>}
        <h2>消息投递</h2>
        {data?.deliveries.map(d=><article key={d.event_id+d.consumer}>
          <b>{d.consumer==="index"?"文档索引":"审核通知"}</b> · {states[d.state]||d.state} · 重试 {d.attempts}
          <small>{d.ref.slice(0,8)} · Trace {d.traceparent?.split("-")[1]||"未记录"}</small>
          {d.fault && <strong>{d.fault}</strong>}
          {d.state==="dead" && ["admin","maintainer"].includes(user.role) && <button onClick={()=>{
            const reason=window.prompt("请填写重放原因");if(reason)save("replay",{event_id:d.event_id,consumer:d.consumer,reason});
          }}>重放死信</button>}
        </article>)}
      </section>
    </fieldset>
  </div>;
}
