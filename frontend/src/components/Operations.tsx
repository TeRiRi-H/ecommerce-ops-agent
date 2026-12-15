"use client";

import { useEffect, useState } from "react";
import ReactMarkdown from "react-markdown";
import { getChatStreamUrl } from "@/lib/api";
import { applyEvent, streamWorkbenchSSE } from "@/lib/sse";
import { ChatMessage, Day, Stock, StoreInfo, User } from "@/lib/types";
import Restock from "./Restock";
import { Audit } from "./MessageBubble";
import Trend, { number, signed } from "./Trend";

const tasks = {
  overview: "近7日 GMV 波动归因",
  daily: "生成最新一天的经营日报",
  stock: "排查低库存商品并计算建议补货",
};
type Task = keyof typeof tasks;
type Go = (view: Task | "ask", focus?: string) => void;
type Props = { user: User; store: StoreInfo; view: Task | "ask" | "tools"; navigate: Go; focus: string };

function download(filename: string, body: string, mime: string) {
  const url = URL.createObjectURL(new Blob([body], { type: mime + ";charset=utf-8" }));
  const link = document.createElement("a");
  link.download = filename;
  link.href = url;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function Overview({ msg, go }: { msg: ChatMessage; go: Go }) {
  const [selected, choose] = useState("");
  const [onlyRisk, filter] = useState(false);
  const { period, channels = [], items = [], issue } = msg.evidence ?? {};
  const rows = msg.execResult?.rows as Day[];
  if (!period || issue) return <div className="load">{issue || "周期数据缺失，无法比较。"}</div>;
  const channel = channels.find(c => c.渠道 === selected) ?? channels[0];
  const max = Math.max(1, ...channels.map(c => Math.abs(c.变化)));
  const products = items.filter(i => i.渠道 === channel?.渠道)
    .sort((a, b) => channel.变化 < 0 ? a.变化 - b.变化 : b.变化 - a.变化);
  const risks = products.filter(i => i.当前库存 <= i.安全阈值);
  const visible = onlyRisk ? risks : products;
  return <>
    <div className="page-title">
      <div><h2>经营概览</h2>
        <p>{period.start} 至 {period.end}　对比 {period.previous_start} 至 {period.previous_end}</p>
      </div>
      <button className="primary" onClick={() => go("daily")}>查看经营日报</button>
    </div>
    <div className="overview-grid">
      <Trend rows={rows}/>
      <section className="sheet contributions">
        <h3>渠道贡献 <span>实付 GMV 变化 / 元</span></h3>
        <div className="insight">
          <strong>全店较前 7 日{period.delta === 0 ? "持平" :
            (period.delta > 0 ? "增加 " : "减少 ") + number(Math.abs(period.delta)) + " 元"}</strong>
          {period.delta !== 0 && <p>{channels[0].渠道}贡献{period.delta > 0 ? "最多增量" : "最大降幅"}，变化 {signed(channels[0].变化)} 元。选择渠道查看商品明细。</p>}
        </div>
        {channels.map(c => <button className="channel" key={c.渠道} aria-pressed={channel === c}
          onClick={() => { choose(c.渠道); filter(false); }}>
          <span>{c.渠道}</span>
          <span className="change-bar">
            <i style={{ width: Math.abs(c.变化) / max * 50 + "%", ...(c.变化 < 0 ? {right:"50%",background:"#cf633d"} : {left:"50%"}) }}/>
          </span>
          <b className={c.变化 < 0 ? "loss" : "gain"}>{signed(c.变化)}</b>
        </button>)}
        <small>两期大盘、渠道与商品金额已核对</small>
      </section>
    </div>
    {channel && <section className="sheet product-sheet">
      <div className="table-head">
        <div><h3>{channel.渠道} · 商品明细</h3>
          <p>实付 ¥{number(channel.本期)}　支付 {channel.支付单数} 单　退款 ¥{number(channel.退款额)}</p>
        </div>
        <label><input type="checkbox" checked={onlyRisk} onChange={e => filter(e.target.checked)}/> 仅看低库存（{risks.length}）</label>
        <button className="secondary" onClick={() => go("ask", "近7天" + channel.渠道 + "的 GMV 波动主要来自订单量还是客单价？")}>追问量价变化</button>
        <button className="primary" title={period.start + " 至 " + period.end + "，按渠道实付销售额前十核对全店库存"}
          onClick={() => go("ask", "近7天" + channel.渠道 + "热销商品中，哪些存在库存风险？")}>调查热销库存</button>
        <button className="secondary" onClick={() => go("stock")}>全店补货计划</button>
      </div>
      <div className="table-wrap"><table>
        <thead><tr>{["商品 / SKU", "上期 GMV", "本期 GMV", "变化额", "售出 / 件", "现货 / 安全库存", "处理"].map(h => <th key={h}>{h}</th>)}</tr></thead>
        <tbody>{visible.map(r => <tr key={r.商品ID}>
          <td>{r.商品名称}<small>{r.商品ID}</small></td>
          <td>{number(r.上期)}</td><td>{number(r.本期)}</td>
          <td className={r.变化 < 0 ? "loss" : r.变化 > 0 ? "gain" : ""}>{signed(r.变化)}</td>
          <td>{r.销量}</td><td>{r.当前库存} / {r.安全阈值}</td>
          <td>{r.当前库存 <= r.安全阈值
            ? <button className="restock" onClick={() => go("stock", r.商品ID)}>复核补货</button> : "充足"}</td>
        </tr>)}</tbody>
      </table></div>
      {!visible.length && <p className="p-5">这个渠道没有符合条件的商品。</p>}
      <p className="note">成交只计已支付订单，退款单单列。库存为全店当前快照，不能据此认定历史销售变化由缺货造成。</p>
    </section>}
  </>;
}

export default function Operations({ user, store, view, navigate, focus }: Props) {
  const [cache, save] = useState<Partial<Record<Task, ChatMessage>>>({});
  const [error, fail] = useState<Partial<Record<Task, string>>>({});
  const task = view === "tools" || view === "ask" ? null : view;
  const message = task && cache[task];
  const issue = task && error[task];
  useEffect(() => {
    if (!task || message || issue) return;
    const controller = new AbortController();
    async function run(name: Task) {
      let result: ChatMessage = { id: name, role: "assistant", content: "" };
      const events = streamWorkbenchSSE(getChatStreamUrl(), {
        question: tasks[name], store_id: store.store_id, force_demo: true,
      }, { apiKey: "", model: "", baseUrl: "", forceDemo: true }, controller.signal);
      for await (const event of events) result = applyEvent(result, event);
      if (!result.status || !result.execResult?.ok) throw new Error(result.execResult?.message || "数据未完整返回");
      if (!controller.signal.aborted) save(prev => ({ ...prev, [name]: result }));
    }
    run(task).catch(e => {
      if (!controller.signal.aborted) fail(prev => ({ ...prev, [task]: e.message }));
    });
    return () => controller.abort();
  }, [task, message, issue, store.store_id]);

  return <div className="operations" hidden={!task}>
    {task && !message && <div className="load" role="status">{issue ? <>
      <p>取数失败 · {issue}</p><button className="primary" onClick={() => fail({ ...error, [task]: "" })}>重新取数</button>
    </> : "正在核对" + store.store_name + "的经营数据…"}</div>}
    {cache.overview && <div hidden={task !== "overview"}><Overview msg={cache.overview} go={navigate}/></div>}
    {cache.stock && <div hidden={task !== "stock"}><Restock user={user} download={download} refresh={() => save({ ...cache, stock: undefined })} id={store.store_id} focus={focus} rows={cache.stock.execResult!.rows as Stock[]}/></div>}
    {task === "daily" && message && <>
      <div className="page-title"><h2>经营日报</h2>
        <button className="secondary" onClick={() => navigate("stock")}>复核补货</button>
        <button className="primary" onClick={() => download(store.store_id + "-日报.md", message.content, "text/markdown")}>下载日报</button>
      </div>
      <article className="sheet daily"><ReactMarkdown>{message.content}</ReactMarkdown></article>
    </>}
    {message && <Audit key={message.id} message={message}/>}
  </div>;
}
