import { afterEach, expect, it, vi } from 'vitest'

import { api } from '@/api/client'
import { lockWrites, readOnly } from '@/lib/offlineAccess'
import { directory, directoryAccess } from '@/lib/offlineResources'
import { ACTIVE_USER_KEY, activeOfflineUser } from '@/lib/offlineStore'
import { SESSION_CHANGED_KEY } from '@/lib/sessionGuard'

afterEach(() => {
  vi.unstubAllGlobals()
  readOnly.value = false
  localStorage.removeItem(ACTIVE_USER_KEY)
  localStorage.removeItem(SESSION_CHANGED_KEY)
})

it('一处声明同时下载和命中新增目录，不扩大到带筛选的请求或其他资源', async () => {
  const resources = directoryAccess({ example: directory<{ id: string }>('/example') })
  const result = { items: [{ id: '9007199254740993' }], next_cursor: null }
  const get = vi.fn().mockResolvedValue(result)
  const snapshot = await resources.load(get)
  expect(get).toHaveBeenCalledExactlyOnceWith('/example')
  const url = (path: string) => new URL('/api/v1/' + path, location.origin)
  expect(resources.read(url('example'), snapshot)).toEqual(result)
  expect(resources.read(url('example?cursor=x'), snapshot)).toBeUndefined()
  expect(resources.read(url('admin'), snapshot)).toBeUndefined()
})

it('只读时拦截所有写方法和插件动作，允许项目页查询，联网事件不释放或重放', async () => {
  const fetch = vi.fn().mockResolvedValue(new Response(null, { status: 204 }))
  vi.stubGlobal('fetch', fetch)
  lockWrites()
  for (const write of [api.post, api.patch, api.put, api.delete]) {
    await expect(write('/tasks')).rejects.toMatchObject({ code: 'offline_readonly' })
  }
  window.dispatchEvent(new Event('online'))
  await expect(api.post('/plugins/example/sync')).rejects.toMatchObject({
    code: 'offline_readonly',
  })
  expect(fetch).not.toHaveBeenCalled()
  await api.post('/plugins/example/project-page')
  expect(fetch).toHaveBeenCalledOnce()
  readOnly.value = false
  await api.post('/tasks')
  expect(fetch).toHaveBeenCalledTimes(2)
})

it('换号通知或登出后不能凭旧的本机编号重新进入', () => {
  localStorage.setItem(ACTIVE_USER_KEY, '12')
  for (const userId of [12, 13, null]) {
    localStorage.setItem(SESSION_CHANGED_KEY, JSON.stringify({ userId }))
    expect(activeOfflineUser()).toBe(userId === 12 ? 12 : null)
  }
})
