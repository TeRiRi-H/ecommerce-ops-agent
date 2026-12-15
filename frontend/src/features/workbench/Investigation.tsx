import { useState } from "react";

const examples = [
  ["销售诊断", "近 7 天的 GMV 波动主要来自哪些渠道？"],
  ["渠道对比", "近 30 天各渠道成交占比是多少？"],
  ["成交概览", "昨天的 GMV 和订单数是多少？"],
];

export default function Investigation({ asOf, ask }: { asOf?: string; ask: (question: string) => void }) {
  const [channel, choose] = useState("抖音小店");
  return <section className="mx-auto max-w-3xl pt-1 sm:pt-[4vh]">
    <div className="relative overflow-hidden rounded-2xl bg-[#132e50] px-5 py-6 text-white sm:p-9">
      <svg className="absolute right-3 top-3 hidden w-[32%] sm:block" viewBox="0 0 220 200" aria-hidden="true">
        <path d="M12 145 134 80 216 125 94 191Z" fill="#1b4069"/>
        {[[25, 81], [91, 47], [91, 115]].map(([x, y], i) =>
          <g key={x + y} transform={`translate(${x} ${y})`}>
            <path d="M0 0 52 -27 104 0 52 27Z" fill={i === 2 ? "#82e8d6" : "#aecbff"}/>
            <path d="M0 0 52 27V71L0 44Z" fill={i === 2 ? "#42b9ae" : "#638ede"}/>
            <path d="M52 27 104 0V44L52 71Z" fill={i === 2 ? "#1d8f89" : "#345fab"}/>
            <path d="M23 -12 75 15V34L84 29V10L32 -17Z" fill="#eef6ff" opacity=".72"/>
            <path d="M10 22 32 33M10 29 24 36" stroke="white" strokeWidth="3"/>
          </g>)}
      </svg>
      <p className="text-xs text-[#a7e8dc]">{asOf ? `店铺数据截至 ${asOf}` : "店铺模拟数据"}</p>
      <h2 className="mt-4 text-xl font-bold sm:text-[27px]">哪些热销商品有缺货风险？</h2>
      <p className="mt-2 text-sm text-[#c6d8ec]">按近 7 天实付销售额取前十，逐款核对全店库存。</p>
      <div className="mt-6 flex gap-3">
        <select aria-label="调查渠道" className="rounded-lg border border-[#6483a3] bg-[#173756] px-3 text-sm"
          value={channel} onChange={e => choose(e.target.value)}>
          {["抖音小店", "天猫旗舰", "微信小程序", "全店"].map(c => <option key={c}>{c}</option>)}
        </select>
        <button className="rounded-lg bg-[#85e1d2] px-4 py-2.5 text-sm font-semibold text-[#102a47] hover:bg-[#a7f6e9]"
          onClick={() => ask(`先查近7天${channel}热销商品，再看哪些需要补货。`)}>开始调查</button>
      </div>
    </div>
    <div className="mt-5 divide-y divide-slate-200">
      {examples.map(([name, question]) => <button key={name} onClick={() => ask(question)}
        className="flex w-full items-center gap-4 py-4 text-left hover:text-blue-700 sm:px-3">
        <span className="shrink-0 text-xs text-slate-500">{name}</span>
        <span className="flex-1 text-sm font-medium">{question}</span>
        <svg aria-hidden="true" width="16" height="16" viewBox="0 0 16 16">
          <path d="m6 3 5 5-5 5" fill="none" stroke="currentColor" strokeWidth="1.6"/>
        </svg>
      </button>)}
    </div>
  </section>;
}
