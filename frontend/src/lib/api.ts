import {
  BenchmarkReport,
  EvalCaseItem,
  EvalRunResponse,
  EvaluationManifest,
  HealthInfo,
  SchemaTable,
  SkillInfo,
  StoreInfo,
  User,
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

export function authHeaders(): Record<string,string> {
  const token = sessionStorage.getItem("workbenchSession");
  if (token) return { Authorization: "Bearer " + token };
  return { "X-Demo-Role": sessionStorage.getItem("demoRole") || "operator" };
}

export function checkSession(response: Response) {
  if (response.status === 401) {
    sessionStorage.removeItem("workbenchSession");
    window.dispatchEvent(new Event("login-required"));
  }
}

export async function getJson<T>(path: string, body?: unknown, method = body ? "POST" : "GET"): Promise<T> {
  const res = await fetch(apiUrl(path), {
    cache: "no-store", method, headers: { ...authHeaders(), ...(body ? { "Content-Type": "application/json" } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    if (path !== "/api/session") checkSession(res);
    const {detail} = await res.json().catch(() => ({}));
    throw new Error(res.status === 429 ? "操作频繁，请稍后再试" :
      typeof detail === "string" ? detail : "请求失败 (" + res.status + ")");
  }
  return res.json();
}

export async function fetchHealth(): Promise<HealthInfo> {
  return getJson<HealthInfo>("/api/health");
}

export async function fetchStores(): Promise<{ stores: StoreInfo[]; default_store_id: string; user: User }> {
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
  return getJson("/api/eval/run", {});
}

export async function fetchBenchmarkManifest(): Promise<EvaluationManifest> {
  return getJson("/api/evaluation/manifest");
}

export async function runBenchmarkSuite(split = "all", storeId?: string): Promise<BenchmarkReport> {
  return getJson("/api/evaluation/run", { suite: "xingfan", split, ...(storeId ? { store_id: storeId } : {}) });
}

export function getChatStreamUrl(): string {
  return apiUrl("/api/chat/stream");
}
