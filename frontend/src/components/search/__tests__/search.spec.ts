import { flushPromises, mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { fetchSearch, fetchSearchKinds } from '@/api/search'
import type { SearchHitOut } from '@/api/search'
import { fetchTags } from '@/api/tags'
import { hitTo, pluginHitTo } from '@/components/search/hitTo'
import {
  parseSearchQuery,
  priorityBandToMinMax,
  searchRangeIso,
  serializeSearchQuery,
} from '@/components/search/urlState'
import { resetHotkeysForTests } from '@/composables/useHotkeys'
import SearchView from '@/views/app/SearchView.vue'
import { createQueryClient } from '@/lib/query'
import { appRoutes } from '@/router/app.routes'

vi.mock('@/api/search', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/search')>()
  return { ...actual, fetchSearch: vi.fn(), fetchSearchKinds: vi.fn() }
})

vi.mock('@/api/tags', () => ({
  fetchTags: vi.fn(),
}))

const fetchSearchMock = vi.mocked(fetchSearch)
const fetchSearchKindsMock = vi.mocked(fetchSearchKinds)
const fetchTagsMock = vi.mocked(fetchTags)

type SearchMountQuery =
  | string
  | {
      q?: string
      kind?: string | string[]
      tag?: string | string[]
      after?: string
      before?: string
      status?: string
      priority?: string
    }

async function mountSearch(query: SearchMountQuery = {}) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [appRoutes],
  })
  const routeQuery = typeof query === 'string' ? { q: query } : query
  await router.push({ name: 'app-search', query: routeQuery })
  await router.isReady()
  const queryClient = createQueryClient()
  const wrapper = mount(SearchView, {
    attachTo: document.body,
    global: {
      plugins: [pinia, router, [VueQueryPlugin, { queryClient }]],
      stubs: { teleport: false },
    },
  })
  await flushPromises()
  return { wrapper, router }
}

const idleEmptyText = '输入关键词搜索事件、待办、联系人和工时'

