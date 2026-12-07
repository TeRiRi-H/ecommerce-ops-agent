import {
  EvalCaseItem,
  EvalRunResponse,
  HealthInfo,
  SchemaTable,
  SkillInfo,
  StoreInfo,
} from "./types";

function resolveApiRoot(): string {
  const configured = process.env.NEXT_PUBLIC_API_URL;
  // When deployed behind Nginx reverse proxy (or explicitly empty), use same-origin relative paths
  if (configured !== undefined) {
    const raw = configured.trim().replace(/\/+$/, "");
    if (!raw) return "";
    if (raw.endsWith("/v1/api")) return raw.slice(0, -"/v1/api".length);
    if (raw.endsWith("/api")) return raw.slice(0, -"/api".length);
    return raw;
  }
  if (typeof window !== "undefined") {
    return window.location.port === "3000" ? "http://localhost:8000" : "";
  }
  return "http://localhost:8000";
}

export const API_ROOT = resolveApiRoot();

function apiUrl(path: string): string {
  return `${API_ROOT}${path}`;
}

async function getJson<T>(path: string): Promise<T> {
  const res = await fetch(apiUrl(path), { cache: "no-store" });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `请求失败 (${res.status})`);
  }
  return (await res.json()) as T;
}

export async function fetchHealth(): Promise<HealthInfo> {
  return getJson<HealthInfo>("/api/health");
}

export async function fetchStores(): Promise<{ stores: StoreInfo[]; default_store_id: string }> {
  return getJson("/api/stores");
}

export async function fetchSkills(): Promise<{ skills: SkillInfo[] }> {
  return getJson("/api/skills");
}

export async function fetchSchema(storeId: string): Promise<{
  store: StoreInfo;
  tables: SchemaTable[];
  tables_schema_xml: string;
}> {
  return getJson(`/api/schema?store_id=${encodeURIComponent(storeId)}`);
}

export async function fetchEvalCases(): Promise<{ cases: EvalCaseItem[] }> {
  return getJson("/api/eval/cases");
}

export async function runEvalSuite(): Promise<EvalRunResponse> {
  const res = await fetch(apiUrl("/api/eval/run"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `评测执行失败 (${res.status})`);
  }
  return (await res.json()) as EvalRunResponse;
}

export function getChatStreamUrl(): string {
  return apiUrl("/api/chat/stream");
}
