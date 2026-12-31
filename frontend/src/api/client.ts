/**
 * REST 客户端底座。组件里不允许出现 fetch —— 一律经过这里。
 *
 * 约定见 docs/04-url-namespace.md 第 3 节与 docs/11-ui-design.md 第 11 节：
 * - 统一错误体 { error: { code, message, detail } }
 * - 422 validation_error：领域信封优先，仍兼容裸 FastAPI `{ detail: [...] }`
 * - 写操作 CSRF：cookie `meridian_csrf` + 头 `X-CSRF-Token`（双提交）
 * - 写操作仅在服务端明确拒绝 CSRF 时 GET /auth/me 并重试一次（11.4a）
 * - 写操作支持 If-Match（值为资源 ETag，来自响应体 etag 字段，不是 HTTP 头）
 * - 列表游标分页 { items, next_cursor }
 */

import { i18n } from '@/i18n'
import { isQueryPost, lockWrites, readOnly } from '@/lib/offlineAccess'
import { offlineTaskWindowUrl, readOfflineRequest } from '@/lib/offlineRead'
import { markOfflineDataUsed, offlineState } from '@/lib/offlineState'
import { activeOfflineUser, announceSessionChange } from '@/lib/offlineStore'
import { expectedSessionUser, sessionIsCurrent, sessionToken } from '@/lib/sessionGuard'

const BASE = '/api/v1'

export const CSRF_COOKIE = 'meridian_csrf'
export const CSRF_HEADER = 'X-CSRF-Token'

const SAFE_METHODS = new Set(['GET', 'HEAD', 'OPTIONS'])
const LOCATION_PREFIXES = new Set(['body', 'query', 'path', 'header', 'cookie'])

export interface ApiErrorBody {
  code: string
  message: string
  detail?: Record<string, unknown>
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly detail: Record<string, unknown> = {},
  ) {
    super(message)
    this.name = 'ApiError'
  }

  /** 412：其它设备已修改此数据，UI 应提示并提供重新加载。 */
  get isConflict(): boolean {
    return this.status === 412
  }

  get isUnauthorized(): boolean {
    return this.status === 401
  }

  /** 403：权限不足或 CSRF 校验失败。 */
  get isForbidden(): boolean {
    return this.status === 403
  }
}

export interface Page<T> {
  items: T[]
  next_cursor: string | null
}

export interface FastApiValidationIssue {
  loc: Array<string | number>
  msg: string
  type?: string
}

interface RequestOptions {
  method?: string
  /**
   * 查询参数。数组会展开成**重复键**（`?calendars=1&calendars=2`），因为后端的
   * 多值筛选声明成 `list[int] | None = Query(...)`，只认这种形式，不认逗号分隔。
   * 数组里的 `undefined` / `null` 会被丢掉；空数组等于不传这个参数。
   */
  query?: Record<
    string,
    string | number | boolean | undefined | null | readonly (string | number)[]
  >
  body?: unknown
  /** 资源当前 ETag，用于乐观并发控制 */
  ifMatch?: string
  signal?: AbortSignal
  /** 下载快照时必须从服务器读取，不能把旧缓存写回为新数据。 */
  networkOnly?: boolean
  /** 待办页面离线时允许使用快照中明确的时间范围。 */
  offlineTaskWindow?: boolean
  /** 对会话核验请求也强制检查预期账号。 */
  expectedUser?: number
  /** 登录等公开接口的 401 不应清会话、跳转登录页 */
  skipUnauthorizedHandler?: boolean
  /**
   * 管理接口 403 默认当成「不是管理员」并跳 /forbidden。
   * DAV 调试日志在开关关闭时也是 403（仍是管理员），需要跳过。
   */
  skipForbiddenHandler?: boolean
  /** 内部：这一跳已经做过 CSRF 403 重试，禁止再套一层 */
  csrfRetried?: boolean
}

type UnauthorizedHandler = () => void
type ForbiddenHandler = () => void

let unauthorizedHandler: UnauthorizedHandler | null = null
let forbiddenHandler: ForbiddenHandler | null = null
/** 响应体 csrf_token 的内存备份；读的时候 cookie 优先。 */
let csrfToken: string | undefined
/** Widget Bearer。只放内存，不要写 localStorage，不要打进日志或错误。 */
let widgetBearer: string | undefined

