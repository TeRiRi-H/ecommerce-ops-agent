"use client";

import { useEffect, useState } from "react";
import { getJson } from "@/lib/api";
import "./supply.css";

export type Line = {sku:string; name:string; stock:number; safety:number; sales:number; forecast:number;
  cover:number|null; incoming:number|null; price:number|null; suggested:number|null; gap?:string;
  net:number|null; boxes:number; pack:number; minimum:number; supplier:string; arrival:number;
  lead:number; arrival_source:string; risk:boolean; excluded:{order:string;qty:number;reason:string}[]};
export type Quote = {origin?:string; source:string; version:string; as_of:string; days:number; items:Record<string,Line>; gap?:string};

export function Evidence({quote:q}:{quote:Quote}) {
  return <div className="supply-evidence">
    <div className="source-tag">{q.source==="sandbox"?"ERP 模拟沙箱":q.source==="manual"?"人工核实":"导入批次"} · {q.as_of} · {q.version.slice(0,12)} · 备货 {q.days} 天</div>
    {q.gap && <p className="loss">{q.gap}</p>}
    <div className="supply-grid">{Object.values(q.items).map(r=><article key={r.sku}>
      <strong>{r.sku}　{r.name}</strong>
      <p>现货 {r.stock} · 安全线 {r.safety} · 全店近 7 天售出 {r.sales} 件</p>
      <p>预计售出 {r.forecast} · 有效在途 {r.incoming??"未知"} · 净需 {r.net??"待核实"}</p>
      {r.gap ? <p className="loss">{r.gap}</p> : <>
        <p>{r.supplier} · 交期 {r.lead} 天 · {r.pack} 件 / 箱 · {r.minimum} 件起订</p>
        <p>{r.price==null?"报价未知":"采购价 ¥"+(r.price/100).toFixed(2)+" / 件"} · {r.cover==null?"暂无销量":"可售 "+r.cover+" 天"}</p>
        <strong className="purchase-qty">建议 {r.suggested} 件 · {r.boxes} 箱</strong>
        <p className={r.risk?"loss":""}>{r.arrival_source} {r.arrival} 天后到货{r.risk?"，有断货风险，请确认能否加急":""}</p>
        {r.excluded.map((l,i)=><small key={i}>{l.order} · {l.qty} 件未抵扣（{l.reason}）</small>)}
      </>}
    </article>)}</div>
  </div>;
}

export default function QuotePanel({store,apply}:{store:string; apply?:(items:Record<string,string>)=>void}) {
  const [days, change]=useState("7");
  const [result,set]=useState<Quote>();
  const [error,fail]=useState("");
  useEffect(()=>{
    let live=true;
    getJson<Quote>("/api/supply/"+store+"/quote?days="+days)
      .then(r=>{if(live)set(r);}).catch(e=>{if(live)fail(e.message);});
    return ()=>{live=false;};
  },[days,store]);
  return <section className="sheet purchase-panel">
    <div className="task-fields"><h3>采购复核</h3>
      <label>备货期 <select aria-label="备货期" value={days} onChange={e=>{change(e.target.value);set(undefined);fail("");}}>
        {[3,7,14,30].map(n=><option key={n} value={n}>{n} 天</option>)}</select></label>
      {apply && result && !result.gap && Object.values(result.items).every(r=>r.suggested!=null) &&
        <button className="secondary" onClick={()=>apply(Object.fromEntries(Object.values(result.items).map(r=>[r.sku,String(r.suggested)])))}>采用整箱建议</button>}
    </div>
    {result?<Evidence quote={result}/>:<p role="status">{error||"正在核对采购条款和在途…"}</p>}
  </section>;
}
