export type ChatMode = "generate" | "agent";
export interface DialogueState {
  stock_review?: boolean;
  store_id: string;
  topic: string | null;
  period: string | null;
  channel: string;
  pending: string | null;
}
export interface ToolStep {
  name: string;
  args: { period?: string; channel?: string };
  ok?: boolean;
  trace?: AuditStep[];
}

export type User = {
  mode: "demo" | "accounts" | "preview" | "full";
  role: "operator" | "reviewer" | "viewer" | "admin" | "maintainer" | "publisher";
  name: string;
};

export interface StoreInfo {
  as_of?: string;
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
  pi_enabled?: boolean;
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

export interface EvaluationManifest {
  name: string;
  version: string;
  snapshot: string;
  description: string;
  valid: boolean;
  total: number;
  by_category: Record<string, number>;
  splits: Record<string, number>;
  dataset_digest: string;
  errors: string[];
}

export interface BenchmarkItem {
  id: string;
  category: string;
  family: string;
  split: string;
  legacy_core: boolean;
  scorer: string;
  program_pass: boolean;
  first_pass: boolean;
  final_pass: boolean;
  failure: string;
  elapsed_ms: number;
  model_calls: number;
}

export interface BenchmarkReport {
  suite: string;
  version: string;
  git_commit: string;
  snapshot: string;
  mode: string;
  dataset_digest: string;
  manifest_valid: boolean;
  manifest_total: number;
  planned: number;
  executed: number;
  missing_count: number;
  first_pass: number;
  first_pass_denom: number;
  final_pass: number;
  final_pass_denom: number;
  p50_ms: number | null;
  p95_ms: number | null;
  model_calls: number;
  tokens: number | null;
  cost_micro: number | null;
  by_category: Record<string, { planned: number; executed: number; passed: number }>;
  failure_counts: Record<string, number>;
  results: BenchmarkItem[];
}

export type StockReview = { status: "incomplete"; reason: string } | {
  status: "matched" | "empty";
  channel: string;
  start: string;
  end: string;
  as_of: string;
  matched_ids: string[];
  items: { id: string; name: string; sales: number; stock: number; threshold: number; alert: boolean }[];
};

export interface ChatMessage {
  stockReview?: StockReview;
  runId?: string;
  stopReason?: string;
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
  evidence?: Evidence;
  repair?: AuditStep;
  status?: string;
  tools?: ToolStep[];
  corrections?: string[];
  choices?: string[];
  modelCalls?: number;
  context?: DialogueState;
}

export type AuditStep = QueryExecResult & { name: string; guard: SqlGuardResult };
export type Day = { 日期: string; GMV: number; 支付单数: number; 退款额: number; 访客数: number };
export type Change = { 渠道: string; 本期: number; 上期: number; 变化: number };
export type Channel = Change & { 退款额: number; 支付单数: number };
export type Product = Change & {
  商品ID: string; 商品名称: string; 销量: number; 当前库存: number; 安全阈值: number;
};
export type Stock = Pick<Product, "商品ID" | "商品名称" | "当前库存" | "安全阈值"> & {
  数据日期: string; 七日销量: number; 库存缺口: number; 建议补货: number; 可售天数: number | null;
};
export interface Evidence {
  trace: AuditStep[];
  issue?: string;
  period?: {
    start: string; end: string; previous_start: string; previous_end: string;
    current: number; previous: number; delta: number; percent: number | null;
  };
  channels?: Channel[];
  items?: Product[];
}
