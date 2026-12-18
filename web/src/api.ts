export interface SuiteItem {
  id: string
  name: string
  description: string
  yaml_content: string
  case_count: number
  baseline_run_id: string | null
  updated_at: string
}

export interface RunSummary {
  run_id: string
  suite_id: string
  suite_name: string
  target_label: string
  total: number
  passed: number
  failed: number
  pass_rate: number
  p50_latency_ms: number
  p95_latency_ms: number
  gate_passed: boolean
  baseline_run_id: string | null
  is_baseline: boolean
  created_at: string
}

export interface GateCheck {
  rule: string
  passed: boolean
  actual: string
  threshold: string
  detail: string
}

export interface BaselineDiff {
  baseline_run_id: string
  pass_rate_delta: number
  p95_latency_delta_ms: number
  regressed_cases: string[]
  fixed_cases: string[]
  regressed_by_category: Record<string, string[]>
}

export interface AssertionResult {
  type: string
  passed: boolean
  message: string
  score?: number | null
}

export interface CaseResult {
  case_id: string
  name: string
  category: string
  input: string
  output: string
  tool_calls: { name: string; arguments: Record<string, unknown> }[]
  latency_ms: number
  passed: boolean
  error?: string | null
  assertions: AssertionResult[]
}

export interface RunReport {
  run_id: string
  suite_name: string
  target_label: string
  created_at: string
  total: number
  passed: number
  failed: number
  pass_rate: number
  p50_latency_ms: number
  p95_latency_ms: number
  categories: Record<string, { total: number; passed: number; pass_rate: number }>
  gate_passed: boolean
  gate_checks: GateCheck[]
  baseline_diff: BaselineDiff | null
  results: CaseResult[]
}

export interface DashboardSummary {
  suite_count: number
  recent_run_count: number
  gate_pass_rate: number
  avg_case_pass_rate: number
  avg_p95_latency_ms: number
  trend: {
    run_id: string
    suite_name: string
    pass_rate: number
    p95_latency_ms: number
    gate_passed: boolean
    created_at: string
  }[]
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, {
    headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) },
    ...init,
  })
  if (!resp.ok) {
    const text = await resp.text()
    throw new Error(text || `HTTP ${resp.status}`)
  }
  return (await resp.json()) as T
}

export const api = {
  getDashboard: () => request<DashboardSummary>('/api/v1/dashboard'),
  listSuites: () => request<SuiteItem[]>('/api/v1/suites'),
  saveSuite: (yaml_content: string, suite_id?: string | null) =>
    request<SuiteItem>('/api/v1/suites', {
      method: 'POST',
      body: JSON.stringify({ suite_id: suite_id || null, yaml_content }),
    }),
  triggerRun: (suiteId: string, entrypointOverride?: string) =>
    request<{ suite_id: string; report: RunReport }>(`/api/v1/suites/${suiteId}/run`, {
      method: 'POST',
      body: JSON.stringify({
        entrypoint_override: entrypointOverride || null,
        use_baseline: true,
      }),
    }),
  listRuns: (suiteId?: string) =>
    request<RunSummary[]>(
      suiteId ? `/api/v1/runs?suite_id=${encodeURIComponent(suiteId)}` : '/api/v1/runs',
    ),
  getRun: (runId: string) =>
    request<{ suite_id: string; is_baseline: boolean; report: RunReport }>(`/api/v1/runs/${runId}`),
  setBaseline: (runId: string) =>
    request<{ suite_id: string; baseline_run_id: string }>(`/api/v1/runs/${runId}/baseline`, {
      method: 'POST',
    }),
}
