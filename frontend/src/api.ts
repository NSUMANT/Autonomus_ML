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
  active_preprocessed_version_id?: string | null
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
  version_id?: string | null
  version_number?: number | null
  is_active_version?: boolean
}
export type VisualizationRequest = {
  dataset_id: string
  version_id?: string | null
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

export type PreprocessingColumnProfile = {
  name: string
  dtype: string
  semantic_type: 'numerical' | 'categorical' | 'boolean' | 'datetime' | 'other'
  missing_count: number
  missing_percentage: number
  unique_count: number
  unique_percentage: number
  constant: boolean
  all_missing: boolean
  identifier_candidate: boolean
  target_candidate: boolean
  sample_values: string[]
  infinite_count: number
  numeric_stats?: Record<string, unknown> | null
  categorical_stats?: {
    top_values?: { value: string; count: number; percentage: number; missing: boolean }[]
    mode?: string | null
    cardinality?: number
    true_count?: number
    false_count?: number
  } | null
  datetime_stats?: Record<string, unknown> | null
}

export type PreprocessingProfile = {
  dataset_id: string
  dataset_name: string
  row_count: number
  column_count: number
  missing_cells: number
  missing_percentage: number
  complete_rows: number
  complete_percentage: number
  duplicate_rows: number
  duplicate_percentage: number
  numeric_column_count: number
  categorical_column_count: number
  constant_columns: string[]
  identifier_columns: string[]
  target_suggestions: { column: string; confidence: number; reason: string }[]
  quality_issues: {
    severity: string
    code: string
    message: string
    columns: string[]
    title?: string
    description?: string
    recommended_action?: string
    affected_rows?: number
    recommended_steps?: PreprocessingStepInput[]
  }[]
  columns: PreprocessingColumnProfile[]
  preview: { columns: string[]; rows: Record<string, unknown>[] }
}

export type ApiErrorKind = 'network' | 'timeout' | 'aborted' | 'http'

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly kind: ApiErrorKind = status === 0 ? 'network' : 'http',
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

const REQUEST_TIMEOUT_MS = 30_000

/**
 * Central API base URL.
 *
 * 1. `VITE_API_BASE_URL` wins when set (absolute URL such as
 *    `http://localhost:8000`, or a reverse-proxy prefix such as `/api`).
 * 2. Otherwise the browser uses the same-origin `/api` prefix. In development
 *    and in Docker the Vite dev server proxies `/api` to FastAPI (see
 *    `vite.config.ts`), so requests never depend on a container's localhost.
 *
 * Production builds should either set `VITE_API_BASE_URL` or serve `/api`
 * through a reverse proxy in front of FastAPI.
 */
export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? '').trim().replace(/\/+$/, '') || '/api'

function apiUrl(path: string): string {
  return `${API_BASE_URL}${path.startsWith('/') ? path : `/${path}`}`
}

function isAbortError(error: unknown): boolean {
  return error instanceof Error && error.name === 'AbortError'
}

function networkFailure(target: string, error: unknown): ApiError {
  const detail = error instanceof Error && error.message ? ` (${error.message})` : ''
  return new ApiError(
    `Cannot reach the backend API at ${target}. Check that FastAPI is running, the API URL is configured correctly, and the network allows the request.${detail}`,
    0,
    'network',
  )
}

/**
 * Fetch helper that enforces a timeout while still honouring caller-supplied
 * abort signals. Network failures, timeouts, and caller cancellations produce
 * distinct outcomes so the UI can explain what actually happened.
 */
async function fetchWithTimeout(target: string, options: RequestInit = {}): Promise<Response> {
  const controller = new AbortController()
  let timedOut = false
  const externalSignal = options.signal
  let abortForwarder: (() => void) | undefined

  const timer = setTimeout(() => {
    timedOut = true
    controller.abort()
  }, REQUEST_TIMEOUT_MS)

  if (externalSignal) {
    if (externalSignal.aborted) controller.abort()
    else {
      abortForwarder = () => controller.abort()
      externalSignal.addEventListener('abort', abortForwarder, { once: true })
    }
  }

  try {
    return await fetch(target, { ...options, signal: controller.signal })
  } catch (error) {
    if (timedOut) {
      throw new ApiError(
        `The backend API at ${target} did not respond within ${REQUEST_TIMEOUT_MS / 1000} seconds.`,
        0,
        'timeout',
      )
    }
    if (externalSignal?.aborted || isAbortError(error)) throw error
    throw networkFailure(target, error)
  } finally {
    clearTimeout(timer)
    if (abortForwarder) externalSignal?.removeEventListener('abort', abortForwarder)
  }
}

