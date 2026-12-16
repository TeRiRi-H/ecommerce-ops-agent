"use client";

import { useState } from "react";

export type Terms = {skus:string[];max_units_per_sku:number;max_amount_cents:number;expires_at:string};

export default function GrantForm({owner,store,id,plan,version,quantities,busy,submit}:{
  owner:string;store:string;id:string;plan:string;version:number;quantities:Record<string,number>;
  busy:boolean;submit:(payload:object)=>void;
}) {
  const [error,fail]=useState("");
  return <details><summary>授权系统送审此版本</summary>
    <p>委托人 {owner} · {store} · 任务 {id.slice(0,8)} · 单据 {plan} V{version}</p>
    <p>{Object.entries(quantities).map(([k,v])=>k+" × "+v+" 件").join("，")}</p>
    <p>仅可对本次模拟草稿提交一次审批。数量按整单复核，金额按每件采购价累计，主管做最终决定。不会采购。</p>
    <form onSubmit={e=>{
      e.preventDefault();
      const fields=new FormData(e.currentTarget);
      const expires=new Date(String(fields.get("expires")));
      const money=String(fields.get("amount"));
      if(!/^\d+(\.\d{1,2})?$/.test(money)||expires.getTime()<=Date.now()){
        fail("请填写有效金额和未来的到期时间");return;
      }
      const [yuan,fen=""]=money.split(".");
      fail("");
      submit({skus:Object.keys(quantities),max_units_per_sku:Number(fields.get("units")),
        max_amount_cents:Number(yuan)*100+Number(fen.padEnd(2,"0")),
        currency:"CNY",action:"submit",expires_at:expires.toISOString()});
    }}>
      <label>每款上限（件）<input required type="number" min="1" max="999999" name="units"/></label>
      <label>本任务累计上限（元）<input required inputMode="decimal" name="amount"/></label>
      <label>到期时间<input required type="datetime-local" name="expires"/></label>
      <label><input type="checkbox" required/>我确认上述范围及限额</label>
      <button disabled={busy}>确认授权并核验</button>
    </form>
    {error&&<p className="loss" role="alert">{error}</p>}
  </details>;
}