export function setUnauthorizedHandler(handler: UnauthorizedHandler | null): void {
  unauthorizedHandler = handler
}

export function setForbiddenHandler(handler: ForbiddenHandler | null): void {
  forbiddenHandler = handler
}

export function setWidgetBearer(token: string): void {
  widgetBearer = token
}

export function clearWidgetBearer(): void {
  widgetBearer = undefined
}

export function readWidgetBearer(): string | undefined {
  return widgetBearer
}

export function rememberCsrfToken(token: string): void {
  csrfToken = token
}

export function clearCsrfToken(): void {
  csrfToken = undefined
}

export function isApiError(error: unknown): error is ApiError {
  return error instanceof ApiError
}

export function isNetworkError(error: unknown): error is ApiError {
  return error instanceof ApiError && error.code === 'network_error'
}

export function normalizeFetchError(error: unknown): Error {
  if (error instanceof Error && error.name === 'AbortError') return error
  return new ApiError(0, 'network_error', i18n.global.t('common.error.network'))
}

function buildUrl(path: string, query?: RequestOptions['query']): string {
  const url = new URL(`${BASE}${path}`, window.location.origin)
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value === undefined || value === null) continue
    if (Array.isArray(value)) {
      for (const item of value) {
        if (item !== undefined && item !== null) url.searchParams.append(key, String(item))
      }
      continue
    }
    url.searchParams.set(key, String(value))
  }
  return url.pathname + url.search
}

function isRawBody(body: unknown): body is FormData | Blob {
  return body instanceof FormData || body instanceof Blob
}

function isAdminApiPath(path: string): boolean {
  return path === '/admin' || path.startsWith('/admin/')
}

function readCsrfCookie(): string | undefined {
  const prefix = `${CSRF_COOKIE}=`
  for (const part of document.cookie.split(';')) {
    const trimmed = part.trim()
    if (trimmed.startsWith(prefix)) {
      return decodeURIComponent(trimmed.slice(prefix.length))
    }
  }
  return undefined
}

export function readCsrfToken(): string | undefined {
  return readCsrfCookie() ?? csrfToken
}

