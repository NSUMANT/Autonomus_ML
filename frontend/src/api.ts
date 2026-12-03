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
