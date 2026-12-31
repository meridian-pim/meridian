import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import {
  api,
  ApiError,
  clearCsrfToken,
  clearWidgetBearer,
  CSRF_HEADER,
  cursorPagination,
  flattenPages,
  normalizeApiError,
  setForbiddenHandler,
  setUnauthorizedHandler,
  setWidgetBearer,
} from '@/api/client'
import { offlineState } from '@/lib/offlineState'
import { ACTIVE_USER_KEY, type OfflineSnapshot } from '@/lib/offlineStore'
import { bindSessionRevision, clearSessionRevision, SESSION_CHANGED_KEY } from '@/lib/sessionGuard'

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function headersOf(init: RequestInit | undefined): Record<string, string> {
  return { ...(init?.headers as Record<string, string> | undefined) }
}

function clearCookies(): void {
  for (const part of document.cookie.split(';')) {
    const name = part.split('=')[0]?.trim()
    if (name) document.cookie = `${name}=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/`
  }
}

describe('api client', () => {
  const fetchMock = vi.fn()

  beforeEach(() => {
    fetchMock.mockReset()
    vi.stubGlobal('fetch', fetchMock)
    clearCookies()
    clearCsrfToken()
    clearWidgetBearer()
    setUnauthorizedHandler(null)
    setForbiddenHandler(null)
    offlineState.snapshot = null
    offlineState.preferCache = false
    offlineState.displayingStale = false
  })

  afterEach(() => {
    vi.unstubAllGlobals()
    setUnauthorizedHandler(null)
    setForbiddenHandler(null)
    clearCsrfToken()
    clearWidgetBearer()
    offlineState.snapshot = null
    offlineState.preferCache = false
    clearSessionRevision()
  })

  it('会话切换后丢弃旧请求的响应', async () => {
    bindSessionRevision(7)
    let respond!: (response: Response) => void
    fetchMock.mockReturnValue(
      new Promise<Response>((resolve) => {
        respond = resolve
      }),
    )
    const pending = api.get('/events')
    localStorage.setItem(SESSION_CHANGED_KEY, 'another-session')
    respond(jsonResponse({ items: [], next_cursor: null }))
    await expect(pending).rejects.toMatchObject({ code: 'session_changed' })
  })

  it('离线只读取当前账号快照，网络专用请求不回退', async () => {
    const snapshot = {
      user: { id: 7, default_tzid: 'UTC' },
      eventWindow: { start: '2026-01-01T00:00:00Z', end: '2026-02-01T00:00:00Z' },
      events: [],
      tasks: [],
      contacts: [],
      eventDetails: {},
      taskDetails: {},
      contactDetails: {},
    } as unknown as OfflineSnapshot
    offlineState.snapshot = snapshot
    localStorage.setItem(ACTIVE_USER_KEY, '7')
    fetchMock.mockRejectedValue(new TypeError('network unavailable'))
    const query = { start: '2026-01-10T00:00:00Z', end: '2026-01-11T00:00:00Z' }
    await expect(api.get('/events', { query })).resolves.toEqual({ items: [], next_cursor: null })
    expect(offlineState.displayingStale).toBe(true)
    await expect(api.get('/events', { query, networkOnly: true })).rejects.toMatchObject({
      code: 'network_error',
    })
    localStorage.setItem(ACTIVE_USER_KEY, '8')
    await expect(api.get('/events', { query })).rejects.toMatchObject({ code: 'network_error' })
  })

  it('数组查询参数展开成重复键，后端的 list[int] 才收得到', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ items: [], next_cursor: null }))

    await api.get('/events', {
      query: { start: '2026-08-01', calendars: [3, 7], tags_any: ['work'], q: undefined },
    })

    const url = new URL(String(fetchMock.mock.calls[0]?.[0]), 'http://localhost')
    // 逗号分隔（calendars=3,7）会被 FastAPI 当成一个非法的 int，必须是重复键。
    expect(url.searchParams.getAll('calendars')).toEqual(['3', '7'])
    expect(url.searchParams.getAll('tags_any')).toEqual(['work'])
    expect(url.searchParams.get('start')).toBe('2026-08-01')
    expect(url.searchParams.has('q')).toBe(false)
  })

  it('空数组不发这个参数，不发成 calendars=', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ items: [], next_cursor: null }))

    await api.get('/events', { query: { calendars: [] } })

    const url = new URL(String(fetchMock.mock.calls[0]?.[0]), 'http://localhost')
    expect(url.searchParams.has('calendars')).toBe(false)
  })

  it('writes 带 X-CSRF-Token，GET 不带', async () => {
    document.cookie = 'meridian_csrf=csrf-test-token'
    fetchMock.mockResolvedValue(jsonResponse({ ok: true }))

    await api.get('/events')
    const getInit = fetchMock.mock.calls[0]?.[1] as RequestInit
    expect(headersOf(getInit)[CSRF_HEADER]).toBeUndefined()

    fetchMock.mockClear()
    fetchMock.mockResolvedValue(jsonResponse({ ok: true }))
    await api.post('/events', { title: 'x' })
    expect(headersOf(fetchMock.mock.calls[0]?.[1] as RequestInit)[CSRF_HEADER]).toBe(
      'csrf-test-token',
    )

    fetchMock.mockClear()
    fetchMock.mockResolvedValue(jsonResponse({ ok: true }))
    await api.put('/events/1', { title: 'y' })
    expect(headersOf(fetchMock.mock.calls[0]?.[1] as RequestInit)[CSRF_HEADER]).toBe(
      'csrf-test-token',
    )

    fetchMock.mockClear()
    fetchMock.mockResolvedValue(jsonResponse({ ok: true }))
    await api.patch('/events/1', { title: 'z' })
    expect(headersOf(fetchMock.mock.calls[0]?.[1] as RequestInit)[CSRF_HEADER]).toBe(
      'csrf-test-token',
    )

    fetchMock.mockClear()
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }))
    await api.delete('/events/1')
    expect(headersOf(fetchMock.mock.calls[0]?.[1] as RequestInit)[CSRF_HEADER]).toBe(
      'csrf-test-token',
    )
  })

  it('FormData 上传不手设 Content-Type', async () => {
    document.cookie = 'meridian_csrf=csrf-test-token'
    fetchMock.mockResolvedValue(jsonResponse({ etag: 'W/"1"' }))
    const body = new FormData()
    body.append('file', new Blob(['x'], { type: 'image/jpeg' }), 'photo.jpg')

    await api.upload('/contacts/1/photo', body, { method: 'PUT', ifMatch: 'W/"0"' })

    const init = fetchMock.mock.calls[0]?.[1] as RequestInit
    const headers = headersOf(init)
    expect(headers['Content-Type']).toBeUndefined()
    expect(headers['If-Match']).toBe('W/"0"')
    expect(headers[CSRF_HEADER]).toBe('csrf-test-token')
    expect(init.body).toBe(body)
  })

  it('401 触发 unauthorized handler，登录 401 不触发', async () => {
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    fetchMock.mockResolvedValue(
      jsonResponse(
        { error: { code: 'authentication_failed', message: '未登录', detail: {} } },
        401,
      ),
    )

    await expect(api.get('/events')).rejects.toMatchObject({
      status: 401,
      code: 'authentication_failed',
    })
    expect(handler).toHaveBeenCalledOnce()

    handler.mockClear()
    fetchMock.mockResolvedValue(
      jsonResponse(
        { error: { code: 'authentication_failed', message: '认证失败', detail: {} } },
        401,
      ),
    )
    await expect(api.post('/auth/login', { username: 'a', password: 'b' })).rejects.toBeInstanceOf(
      ApiError,
    )
    expect(handler).not.toHaveBeenCalled()

    handler.mockClear()
    await expect(
      api.post('/setup', { username: 'a', password: 'abcdefgh' }),
    ).rejects.toBeInstanceOf(ApiError)
    expect(handler).not.toHaveBeenCalled()
  })

  it('widget 路径 401 默认不走 unauthorized handler', async () => {
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    fetchMock.mockResolvedValue(
      jsonResponse(
        { error: { code: 'authentication_failed', message: '未登录', detail: {} } },
        401,
      ),
    )

    await expect(api.get('/widget/today')).rejects.toMatchObject({
      status: 401,
      code: 'authentication_failed',
    })
    expect(handler).not.toHaveBeenCalled()
  })

  it('setWidgetBearer 后请求带 Authorization，credentials 仍是 same-origin', async () => {
    setWidgetBearer('wdg_test_token')
    fetchMock.mockResolvedValue(jsonResponse({ date: '2026-08-20' }))

    await api.get('/widget/today')

    const init = fetchMock.mock.calls[0]?.[1] as RequestInit
    expect(headersOf(init).Authorization).toBe('Bearer wdg_test_token')
    expect(init.credentials).toBe('same-origin')
  })

  it('写操作收到明确 CSRF 拒绝才会 GET /auth/me 后重试一次，成功则返回', async () => {
    fetchMock
      .mockResolvedValueOnce(
        jsonResponse(
          {
            error: {
              code: 'permission_denied',
              message: '校验失败',
              detail: { reason: 'csrf_mismatch' },
            },
          },
          403,
        ),
      )
      .mockResolvedValueOnce(
        jsonResponse({
          user: {
            id: 1,
            username: 'loong',
            display_name: 'Loong',
            email: null,
            is_admin: false,
            default_tzid: 'Asia/Shanghai',
            week_start: 1,
            calendar_overlap_mode: 'overlay',
          },
          csrf_token: 'fresh-csrf',
        }),
      )
      .mockResolvedValueOnce(jsonResponse({ ok: true }))

    await expect(api.post('/events', { title: 'x' })).resolves.toEqual({ ok: true })
    expect(fetchMock).toHaveBeenCalledTimes(3)
    expect(String(fetchMock.mock.calls[1]?.[0])).toContain('/api/v1/auth/me')
    expect(headersOf(fetchMock.mock.calls[2]?.[1] as RequestInit)[CSRF_HEADER]).toBe('fresh-csrf')
  })

  it('写操作 403 重试后仍 403 则抛出，不再套第三跳', async () => {
    const deniedBody = {
      error: {
        code: 'permission_denied',
        message: '校验失败',
        detail: { reason: 'csrf_mismatch' },
      },
    }
    fetchMock
      .mockResolvedValueOnce(jsonResponse(deniedBody, 403))
      .mockResolvedValueOnce(
        jsonResponse({ user: { id: 1, is_admin: false }, csrf_token: 'fresh' }),
      )
      .mockResolvedValueOnce(jsonResponse(deniedBody, 403))

    const error = await api.post('/events', { title: 'x' }).catch((cause: unknown) => cause)
    expect(error).toBeInstanceOf(ApiError)
    expect((error as ApiError).status).toBe(403)
    expect((error as ApiError).isForbidden).toBe(true)
    expect(fetchMock).toHaveBeenCalledTimes(3)
  })

  it('GET /auth/me 的 403 不触发 CSRF 重试', async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(
        { error: { code: 'permission_denied', message: '需要管理员权限', detail: {} } },
        403,
      ),
    )
    await expect(api.get('/auth/me')).rejects.toMatchObject({ status: 403 })
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('管理接口 403 走 forbidden handler，不跳登录', async () => {
    const unauthorized = vi.fn()
    const forbidden = vi.fn()
    setUnauthorizedHandler(unauthorized)
    setForbiddenHandler(forbidden)
    fetchMock.mockResolvedValue(
      jsonResponse(
        { error: { code: 'permission_denied', message: '需要管理员权限', detail: {} } },
        403,
      ),
    )

    await expect(api.get('/admin/system')).rejects.toMatchObject({
      status: 403,
      code: 'permission_denied',
    })
    expect(forbidden).toHaveBeenCalledOnce()
    expect(unauthorized).not.toHaveBeenCalled()
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('skipForbiddenHandler 时管理 403 不走 forbidden handler', async () => {
    const forbidden = vi.fn()
    setForbiddenHandler(forbidden)
    fetchMock.mockResolvedValue(
      jsonResponse(
        { error: { code: 'permission_denied', message: 'DAV 调试日志未开启', detail: {} } },
        403,
      ),
    )

    await expect(
      api.get('/admin/dav-requests', { skipForbiddenHandler: true }),
    ).rejects.toMatchObject({ status: 403, code: 'permission_denied' })
    expect(forbidden).not.toHaveBeenCalled()
  })

  it('管理写接口业务拒绝直接进 forbidden，不重发', async () => {
    const forbidden = vi.fn()
    setForbiddenHandler(forbidden)
    fetchMock.mockResolvedValueOnce(
      jsonResponse(
        { error: { code: 'permission_denied', message: '需要管理员权限', detail: {} } },
        403,
      ),
    )
    await expect(api.post('/admin/users', { username: 'x' })).rejects.toMatchObject({ status: 403 })
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(forbidden).toHaveBeenCalledOnce()
  })

  it.each([
    ['/plugins/example/project-board/status', 'permission_denied', '权限已撤回', {}],
    ['/events', 'permission_denied', 'CSRF 校验失败', {}],
    ['/events', 'other', '校验失败', { reason: 'csrf_mismatch' }],
    ['/auth/login', 'permission_denied', '校验失败', { reason: 'csrf_mismatch' }],
  ] as const)('%s 的普通拒绝或登录失败不重放 POST', async (path, code, message, detail) => {
    fetchMock.mockResolvedValue(jsonResponse({ error: { code, message, detail } }, 403))
    await expect(api.post(path, {})).rejects.toMatchObject({ status: 403 })
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('刷新期间切换账号时，旧会话的创建请求不重发', async () => {
    bindSessionRevision(7)
    fetchMock
      .mockResolvedValueOnce(
        jsonResponse(
          {
            error: {
              code: 'permission_denied',
              message: '校验失败',
              detail: { reason: 'csrf_mismatch' },
            },
          },
          403,
        ),
      )
      .mockImplementationOnce(async () => {
        bindSessionRevision(8)
        return jsonResponse({ user: { id: 8 } })
      })
    await expect(api.post('/tasks', { summary: 'x' })).rejects.toMatchObject({
      code: 'session_changed',
    })
    expect(fetchMock).toHaveBeenCalledTimes(2)
    expect(headersOf(fetchMock.mock.calls[1]?.[1])['X-Meridian-Expected-User']).toBe('7')
  })

  it('422 领域信封与裸 FastAPI detail 数组归一成相同的 fields', () => {
    const issues = [
      { loc: ['body', 'summary'], msg: 'Field required', type: 'missing' },
      { loc: ['body', 'alarms', 0, 'trigger'], msg: 'Invalid datetime', type: 'value_error' },
    ]
    const fromRaw = normalizeApiError(422, { detail: issues })
    const fromEnvelope = normalizeApiError(422, {
      error: {
        code: 'validation_error',
        message: 'Field required',
        detail: {
          fields: { summary: 'Field required', 'alarms.0.trigger': 'Invalid datetime' },
          errors: issues,
        },
      },
    })

    expect(fromRaw.code).toBe('validation_error')
    expect(fromEnvelope.code).toBe(fromRaw.code)
    expect(fromEnvelope.status).toBe(fromRaw.status)
    expect(fromEnvelope.message).toBe(fromRaw.message)
    expect(fromEnvelope.detail.fields).toEqual(fromRaw.detail.fields)
    expect(fromEnvelope.detail.fields).toEqual({
      summary: 'Field required',
      'alarms.0.trigger': 'Invalid datetime',
    })
  })

  it('领域错误体 { error: {...} } 原样归一', async () => {
    fetchMock.mockResolvedValue(
      jsonResponse({ error: { code: 'not_found', message: '资源不存在', detail: { id: 7 } } }, 404),
    )

    const error = await api.get('/events/7').catch((cause: unknown) => cause)
    expect(error).toBeInstanceOf(ApiError)
    const apiError = error as ApiError
    expect(apiError.status).toBe(404)
    expect(apiError.code).toBe('not_found')
    expect(apiError.message).toBe('资源不存在')
    expect(apiError.detail).toEqual({ id: 7 })
    expect(apiError.isUnauthorized).toBe(false)
    expect(apiError.isConflict).toBe(false)
    expect(apiError.isForbidden).toBe(false)
  })

  it('cursorPagination 在 next_cursor 为 null 时结束', () => {
    const helper = cursorPagination<{ id: number }>()
    expect(helper.initialPageParam).toBeUndefined()
    expect(helper.getNextPageParam({ items: [{ id: 1 }], next_cursor: 'abc' })).toBe('abc')
    expect(helper.getNextPageParam({ items: [], next_cursor: null })).toBeUndefined()
    expect(
      flattenPages([
        { items: [1, 2], next_cursor: 'a' },
        { items: [3], next_cursor: null },
      ]),
    ).toEqual([1, 2, 3])
  })
})
