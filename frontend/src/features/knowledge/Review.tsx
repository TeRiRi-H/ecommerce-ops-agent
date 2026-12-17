import { useState } from "react";
import type { User } from "@/lib/types";

export type Memory = {
  id:string; revision:number; author:string; reviewer?:string; text_value:string; sku?:string;
  pack?:number; current_pack?:number; filename:string; part:number; expires:string;
  state:string; conflict:boolean; version:string;
};
type Audit = {operation:string; actor:string; revision:number; snapshot:Memory};
type Props = { row:Memory; user:User; act:(action:string,note?:string)=>void; audit:()=>Promise<Audit[]> };

export const states:Record<string,string> = {
  confirmed:"已确认",pending:"待审核",expired:"已失效",rejected:"已驳回",replaced:"已替换",
  ready:"待启用",indexing:"索引中",active:"生效中",superseded:"已被替换",done:"已完成",
  sending:"投递中",sent:"已送达",dead:"死信",propose:"提议",edit:"编辑"
};

export function Review({row:m,user,act,audit}:Props) {
  const [log,setLog]=useState<Audit[]>([]);
  const [error,setError]=useState(false);
  const [note,setNote]=useState(m.text_value);
  const canReview=["reviewer","admin"].includes(user.role);
  const editable=m.state==="pending" && m.author===user.name;
  return <article>
    <div><b>{states[m.state]}</b> · {m.filename} §{m.part} · 修订 {m.revision}</div>
    <small>提议人 {m.author} {m.reviewer && " / 处理人 "+m.reviewer} · 截止 {new Date(m.expires).toLocaleString()}</small>
    {editable ? <textarea aria-label="修改候选" value={note} onChange={e=>setNote(e.target.value)}/> : <p>{m.text_value}</p>}
    {m.sku && <p>{m.sku} · {m.pack} 件 / 箱 {m.conflict && <strong>需复核，当前采购记录为 {m.current_pack ?? "未知"}</strong>}</p>}
    <div className="kb-actions">
      {editable && <button disabled={!note.trim() || note===m.text_value} onClick={()=>act("edit",note)}>保存修订</button>}
      {canReview && m.state==="pending" && <>
        <button disabled={editable} onClick={()=>act("confirm")}>确认记忆</button>
        <button onClick={()=>act("reject")}>驳回</button></>}
      {canReview && m.state==="confirmed" && <button onClick={()=>act("expire")}>使其失效</button>}
      <button onClick={()=>log.length ? setLog([]) : audit().then(rows=>{setLog(rows);setError(false)}).catch(()=>setError(true))}>
        {log.length?"收起":"修订记录"}</button>
    </div>
    {error && <strong>无法读取修订记录，请重新检查权限</strong>}
    {log.map(r=><p key={r.revision}>v{r.revision} · {r.actor} · {states[r.operation]}　{r.snapshot.text_value}</p>)}
  </article>;
}