async function request<T>(path: string, options: RequestInit = {}, token?: string): Promise<T> {
  const headers = new Headers(options.headers)
  headers.set('Accept', 'application/json')
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const target = apiUrl(path)
  const response = await fetchWithTimeout(target, { ...options, headers })
  if (!response.ok) {
    let message = `Request failed (${response.status}${response.statusText ? ` ${response.statusText}` : ''})`
    try {
      const body = await response.json() as { detail?: string | Array<{ msg?: string }> }
      if (typeof body.detail === 'string') message = body.detail
      else if (Array.isArray(body.detail)) message = body.detail.map((entry) => entry.msg).filter(Boolean).join(', ') || message
    } catch { /* A non-JSON error response keeps the status message. */ }
    throw new ApiError(`${message} (${target})`, response.status, 'http')
  }
  if (response.status === 204) return undefined as T
  try {
    return await response.json() as T
  } catch {
    throw new ApiError(`The backend returned an unreadable response from ${target}.`, response.status, 'http')
  }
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

export type MissingValueAnalysis = {
  dataset_id: string
  dataset_name: string
  row_count: number
  columns: { name: string; dtype: string; semantic_type: string; missing_count: number; missing_percentage: number; suggested_strategy: string; suggested_constant?: string | null }[]
}

export type DuplicateAnalysis = {
  dataset_id: string
  dataset_name: string
  row_count: number
  duplicate_rows: number
  duplicate_percentage: number
  unique_rows: number
  preview: Record<string, unknown>[]
}

export type OutlierAnalysisResult = {
  dataset_id: string
  row_count_before: number
  row_count_after: number
  rows_removed: number
  handling: string
  columns: string[]
  results: Record<string, unknown>[]
}

export type ApplyMissingRequest = { dataset_id: string; strategies: Record<string, { strategy: string; value?: string | number | null }> }
export type ApplyMissingResponse = { dataset_id: string; rows_removed: number; columns_processed: number; reports: Record<string, unknown>[] }
export type RemoveDuplicatesResponse = { dataset_id: string; rows_removed: number; row_count_before: number; row_count_after: number; unique_rows: number }
export type EncodingResponse = { dataset_id: string; encoding_type: string; columns_encoded: number; new_columns: unknown[]; reports: Record<string, unknown>[] }
export type ScalingResponse = { dataset_id: string; scaler_type: string; columns_scaled: number; fitted_parameters: Record<string, unknown>[]; row_count_before: number; row_count_after: number }
export type TypeConversionResponse = { dataset_id: string; column: string; target_type: string; original_dtype: string; final_dtype: string; errors: string[]; invalid_count: number }
export type CleaningResponse = { dataset_id: string; operation: string; column?: string | null; report: Record<string, unknown> }

export type PreprocessingStepInput = { step_id?: string; operation: string; column?: string | string[] | null; parameters?: Record<string, unknown>; enabled?: boolean }
export type SavePreprocessedVersionRequest = { dataset_id: string; name?: string; steps: PreprocessingStepInput[]; notes?: string }
export type PreprocessedDatasetRecord = {
  id: string
  source_dataset_id: string
  name: string
  file_size: number
  row_count: number
  column_count: number
  columns: DatasetColumn[]
  preprocessing_config: { source_dataset_name?: string; source_dataset_id?: string; restored_from_version_id?: string; restored_from_name?: string; version_number?: number; steps?: PreprocessingStepInput[]; reports?: unknown[]; notes?: string | null; row_count_before?: number; row_count_after?: number; column_count_before?: number; column_count_after?: number; created_at?: string; last_restored_at?: string; last_rolled_back_at?: string }
  created_at: string
  version_number?: number | null
  is_active?: boolean
  is_latest?: boolean
}
export type PreprocessedDatasetListResponse = { items: PreprocessedDatasetRecord[]; count: number; active_version_id?: string | null }

export type PreviewStepResult = { step_id?: string | null; operation: string; column?: string | string[] | null; parameters?: Record<string, unknown>; status: 'applied' | 'failed'; report?: Record<string, unknown> }
export type PreviewPreprocessingResponse = { dataset_id: string; row_count_before: number; row_count_after: number; column_count_before: number; column_count_after: number; columns: DatasetColumn[]; steps: PreviewStepResult[]; preview_rows: Record<string, unknown>[] }

export function previewPreprocessing(token: string, payload: { dataset_id: string; steps: PreprocessingStepInput[] }) {
  return request<PreviewPreprocessingResponse>('/preprocessing/preview', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) }, token)
}
export function restorePreprocessedVersion(token: string, versionId: string, payload: { version_id: string; notes?: string }) {
  return request<PreprocessedDatasetRecord>(`/preprocessing/versions/${encodeURIComponent(versionId)}/restore`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) }, token)
}
export function rollbackPreprocessedVersion(token: string, sourceDatasetId: string, payload: { target_version_id?: string | null; notes?: string } = {}) {
  return request<PreprocessedDatasetRecord>(`/preprocessing/versions/${encodeURIComponent(sourceDatasetId)}/rollback`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) }, token)
}

