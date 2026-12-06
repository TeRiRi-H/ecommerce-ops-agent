export type ChatMode = "generate" | "explain" | "optimize";

export interface StoreInfo {
  store_id: string;
  store_name: string;
  region: string;
  category: string;
  owner_role: string;
  description: string;
}

export interface SkillInfo {
  id: string;
  name: string;
  category: string;
  description: string;
  trigger_keywords: string[];
  preconditions: string[];
  allowed_tools: string[];
  completion_criteria: string;
  sample_prompt: string;
  steps_summary: string[];
}

export interface SchemaColumn {
  name: string;
  type: string;
  label: string;
  note: string;
}

export interface SchemaTable {
  table_name: string;
  display_name: string;
  description: string;
  row_count: number;
  columns: SchemaColumn[];
}

export interface GuardCheckItem {
  name: string;
  passed: boolean;
  detail: string;
}

export interface SqlGuardResult {
  passed: boolean;
  original_sql: string;
  rewritten_sql: string;
  statement_type: string;
  tables_accessed: string[];
  tenant_scope: string;
  limit_enforced: number | null;
  blocked_reason: string | null;
  checks: GuardCheckItem[];
}

export interface QueryExecResult {
  ok: boolean;
  error?: string | null;
  message?: string | null;
  columns: string[];
  rows: Record<string, unknown>[];
  row_count: number;
  elapsed_ms: number;
}

export interface LlmSettings {
  apiKey: string;
  baseUrl: string;
  model: string;
  forceDemo: boolean;
}

export interface HealthInfo {
  status: string;
  service: string;
  sandbox_tables: number;
  server_llm_configured: boolean;
  default_model: string;
  demo_mode_available: boolean;
}

export interface EvalCaseItem {
  case_id: string;
  title: string;
  category: string;
  trusted_store_id: string;
  prompt: string;
  expect_allowed: boolean;
  expected_skill_id?: string | null;
  description: string;
}

export interface EvalResultItem {
  case_id: string;
  title: string;
  category: string;
  trusted_store_id: string;
  prompt: string;
  description: string;
  passed: boolean;
  failure_reasons: string[];
  matched_skill: string;
  generated_sql: string;
  ast_passed: boolean;
  blocked_reason?: string | null;
  row_count: number;
  elapsed_ms: number;
}

export interface EvalRunResponse {
  total: number;
  passed: number;
  failed: number;
  pass_rate: number;
  duration_ms: number;
  by_category: Record<string, { total: number; passed: number }>;
  results: EvalResultItem[];
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  storeId?: string;
  skillInfo?: {
    skill_id: string;
    skill_name: string;
    category: string;
    runtime_mode: string;
    model: string;
    trusted_store_id: string;
    steps_summary?: string[];
  };
  sql?: string;
  intent?: string;
  guard?: SqlGuardResult;
  execResult?: QueryExecResult;
  chartRows?: Record<string, unknown>[];
  notice?: string;
}
