"use client";

import { useState } from "react";
import { Day } from "@/lib/types";

export const number = (n: number) => n.toLocaleString("zh-CN", { maximumFractionDigits: 2 });
export const signed = (n: number) => (n > 0 ? "+" : "") + number(n);
const metrics = ["GMV", "支付单数", "退款额", "访客数"] as const;
const labels = ["实付 GMV", "支付订单", "退款金额", "访客人次"];

export default function Trend({ rows }: { rows: Day[] }) {
  const [index, choose] = useState(0);
  const [hover, select] = useState<number | null>(null);
  const key = metrics[index];
  const days = rows.slice(0, 7).reverse();
  const prior = rows.slice(7, 14).reverse();
  const max = Math.max(1, ...rows.map(r => r[key]));
  const unit = 10 ** Math.floor(Math.log10(max / 4));
  const step = Math.ceil(max / 4 / unit) * unit;
  const x = (i: number) => 6 + i * 98;
  const y = (n: number) => 160 - n * 40 / step;
  const points = (rs: Day[]) => rs.map((r, i) => x(i) + "," + y(r[key])).join(" ");
  return <section className="trend sheet">
    <div className="metrics">{metrics.map((m, i) => {
      const a = days.reduce((s, r) => s + r[m], 0);
      const b = prior.reduce((s, r) => s + r[m], 0);
      const diff = b ? (a - b) * 100 / b : null;
      const good = m === "退款额" ? a < b : a > b;
      return <button key={m} aria-pressed={index === i} onClick={() => choose(i)}>
        {labels[i]}<strong>{i % 2 === 0 ? "¥" : ""}{number(a)}</strong>
        <span className={a === b || !b ? "" : good ? "gain" : "loss"}>
          {diff === null ? "无可比基数" : (diff > 0 ? "+" : "") + diff.toFixed(2) + "%"}
        </span>
      </button>;
    })}</div>
    <div className="plot-title">
      <b>{labels[index]}趋势</b><span>本期</span><span>前 7 日</span>
    </div>
    <div className="plot" onMouseLeave={() => select(null)}>
      {[4, 3, 2, 1, 0].map(n => <div className="grid-line" style={{ top: (4-n)*25+"%" }} key={n}>
        <span>{number(n * step)}</span>
      </div>)}
      <svg viewBox="0 0 600 160" preserveAspectRatio="none" aria-hidden="true">
        <defs><linearGradient id="area" x1="0" x2="0" y1="0" y2="1">
          <stop stopColor="#3668ef" stopOpacity=".20"/><stop offset="1" stopColor="#3668ef" stopOpacity="0"/>
        </linearGradient></defs>
        <polygon points={"6,160 " + points(days) + " 594,160"} fill="url(#area)"/>
        <polyline points={points(prior)} stroke="#93a2bc" strokeWidth="2" strokeDasharray="5 5" fill="none" vectorEffect="non-scaling-stroke"/>
        <polyline points={points(days)} stroke="#365fea" strokeWidth="2.8" strokeLinejoin="round" fill="none" vectorEffect="non-scaling-stroke"/>
      </svg>
      {days.map((r, i) => <button key={r.日期} style={{ left: x(i)/6+"%" }} onFocus={() => select(i)} onBlur={() => select(null)}
        onMouseEnter={() => select(i)} onClick={() => select(i)} aria-label={r.日期 + labels[index] + number(r[key]) + "，上期" + number(prior[i][key])}>
        <i style={{ top: y(r[key])/1.6+"%" }}/><span>{r.日期.slice(5).replace("-", "/")}</span>
        {hover === i && <em style={{ left: i < 4 ? "70%" : undefined, right: i >= 4 ? "70%" : undefined }}>
          {r.日期.slice(5)}　本期 {number(r[key])}<br/>{prior[i].日期.slice(5)}　上期 {number(prior[i][key])}
        </em>}
      </button>)}
    </div>
  </section>;
}