export type PreprocessingOperationRecord = {
  id: string
  session_id: string
  source_dataset_id: string
  step_id: string
  operation: string
  column: string | string[] | null
  parameters: Record<string, unknown>
  order_index: number
  status: 'applied' | 'undone' | 'reapplied'
  rows_before: number | null
  cols_before: number | null
  rows_after: number | null
  cols_after: number | null
  report: Record<string, unknown> | null
  executed_at: string
  undone_at: string | null
  reapplied_at: string | null
}

export type PreprocessingSessionRecord = {
  id: string
  source_dataset_id: string
  active_steps: PreprocessingStepInput[]
  undone_steps: PreprocessingStepInput[]
  history: Array<Record<string, unknown>>
  current_cursor_index: number
  operations: PreprocessingOperationRecord[]
  created_at: string
  updated_at: string
}

export type ApplyOperationRequest = { dataset_id: string; step_id: string; operation: string; column?: string | string[] | null; parameters?: Record<string, unknown> }
export type ApplyOperationResponse = {
  operation_id: string
  step_id: string
  operation: string
  column: string | string[] | null
  status: string
  order_index: number
  rows_before: number | null
  cols_before: number | null
  rows_after: number | null
  cols_after: number | null
  report: Record<string, unknown> | null
  cursor_index: number
  working_row_count: number
  working_column_count: number
}
export type ApplyBatchStepResult = {
  step_id: string
  operation: string
  column?: string | string[] | null
  parameters: Record<string, unknown>
  rows_before?: number | null
  cols_before?: number | null
  rows_after?: number | null
  cols_after?: number | null
  status?: 'applied' | 'failed' | 'skipped'
  error?: string | null
  report?: Record<string, unknown> | null
}
export type ApplyBatchRequest = {
  dataset_id: string
  steps: PreprocessingStepInput[]
  save_version?: boolean
  name?: string
  notes?: string
}
export type ApplyBatchResponse = {
  dataset_id: string
  operations: ApplyBatchStepResult[]
  rows_before: number
  cols_before: number
  rows_after: number
  cols_after: number
  applied_count: number
  failed_count?: number
  cursor_index: number
  working_row_count: number
  working_column_count: number
  version: PreprocessedDatasetRecord | null
}
export type UndoRedoResponse = {
  step_id: string
  operation: string
  column: string | string[] | null
  status: string
  order_index: number
  cursor_index: number
  working_row_count: number
  working_column_count: number
}
export type SessionPreviewResponse = {
  dataset_id: string
  working_row_count: number
  working_column_count: number
  cursor_index: number
  applied_count: number
  columns: DatasetColumn[]
  preview_rows: Record<string, unknown>[]
}

