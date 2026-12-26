/* 极简 fetch 封装：统一前缀、查询串序列化、超时与错误信息提取 */

export class ApiError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

const API_PREFIX = '/api'
const DEFAULT_TIMEOUT = 30000

export type QueryParams = Record<string, unknown>

export function buildQuery(params?: QueryParams): string {
  if (!params) return ''
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === '') continue
    if (Array.isArray(value)) {
      for (const item of value) {
        if (item === undefined || item === null || item === '') continue
        search.append(key, String(item))
      }
    } else {
      search.append(key, String(value))
    }
  }
  const query = search.toString()
  return query ? `?${query}` : ''
}

interface RequestOptions {
  method?: string
  params?: QueryParams
  body?: unknown
  signal?: AbortSignal
  timeout?: number
}

function extractDetail(payload: unknown): string | null {
  if (!payload || typeof payload !== 'object') return null
  const detail = (payload as { detail?: unknown }).detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => (item && typeof item === 'object' && 'msg' in item ? String((item as { msg: unknown }).msg) : ''))
      .filter(Boolean)
    return messages.length ? messages.join('；') : null
  }
  return null
}

async function request<T>(options: RequestOptions & { path: string }): Promise<T> {
  const controller = new AbortController()
  const timeout = options.timeout ?? DEFAULT_TIMEOUT
  const timer = window.setTimeout(() => controller.abort(), timeout)
  const onExternalAbort = () => controller.abort()
  if (options.signal) {
    if (options.signal.aborted) controller.abort()
    else options.signal.addEventListener('abort', onExternalAbort, { once: true })
  }

  let response: Response
  let text: string
  try {
    response = await fetch(`${API_PREFIX}${options.path}${buildQuery(options.params)}`, {
      method: options.method ?? 'GET',
      headers: options.body !== undefined ? { 'Content-Type': 'application/json' } : undefined,
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
      signal: controller.signal,
    })
    text = await response.text()
  } catch (error) {
    if ((error as Error)?.name === 'AbortError') {
      if (options.signal?.aborted) throw error
      throw new ApiError(408, '请求超时，请检查网络或稍后重试')
    }
    throw new ApiError(0, '无法连接后端服务，请确认服务已启动')
  } finally {
    window.clearTimeout(timer)
    options.signal?.removeEventListener('abort', onExternalAbort)
  }

  let payload: unknown = null
  if (text) {
    try {
      payload = JSON.parse(text)
    } catch {
      payload = text
    }
  }

  if (!response.ok) {
    // 访问保护启用且会话失效时，通知上层切回登录页
    if (response.status === 401 && !options.path.startsWith('/auth')) {
      window.dispatchEvent(new CustomEvent('h1:unauthorized'))
    }
    const detail = extractDetail(payload) || (typeof payload === 'string' && payload ? payload : null)
    throw new ApiError(response.status, detail || `请求失败（HTTP ${response.status}）`)
  }
  return payload as T
}

export function apiGet<T>(path: string, params?: QueryParams, options: { signal?: AbortSignal; timeout?: number } = {}): Promise<T> {
  return request<T>({ path, params, ...options })
}

export function apiPost<T>(path: string, body?: unknown, options: { signal?: AbortSignal; timeout?: number } = {}): Promise<T> {
  return request<T>({ path, method: 'POST', body: body ?? {}, ...options })
}

export function apiPut<T>(path: string, body?: unknown, options: { signal?: AbortSignal; timeout?: number } = {}): Promise<T> {
  return request<T>({ path, method: 'PUT', body: body ?? {}, ...options })
}

export function apiDelete<T>(path: string, options: { signal?: AbortSignal; timeout?: number } = {}): Promise<T> {
  return request<T>({ path, method: 'DELETE', ...options })
}

export function getApiErrorMessage(error: unknown, fallback = '操作失败，请稍后重试'): string {
  if (error instanceof ApiError) return error.message
  if (error instanceof Error && error.message) return error.message
  return fallback
}

export function isAbortError(error: unknown): boolean {
  return (error as Error)?.name === 'AbortError'
}
