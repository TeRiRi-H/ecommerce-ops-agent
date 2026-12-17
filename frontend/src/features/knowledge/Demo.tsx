"use client";

import {useState} from "react";

const phases = ["待确认","已确认 · 需复核","已过期"];
export default function Demo({store}:{store:string}) {
  const [step,setStep]=useState(0);
  const [query,setQuery]=useState("箱规");
  const first=store==="store_001";
  const sku=first?"P103":"本店示例款";
  const pack=first?24:18;
  const text=`供应商甲 · ${sku} 的新包装为每箱 ${pack} 件。替换旧箱规前须复核最新采购批次。`;
  const match=!!query.trim() && text.toLowerCase().includes(query.trim().toLowerCase());
  const expired=step===2;
  return <div className="kb">
    <header><div><small>合成样例　/　仅本页回放</small><h1>制度与记忆</h1></div>
      <button onClick={()=>{setStep(0);setQuery("箱规")}}>重置演示</button></header>
    <div className="kb-grid">
      <section><h2>查找制度依据</h2>
        <input aria-label="检索制度" value={query} placeholder="输入箱规或供应商" onChange={e=>setQuery(e.target.value)}/>
        <small>本店样例全文匹配 · 切换店铺可对照同名制度</small>
        {match && !expired ? <article><b>供货验收制度.md</b><small>版本 2　/　第 1 页 · 段落 3</small>
          <p>{text}</p></article>:<p>{expired?"制度已到期，引用已失效":"没有匹配的有效段落"}</p>}
        <h2>采购复核</h2>
        <p>当前采购样例　<b>12 件 / 箱</b></p>
        <p>{step===1?<strong>需复核 · 已确认记忆与采购记录冲突，仍按 12 件试算。</strong>:
          expired?"过期记忆不再参与建议。":"候选未经确认，仅供审核。"}</p>
        <details><summary>查看投递记录 · 模拟</summary><p>制度上传 → 索引完成 → 审核通知已送达</p>
          <small>重复消息已跳过 · 索引 1 次，通知 1 次</small></details>
      </section>
      <section><h2>记忆复查</h2><small>沿时间线查看主管确认与到期后的变化</small>
        {phases.map((p,i)=><article className={step===i?"kb-now":""} key={p}>
          <small>第 {[1,2,31][i]} 天　{step===i?"当前步骤":""}</small><b>{p}</b>
          <p>{[`运营提议采用每箱 ${pack} 件。`,"主管确认后，系统再次核对采购记录。","有效期结束，原引用与记忆一同退出检索。"][i]}</p>
        </article>)}
        <button className="kb-go" onClick={()=>setStep((step+1)%3)}>{["查看主管确认结果","推进到过期日","重新体验"][step]}</button>
      </section>
    </div>
  </div>;
}
