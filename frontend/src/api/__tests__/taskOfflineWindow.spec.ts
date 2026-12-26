import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '@/api/client'
import { fetchTasks } from '@/api/tasks'
import { offlineState } from '@/lib/offlineState'
import { ACTIVE_USER_KEY, type OfflineSnapshot } from '@/lib/offlineStore'
import { bindSessionRevision, clearSessionRevision } from '@/lib/sessionGuard'

const snapshot = {
  user: { id: 7, default_tzid: 'UTC' },
  taskWindow: { start: '2026-01-01T00:00:00Z', end: '2026-02-01T00:00:00Z' },
  tasks: [
    { id: 1, summary: 'cached', tags: [], instance_start: null, instance_end: null, status: null },
  ],
} as unknown as OfflineSnapshot

describe('待办页面离线范围', () => {
  const fetchMock = vi.fn()
  beforeEach(() => {
    fetchMock.mockReset()
    vi.stubGlobal('fetch', fetchMock)
    localStorage.setItem(ACTIVE_USER_KEY, '7')
    bindSessionRevision(7)
    offlineState.snapshot = snapshot
    offlineState.preferCache = false
    offlineState.displayingStale = false
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    offlineState.snapshot = null
    offlineState.preferCache = false
    clearSessionRevision()
    vi.useRealTimers()
  })

  it('在线请求不附加范围，恢复连接后仍读取完整在线结果', async () => {
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify({ items: [{ id: 2 }], next_cursor: null }), {
        headers: { 'Content-Type': 'application/json' },
      }),
    )
    expect(
      (await fetchTasks({ view: 'all' }, undefined, false, { offlineTaskWindow: true })).items[0]
        ?.id,
    ).toBe(2)
    expect(String(fetchMock.mock.calls[0]?.[0])).toBe('/api/v1/tasks?view=all')
  })

  it('网络错误和预先离线都只在页面显式启用时读取当前账号快照', async () => {
    fetchMock.mockRejectedValue(new TypeError('offline'))
    await expect(api.get('/tasks', { query: { view: 'all' } })).rejects.toMatchObject({
      code: 'network_error',
    })
    expect(
      (await fetchTasks({ view: 'all' }, undefined, false, { offlineTaskWindow: true })).items[0]
        ?.id,
    ).toBe(1)
    expect(offlineState.displayingStale).toBe(true)
    offlineState.preferCache = true
    fetchMock.mockClear()
    expect(
      (await fetchTasks({ view: 'all' }, undefined, false, { offlineTaskWindow: true })).items[0]
        ?.id,
    ).toBe(1)
    expect(fetchMock).not.toHaveBeenCalled()
    localStorage.setItem(ACTIVE_USER_KEY, '8')
    await expect(
      fetchTasks({ view: 'all' }, undefined, false, { offlineTaskWindow: true }),
    ).rejects.toMatchObject({
      code: 'network_error',
    })
  })

  it('将将至视图与当前时刻及 90 天上界求交，空交集不命中', async () => {
    vi.useFakeTimers()
    vi.setSystemTime(new Date('2026-01-15T00:00:00Z'))
    const task = (id: number, start: string | null, end: string | null) => ({
      id,
      summary: String(id),
      tags: [],
      instance_start: start,
      instance_end: end,
      status: null,
    })
    offlineState.snapshot = {
      ...snapshot,
      taskWindow: { start: '2025-01-01T00:00:00Z', end: '2027-01-01T00:00:00Z' },
      tasks: [
        task(1, '2026-01-14T22:00:00Z', '2026-01-14T23:00:00Z'),
        task(2, '2026-01-15T00:00:00Z', '2026-01-15T00:00:00Z'),
        task(3, '2026-04-15T00:00:00Z', '2026-04-15T00:00:00Z'),
        task(4, null, null),
      ],
    } as unknown as OfflineSnapshot
    offlineState.preferCache = true
    const page = await fetchTasks({ view: 'upcoming' }, undefined, false, {
      offlineTaskWindow: true,
    })
    expect(page.items.map((item) => item.id)).toEqual([2, 4])
    offlineState.snapshot = {
      ...offlineState.snapshot,
      taskWindow: { start: '2025-01-01T00:00:00Z', end: '2025-02-01T00:00:00Z' },
    }
    fetchMock.mockRejectedValue(new TypeError('offline'))
    await expect(
      fetchTasks({ view: 'upcoming' }, undefined, false, {
        offlineTaskWindow: true,
      }),
    ).rejects.toMatchObject({ code: 'network_error' })
  })

  it('旧快照没有任务窗口时不应报错或伪造数据', async () => {
    offlineState.snapshot = { ...snapshot, taskWindow: undefined } as unknown as OfflineSnapshot
    fetchMock.mockRejectedValue(new TypeError('offline'))
    await expect(
      fetchTasks({ view: 'all' }, undefined, false, { offlineTaskWindow: true }),
    ).rejects.toMatchObject({ code: 'network_error' })
  })

  it('不放宽显式范围、游标或已取消请求', async () => {
    fetchMock.mockRejectedValue(new TypeError('offline'))
    await expect(
      fetchTasks({ view: 'all', start: '2025-01-01T00:00:00Z' }, undefined, false, {
        offlineTaskWindow: true,
      }),
    ).rejects.toMatchObject({ code: 'network_error' })
    await expect(
      fetchTasks({ view: 'all', cursor: 'next' }, undefined, false, { offlineTaskWindow: true }),
    ).rejects.toMatchObject({ code: 'network_error' })
    const controller = new AbortController()
    controller.abort()
    await expect(
      fetchTasks({ view: 'all' }, controller.signal, false, { offlineTaskWindow: true }),
    ).rejects.toBeDefined()
  })
})
