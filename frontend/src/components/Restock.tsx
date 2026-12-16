"use client";

import { useEffect, useState } from "react";
import QuotePanel from "@/features/supply/QuotePanel";
import { getJson } from "@/lib/api";
import { Stock, User } from "@/lib/types";

const labels = { draft: "草稿", pending: "待审批", returned: "已退回", approved: "已通过", cancelled: "已作废" };
type Summary = { plan: string; status: keyof typeof labels; created: string };
type Revision = Summary & {
  task_id?: string; version: number; actor: string; note: string; snapshot: Stock[]; quantities: Record<string, number>;
};
type Book = { recent: Summary[]; events: Revision[] };
type Props = {
  id: string; rows: Stock[]; focus: string; user: User; refresh: () => void;
  download: (name: string, data: string, mime: string) => void;
};
function date(iso: string) {
  return new Date(iso).toLocaleString("zh-CN", {month:"2-digit", day:"2-digit", hour:"2-digit", minute:"2-digit"});
}
function sameStock(a: Stock[], b: Stock[]) {
  return a.length === b.length && a.every((row,i) =>
    (Object.keys(row) as (keyof Stock)[]).every(key => row[key] === b[i][key]));
}

export default function Restock(props: Props) {
  const [selected, select] = useState({plan:""});
  const [book, setBook] = useState<Book>();
  const [error, fail] = useState("");
  const url = "/api/plans/" + props.id;
  useEffect(() => {
    let active = true;
    getJson<Book>(url + "?plan=" + encodeURIComponent(selected.plan))
      .then(data => { if (active) setBook(data); })
      .catch(err => { if (active) fail(err.message); });
    return () => { active = false; };
  }, [url, selected]);
  function open(plan: string) {
    setBook(undefined);
    fail("");
    select({plan});
  }
  if (error) return <div className="load"><p>{error}</p><button className="primary" onClick={() => open("")}>重新加载单据</button></div>;
  if (!book) return <div className="load">正在读取补货单…</div>;
  return <Editor {...props} url={url} book={book} open={open}/>;
}

