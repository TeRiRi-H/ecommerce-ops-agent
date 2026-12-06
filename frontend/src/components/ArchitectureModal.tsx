"use client";

interface Props {
  open: boolean;
  onClose: () => void;
}

export default function ArchitectureModal({ open, onClose }: Props) {
  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4">
      <div className="w-full max-w-2xl rounded-2xl border border-border bg-card p-6 space-y-4 shadow-2xl max-h-[88vh] overflow-y-auto">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-base font-semibold text-white">
              系统架构与工程安全设计
            </h2>
            <p className="text-xs text-muted mt-0.5">
              对齐电商经营 Agent、Text2SQL AST 约束、可信租户隔离与 Eval 回归体系
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="text-xs text-muted hover:text-white px-2.5 py-1 rounded bg-zinc-800"
          >
            关闭
          </button>
        </div>

        <div className="rounded-xl border border-border bg-background/70 p-4 font-mono text-xs text-sky-200 leading-relaxed overflow-x-auto">
          <div>商家自然语言 / 经营 Skill 请求</div>
          <div className="text-zinc-500">  ↓ (服务端注入可信 store_id 授权上下文)</div>
          <div>1. Skill 意图路由（经营日报 / 库存预警 / GMV归因 / 通用问数）</div>
          <div className="text-zinc-500">  ↓</div>
          <div>2. SQL 生成层（OpenAI 兼容模型 或 免 Key 演示引擎）</div>
          <div className="text-zinc-500">  ↓</div>
          <div className="text-emerald-300">
            3. sqlglot AST 安全检查（单语句 · SELECT 只读 · 表白名单 · 跨店字面量拦截 · LIMIT 收敛）
          </div>
          <div className="text-zinc-500">  ↓</div>
          <div className="text-amber-300">
            4. 执行期硬隔离（按可信 store_id 构造隔离只读 DuckDB 视图，遗漏 WHERE 也不跨店）
          </div>
          <div className="text-zinc-500">  ↓</div>
          <div>5. SSE 流式返回 + 口径化经营摘要 + 9 条 Eval 回归验证</div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
          <div className="p-3.5 rounded-xl border border-border bg-background/40 space-y-1">
            <h3 className="font-semibold text-white">1. 可信服务端店铺隔离</h3>
            <p className="text-muted leading-relaxed">
              绝不以模型生成的 <code className="text-sky-300">store_id</code> 作为鉴权依据。
              静态阶段拦截跨店字面量，执行阶段按服务端 <code className="text-sky-300">store_id</code> 构造独立只读内存沙箱。
            </p>
          </div>
          <div className="p-3.5 rounded-xl border border-border bg-background/40 space-y-1">
            <h3 className="font-semibold text-white">2. sqlglot AST 深层护栏</h3>
            <p className="text-muted leading-relaxed">
              拒绝堆叠多语句、DDL/DML 写操作、系统表与表值函数（如 <code className="text-sky-300">duckdb_tables()</code>），并自动补充或收敛 <code className="text-sky-300">LIMIT</code>。
            </p>
          </div>
          <div className="p-3.5 rounded-xl border border-border bg-background/40 space-y-1">
            <h3 className="font-semibold text-white">3. 经营 Skill 与日报上下文</h3>
            <p className="text-muted leading-relaxed">
              每个 Skill 明确定义触发词、前置条件、工具白名单与完成标准；日报串联大盘、渠道、Top 商品与库存缺口，缺项显式保留。
            </p>
          </div>
          <div className="p-3.5 rounded-xl border border-border bg-background/40 space-y-1">
            <h3 className="font-semibold text-white">4. 自动化 Eval 回归</h3>
            <p className="text-muted leading-relaxed">
              内置 9 条覆盖正常问数、Skill 完整性、注入拦截与隔离边界的回归样例，改完策略或 Prompt 可一键核验通过率。
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
