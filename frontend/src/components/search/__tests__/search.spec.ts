import { flushPromises, mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { fetchSearch } from '@/api/search'
import type { SearchHitOut } from '@/api/search'
import { fetchTags } from '@/api/tags'
import { hitTo } from '@/components/search/hitTo'
import SearchView from '@/views/app/SearchView.vue'
import { createQueryClient } from '@/lib/query'
import { appRoutes } from '@/router/app.routes'

vi.mock('@/api/search', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/search')>()
  return { ...actual, fetchSearch: vi.fn() }
})

vi.mock('@/api/tags', () => ({
  fetchTags: vi.fn(),
}))

const fetchSearchMock = vi.mocked(fetchSearch)
const fetchTagsMock = vi.mocked(fetchTags)

async function mountSearch(query: string) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [appRoutes],
  })
  await router.push({ name: 'app-search', query: { q: query } })
  await router.isReady()
  const queryClient = createQueryClient()
  const wrapper = mount(SearchView, {
    global: {
      plugins: [pinia, router, [VueQueryPlugin, { queryClient }]],
    },
  })
  await flushPromises()
  return wrapper
}

describe('SearchView no-results', () => {
  beforeEach(() => {
    fetchSearchMock.mockReset()
    fetchTagsMock.mockReset()
    fetchTagsMock.mockResolvedValue({ items: [], next_cursor: null })
    fetchSearchMock.mockResolvedValue({
      events: [],
      tasks: [],
      contacts: [],
      items: [],
      next_cursor: null,
    })
  })

  it('无结果时回显检索词并提示搜索语法', async () => {
    const wrapper = await mountSearch('unicorn-xyz')
    const text = wrapper.text()
    expect(text).toContain('unicorn-xyz')
    expect(text).toContain('没有与「unicorn-xyz」匹配的结果')
    expect(text).toContain('可用语法：#标签、before:、after:、is:done')
    expect(fetchSearchMock).toHaveBeenCalled()
    const query = fetchSearchMock.mock.calls[0]?.[0]
    expect(query?.q).toBe('unicorn-xyz')
    wrapper.unmount()
  })
})

function searchHit(overrides: Partial<SearchHitOut> & Pick<SearchHitOut, 'kind' | 'id'>): SearchHitOut {
  return {
    collection_id: 1,
    uid: 'uid',
    summary: 'Standup',
    snippet: null,
    score: 1,
    instance_start: null,
    extra: {},
    ...overrides,
  }
}

describe('hitTo', () => {
  it('emits calendar query.id for an event, keeping the instance_start day', () => {
    expect(
      hitTo(
        searchHit({
          kind: 'event',
          id: 42,
          instance_start: '2026-08-19T09:00:00+00:00',
        }),
      ),
    ).toEqual({
      name: 'app-calendar',
      query: { view: 'day', date: '2026-08-19', id: '42' },
    })
  })

  it('still emits query.id when the event has no instance_start', () => {
    expect(hitTo(searchHit({ kind: 'event', id: 7 }))).toEqual({
      name: 'app-calendar',
      query: { view: 'day', id: '7' },
    })
  })

  it('keeps task and contact deep links unchanged', () => {
    expect(hitTo(searchHit({ kind: 'task', id: 9 }))).toEqual({
      name: 'app-tasks',
      query: { id: '9' },
    })
    expect(hitTo(searchHit({ kind: 'contact', id: 3 }))).toEqual({
      name: 'app-contacts',
      params: { id: '3' },
    })
  })
})
