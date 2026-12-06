import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "星帆 · 电商经营 Agent & Text2SQL 工作台",
  description:
    "多店铺电商经营分析 Agent 工作台：经营 Skill 编排、sqlglot AST 安全约束、可信服务端租户隔离与 Eval 回归评测",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="zh-CN" className="h-full antialiased dark">
      <body className="h-full bg-background text-foreground">{children}</body>
    </html>
  );
}
