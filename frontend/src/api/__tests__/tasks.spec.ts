import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { fetchTasks } from '@/api/tasks'

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

describe('tasks API filters', () => {
  const fetchMock = vi.fn()

  beforeEach(() => {
    fetchMock.mockReset()
    vi.stubGlobal('fetch', fetchMock)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('多日历 + 多标签展开成重复键，不是逗号分隔', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ items: [], next_cursor: null }))

    await fetchTasks({
      view: 'all',
      calendars: [3, 7],
      tags_any: ['work', 'home'],
    })

    const url = new URL(String(fetchMock.mock.calls[0]?.[0]), 'http://localhost')
    expect(url.searchParams.getAll('calendars')).toEqual(['3', '7'])
    expect(url.searchParams.getAll('tags_any')).toEqual(['work', 'home'])
    expect(url.searchParams.get('view')).toBe('all')
    expect(url.searchParams.get('calendars')).not.toBe('3,7')
  })

  it('多优先级档位展开成重复键，none 作为档位发出', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ items: [], next_cursor: null }))

    await fetchTasks({
      view: 'all',
      priority: ['high', 'none'],
    })

    const url = new URL(String(fetchMock.mock.calls[0]?.[0]), 'http://localhost')
    expect(url.searchParams.getAll('priority')).toEqual(['high', 'none'])
    expect(url.searchParams.get('view')).toBe('all')
    expect(url.searchParams.get('priority')).not.toBe('high,none')
  })

  it('空 priority 数组不发该参数', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ items: [], next_cursor: null }))

    await fetchTasks({ view: 'all', priority: [] })

    const url = new URL(String(fetchMock.mock.calls[0]?.[0]), 'http://localhost')
    expect(url.searchParams.has('priority')).toBe(false)
    expect(url.searchParams.get('view')).toBe('all')
  })
})
