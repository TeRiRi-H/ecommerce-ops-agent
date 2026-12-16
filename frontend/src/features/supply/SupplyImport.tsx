"use client";

import { useState } from "react";
import { API_ROOT, authHeaders, checkSession } from "@/lib/api";
import { request } from "@/features/tasks/client";

type Batch = {version:string; previous:string; changed:string[]; as_of:string;
  items:Record<string,{supplier:string; pack:number; complete:boolean; price:number|null; lines:unknown[]}>;
  errors?:{row:number;error:string}[]};

export function commandKey() {
  return Array.from(crypto.getRandomValues(new Uint32Array(4))).join("-");
}

export default function SupplyImport({store, reload}:{store:string; reload:()=>void}) {
  const [batch, show] = useState<Batch>();
  const [message, tell] = useState("");
  const [busy, lock] = useState(false);
  const root = "supply/"+store+"/";
  async function load(path:string, body?:FormData) {
    lock(true); tell(""); show(undefined);
    try {
      const res = await fetch(API_ROOT+"/api/"+root+path,{headers:authHeaders(), method:body?"POST":"GET",body});
      checkSession(res);
      if (!res.ok) throw Error((await res.json()).detail || "请核对文件");
      if (body) show(await res.json());
      else {
        const link = document.createElement("a");
        link.href = URL.createObjectURL(await res.blob());
        link.download = store+"-采购模板.csv"; link.click();
        setTimeout(()=>URL.revokeObjectURL(link.href),1000);
      }
    } catch(e) { tell((e as Error).message); } finally { lock(false); }
  }
  return <details className="purchase-import"><summary>导入采购数据 · Excel / CSV</summary>
    <p>仅用于模拟店铺。下载示例后替换数据，当天全量覆盖。单价按人民币分 / 件填写，完整标志 1 表示已核实，0 表示资料不全。</p>
    <button disabled={busy} onClick={()=>load("template")}>下载 CSV 模板</button>
    <form onChange={()=>show(undefined)} onSubmit={e=>{e.preventDefault();void load("preview",new FormData(e.currentTarget));}}>
      <input type="file" name="file" accept=".csv,.xlsx" required/>
      <label>列映射（可选）<input name="mapping" defaultValue="{}" placeholder='{"sku":"商品编号"}'/></label>
      <small>例如填入 {JSON.stringify({sku:"商品编号"})}，未映射的列沿用模板表头。</small>
      <button disabled={busy}>预览批次</button>
    </form>
    {batch?.errors?.map(e=><p key={e.row} className="loss">第 {e.row} 行 · {e.error}</p>)}
    {batch?.version && <><p>{batch.as_of} · {batch.version.slice(0,12)} · 变化或移除 {batch.changed.join("、")||"无"}</p>
      {Object.entries(batch.items).map(([sku,r])=><p key={sku}>{sku} · {r.supplier} · 每箱 {r.pack} 件 · {r.price==null?"报价未知":r.price+" 分 / 件"} · {r.lines.length} 条采购 · {r.complete?"完整":"待核实"}</p>)}
      <button className="primary" disabled={busy} onClick={async()=>{
        lock(true);
        try {
          await request(root+"activate",undefined,{version:batch.version,previous:batch.previous},commandKey());
          show(undefined); tell("已启用。已有任务仍绑定原批次。"); reload();
        }catch(e){tell((e as Error).message);}finally{lock(false);}
      }}>确认启用此批次</button></>}
    <p role="status">{message}</p>
  </details>;
}
