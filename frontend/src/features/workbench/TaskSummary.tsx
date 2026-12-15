import type { ChatMessage } from "@/lib/types";

const states: Record<string, string> = {
  success: "已完成", partial: "部分完成", blocked: "已拦截", error: "未完成",
  clarify: "等待补充", cancelled: "已停止",
};

export default function TaskSummary({ message }: { message: ChatMessage }) {
  const review = message.stockReview;
  if (!message.runId) return null;
  const state = states[message.status ?? ""] ?? "未完成";
  return <section aria-label="调查结论" className="rounded-xl border border-slate-200 bg-white px-4 py-3 text-sm">
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
      <strong className={message.status === "success" ? "text-emerald-800" : "text-amber-800"}>{state}</strong>
      {message.stopReason !== state && <span>{message.stopReason}</span>}
      <span className="ml-auto text-slate-500" title={message.runId}>调查编号 {message.runId.slice(0, 10)}</span>
    </div>
    {review && review.status !== "incomplete" && <>
      <h3 className="mt-3 font-semibold">全店库存核对 · {review.channel}热销榜</h3>
      <p className="my-2 text-xs text-slate-600">
        {review.start} 至 {review.end} 实付销售额排名，库存截至 {review.as_of}
      </p>
      <p className="mt-2 text-xs text-slate-600">已核对 {review.items.length} 款，{review.matched_ids.length} 款达到或低于安全库存。仅供复核，未创建单据。</p>
      {review.items.length > 0 && <details className="mt-3 text-slate-800">
        <summary className="cursor-pointer text-sm font-medium text-blue-800">逐款查看销售额和库存</summary>
        <div className="mt-2 overflow-x-auto">
        <table className="w-full text-right text-xs">
          <thead className="bg-slate-50 text-slate-600"><tr>
            <th className="py-2 text-left">商品 / SKU</th>
            <th>销售额</th><th>现货 / 安全</th><th>核验</th>
          </tr></thead>
          <tbody>{review.items.map(item =>
            <tr key={item.id} className="border-t border-slate-100">
              <td className="py-2 pr-2 text-left">{item.name}<span className="block text-slate-500">{item.id}</span></td>
              <td className="whitespace-nowrap">¥{item.sales.toLocaleString("zh-CN")}</td>
              <td className="whitespace-nowrap">{item.stock} / {item.threshold}</td>
              <td className={item.alert ? "whitespace-nowrap font-semibold text-orange-800" : "whitespace-nowrap text-emerald-800"}>
                {item.alert ? "预警" : "充足"}
              </td>
            </tr>)}</tbody>
        </table>
        </div>
      </details>}
    </>}
  </section>;
}