describe('SearchView no-results', () => {
  beforeEach(() => {
    resetHotkeysForTests()
    fetchSearchKindsMock.mockReset()
    fetchSearchKindsMock.mockResolvedValue({
      kinds: ['event', 'task', 'contact', 'time_record'],
      plugin_kinds: [],
    })
    fetchSearchMock.mockReset()
    fetchTagsMock.mockReset()
    fetchTagsMock.mockResolvedValue({ items: [], next_cursor: null })
    fetchSearchMock.mockResolvedValue({
      events: [],
      tasks: [],
      contacts: [],
      time_records: [],
      items: [],
      next_cursor: null,
    })
  })

  it('无结果时回显检索词并提示搜索语法', async () => {
    const { wrapper } = await mountSearch('unicorn-xyz')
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

describe('SearchView kinds-only and idle', () => {
  beforeEach(() => {
    resetHotkeysForTests()
    fetchSearchKindsMock.mockReset()
    fetchSearchKindsMock.mockResolvedValue({
      kinds: ['event', 'task', 'contact', 'time_record'],
      plugin_kinds: [],
    })
    fetchSearchMock.mockReset()
    fetchTagsMock.mockReset()
    fetchTagsMock.mockResolvedValue({ items: [], next_cursor: null })
    fetchSearchMock.mockResolvedValue({
      events: [],
      tasks: [],
      contacts: [],
      time_records: [],
      items: [],
      next_cursor: null,
    })
  })

  it('只勾类型、无关键词时会请求搜索且不显示引导空态', async () => {
    const { wrapper } = await mountSearch({ kind: 'event' })
    expect(wrapper.text()).not.toContain(idleEmptyText)
    expect(fetchSearchMock).toHaveBeenCalled()
    const query = fetchSearchMock.mock.calls[0]?.[0]
    expect(query?.kinds).toEqual(expect.arrayContaining(['event']))
    expect(query?.q == null || query?.q === '').toBe(true)
    wrapper.unmount()
  })

  it('无关键词、无标签、无类型时显示引导空态且不请求', async () => {
    const { wrapper } = await mountSearch({})
    expect(wrapper.text()).toContain(idleEmptyText)
    expect(fetchSearchMock).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('引导空态主操作是按钮，点击后聚焦搜索框', async () => {
    const { wrapper } = await mountSearch({})
    const action = wrapper.findAll('button').find((btn) => btn.text() === '开始搜索')
    expect(action).toBeDefined()
    expect(action!.element.tagName).toBe('BUTTON')
    expect(wrapper.find('a').exists()).toBe(false)
    await action!.trigger('click')
    await flushPromises()
    const input = document.body.querySelector('input[type="search"]')
    expect(input).not.toBeNull()
    expect(document.activeElement).toBe(input)
    wrapper.unmount()
  })

  it('进入搜索页时搜索筛选弹层保持关闭', async () => {
    const { wrapper } = await mountSearch({})
    const trigger = wrapper.findAll('button').find((button) => button.text().includes('搜索与筛选'))
    expect(trigger).toBeDefined()
    expect(trigger!.attributes('aria-expanded')).toBe('false')
    expect(document.body.querySelector('input[type="search"]')).toBeNull()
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
    overlay: 'none',
    overlay_hidden: false,
    ...overrides,
  }
}

function emptySearch(overrides: Partial<{
  events: SearchHitOut[]
  tasks: SearchHitOut[]
  contacts: SearchHitOut[]
  time_records: SearchHitOut[]
}> = {}) {
  return {
    events: overrides.events ?? [],
    tasks: overrides.tasks ?? [],
    contacts: overrides.contacts ?? [],
    time_records: overrides.time_records ?? [],
    items: [
      ...(overrides.events ?? []),
      ...(overrides.tasks ?? []),
      ...(overrides.contacts ?? []),
      ...(overrides.time_records ?? []),
    ],
    next_cursor: null,
  }
}

describe('SearchView query transitions', () => {
  const standup = searchHit({ kind: 'event', id: 42, summary: 'Standup' })

  beforeEach(() => {
    resetHotkeysForTests()
    fetchSearchKindsMock.mockReset()
    fetchSearchKindsMock.mockResolvedValue({
      kinds: ['event', 'task', 'contact', 'time_record'],
      plugin_kinds: [],
    })
    fetchSearchMock.mockReset()
    fetchTagsMock.mockReset()
    fetchTagsMock.mockResolvedValue({ items: [], next_cursor: null })
  })

  it('换检索词时显示骨架而不是上一轮结果，且不禁点', async () => {
    fetchSearchMock.mockResolvedValueOnce(emptySearch({ events: [standup] }))
    fetchSearchMock.mockImplementation(() => new Promise(() => {}))

    const { wrapper, router } = await mountSearch('alpha')
    expect(wrapper.text()).toContain('Standup')

    await router.replace({ name: 'app-search', query: { q: 'beta' } })
    await flushPromises()

    expect(wrapper.text()).not.toContain('Standup')
    expect(wrapper.find('[aria-label="加载中"]').exists()).toBe(true)
    expect(wrapper.find('.pointer-events-none').exists()).toBe(false)
    wrapper.unmount()
  })

  it('只改类型筛选时保留上一轮结果并就地淡化', async () => {
    fetchSearchMock.mockResolvedValueOnce(emptySearch({ events: [standup] }))
    fetchSearchMock.mockImplementation(() => new Promise(() => {}))

    const { wrapper, router } = await mountSearch('alpha')
    expect(wrapper.text()).toContain('Standup')

    await router.replace({ name: 'app-search', query: { q: 'alpha', kind: 'event' } })
    await flushPromises()

    expect(wrapper.text()).toContain('Standup')
    expect(wrapper.find('.pointer-events-none').exists()).toBe(true)
    wrapper.unmount()
  })
})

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

  it('routes time records to the time view on the started day', () => {
    expect(
      hitTo(
        searchHit({
          kind: 'time_record',
          id: 5,
          instance_start: '2026-08-19T16:30:00.000Z',
        }),
        'Asia/Shanghai',
      ),
    ).toEqual({
      name: 'app-time',
      query: { date: '2026-08-20', id: '5' },
    })
  })

  it('formats a timed UTC evening instance onto the next civil day in Asia/Shanghai', () => {
    expect(
      hitTo(
        searchHit({
          kind: 'event',
          id: 42,
          instance_start: '2026-08-19T16:30:00.000Z',
        }),
        'Asia/Shanghai',
      ),
    ).toEqual({
      name: 'app-calendar',
      query: { view: 'day', date: '2026-08-20', id: '42' },
    })
  })

  it('keeps an all-day DATE on that calendar day in America/Los_Angeles', () => {
    expect(
      hitTo(
        searchHit({
          kind: 'event',
          id: 42,
          instance_start: '2026-08-20',
        }),
        'America/Los_Angeles',
      ),
    ).toEqual({
      name: 'app-calendar',
      query: { view: 'day', date: '2026-08-20', id: '42' },
    })
  })
})

describe('pluginHitTo', () => {
  it('uses an in-app href when present', () => {
    expect(
      pluginHitTo({
        plugin_id: 'example',
        kind: 'plugin_example_ping',
        id: 'ping',
        title: 'Example ping',
        href: '/app/settings/plugins/example',
        score: 1,
      }),
    ).toBe('/app/settings/plugins/example')
  })

  it('falls back to the plugin user settings page', () => {
    expect(
      pluginHitTo({
        plugin_id: 'example',
        kind: 'plugin_example_ping',
        id: 'ping',
        title: 'Example ping',
        score: 1,
      }),
    ).toEqual({ name: 'app-plugin-settings-detail', params: { id: 'example' } })
  })

  it('rejects protocol-relative hrefs', () => {
    expect(
      pluginHitTo({
        plugin_id: 'example',
        kind: 'plugin_example_ping',
        id: 'ping',
        title: 'Example ping',
        href: '//evil.example/phish',
        score: 1,
      }),
    ).toEqual({ name: 'app-plugin-settings-detail', params: { id: 'example' } })
  })
})

describe('search urlState extra filters', () => {
  it('parses and serializes after/before/status/priority', () => {
    const parsed = parseSearchQuery({
      after: '2026-08-20',
      before: '2026-08-22',
      status: 'done',
      priority: 'eq:high',
    })
    expect(parsed).toMatchObject({
      after: '2026-08-20',
      before: '2026-08-22',
      status: 'done',
      priorityOp: 'eq',
      priorityBand: 'high',
    })
    expect(serializeSearchQuery(parsed)).toEqual({
      after: '2026-08-20',
      before: '2026-08-22',
      status: 'done',
      priority: 'eq:high',
    })
    expect(serializeSearchQuery({ ...parsed, statuses: ['todo', 'done'] })).toEqual({
      after: '2026-08-20',
      before: '2026-08-22',
      statuses: ['todo', 'done'],
      priority: 'eq:high',
    })
    expect(serializeSearchQuery(parseSearchQuery({ priority: 'high...low' }))).toEqual({
      priority: 'high...low',
    })
  })

  it('maps priority bands to iCal min/max', () => {
    expect(priorityBandToMinMax('eq', 'high')).toEqual({ priority_min: 1, priority_max: 4 })
    expect(priorityBandToMinMax('eq', 'none')).toEqual({ priority_min: 0, priority_max: 0 })
    expect(priorityBandToMinMax('gt', 'medium')).toEqual({ priority_min: 1, priority_max: 4 })
    expect(priorityBandToMinMax('gt', 'high')).toEqual({ priority_min: 1, priority_max: 0 })
    expect(priorityBandToMinMax('lt', 'medium')).toEqual({ priority_min: 6, priority_max: 9 })
    expect(priorityBandToMinMax('range', 'high', 'low')).toEqual({
      priority_min: 1,
      priority_max: 9,
    })
    expect(priorityBandToMinMax('eq', '')).toBeNull()
  })

  it('maps from/to dates to inclusive civil-day bounds', () => {
    expect(searchRangeIso('2026-08-20', '', 'UTC')).toEqual({
      start: '2026-08-20T00:00:00.000Z',
    })
    expect(searchRangeIso('', '2026-08-20', 'UTC')).toEqual({
      end: '2026-08-21T00:00:00.000Z',
    })
    expect(searchRangeIso('2026-08-20', '2026-08-22', 'Asia/Shanghai')).toEqual({
      start: '2026-08-19T16:00:00.000Z',
      end: '2026-08-22T16:00:00.000Z',
    })
  })
})

describe('SearchView date-only criteria', () => {
  beforeEach(() => {
    resetHotkeysForTests()
    fetchSearchKindsMock.mockReset()
    fetchSearchKindsMock.mockResolvedValue({
      kinds: ['event', 'task', 'contact', 'time_record'],
      plugin_kinds: [],
    })
    fetchSearchMock.mockReset()
    fetchTagsMock.mockReset()
    fetchTagsMock.mockResolvedValue({ items: [], next_cursor: null })
    fetchSearchMock.mockResolvedValue({
      events: [],
      tasks: [],
      contacts: [],
      time_records: [],
      items: [],
      next_cursor: null,
    })
  })

  it('only after date still requests search', async () => {
    const { wrapper } = await mountSearch({ after: '2026-08-20' })
    expect(wrapper.text()).not.toContain(idleEmptyText)
    expect(fetchSearchMock).toHaveBeenCalled()
    const query = fetchSearchMock.mock.calls[0]?.[0]
    expect(query?.start).toBe('2026-08-20T00:00:00.000Z')
    wrapper.unmount()
  })
})