export function getPreprocessingSession(token: string, datasetId: string) {
  return request<PreprocessingSessionRecord>(`/preprocessing/sessions/${encodeURIComponent(datasetId)}`, {}, token)
}
export function resetPreprocessingSession(token: string, datasetId: string) {
  return request<PreprocessingSessionRecord>(`/preprocessing/sessions/${encodeURIComponent(datasetId)}/reset`, { method: 'POST' }, token)
}

export function applyPreprocessingOperation(token: string, payload: ApplyOperationRequest) {
  return request<ApplyOperationResponse>(`/preprocessing/sessions/${encodeURIComponent(payload.dataset_id)}/apply`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) }, token)
}
export function applyPreprocessingBatch(token: string, payload: ApplyBatchRequest) {
  return request<ApplyBatchResponse>(`/preprocessing/sessions/${encodeURIComponent(payload.dataset_id)}/apply-batch`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) }, token)
}
export function undoPreprocessingOperation(token: string, datasetId: string) {
  return request<UndoRedoResponse>(`/preprocessing/sessions/${encodeURIComponent(datasetId)}/undo`, { method: 'POST' }, token)
}
export function redoPreprocessingOperation(token: string, datasetId: string) {
  return request<UndoRedoResponse>(`/preprocessing/sessions/${encodeURIComponent(datasetId)}/redo`, { method: 'POST' }, token)
}
export function getSessionPreview(token: string, datasetId: string) {
  return request<SessionPreviewResponse>(`/preprocessing/sessions/${encodeURIComponent(datasetId)}/preview`, {}, token)
}



export function savePreprocessedVersion(token: string, payload: SavePreprocessedVersionRequest) {
  return request<PreprocessedDatasetRecord>('/preprocessing/versions/save', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) }, token)
}
export function getPreprocessedVersions(token: string, sourceDatasetId: string) {
  return request<PreprocessedDatasetListResponse>(`/preprocessing/versions/${encodeURIComponent(sourceDatasetId)}`, {}, token)
}
export function getPreprocessedVersion(token: string, versionId: string) {
  return request<PreprocessedDatasetRecord>(`/preprocessing/versions/detail/${encodeURIComponent(versionId)}`, {}, token)
}
export async function downloadPreprocessedVersionFile(token: string, versionId: string): Promise<string> {
  const target = apiUrl(`/preprocessing/versions/${encodeURIComponent(versionId)}/file`)
  const response = await fetchWithTimeout(target, { headers: { Accept: 'text/csv', Authorization: `Bearer ${token}` } })
  if (!response.ok) {
    let message = `Could not download processed dataset (${response.status})`
    try { const body = await response.json() as { detail?: string }; if (body.detail) message = body.detail } catch { /* ignore */ }
    throw new ApiError(message, response.status, 'http')
  }
  return response.text()
}


export function getPreprocessingProfile(token: string, datasetId: string, versionId?: string | null, signal?: AbortSignal) {
  const query = versionId ? `?version_id=${encodeURIComponent(versionId)}` : ''
  return request<PreprocessingProfile>(
    `/preprocessing/profile/${encodeURIComponent(datasetId)}${query}`,
    { signal },
    token,
  )
}

export function getSessionProfile(token: string, datasetId: string, signal?: AbortSignal) {
  return request<PreprocessingProfile>(
    `/preprocessing/sessions/${encodeURIComponent(datasetId)}/profile`,
    { signal },
    token,
  )
}

export function getPreprocessingMissing(token: string, datasetId: string) {
  return request<MissingValueAnalysis>(`/preprocessing/missing/${encodeURIComponent(datasetId)}`, {}, token)
}

export function getPreprocessingDuplicates(token: string, datasetId: string) {
  return request<DuplicateAnalysis>(`/preprocessing/duplicates/${encodeURIComponent(datasetId)}`, {}, token)
}

export function applyMissingValues(token: string, payload: ApplyMissingRequest) {
  return request<ApplyMissingResponse>('/preprocessing/missing/apply', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) }, token)
}

export function removePreprocessingDuplicates(token: string, datasetId: string, keep = 'first') {
  return request<RemoveDuplicatesResponse>(`/preprocessing/duplicates/remove?dataset_id=${encodeURIComponent(datasetId)}&keep=${encodeURIComponent(keep)}`, { method: 'POST' }, token)
}

