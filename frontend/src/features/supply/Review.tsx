"use client";

import { useState } from "react";
import type { Detail } from "@/features/tasks/client";
import GrantForm, { Terms } from "./GrantForm";
import { Evidence, Quote } from "./QuotePanel";

type Revision = {plan:string;version:number;actor:string;note:string;via:string;status:string;
  quote:Quote;quantities:Record<string,number>};
export type Purchase = {changes?:string[];actions:string[];owner:string;history:Revision[];grant?:{grant_id:string;terms:Terms}};
const status:Record<string,string>={draft:"草稿",returned:"已退回",pending:"待主管审批",approved:"已通过",cancelled:"已作废"};

export default function Review({task,busy,send}:{task:Detail;busy:boolean;send:(path:string,body:object)=>void}){
  const [note,write]=useState("");
  const [edits,change]=useState<Record<string,string>>({});
  const p=task.purchase;
  const plan=p?.history[0];
  const quote=task.result.quote;
  if (!quote) return null;
  const can=(action:string)=>p?.actions.includes(action);
  const changed=Object.keys(edits).length>0;
  const post=(endpoint:string,data:object)=>send("tasks/"+task.task_id+"/"+endpoint,{expected_version:task.version,...data});
  const act=(action:string)=>post("plan",{action,plan:plan!.plan,version:plan!.version,note,
    ...(action==="save"?{quantities:Object.fromEntries(Object.keys(plan!.quantities)
      .map(k=>[k,Number(edits[k]??plan!.quantities[k])]))}:{})});
  return <section className="purchase-review" aria-label="补货复核">
    <h3>补货复核{plan?" · "+status[plan.status]:""}</h3>
    {plan && <p>单号 {plan.plan} · V{plan.version} · 经办 {p!.owner} ·
      {task.state==="waiting_submit"?" 等待运营复核":task.state==="waiting_approval"?" 等待业务主管审批":" "+status[plan.status]}</p>}
    {p?.changes?.map(change=><p key={change} className="loss">{change}</p>)}
    <Evidence quote={quote}/>
    {quote.origin && <p>人工确认依据　{quote.origin}</p>}
    {task.result.summary && <p>{task.result.summary}</p>}
    {plan && <>
      <form onSubmit={e=>{e.preventDefault();act("save");}}>
        {Object.entries(plan.quantities).map(([sku,n])=><label key={sku}>{sku} 复核数量
          <input type="number" required min="0" max="999999" disabled={busy||!can("save")}
            value={edits[sku]??n} onChange={e=>change({...edits,[sku]:e.target.value})}/> 件</label>)}
        {(can("save")||can("approve")) && <textarea value={note} onChange={e=>write(e.target.value)}
          aria-label="复核意见" placeholder="退回必填，改量请说明原因" maxLength={300}/>}
        {can("save")&&<button disabled={busy||!changed}>保存改量</button>}
        {can("submit")&&<button type="button" className="primary" disabled={busy||changed}
          onClick={()=>act("submit")}>人工送审</button>}
        {can("cancel")&&<button type="button" disabled={busy} onClick={()=>{if(confirm("确认作废此补货单？"))act("cancel");}}>作废单据</button>}
        {can("return")&&<button type="button" disabled={busy||!note.trim()} onClick={()=>act("return")}>退回修改</button>}
        {can("approve")&&<button className="primary" type="button" disabled={busy} onClick={()=>act("approve")}>主管批准</button>}
      </form>
      {changed&&<p>请先保存改量。改量后原授权失效。</p>}
      {can("grant")&&!changed&&<GrantForm owner={p!.owner} store={task.store_id} id={task.task_id} plan={plan.plan}
        version={plan.version} quantities={plan.quantities} busy={busy} submit={body=>post("grants",body)}/>}
      {p?.grant&&<p>授权每款 {p.grant.terms.max_units_per_sku} 件 · 累计上限 ¥{p.grant.terms.max_amount_cents/100} ·
        截止 {new Date(p.grant.terms.expires_at).toLocaleString()}
        {can("revoke")&&<button disabled={busy} onClick={()=>post("grants/"+p.grant!.grant_id+"/revoke",{})}>撤销授权</button>}</p>}
      {task.result.spent!=null&&<p>已累计送审 ¥{(task.result.spent/100).toFixed(2)} · 撤销授权不会撤回已送审单据</p>}
      <h3>版本记录</h3>
      {p!.history.map((h,i)=><p key={h.version}>V{h.version} · {status[h.status]} · {h.actor}
        {h.via==="supervisor"?"（系统代办）":""} · {Object.entries(h.quantities).map(([sku,n])=>{
          const old=p!.history[i+1]?.quantities[sku];
          return sku+" "+(old!=null&&old!==n?old+" → ":"")+n+" 件";
        }).join("，")} {h.note}</p>)}
    </>}
    {(task.actions.includes("supply")||can("save"))&&<details>
      <summary>补充或重核在途</summary>
      <p>填写已核实的期内在途总件数，确认无在途填 0。保存后生成新建议并使旧授权失效。留空沿用原始资料。</p>
      <form onSubmit={e=>{
        e.preventDefault();
        const data=new FormData(e.currentTarget);
        const incoming:Record<string,number>={}, arrival:Record<string,string>={};
        for(const sku of Object.keys(quote.items)){
          const n=data.get(sku);
          if(n){incoming[sku]=Number(n);if(Number(n))arrival[sku]=String(data.get("eta-"+sku));}
        }
        post("supply",{incoming,arrival,origin:data.get("origin")});
      }}>
        {Object.keys(quote.items).map(k=><label key={k}>{k} 期内在途
          <input type="number" name={k} min="0" max="999999"/>
          到货日<input type="date" name={"eta-"+k}/></label>)}
        <input name="origin" aria-label="确认依据" placeholder="确认依据，如供货方回执号" maxLength={100}/>
        <button disabled={busy||changed}>重新核验</button>
      </form>
    </details>}
    <p>仅记录补货计划和审批，不向供应商下单。</p>
  </section>;
}
