/** Клиент API: cookie-сессия, CSRF, единый формат ошибок {code, message, field_errors, request_id}. */

export class ApiError extends Error {
  status: number
  code: string
  fieldErrors: Record<string, string[]>
  requestId?: string

  constructor(status: number, body: Partial<{ code: string; message: string; field_errors: Record<string, string[]>; request_id: string }>) {
    super(body.message || 'Ошибка запроса')
    this.status = status
    this.code = body.code || 'error'
    this.fieldErrors = body.field_errors || {}
    this.requestId = body.request_id
  }
}

function getCookie(name: string): string | undefined {
  return document.cookie
    .split('; ')
    .find((c) => c.startsWith(name + '='))
    ?.split('=')[1]
}

async function ensureCsrf(): Promise<string> {
  let token = getCookie('csrftoken')
  if (!token) {
    await fetch('/api/v1/auth/csrf/', { credentials: 'include' })
    token = getCookie('csrftoken')
  }
  return token || ''
}

export async function api<T = unknown>(path: string, options: { method?: string; body?: unknown; params?: Record<string, unknown>; idempotencyKey?: string } = {}): Promise<T> {
  const method = options.method || 'GET'
  const url = new URL('/api/v1' + path, window.location.origin)
  for (const [k, v] of Object.entries(options.params || {})) {
    if (v !== undefined && v !== null && v !== '') url.searchParams.set(k, String(v))
  }
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (method !== 'GET') {
    headers['Content-Type'] = 'application/json'
    headers['X-CSRFToken'] = await ensureCsrf()
    if (options.idempotencyKey) headers['Idempotency-Key'] = options.idempotencyKey
  }
  const res = await fetch(url, {
    method,
    headers,
    credentials: 'include',
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  })
  if (res.status === 204) return undefined as T
  const data = await res.json().catch(() => ({}))
  if (!res.ok) throw new ApiError(res.status, data)
  return data as T
}

export type Paginated<T> = { count: number; next: string | null; previous: string | null; results: T[] }

/** Отправка файла (multipart) с CSRF и единым форматом ошибок. */
export async function upload<T = unknown>(path: string, form: FormData): Promise<T> {
  const res = await fetch('/api/v1' + path, {
    method: 'POST',
    body: form,
    credentials: 'include',
    headers: { 'X-CSRFToken': await ensureCsrf(), Accept: 'application/json' },
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) throw new ApiError(res.status, data)
  return data as T
}
