/** Thin fetch wrapper. Errors from the backend carry a stable `code` (see sagebox/api/deps.py). */

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly data: Record<string, unknown>

  constructor(status: number, code: string, message: string, data: Record<string, unknown> = {}) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.data = data
  }
}

/** Fired on the window when the server says the request is not signed in. */
export const UNAUTHORIZED = 'sagebox:unauthorized'

type ErrorBody = { code?: string; message?: string; detail?: unknown }

function messageFrom(body: ErrorBody, status: number): string {
  if (body.message) return body.message
  // FastAPI's own validation errors: { detail: [{ loc, msg }] }
  if (Array.isArray(body.detail)) {
    const first = body.detail[0] as { loc?: unknown[]; msg?: string } | undefined
    if (first?.msg) {
      const field = Array.isArray(first.loc) ? String(first.loc[first.loc.length - 1]) : ''
      return field ? `${field}: ${first.msg}` : first.msg
    }
  }
  if (typeof body.detail === 'string') return body.detail
  return `The request failed (${status}).`
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await fetch(path, {
    method,
    credentials: 'same-origin',
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (response.status === 204) return undefined as T
  const text = await response.text()
  let data: unknown = null
  try {
    data = text ? JSON.parse(text) : null
  } catch {
    // not JSON: leave data null and report the status
  }
  if (!response.ok) {
    if (response.status === 401 && !path.startsWith('/api/auth/')) window.dispatchEvent(new Event(UNAUTHORIZED))
    const bodyObject = (data && typeof data === 'object' ? data : {}) as ErrorBody & Record<string, unknown>
    throw new ApiError(response.status, bodyObject.code ?? 'http_error', messageFrom(bodyObject, response.status), bodyObject)
  }
  return data as T
}

export const api = {
  get: <T>(path: string) => request<T>('GET', path),
  post: <T>(path: string, body?: unknown) => request<T>('POST', path, body ?? {}),
  put: <T>(path: string, body: unknown) => request<T>('PUT', path, body),
  patch: <T>(path: string, body: unknown) => request<T>('PATCH', path, body),
  del: (path: string) => request<void>('DELETE', path),
}

export function describeError(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}
