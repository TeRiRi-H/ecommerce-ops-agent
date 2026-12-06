import {
  EvalCaseItem,
  EvalRunResponse,
  HealthInfo,
  SchemaTable,
  SkillInfo,
  StoreInfo,
} from "./types";

const RAW_API_BASE = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/+$/, "");

// Support both http://host:8000 and http://host:8000/v1/api style env configs
export const API_ROOT = RAW_API_BASE.endsWith("/v1/api")
  ? RAW_API_BASE.slice(0, -"/v1/api".length)
  : RAW_API_BASE.endsWith("/api")
  ? RAW_API_BASE.slice(0, -"/api".length)
  : RAW_API_BASE;

async function getJson<T>(path: string): Promise<T> {
  const res = await fetch(`${API_ROOT}${path}`, { cache: "no-store" });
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
  const res = await fetch(`${API_ROOT}/api/eval/run`, {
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
  return `${API_ROOT}/api/chat/stream`;
}
