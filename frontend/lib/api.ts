export const API_BASE = process.env.NEXT_PUBLIC_API_BASE || "http://localhost:8000";

export type Shop = {
  id: string;
  name: string;
  platform: string;
  category?: string | null;
  is_demo: boolean;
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
  is_demo: boolean;
  period: { start?: string; end?: string };
  kpis: Record<string, number>;
  trend: Array<Record<string, number | string>>;
  high_priority_issues: Diagnosis[];
  recommended_actions: Strategy[];
};

export type Sku = {
  id: string;
  sku_code: string;
  sku_name: string;
  net_sales_revenue: number;
  contribution_profit: number;
  contribution_margin: number;
  unit_contribution_profit: number;
  ad_roas: number;
  refund_loss_rate: number;
  inventory_days: number;
  sku_segment: string;
  risk_type: string;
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
  issue_type: string;
  strategy_name: string;
  priority_score: number;
  expected_impact: number;
  data_confidence: number;
  feasibility: number;
  speed: number;
  risk_penalty: number;
  constraint_fit: number;
  is_disabled: boolean;
  disabled_reason?: string | null;
  reason: string;
  recommended_action: string;
  raw: Record<string, unknown>;
};

export type Experiment = {
  id: string;
  shop_id: string;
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

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: init?.body instanceof FormData ? init.headers : { "Content-Type": "application/json", ...init?.headers }
  });
  if (!response.ok) {
    const detail = await response.json().catch(() => ({ detail: response.statusText }));
    throw new Error(typeof detail.detail === "string" ? detail.detail : "请求失败");
  }
  return response.json() as Promise<T>;
}

export const api = {
  shops: () => request<Shop[]>("/api/shops"),
  createShop: (payload: { name: string; platform: string; category?: string; use_demo_data?: boolean }) =>
    request<Shop>("/api/shops", { method: "POST", body: JSON.stringify(payload) }),
  upload: (shopId: string, form: FormData) => request<{ upload_id: string; validation: UploadValidation }>(`/api/shops/${shopId}/uploads`, { method: "POST", body: form }),
  runAnalysis: (shopId: string) => request<{ id: string; status: string; error_message?: string }>(`/api/shops/${shopId}/analysis`, { method: "POST" }),
  dashboard: (shopId: string) => request<Dashboard>(`/api/shops/${shopId}/dashboard`),
  skus: (shopId: string, params = "") => request<Sku[]>(`/api/shops/${shopId}/skus${params}`),
  skuDetail: (shopId: string, skuCode: string) => request<{ sku: Sku; diagnoses: Diagnosis[]; strategies: Strategy[]; daily_metrics: Record<string, unknown>[]; costs: Record<string, unknown>[] }>(`/api/shops/${shopId}/skus/${skuCode}`),
  diagnoses: (shopId: string) => request<Diagnosis[]>(`/api/shops/${shopId}/diagnoses`),
  strategies: (shopId: string, params = "") => request<Strategy[]>(`/api/shops/${shopId}/strategies${params}`),
  experiments: (shopId: string) => request<Experiment[]>(`/api/shops/${shopId}/experiments`),
  createExperiment: (shopId: string, payload: Record<string, unknown>) => request<Experiment>(`/api/shops/${shopId}/experiments`, { method: "POST", body: JSON.stringify(payload) }),
  deleteData: (shopId: string) => request<{ status: string }>(`/api/shops/${shopId}/data`, { method: "DELETE" }),
  reportUrl: (shopId: string, format = "html") => `${API_BASE}/api/shops/${shopId}/report?format=${format}`
};
