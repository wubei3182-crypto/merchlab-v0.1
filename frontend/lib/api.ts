export const API_BASE = process.env.NEXT_PUBLIC_API_BASE || "http://localhost:8000";
const SESSION_KEY = "merchlab_demo_session_id";

function getSessionId() {
  if (typeof window === "undefined") return "server-render";
  const existing = window.localStorage.getItem(SESSION_KEY);
  if (existing) return existing;
  const next = `session-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
  window.localStorage.setItem(SESSION_KEY, next);
  return next;
}

export type Shop = {
  id: string;
  name: string;
  platform: string;
  category?: string | null;
  is_demo: boolean;
  is_temporary?: boolean;
  status: string;
  created_at: string;
};

export type ValidationIssue = {
  level: "error" | "warning";
  file_type: string;
  field?: string | null;
  message: string;
  rows: number[];
};

export type UploadValidation = {
  upload_id: string;
  shop_id: string;
  can_start_analysis: boolean;
  completeness_level: string;
  available_features: string[];
  unavailable_features: string[];
  missing_for_next_level: string[];
  files: Array<{
    file_type: string;
    filename: string;
    row_count: number;
    date_range: [string | null, string | null];
    sku_count: number;
    required_fields_ok: boolean;
    missing_fields: string[];
    duplicate_count: number;
    unknown_skus: string[];
    issues: ValidationIssue[];
  }>;
  blocking_errors: ValidationIssue[];
  warnings: ValidationIssue[];
};

export type Dashboard = {
  shop_id: string;
  analysis_id: string;
  upload_batch_id?: string;
  is_demo: boolean;
  completeness_level: string;
  profit_metric_mode: "gross_profit" | "contribution_profit";
  period: { start?: string; end?: string };
  kpis: Record<string, number | null>;
  trend: Array<Record<string, number | string>>;
  high_priority_issues: Diagnosis[];
  recommended_actions: Strategy[];
};

export type Sku = {
  id: string;
  sku_code: string;
  sku_name: string;
  net_sales_revenue: number;
  gross_profit?: number | null;
  gross_margin?: number | null;
  unit_gross_profit?: number | null;
  contribution_profit?: number | null;
  contribution_profit_lower?: number | null;
  contribution_profit_upper?: number | null;
  contribution_margin?: number | null;
  contribution_margin_lower?: number | null;
  contribution_margin_upper?: number | null;
  unit_contribution_profit?: number | null;
  ad_roas: number;
  refund_loss_rate: number;
  inventory_days: number;
  sku_segment: string;
  risk_type: string;
  cost_confidence: string;
  profit_status: string;
  raw: Record<string, unknown>;
};

export type Diagnosis = {
  id: string;
  rule_id: string;
  sku_code: string;
  title: string;
  severity: string;
  analysis_window: string;
  observation: string;
  impact: string;
  evidence: string[];
  possible_causes: string[];
  uncertainty: string;
  recommended_actions: string[];
  confidence: number;
  experiment_template: Record<string, string>;
};

export type Strategy = {
  id: string;
  diagnosis_id?: string | null;
  sku_code: string;
  strategy_code: string;
  action_type: string;
  issue_type: string;
  strategy_name: string;
  priority_score: number;
  expected_impact: number;
  estimated_profit_impact_lower?: number | null;
  estimated_profit_impact_upper?: number | null;
  data_confidence: number;
  feasibility: number;
  speed: number;
  risk_penalty: number;
  constraint_fit: number;
  is_disabled: boolean;
  disabled_reason?: string | null;
  reason: string;
  recommended_action: string;
  recommended_experiment_method: string;
  raw: Record<string, unknown>;
};

export type Experiment = {
  id: string;
  shop_id: string;
  analysis_run_id?: string | null;
  upload_batch_id?: string | null;
  name: string;
  status: string;
  method: string;
  target_sku: string;
  control_sku?: string | null;
  core_metric: string;
  progress: number;
  created_at: string;
  hypothesis: string;
  start_date: string;
  end_date: string;
  guardrail_metric: string;
  stop_condition: string;
  notes?: string | null;
};

export type ExperimentResult = {
  experiment_id: string;
  status: string;
  method: string;
  sample_size: number;
  core_metric_change?: number | null;
  core_metric_change_rate?: number | null;
  guardrail_metric_change?: number | null;
  guardrail_metric_change_rate?: number | null;
  contribution_profit_change?: number | null;
  net_effect?: number | null;
  data_sufficiency: string;
  recommendation: string;
  uncertainty: string;
  next_step: string;
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = {
    "X-Demo-Session-ID": getSessionId(),
    "X-Tenant-ID": getSessionId(),
    ...(init?.body instanceof FormData ? init.headers : { "Content-Type": "application/json", ...init?.headers })
  };
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers
  });
  if (!response.ok) {
    const detail = await response.json().catch(() => ({ detail: response.statusText }));
    throw new Error(typeof detail.detail === "string" ? detail.detail : "请求失败");
  }
  return response.json() as Promise<T>;
}

export const api = {
  health: () => request<{ status: string; database: string; version: string; environment: string }>("/health"),
  shops: () => request<Shop[]>("/api/shops"),
  createShop: (payload: { name: string; platform: string; category?: string; use_demo_data?: boolean }) =>
    request<Shop>("/api/shops", { method: "POST", body: JSON.stringify(payload) }),
  enterDemo: () => request<{ shop: Shop; dashboard: Dashboard; experiments: Experiment[] }>("/api/demo/shop", { method: "POST" }),
  resetDemo: () => request<{ status: string; deleted_records: number; deleted_files: number }>("/api/demo/reset", { method: "POST" }),
  track: (payload: Record<string, unknown>) => request<{ id: string }>("/api/events", { method: "POST", body: JSON.stringify(payload) }).catch(() => null),
  upload: (shopId: string, form: FormData) => request<{ upload_id: string; validation: UploadValidation }>(`/api/shops/${shopId}/uploads`, { method: "POST", body: form }),
  runAnalysis: (shopId: string, uploadBatchId: string) => request<{ id: string; status: string; error_message?: string }>(`/api/shops/${shopId}/analysis`, { method: "POST", body: JSON.stringify({ upload_batch_id: uploadBatchId }) }),
  dashboard: (shopId: string) => request<Dashboard>(`/api/shops/${shopId}/dashboard`),
  skus: (shopId: string, params = "") => request<Sku[]>(`/api/shops/${shopId}/skus${params}`),
  skuDetail: (shopId: string, skuCode: string) => request<{ sku: Sku; diagnoses: Diagnosis[]; strategies: Strategy[]; daily_metrics: Record<string, unknown>[]; costs: Record<string, unknown>[] }>(`/api/shops/${shopId}/skus/${skuCode}`),
  diagnoses: (shopId: string) => request<Diagnosis[]>(`/api/shops/${shopId}/diagnoses`),
  strategies: (shopId: string, params = "") => request<Strategy[]>(`/api/shops/${shopId}/strategies${params}`),
  experiments: (shopId: string) => request<Experiment[]>(`/api/shops/${shopId}/experiments`),
  createExperiment: (shopId: string, payload: Record<string, unknown>) => request<Experiment>(`/api/shops/${shopId}/experiments`, { method: "POST", body: JSON.stringify(payload) }),
  updateExperiment: (experimentId: string, payload: Record<string, unknown>) => request<Experiment>(`/api/experiments/${experimentId}`, { method: "PATCH", body: JSON.stringify(payload) }),
  startExperiment: (experimentId: string) => request<Experiment>(`/api/experiments/${experimentId}/start`, { method: "POST" }),
  stopExperiment: (experimentId: string) => request<Experiment>(`/api/experiments/${experimentId}/stop`, { method: "POST" }),
  manualExperimentResult: (experimentId: string, payload: Record<string, unknown>) => request<{ result: Record<string, unknown> }>(`/api/experiments/${experimentId}/results/manual`, { method: "POST", body: JSON.stringify(payload) }),
  uploadExperimentData: (experimentId: string, form: FormData, phase: string, group: string) => request<{ rows: number; phase: string; group: string }>(`/api/experiments/${experimentId}/data?phase=${phase}&group=${group}`, { method: "POST", body: form }),
  analyzeExperiment: (experimentId: string) => request<ExperimentResult>(`/api/experiments/${experimentId}/analyze`, { method: "POST" }),
  experimentResult: (experimentId: string) => request<ExperimentResult>(`/api/experiments/${experimentId}/result`),
  deleteData: (shopId: string) => request<{ status: string }>(`/api/shops/${shopId}/data`, { method: "DELETE" }),
  reportUrl: (shopId: string, format = "html") => `${API_BASE}/api/shops/${shopId}/report?format=${format}`
};
