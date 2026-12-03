export type ApiUser = { id: string; username: string; email: string; created_at: string }
export type AuthResponse = { access_token: string; token_type: string; user: ApiUser }
export type DatasetColumn = { name: string; data_type: string }
export type DatasetRecord = {
  id: string
  name: string
  original_filename: string
  file_size: number
  row_count: number
  column_count: number
  columns: DatasetColumn[]
  created_at: string
}
export type DatasetListResponse = { items: DatasetRecord[]; count: number }

export type VisualizationChartType = 'bar' | 'pie' | 'histogram' | 'scatter' | 'line' | 'box' | 'heatmap'
export type VisualizationSemanticType = 'numerical' | 'categorical' | 'boolean' | 'datetime' | 'other'
export type VisualizationColumn = {
  name: string
  dtype: string
  semantic_type: VisualizationSemanticType
  unique_count: number
  missing_count: number
  sample_values: string[]
  categorical_allowed: boolean
}
export type VisualizationColumnsResponse = {
  dataset_id: string
  dataset_name: string
  row_count: number
  column_count: number
  columns: VisualizationColumn[]
  warnings: string[]
}
export type VisualizationRequest = {
  dataset_id: string
  chart_type: VisualizationChartType
  x_column?: string | null
  y_column?: string | null
  group_column?: string | null
  columns?: string[]
  aggregation?: 'count' | 'sum' | 'mean' | 'min' | 'max'
  sort?: 'none' | 'category_asc' | 'category_desc' | 'value_asc' | 'value_desc' | 'x_asc' | 'x_desc'
  bins?: number
  opacity?: number
  point_size?: number
  correlation?: 'pearson' | 'spearman'
}
export type VisualizationBin = { start: number; end: number; count: number; label: string }
export type VisualizationPoint = { x: number | string; y: number; group?: string }
export type VisualizationBoxGroup = {
  label: string
  count: number
  q1: number
  median: number
  q3: number
  lower_whisker: number
  upper_whisker: number
  outliers: number[]
  outlier_count: number
}
export type VisualizationData = {
  labels?: string[]
  values?: number[]
  percentages?: number[]
  bins?: VisualizationBin[]
  points?: VisualizationPoint[]
  groups?: (VisualizationBoxGroup | string)[]
  columns?: string[]
  matrix?: (number | null)[][]
  counts?: number[][]
  method?: string
  x_label?: string
  y_label?: string
  group_label?: string | null
  feature?: string
  aggregation?: string
  sort?: string
  x_type?: string
  omitted_categories?: number
  bin_count?: number
  opacity?: number
  point_size?: number
  min?: number | null
  max?: number | null
}
export type VisualizationResult = {
  chart_type: VisualizationChartType
  title: string
  data: VisualizationData
  summary: {
    rows_total: number
    rows_used: number
    missing_values_skipped: number
    truncated: boolean
    warnings: string[]
  }
}

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message)
    this.name = 'ApiError'
  }
}

const apiBaseUrl = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000').replace(/\/$/, '')

async function request<T>(path: string, options: RequestInit = {}, token?: string): Promise<T> {
  const headers = new Headers(options.headers)
  headers.set('Accept', 'application/json')
  if (token) headers.set('Authorization', `Bearer ${token}`)
  let response: Response
  try {
    response = await fetch(`${apiBaseUrl}${path}`, { ...options, headers })
  } catch {
    throw new ApiError('Cannot reach the backend API. Check that FastAPI is running and the API URL is correct.', 0)
  }
  if (!response.ok) {
    let message = `Request failed (${response.status})`
    try {
      const body = await response.json() as { detail?: string | Array<{ msg?: string }> }
      if (typeof body.detail === 'string') message = body.detail
      else if (Array.isArray(body.detail)) message = body.detail.map((entry) => entry.msg).filter(Boolean).join(', ') || message
    } catch { /* A non-JSON error response keeps the generic status message. */ }
    throw new ApiError(message, response.status)
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

export function registerUser(username: string, email: string, password: string) {
  return request<ApiUser>('/auth/register', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, email, password }),
  })
}

export function loginUser(email: string, password: string) {
  return request<AuthResponse>('/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  })
}

export function getCurrentUser(token: string) {
  return request<ApiUser>('/auth/me', {}, token)
}

export function getDatasets(token: string) {
  return request<DatasetListResponse>('/datasets', {}, token)
}

export function uploadDataset(token: string, file: File) {
  const body = new FormData()
  body.set('file', file)
  return request<DatasetRecord>('/datasets/upload', { method: 'POST', body }, token)
}

export function deleteDataset(token: string, datasetId: string) {
  return request<void>(`/datasets/${encodeURIComponent(datasetId)}`, { method: 'DELETE' }, token)
}

export function getVisualizationColumns(token: string, datasetId: string, signal?: AbortSignal) {
  return request<VisualizationColumnsResponse>(
    `/visualizations/columns/${encodeURIComponent(datasetId)}`,
    { signal },
    token,
  )
}

export function generateVisualization(token: string, payload: VisualizationRequest, signal?: AbortSignal) {
  return request<VisualizationResult>(
    '/visualizations/generate',
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      signal,
    },
    token,
  )
}

export async function downloadDatasetFile(token: string, datasetId: string): Promise<string> {
  let response: Response
  try {
    response = await fetch(`${apiBaseUrl}/datasets/${encodeURIComponent(datasetId)}/file`, {
      headers: { Accept: 'text/csv', Authorization: `Bearer ${token}` },
    })
  } catch {
    throw new ApiError('Cannot reach the backend API. Check that FastAPI is running and the API URL is correct.', 0)
  }
  if (!response.ok) {
    let message = `Could not download dataset (${response.status})`
    try {
      const body = await response.json() as { detail?: string }
      if (body.detail) message = body.detail
    } catch { /* Keep generic status message. */ }
    throw new ApiError(message, response.status)
  }
  return response.text()
}
