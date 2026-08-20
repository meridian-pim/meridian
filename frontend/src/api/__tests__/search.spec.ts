import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { fetchSearch } from '@/api/search'

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

describe('search API filters', () => {
  const fetchMock = vi.fn()

  beforeEach(() => {
    fetchMock.mockReset()
    vi.stubGlobal('fetch', fetchMock)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('kinds 与 tags_any 展开成重复键', async () => {
    fetchMock.mockResolvedValue(
      jsonResponse({ events: [], tasks: [], contacts: [], items: [], next_cursor: null }),
    )

    await fetchSearch({ q: 'hello', kinds: ['event', 'task'], tags_any: ['work', 'home'] })

    const url = new URL(String(fetchMock.mock.calls[0]?.[0]), 'http://localhost')
    expect(url.searchParams.getAll('kinds')).toEqual(['event', 'task'])
    expect(url.searchParams.getAll('tags_any')).toEqual(['work', 'home'])
    expect(url.searchParams.get('q')).toBe('hello')
    expect(url.searchParams.get('kinds')).not.toBe('event,task')
  })
})