export function applyPreprocessingOutliers(token: string, datasetId: string, payload: { columns: string[]; method: 'iqr' | 'zscore'; threshold?: number; handling: 'cap' | 'remove_rows' | 'median' | 'none' }) {
  return request<OutlierAnalysisResult>(`/preprocessing/outliers/${encodeURIComponent(datasetId)}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) }, token)
}

export function encodePreprocessingFeatures(token: string, payload: { dataset_id: string; columns: string[]; encoding_type: 'onehot' | 'label' | 'ordinal'; drop_first?: boolean }) {
  return request<EncodingResponse>('/preprocessing/encode', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) }, token)
}

export function scalePreprocessingFeatures(token: string, payload: { dataset_id: string; columns: string[]; scaler_type: 'standard' | 'minmax' | 'robust' | 'maxabs' | 'normalize' }) {
  return request<ScalingResponse>('/preprocessing/scale', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) }, token)
}

export function convertPreprocessingType(token: string, payload: { dataset_id: string; column: string; target_type: 'integer' | 'float' | 'string' | 'boolean' | 'category' | 'datetime' }) {
  return request<TypeConversionResponse>('/preprocessing/convert-type', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) }, token)
}

export function cleanPreprocessingFeature(token: string, payload: { dataset_id: string; operation: string; column?: string; parameters?: Record<string, unknown> }) {
  return request<CleaningResponse>('/preprocessing/clean', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) }, token)
}

export function getVisualizationColumns(token: string, datasetId: string, versionId?: string | null, signal?: AbortSignal) {
  const query = versionId ? `?version_id=${encodeURIComponent(versionId)}` : ''
  return request<VisualizationColumnsResponse>(
    `/visualizations/columns/${encodeURIComponent(datasetId)}${query}`,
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

export type PreprocessingJobRecord = {
  id: string
  dataset_id: string
  source_version_id: string | null
  mode: string
  status: 'queued' | 'running' | 'completed' | 'failed' | 'cancelled'
  progress_percentage: number
  current_operation: string | null
  completed_operations: Record<string, unknown>
  pending_operations: Record<string, unknown>
  start_time: string
  end_time: string | null
  elapsed_time: number | null
  execution_logs: Record<string, unknown>
  error_details: string | null
  cancellation_state: 'active' | 'cancelled' | 'paused'
  resulting_dataset_version_id: string | null
}

export type PreprocessingJobListResponse = { items: PreprocessingJobRecord[]; count: number }

export type CreatePreprocessingJobRequest = { dataset_id: string; mode?: 'automatic' | 'manual' }

export function createPreprocessingJob(token: string, payload: CreatePreprocessingJobRequest) {
  return request<PreprocessingJobRecord>('/preprocessing/jobs', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) }, token)
}
export function getPreprocessingJobs(token: string) {
  return request<PreprocessingJobListResponse>('/preprocessing/jobs', {}, token)
}
export function getPreprocessingJob(token: string, jobId: string) {
  return request<PreprocessingJobRecord>(`/preprocessing/jobs/${encodeURIComponent(jobId)}`, {}, token)
}
export function cancelPreprocessingJob(token: string, jobId: string) {
  return request<PreprocessingJobRecord>(`/preprocessing/jobs/${encodeURIComponent(jobId)}/cancel`, { method: 'POST' }, token)
}
export function retryPreprocessingJob(token: string, jobId: string) {
  return request<PreprocessingJobRecord>(`/preprocessing/jobs/${encodeURIComponent(jobId)}/retry`, { method: 'POST' }, token)
}

export async function downloadDatasetFile(token: string, datasetId: string): Promise<string> {
  const target = apiUrl(`/datasets/${encodeURIComponent(datasetId)}/file`)
  const response = await fetchWithTimeout(target, {
    headers: { Accept: 'text/csv', Authorization: `Bearer ${token}` },
  })
  if (!response.ok) {
    let message = `Could not download dataset (${response.status})`
    try {
      const body = await response.json() as { detail?: string }
      if (body.detail) message = body.detail
    } catch { /* Keep generic status message. */ }
    throw new ApiError(message, response.status, 'http')
  }
  return response.text()
}
