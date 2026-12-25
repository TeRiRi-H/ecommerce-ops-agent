import type { Purchase } from "@/features/supply/Review";
import type { Quote } from "@/features/supply/QuotePanel";
import { API_ROOT, authHeaders, checkSession } from "@/lib/api";

export type Item = {
  task_id: string; store_id: string; goal: string; version: number; state: string; last_seq: number;
  retry_of?: string; created?: string;
};
export type Detail = Item & {
  context: { channel: string; period?: string; pending?: string };
  actions: string[];
  purchase?: Purchase;
  result: { quote?:Quote; summary?:string; spent?:number; answer?: string; gap?: string; stock_review?: {items?: {
    id:string; name:string; alert:boolean; stock:number; threshold:number;
  }[]} };
  engine: string; binding_version?: number;
  runs: {run_id:string; role:string; state:string; parent_id?:string; resume_of?:string;
    detail:{label?:string; rows?:number; gap?:string; version?:string; tool?:string; skill?:string;
      started_at?:string; ended_at?:string; active_ms?:number}}[];
  limits: {models:number; tools:number; tokens:number; children:number};
  usage: {models?:number; tools?:number; tokens?:number; children?:number; unknown?:number;
    attempts?:{attempt:number; role:string; switch:string; requested:string; actual:string;
      engine?:string; failure_category?:string; price_version?:string|null;
      error?:string; ms?:number; cost_micro?:number|null}[]};
  trace?: {
    timing: {wall_ms:number; active_ms:number; wait_ms:number};
    cost: {status:"known"|"unknown"; total_cost_micro:number|null; unknown_count:number};
    export_enabled: boolean;
  };
};

export class RequestError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

export async function request<T>(path: string, signal?: AbortSignal, body?: object, key?: string): Promise<T> {
  const response = await fetch(API_ROOT + "/api/" + path, {
    signal, cache: "no-store", method: body ? "POST" : "GET",
    headers: { ...authHeaders(), ...(body ? {"Content-Type":"application/json", "Idempotency-Key": key!} : {}) },
    body: body && JSON.stringify(body),
  });
  checkSession(response);
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new RequestError(response.status,
    typeof data?.detail === "string" ? data.detail : "请求失败，请核对条件后重试");
  return data;
}

export async function follow(id: string, signal: AbortSignal, update: (t: Detail) => void) {
  const path = "tasks/" + encodeURIComponent(id);
  while (!signal.aborted) {
    const task = await request<Detail>(path, signal);
    if (signal.aborted) return;
    update(task);
    if (!["queued", "running"].includes(task.state)) return;
    let seq = task.last_seq;
    const stream = await fetch(API_ROOT + "/api/" + path + "/events?after=" + seq, {
      headers: authHeaders(), signal, cache: "no-store",
    });
    checkSession(stream);
    if (stream.status === 410) continue;
    if (!stream.ok || !stream.body) throw new RequestError(stream.status, "无法继续读取任务");
    const reader = stream.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = "";
    try {
      while (!signal.aborted) {
        const chunk = await reader.read();
        if (chunk.done) break;
        buffer += chunk.value;
        const frames = buffer.replaceAll("\r\n", "\n").split("\n\n");
        buffer = frames.pop()!;
        let refresh = false;
        for (const frame of frames) {
          const next = Number(frame.match(/^id: *(\d+)$/m)?.[1]);
          if (!next || next <= seq) continue;
          if (next !== seq + 1) { refresh = true; break; }
          seq = next;
          refresh = true;
        }
        if (refresh) {
          const latest = await request<Detail>(path, signal);
          if (signal.aborted) return;
          update(latest);
          if (!["queued", "running"].includes(latest.state)) return;
          seq = latest.last_seq;
        }
      }
    } finally {
      await reader.cancel();
    }
  }
}
