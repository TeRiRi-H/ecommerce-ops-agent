"use client";

import { useState } from "react";
import { SchemaTable } from "@/lib/types";

interface Props {
  tables: SchemaTable[];
  storeName?: string;
}

export default function SchemaViewer({ tables, storeName }: Props) {
  const [expanded, setExpanded] = useState<Set<string>>(new Set(["daily_metrics"]));

  if (!tables.length) {
    return (
      <div className="text-xs text-muted py-3 px-2 rounded-lg border border-border/60 bg-background/50">
        正在加载沙箱表结构...
      </div>
    );
  }

  const toggle = (name: string) => {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(name)) next.delete(name);
      else next.add(name);
      return next;
    });
  };

  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between mb-2">
        <p className="text-xs text-muted font-medium tracking-wider">
          数据表与口径 ({tables.length})
        </p>
        {storeName && (
          <span className="text-[11px] text-emerald-400/90 bg-emerald-500/10 border border-emerald-500/20 px-1.5 py-0.5 rounded">
            已隔离视图
          </span>
        )}
      </div>

      {tables.map((table) => {
        const isOpen = expanded.has(table.table_name);
        return (
          <div
            key={table.table_name}
            className="rounded-lg border border-border/60 bg-background/40 overflow-hidden"
          >
            <button
              onClick={() => toggle(table.table_name)}
              className="w-full flex items-center gap-2 px-2.5 py-2 text-left hover:bg-background/80 transition-colors"
            >
              <svg
                className={`w-3 h-3 text-muted shrink-0 transition-transform ${
                  isOpen ? "rotate-90" : ""
                }`}
                fill="currentColor"
                viewBox="0 0 20 20"
              >
                <path
                  fillRule="evenodd"
                  d="M7.21 14.77a.75.75 0 01.02-1.06L11.168 10 7.23 6.29a.75.75 0 111.04-1.08l4.5 4.25a.75.75 0 010 1.08l-4.5 4.25a.75.75 0 01-1.06-.02z"
                  clipRule="evenodd"
                />
              </svg>
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-1.5">
                  <span className="font-mono text-xs text-zinc-100 truncate">
                    {table.table_name}
                  </span>
                  <span className="text-[11px] text-muted truncate">
                    {table.display_name}
                  </span>
                </div>
              </div>
              <span className="text-[11px] font-mono text-muted shrink-0">
                {table.row_count} 行
              </span>
            </button>

            {isOpen && (
              <div className="px-2.5 pb-2.5 pt-1 border-t border-border/50 space-y-1.5">
                <p className="text-[11px] text-muted leading-relaxed">
                  {table.description}
                </p>
                <div className="space-y-1">
                  {table.columns.map((col) => (
                    <div
                      key={col.name}
                      className="flex flex-col px-2 py-1 rounded bg-background/70 text-[11px]"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono text-sky-300 truncate">
                          {col.name}
                        </span>
                        <span className="text-zinc-500 font-mono shrink-0">
                          {col.type}
                        </span>
                      </div>
                      <span className="text-zinc-400 text-[10px] mt-0.5">
                        {col.label} · {col.note}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