function rememberCsrfFromPayload(payload: unknown): void {
  if (!payload || typeof payload !== 'object' || !('csrf_token' in payload)) return
  const token = (payload as { csrf_token: unknown }).csrf_token
  if (typeof token === 'string' && token.length > 0) csrfToken = token
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

function fieldPath(loc: unknown[]): string {
  const parts: string[] = []
  for (const part of loc) {
    if (typeof part === 'string') {
      if (!LOCATION_PREFIXES.has(part)) parts.push(part)
      continue
    }
    if (typeof part === 'number') parts.push(String(part))
  }
  return parts.join('.')
}

function isValidationIssue(value: unknown): value is FastApiValidationIssue {
  if (!value || typeof value !== 'object') return false
  const loc = (value as { loc?: unknown }).loc
  return Array.isArray(loc)
}

function validationFields(issues: unknown[]): Record<string, string> {
  const fields: Record<string, string> = {}
  for (const issue of issues) {
    if (!isValidationIssue(issue)) continue
    const path = fieldPath(issue.loc)
    if (!path || fields[path] !== undefined) continue
    fields[path] = issue.msg
  }
  return fields
}

function validationMessage(issues: unknown[]): string {
  for (const issue of issues) {
    if (isValidationIssue(issue) && issue.msg) return issue.msg
  }
  return '校验失败'
}

function fieldsFromUnknown(value: unknown): Record<string, string> | undefined {
  if (!isPlainObject(value)) return undefined
  const fields: Record<string, string> = {}
  for (const [key, message] of Object.entries(value)) {
    if (typeof message === 'string') fields[key] = message
  }
  return fields
}

/** 两条 422 分支都落到 `{ fields, errors }`，表单只认 `detail.fields`。 */
function validationDetail(detail: unknown, fallbackIssues?: unknown[]): Record<string, unknown> {
  const record = isPlainObject(detail) ? detail : {}
  const errors = Array.isArray(record.errors) ? record.errors : fallbackIssues
  const fields = fieldsFromUnknown(record.fields) ?? (errors ? validationFields(errors) : {})
  return {
    ...record,
    fields,
    ...(errors ? { errors } : {}),
  }
}

export function normalizeApiError(status: number, payload: unknown): ApiError {
  if (payload && typeof payload === 'object') {
    const record = payload as Record<string, unknown>
    const nested = record.error
    if (nested && typeof nested === 'object') {
      const error = nested as ApiErrorBody
      const code = error.code ?? 'unknown'
      const detail =
        code === 'validation_error' ? validationDetail(error.detail ?? {}) : (error.detail ?? {})
      return new ApiError(status, code, error.message ?? `请求失败（HTTP ${status}）`, detail)
    }
    if (Array.isArray(record.detail)) {
      return new ApiError(
        status,
        'validation_error',
        validationMessage(record.detail),
        validationDetail({}, record.detail),
      )
    }
  }
  return new ApiError(status, 'unknown', `请求失败（HTTP ${status}）`)
}

/**
 * 给 useInfiniteQuery 用的游标分页：后端是 `{ items, next_cursor }`，没有总数也没有页码。
 * 第一次请求不带 cursor；`next_cursor` 为 null 时停止。
 */
export function cursorPagination<T = unknown>(): {
  initialPageParam: string | undefined
  getNextPageParam: (lastPage: Page<T>) => string | undefined
} {
  return {
    initialPageParam: undefined,
    getNextPageParam: (lastPage) => lastPage.next_cursor ?? undefined,
  }
}

export function flattenPages<T>(pages: Array<Page<T>> | undefined): T[] {
  if (!pages) return []
  return pages.flatMap((page) => page.items)
}

async function parseJson(response: Response): Promise<unknown> {
  if (response.status === 204) return undefined
  const contentType = response.headers.get('content-type') ?? ''
  if (!contentType.includes('application/json')) {
    const text = await response.text().catch(() => '')
    return text.length > 0 ? text : undefined
  }
  return await response.json().catch(() => null)
}

function isAnonymousApiPath(path: string): boolean {
  return path === '/auth/login' || path === '/setup'
}

function isWidgetApiPath(path: string): boolean {
  return path === '/widget' || path.startsWith('/widget/')
}

function shouldSkipUnauthorizedHandler(path: string, skip?: boolean): boolean {
  if (skip !== undefined) return skip
  return isAnonymousApiPath(path) || isWidgetApiPath(path)
}

function shouldRetryCsrf(path: string, verb: string, error: ApiError, retried: boolean): boolean {
  return (
    error.status === 403 &&
    error.code === 'permission_denied' &&
    error.detail.reason === 'csrf_mismatch' &&
    !retried &&
    !SAFE_METHODS.has(verb) &&
    path !== '/auth/me' &&
    !isAnonymousApiPath(path)
  )
}

function notifyAuthHandlers(
  path: string,
  error: ApiError,
  skipUnauthorizedHandler?: boolean,
  skipForbiddenHandler?: boolean,
): void {
  if (error.isUnauthorized || (path === '/auth/me' && error.isForbidden)) {
    csrfToken = undefined
    if (!shouldSkipUnauthorizedHandler(path, skipUnauthorizedHandler)) {
      unauthorizedHandler?.()
    }
    return
  }
  if (error.isForbidden && isAdminApiPath(path) && !skipForbiddenHandler) {
    forbiddenHandler?.()
  }
}

export function assertWritable(): void {
  if (readOnly.value || navigator.onLine === false)
    throw new ApiError(0, 'offline_readonly', i18n.global.t('app.shell.sync.readOnly'))
}

function checkWrite(path: string, verb: string): void {
  if (
    SAFE_METHODS.has(verb) ||
    isAnonymousApiPath(path) ||
    isWidgetApiPath(path) ||
    (verb === 'POST' && (isQueryPost(path) || path === '/auth/logout'))
  )
    return
  assertWritable()
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const {
    method = 'GET',
    query,
    body,
    ifMatch,
    signal,
    skipUnauthorizedHandler,
    skipForbiddenHandler,
    csrfRetried = false,
    networkOnly = false,
    offlineTaskWindow = false,
    expectedUser: explicitExpectedUser,
  } = options
  const verb = method.toUpperCase()
  checkWrite(path, verb)
  const guarded =
    explicitExpectedUser != null ||
    (path !== '/auth/login' && path !== '/auth/me' && path !== '/setup' && !isWidgetApiPath(path))
  const revision = sessionToken()
  if (guarded && !sessionIsCurrent())
    throw new ApiError(0, 'session_changed', '会话已变化，请重新登录')
  const url = buildUrl(path, query)
  const readCached = (): { found: true; value: unknown } | { found: false } => {
    if (
      verb !== 'GET' ||
      networkOnly ||
      !offlineState.snapshot ||
      activeOfflineUser() !== offlineState.snapshot.user.id
    )
      return { found: false }
    const cacheUrl = new URL(url, window.location.origin)
    if (
      offlineTaskWindow &&
      path === '/tasks' &&
      !cacheUrl.searchParams.has('start') &&
      !cacheUrl.searchParams.has('end') &&
      !cacheUrl.searchParams.has('cursor') &&
      expectedSessionUser() === offlineState.snapshot.user.id &&
      offlineState.snapshot.taskWindow
    ) {
      const bounded = offlineTaskWindowUrl(cacheUrl, offlineState.snapshot)
      if (!bounded) return { found: false }
      return readOfflineRequest(bounded, offlineState.snapshot)
    }
    return readOfflineRequest(cacheUrl, offlineState.snapshot)
  }
  if ((readOnly.value || offlineState.preferCache) && !signal?.aborted) {
    const cached = readCached()
    if (cached.found) {
      markOfflineDataUsed()
      return cached.value as T
    }
  }

  const headers: Record<string, string> = { Accept: 'application/json' }
  const expectedUser = explicitExpectedUser ?? expectedSessionUser()
  if (guarded && expectedUser != null) headers['X-Meridian-Expected-User'] = String(expectedUser)
  const raw = isRawBody(body)
  if (body !== undefined && !raw) headers['Content-Type'] = 'application/json'
  if (ifMatch) headers['If-Match'] = ifMatch
  if (widgetBearer) headers.Authorization = `Bearer ${widgetBearer}`
  if (!SAFE_METHODS.has(verb)) {
    const csrf = readCsrfToken()
    if (csrf) headers[CSRF_HEADER] = csrf
  }

  let response: Response
  try {
    // nosemgrep: nodejs_scan.javascript-ssrf-rule-node_ssrf
    const bounded =
      path === '/setup' || path === '/auth/me' || path === '/auth/login' || path === '/auth/logout'
    response = await fetch(url, {
      method: verb,
      headers,
      body: body === undefined ? undefined : raw ? body : JSON.stringify(body),
      credentials: 'same-origin',
      signal: bounded && !signal ? AbortSignal.timeout(6000) : signal,
    })
  } catch (error) {
    if (guarded && (revision !== sessionToken() || !sessionIsCurrent())) {
      throw new ApiError(0, 'session_changed', '会话已变化，请重新登录')
    }
    if (!(error instanceof Error && error.name === 'AbortError') && !signal?.aborted) {
      const cached = readCached()
      // 单个辅助查询失败不意味着整个客户端断网。使用快照或会话不可达时才切换。
      if (
        !isWidgetApiPath(path) &&
        expectedUser != null &&
        (cached.found ||
          path === '/auth/me' ||
          !SAFE_METHODS.has(verb) ||
          navigator.onLine === false)
      )
        lockWrites()
      if (cached.found) {
        markOfflineDataUsed()
        return cached.value as T
      }
    }
    throw normalizeFetchError(error)
  }

  if (guarded && (revision !== sessionToken() || !sessionIsCurrent())) {
    throw new ApiError(0, 'session_changed', '会话已变化，请重新登录')
  }
  if (response.ok && verb === 'POST' && (path === '/auth/login' || path === '/setup')) {
    announceSessionChange(null)
  }

  if (response.status === 204) {
    if (!response.ok) {
      throw normalizeApiError(response.status, null)
    }
    return undefined as T
  }

  const payload = await parseJson(response)
  if (guarded && (revision !== sessionToken() || !sessionIsCurrent())) {
    throw new ApiError(0, 'session_changed', '会话已变化，请重新登录')
  }

  if (!response.ok) {
    const error = normalizeApiError(response.status, payload)
    if (shouldRetryCsrf(path, verb, error, csrfRetried)) {
      await request('/auth/me', {
        method: 'GET',
        networkOnly: true,
        expectedUser: expectedUser ?? undefined,
      })
      if (guarded && (revision !== sessionToken() || !sessionIsCurrent())) {
        throw new ApiError(0, 'session_changed', '会话已变化，请重新登录')
      }
      return request<T>(path, { ...options, csrfRetried: true })
    }
    notifyAuthHandlers(path, error, skipUnauthorizedHandler, skipForbiddenHandler)
    throw error
  }

  rememberCsrfFromPayload(payload)
  return payload as T
}

async function requestBlob(
  path: string,
  options: Omit<RequestOptions, 'body'> = {},
): Promise<Blob> {
  const {
    method = 'GET',
    query,
    ifMatch,
    signal,
    skipUnauthorizedHandler,
    skipForbiddenHandler,
    csrfRetried = false,
  } = options
  const verb = method.toUpperCase()
  checkWrite(path, verb)
  const guarded =
    path !== '/auth/login' && path !== '/auth/me' && path !== '/setup' && !isWidgetApiPath(path)
  const revision = sessionToken()
  const checkSession = (): void => {
    if (guarded && (revision !== sessionToken() || !sessionIsCurrent())) {
      throw new ApiError(0, 'session_changed', '会话已变化，请重新登录')
    }
  }
  checkSession()
  const headers: Record<string, string> = { Accept: '*/*' }
  const expectedUser = expectedSessionUser()
  if (guarded && expectedUser != null) headers['X-Meridian-Expected-User'] = String(expectedUser)
  if (ifMatch) headers['If-Match'] = ifMatch
  if (widgetBearer) headers.Authorization = `Bearer ${widgetBearer}`
  if (!SAFE_METHODS.has(verb)) {
    const csrf = readCsrfToken()
    if (csrf) headers[CSRF_HEADER] = csrf
  }

  let response: Response
  try {
    // nosemgrep: nodejs_scan.javascript-ssrf-rule-node_ssrf
    response = await fetch(buildUrl(path, query), {
      method: verb,
      headers,
      credentials: 'same-origin',
      signal,
    })
  } catch (error) {
    checkSession()
    throw normalizeFetchError(error)
  }
  checkSession()

  if (!response.ok) {
    const payload = await parseJson(response)
    checkSession()
    const error = normalizeApiError(response.status, payload)
    if (shouldRetryCsrf(path, verb, error, csrfRetried)) {
      await request('/auth/me', {
        method: 'GET',
        networkOnly: true,
        expectedUser: expectedUser ?? undefined,
      })
      checkSession()
      return requestBlob(path, { ...options, csrfRetried: true })
    }
    notifyAuthHandlers(path, error, skipUnauthorizedHandler, skipForbiddenHandler)
    throw error
  }

  const blob = await response.blob()
  checkSession()
  return blob
}

export const api = {
  get: <T>(path: string, options?: Omit<RequestOptions, 'method' | 'body'>) =>
    request<T>(path, { ...options, method: 'GET' }),
  post: <T>(path: string, body?: unknown, options?: Omit<RequestOptions, 'method' | 'body'>) =>
    request<T>(path, { ...options, method: 'POST', body }),
  put: <T>(path: string, body?: unknown, options?: Omit<RequestOptions, 'method' | 'body'>) =>
    request<T>(path, { ...options, method: 'PUT', body }),
  patch: <T>(path: string, body?: unknown, options?: Omit<RequestOptions, 'method' | 'body'>) =>
    request<T>(path, { ...options, method: 'PATCH', body }),
  delete: <T>(path: string, options?: Omit<RequestOptions, 'method' | 'body'>) =>
    request<T>(path, { ...options, method: 'DELETE' }),
  /**
   * 非 JSON 上传（联系人头像 PUT、导入 POST）。
   * FormData 不要手设 Content-Type，浏览器必须带 multipart boundary。
   * Blob 应自带 `type`（如 image/jpeg），后端靠它识别 MIME。
   */
  upload: <T>(
    path: string,
    body: FormData | Blob,
    options?: Omit<RequestOptions, 'body'> & { method?: 'POST' | 'PUT' | 'PATCH' },
  ) => request<T>(path, { ...options, method: options?.method ?? 'POST', body }),
  getBlob: (path: string, options?: Omit<RequestOptions, 'method' | 'body'>) =>
    requestBlob(path, { ...options, method: 'GET' }),
}