function Editor({user, id, rows: live, focus, download, refresh, url, book, open}: Props & {
  book: Book; url: string; open: (id: string) => void;
}) {
  const [draft, edit] = useState<Record<string, string>>({});
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, fail] = useState("");
  const [index, choose] = useState(0);
  const [updated, update] = useState(false);
  const [exported, mark] = useState(false);
  const current = book.events[0] as Revision | undefined;
  const rev = book.events[index] as Revision | undefined;
  const closed = current?.status === "approved" || current?.status === "cancelled";
  const pending = current?.status === "pending";
  const owner = book.events.at(-1)?.actor;
  const operator = !current?.task_id && user.role === "operator" && (!owner || owner === user.name) && !closed && !pending && index === 0;
  const review = !current?.task_id && user.role === "reviewer" && pending && index === 0;
  const stale = !!rev && !closed && !sameStock(rev.snapshot, live) && !updated;
  const editable = operator && !stale;
  const rows = rev && !updated ? rev.snapshot : live;
  const qty = (r: Stock) => draft[r.商品ID] ?? String(rev?.quantities[r.商品ID] ?? r.建议补货);
  const valid = rows.every(r => /^\d{1,6}$/.test(qty(r)));
  const selected = rows.filter(r => +qty(r) > 0);
  const total = selected.reduce((sum, r) => sum + Number(qty(r)), 0);
  const dirty = updated || Object.keys(draft).length > 0 || !!note;
  useEffect(() => {
    if (!dirty) return;
    function protect(e: BeforeUnloadEvent) { e.preventDefault(); }
    window.addEventListener("beforeunload", protect);
    return () => window.removeEventListener("beforeunload", protect);
  }, [dirty]);
  function leave() {
    return !dirty || window.confirm("放弃尚未保存的数量和备注？");
  }
  async function act(action: string) {
    if (action === "cancel" && !window.confirm("确认作废此单？历史记录会保留。")) return;
    setBusy(true);
    fail("");
    try {
      const result = await getJson<Summary>(url, {
        plan: current?.plan ?? "", version: current?.version ?? 0, action, note,
        ...(operator && action !== "cancel" ? {
          snapshot: live, quantities: Object.fromEntries(live.map(r => [r.商品ID, Number(qty(r))])),
        } : {}),
      });
      open(result.plan);
    } catch (err) {
      fail((err as Error).message);
      setBusy(false);
    }
  }
  function exportPlan() {
    const columns = ["店铺", "商品ID", "商品名称", "当前库存", "安全阈值", "七日销量", "建议补货", "复核数量"];
    const data = selected.map(r => [id, r.商品ID, r.商品名称, r.当前库存, r.安全阈值, r.七日销量, r.建议补货, Number(qty(r))]);
    const csv = [columns, ...data].map(line => line.map(cell => {
      const text = String(cell).replace(/^[=+@-]/, "'$&").replaceAll('"', '""');
      return '"' + text + '"';
    }).join(",")).join("\r\n");
    download(id + (rev ? "-" + rev.plan + "-V" + rev.version : "") + (rev?.status === "approved" ? "-已通过.csv" : "-补货草稿.csv"), "\uFEFF" + csv, "text/csv");
    mark(true);
  }

  return <>
    <div className="page-title">
      <div><h2>补货计划</h2><p>{rows[0]?.数据日期 || "当前"} · {rows.length} 款商品达到或低于安全库存，按预计可售天数排序。</p></div>
      {!!book.recent.length && <select className="plan-select" aria-label="历史补货单" value={current?.plan || ""} disabled={busy}
        onChange={e => { if (leave()) open(e.target.value); }}>
        <option value="">当前计划</option>
        {book.recent.map(item => <option key={item.plan} value={item.plan}>{date(item.created)} · {labels[item.status]} · {item.plan.slice(-6)}</option>)}
      </select>}
      <button className="secondary" disabled={busy} onClick={() => { if (leave()) refresh(); }}>刷新单据</button>
      {closed && <button className="primary" onClick={() => open("")}>返回当前计划</button>}
    </div>
    {current?.task_id && <div className="plan-warning"><a href={"?view=tasks&store="+id+"&task="+current.task_id}>打开关联任务，复核数量与审批记录 →</a></div>}
    {!rev ? <QuotePanel store={id} apply={editable || user.mode==="preview" ? items=>{edit(items);mark(false);} : undefined}/> :
      !current?.task_id && <p className="note">历史人工单据 · 采购来源未绑定，原始建议未扣在途。</p>}
    <section className="sheet product-sheet plan-table">
      <div className="table-head">
        <span className={"plan-tag " + rev?.status}>{rev ? labels[rev.status] : "库存建议"}</span>
        <h3>{valid ? selected.length + " 款待补 · 共 " + total + " 件" : "请输入 0 至 999999 的整数"}</h3>
        {rev && <small>单号 {rev.plan}　V{rev.version}　经办 {owner}</small>}
        {editable && <button className="secondary ml-auto" disabled={busy} onClick={() => {
          edit(Object.fromEntries(rows.map(r => [r.商品ID, String(r.建议补货)]))); mark(false);
        }}>恢复建议</button>}
        <button className={"secondary" + (editable ? "" : " ml-auto")} disabled={!valid || !total}
          onClick={exportPlan}>{rev?.status === "approved" ? "导出已通过清单" : "导出补货草稿"}</button>
      </div>
      {index > 0 && <div className="plan-warning">当前为历史版本，仅供查阅。<button onClick={() => {choose(0); mark(false);}}>返回最新版本</button></div>}
      {index === 0 && stale && <div className="plan-warning">库存或日期已变化。{operator ?
        <button onClick={() => {update(true); mark(false);}}>载入最新库存并保留同款数量</button> : "请主管退回，运营重新核对。"}</div>}
      {updated && <p className="plan-warning">已加载最新商品清单。请复核保留数量和新增商品后重新保存。</p>}
      {current?.status === "returned" && !index && <div className="plan-warning">退回原因　{current.note}</div>}
      <div className="table-wrap"><table>
        <thead><tr>{["商品 / SKU", "现货", "安全库存", "近 7 日销量", "可售天数", "原始建议（3 天）", "复核数量"].map(h => <th key={h}>{h}</th>)}</tr></thead>
        <tbody>{rows.map(r => <tr key={r.商品ID} className={r.商品ID === focus ? "focused" : ""}>
          <td>{r.商品名称}<small>{r.商品ID}{r.商品ID === focus ? " · 来自渠道明细" : ""}</small></td>
          <td>{r.当前库存}</td><td>{r.安全阈值}</td><td>{r.七日销量}</td>
          <td>{r.可售天数 ?? "暂无销量"}</td><td>{r.建议补货}</td>
          <td className={+qty(r) !== r.建议补货 ? "gain" : ""}>{editable || (!rev && user.mode === "preview") ? <input type="number" disabled={busy} aria-label={r.商品名称 + "复核数量"} min={0} max={999999} value={qty(r)}
            onChange={e => { edit({ ...draft, [r.商品ID]: e.target.value }); mark(false); }}/> : <b>{qty(r)}</b>}</td>
        </tr>)}</tbody>
      </table></div>
      {!rows.length && <p className="p-5">库存均高于安全阈值，无需补货。</p>}
      <p className="note">建议量 = 安全库存缺口 + 近 7 日全店日均销量 × 3 天（向上取整）。未扣除在途库存。填 0 可排除商品。</p>

      {exported && <p role="status" className="note">已生成 CSV，未提交采购或修改库存。</p>}
    </section>
    <div className="plan-grid">
      <section className="sheet plan-action">
        <h3>{index ? "历史记录" : operator ? "提交复核" : review ? "审批意见" : "处理进度"}</h3>
        <p>{index ? "正在查看历史数量，返回最新版本后可继续处理。" : user.mode === "preview" ? "公开预览仅支持查看与导出。" : operator ? "保存后可跨会话继续编辑。提交后由主管审批。" :
          review ? "请核对数量与建议量的差异。退回时需说明原因。" :
          pending ? "已提交，等待主管审批。" : closed ? "该单已归档，可点击操作记录查看每一版数量。" :
          owner ? "等待经办人 " + owner + " 提交。" : "当前没有待审批单据。请由运营提交补货计划。"}</p>
        {(operator || review) && <textarea aria-label="处理备注" maxLength={300} disabled={busy} value={note}
          placeholder={review ? "填写审批意见，退回时必填" : "备注调整原因，例如活动备货（选填）"}
          onChange={e => setNote(e.target.value)}/>}
        {error && <div role="alert" className="loss">{error}</div>}
        <div className="plan-actions">
          {operator && <>
            {current && <button className="loss mr-auto" disabled={busy} onClick={() => act("cancel")}>作废单据</button>}
            <button className="secondary" disabled={busy || !valid || !total || stale} onClick={() => act("save")}>保存草稿</button>
            <button className="primary" disabled={busy || !valid || !total || stale} onClick={() => act("submit")}>提交审批</button>
          </>}
          {review && <>
            <button className="secondary" disabled={!note.trim() || busy} onClick={() => act("return")}>退回修改</button>
            <button className="primary" disabled={busy || stale} onClick={() => act("approve")}>审批通过</button>
          </>}
        </div>
        <small>仅记录模拟审批，不下单、不修改库存。{user.mode === "demo" && "可在顶部切换演示角色。"}</small>
      </section>
      <section className="sheet plan-log">
        <h3>操作记录 <small>选择记录查看当时的数量</small></h3>
        {!book.events.length && <p>保存第一版后，这里会记录经办人、时间和每次调整。</p>}
        {book.events.map((item,i) => <button key={item.version} disabled={busy} aria-pressed={index === i}
          onClick={() => {
            if (i === index || !leave()) return;
            choose(i); edit({}); update(false); mark(false); setNote(""); fail("");
          }}>
          <span>V{item.version}　{item.actor} · {labels[item.status]}</span>
          <time>{date(item.created)}</time>
          <small>{Object.values(item.quantities).reduce((sum,n) => sum+n,0)} 件{item.note && "　" + item.note}</small>
        </button>)}
      </section>
    </div>
  </>;
}
