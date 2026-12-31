import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { api, ApiError } from '@/api/client'
import { readOnly } from '@/lib/offlineAccess'
import { useAuthStore } from '@/stores/auth'
import { SESSION_CHANGED_KEY } from '@/lib/sessionGuard'

vi.mock('@/api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/client')>()
  return {
    ...actual,
    api: {
      ...actual.api,
      get: vi.fn(),
      post: vi.fn(),
    },
  }
})

const mockedApi = vi.mocked(api)

const user = {
  id: 1,
  username: 'loong',
  display_name: 'Loong',
  email: null,
  is_admin: true,
  default_tzid: 'Asia/Shanghai',
  week_start: 1,
  calendar_overlap_mode: 'overlay' as const,
}

describe('auth store', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    mockedApi.get.mockReset()
    mockedApi.get.mockResolvedValue({ user, csrf_token: 'tok' })
    mockedApi.post.mockReset()
  })

  it('login 写入身份，logout 清空且不持久化', async () => {
    mockedApi.post.mockResolvedValueOnce({ user, csrf_token: 'tok' })
    const store = useAuthStore()

    expect(store.isAuthenticated).toBe(false)
    expect(store.isAdmin).toBe(false)

    await store.login('loong', 'secret')
    expect(mockedApi.post).toHaveBeenCalledWith(
      '/auth/login',
      { username: 'loong', password: 'secret' },
      { skipUnauthorizedHandler: true },
    )
    expect(store.isAuthenticated).toBe(true)
    expect(store.isAdmin).toBe(true)
    expect(store.user?.username).toBe('loong')
    expect(localStorage.getItem('user')).toBeNull()
    expect(localStorage.getItem('auth')).toBeNull()

    mockedApi.post.mockResolvedValueOnce(undefined)
    await store.logout()
    expect(store.isAuthenticated).toBe(false)
    expect(store.isAdmin).toBe(false)
    expect(store.user).toBeNull()
  })

  it('fetchMe 401 视为未登录', async () => {
    mockedApi.get.mockRejectedValueOnce(new ApiError(401, 'authentication_failed', '未登录'))
    const store = useAuthStore()
    const result = await store.fetchMe()
    expect(result).toBeNull()
    expect(store.hydrated).toBe(true)
    expect(store.isAuthenticated).toBe(false)
  })

  it('markNotAdmin 只降管理员标记，不退出登录', async () => {
    mockedApi.post.mockResolvedValueOnce({ user, csrf_token: 'tok' })
    const store = useAuthStore()
    await store.login('loong', 'secret')
    store.markNotAdmin()
    expect(store.isAuthenticated).toBe(true)
    expect(store.isAdmin).toBe(false)
  })

  it('fetchMe 把已 hydrate 的 is_admin 改成服务端现值', async () => {
    mockedApi.post.mockResolvedValueOnce({ user, csrf_token: 'tok' })
    const store = useAuthStore()
    await store.login('loong', 'secret')
    expect(store.isAdmin).toBe(true)
    mockedApi.get.mockResolvedValueOnce({
      user: { ...user, is_admin: false },
      csrf_token: 'tok',
    })
    await store.fetchMe()
    expect(store.isAuthenticated).toBe(true)
    expect(store.isAdmin).toBe(false)
  })

  it('切换会话后不应用延迟返回的旧身份', async () => {
    const store = useAuthStore()
    store.applySession({ user, csrf_token: 'old' })
    let resolveMe!: (value: unknown) => void
    mockedApi.get.mockReturnValueOnce(
      new Promise((resolve) => {
        resolveMe = resolve
      }),
    )
    const pending = store.fetchMe()
    localStorage.setItem(SESSION_CHANGED_KEY, JSON.stringify({ userId: 2, nonce: 'new' }))
    store.clear()
    resolveMe({ user, csrf_token: 'old' })
    await expect(pending).rejects.toThrow('会话已变化')
    expect(store.user).toBeNull()
  })

  it('初始化期间会话变化时不恢复旧身份', async () => {
    const store = useAuthStore()
    let resolveMe!: (value: unknown) => void
    mockedApi.get.mockReturnValueOnce(
      new Promise((resolve) => {
        resolveMe = resolve
      }),
    )
    const pending = store.hydrate()
    localStorage.setItem(SESSION_CHANGED_KEY, JSON.stringify({ userId: 2, nonce: 'changed' }))
    resolveMe({ user, csrf_token: 'old' })
    await pending
    expect(store.user).toBeNull()
  })

  it('已有身份的会话核验拒绝不同账号', async () => {
    const store = useAuthStore()
    store.applySession({ user, csrf_token: 'old' })
    mockedApi.get.mockResolvedValueOnce({ user: { ...user, id: 2 }, csrf_token: 'other' })
    await expect(store.fetchMe()).resolves.toBeNull()
    expect(store.user).toBeNull()
  })

  it('登录确认时共享 cookie 已切换账号则拒绝建立身份', async () => {
    const store = useAuthStore()
    mockedApi.post.mockResolvedValueOnce({ user, csrf_token: 'first' })
    mockedApi.get.mockResolvedValueOnce({ user: { ...user, id: 2 }, csrf_token: 'other' })
    await expect(store.login('loong', 'secret')).rejects.toThrow('会话已变化')
    expect(store.user).toBeNull()
  })
})

it('离线退出后即使服务端 cookie 未失效也要本人重新登录', async () => {
  setActivePinia(createPinia())
  const auth = useAuthStore()
  const session = { user, csrf_token: 'test' }
  auth.establishSession(session)
  mockedApi.post.mockRejectedValueOnce(new ApiError(0, 'network_error', 'offline'))
  await auth.logout()
  setActivePinia(createPinia())
  const next = useAuthStore()
  mockedApi.get.mockResolvedValue(session)
  await next.hydrate()
  expect(next.isAuthenticated).toBe(false)
  expect(await next.restoreLocal()).toBe(false)
  mockedApi.post.mockResolvedValueOnce(session)
  await next.login('test', 'synthetic')
  expect(next.isAuthenticated).toBe(true)
})

it('管理页重新核验后只有仍是管理员才能解除断网锁', async () => {
  setActivePinia(createPinia())
  const auth = useAuthStore()
  const session = { user, csrf_token: 'test' }
  auth.establishSession(session)
  readOnly.value = true
  mockedApi.get.mockResolvedValueOnce({ ...session, user: { ...user, is_admin: false } })
  await auth.fetchMe(true)
  expect(auth.isAdmin).toBe(false)
  expect(readOnly.value).toBe(true)
  mockedApi.get.mockResolvedValueOnce(session)
  await auth.fetchMe(true)
  expect(auth.isAdmin).toBe(true)
  expect(readOnly.value).toBe(false)
})
