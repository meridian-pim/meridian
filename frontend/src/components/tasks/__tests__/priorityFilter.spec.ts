import { flushPromises, mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { fetchCalendars, type Collection } from '@/api/collections'
import { fetchTags } from '@/api/tags'
import { fetchTasks, type TaskOccurrenceOut } from '@/api/tasks'
import TaskFilters from '@/components/tasks/TaskFilters.vue'
import TaskList from '@/components/tasks/TaskList.vue'
import { TooltipProvider } from '@/components/ui/tooltip'
import { createQueryClient } from '@/lib/query'
import { appRoutes } from '@/router/app.routes'
import { useCalendarFilterStore } from '@/stores/calendarFilter'
import TasksView from '@/views/app/TasksView.vue'

vi.mock('@/api/tasks', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/tasks')>()
  return { ...actual, fetchTasks: vi.fn() }
})

vi.mock('@/api/collections', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/collections')>()
  return { ...actual, fetchCalendars: vi.fn() }
})

vi.mock('@/api/tags', () => ({
  fetchTags: vi.fn(),
}))


vi.mock('@/api/taskSortPresets', () => ({
  fetchTaskSortPresets: vi.fn().mockResolvedValue({ items: [], next_cursor: null }),
  createTaskSortPreset: vi.fn(),
  patchTaskSortPreset: vi.fn(),
  deleteTaskSortPreset: vi.fn(),
}))

const fetchTasksMock = vi.mocked(fetchTasks)
const fetchCalendarsMock = vi.mocked(fetchCalendars)
const fetchTagsMock = vi.mocked(fetchTags)

function bodyButton(label: string): HTMLButtonElement | undefined {
  return [...document.body.querySelectorAll<HTMLButtonElement>('button')].find(
    (button) => (button.textContent ?? '').replace(/\s+/g, ' ').trim() === label,
  )
}

async function openFilters(wrapper: ReturnType<typeof mount>): Promise<void> {
  const trigger = wrapper.find('button[aria-label="筛选"]')
  await trigger.trigger('click')
  await flushPromises()
}

function task(overrides: Partial<TaskOccurrenceOut> = {}): TaskOccurrenceOut {
  return {
    id: 1,
    uid: 'u',
    collection_id: 1,
    recurrence_id: null,
    instance_start: '2026-08-19T00:00:00+00:00',
    instance_end: '2026-08-20T00:00:00+00:00',
    summary: 'Item',
    status: 'NEEDS-ACTION',
    tags: [],
    etag: '"e"',
    location: null,
    time_type: 'date',
    is_all_day: true,
    tzid: null,
    is_recurring: false,
    has_alarms: false,
    due: '2026-08-19T00:00:00+00:00',
    priority: null,
    percent_complete: 0,
    collection_name: 'Cal',
    collection_color: null,
    undated: false,
    overlay: 'none',
    overlay_hidden: false,
    ...overrides,
  }
}

describe('task priority filter', () => {
  beforeEach(() => {
    fetchTasksMock.mockReset()
    fetchCalendarsMock.mockReset()
    fetchTagsMock.mockReset()
    fetchCalendarsMock.mockResolvedValue({ items: [], next_cursor: null })
    fetchTagsMock.mockResolvedValue({ items: [], next_cursor: null })
    fetchTasksMock.mockResolvedValue({ items: [], next_cursor: null })
  })

  afterEach(() => {
    document.body.innerHTML = ''
  })

  it('触发器把「未设置」显示成已选档位，和「全部优先级」不是同一句话', async () => {
    const pinia = createPinia()
    setActivePinia(pinia)
    const queryClient = createQueryClient()
    queryClient.setDefaultOptions({ queries: { retry: false } })

    const empty = mount(TaskFilters, {
      props: { view: 'all', calendarIds: [], tags: [], priorities: [], overdue: false },
      attachTo: document.body,
      global: {
        plugins: [pinia, [VueQueryPlugin, { queryClient }]],
        stubs: { teleport: false },
      },
    })
    await openFilters(empty)
    expect(bodyButton('全部优先级')).toBeDefined()
    expect(document.body.textContent).not.toContain('未设置')
    expect(bodyButton('清除')).toBeDefined()
    empty.unmount()

    const unset = mount(TaskFilters, {
      props: { view: 'all', calendarIds: [], tags: [], priorities: ['none'], overdue: false },
      attachTo: document.body,
      global: {
        plugins: [pinia, [VueQueryPlugin, { queryClient }]],
        stubs: { teleport: false },
      },
    })
    await openFilters(unset)
    expect(bodyButton('未设置')).toBeDefined()
    expect(bodyButton('全部优先级')).toBeUndefined()
    expect(bodyButton('清除')).toBeDefined()
    unset.unmount()

    const completed = mount(TaskFilters, {
      props: { view: 'completed', calendarIds: [], tags: [], priorities: [], overdue: false },
      attachTo: document.body,
      global: {
        plugins: [pinia, [VueQueryPlugin, { queryClient }]],
        stubs: { teleport: false },
      },
    })
    await openFilters(completed)
    expect(document.body.textContent).not.toContain('只看逾期')
    completed.unmount()
  })

  it('筛选到零结果用 filtered 空状态，不是「还没有待办」', () => {
    const filtered = mount(TaskList, {
      props: {
        items: [],
        view: 'all',
        pending: false,
        refreshing: false,
        errorMessage: null,
        readonlyIds: new Set<number>(),
        collectionsById: new Map(),
        overdueFilter: false,
        hasActiveFilters: true,
        hasMore: false,
        loadingMore: false,
      },
    })
    expect(filtered.text()).toContain('没有符合筛选条件的待办')
    expect(filtered.text()).not.toContain('还没有待办')
    filtered.unmount()

    const none = mount(TaskList, {
      props: {
        items: [],
        view: 'all',
        pending: false,
        refreshing: false,
        errorMessage: null,
        readonlyIds: new Set<number>(),
        collectionsById: new Map(),
        overdueFilter: false,
        hasActiveFilters: false,
        hasMore: false,
        loadingMore: false,
      },
    })
    expect(none.text()).toContain('还没有待办')
    expect(none.text()).not.toContain('没有符合筛选条件的待办')
    none.unmount()
  })

  it('把档位交给 GET /tasks，不在取回后再按优先级丢掉行', async () => {
    fetchTasksMock.mockResolvedValue({
      items: [
        task({ id: 1, summary: 'High one', priority: 1 }),
        task({ id: 2, summary: 'Medium still rendered', priority: 5 }),
      ],
      next_cursor: null,
    })

    const pinia = createPinia()
    setActivePinia(pinia)
    const router = createRouter({ history: createMemoryHistory(), routes: [appRoutes] })
    await router.push({
      name: 'app-tasks',
      query: { view: 'all', calendar: '3', tag: 'work', priority: ['high', 'none'] },
    })
    await router.isReady()
    const queryClient = createQueryClient()
    queryClient.setDefaultOptions({ queries: { retry: false } })
    const wrapper = mount(
      {
        components: { TasksView, TooltipProvider },
        template: '<TooltipProvider><TasksView /></TooltipProvider>',
      },
      { global: { plugins: [pinia, router, [VueQueryPlugin, { queryClient }]] } },
    )
    await flushPromises()

    expect(fetchTasksMock).toHaveBeenCalled()
    const query = fetchTasksMock.mock.calls[0]?.[0]
    expect(query?.view).toBe('all')
    expect(query?.priority).toEqual(['high', 'none'])
    expect(query?.calendars).toEqual([3])
    expect(query?.tags_any).toEqual(['work'])
    expect(query).not.toHaveProperty('filter')

    const text = wrapper.text()
    expect(text).toContain('High one')
    expect(text).toContain('Medium still rendered')
    wrapper.unmount()
  })

  it('侧栏关掉日历后 GET /tasks 只带仍可见的待办日历', async () => {
    const calendar = (over: Partial<Collection> = {}): Collection => ({
      id: 1,
      type: 'calendar',
      slug: 'a',
      name: 'A',
      description: null,
      color: null,
      display_order: 0,
      source_type: 'local',
      supported_components: ['VEVENT', 'VTODO'],
      calendar_timezone: null,
      writable: true,
      etag: null,
      sync_seq: 1,
      dav_url: '/dav/calendars/u/a/',
      compat_url: '/caldav/u/a/',
      resource_count: 0,
      ...over,
    })
    fetchCalendarsMock.mockResolvedValue({
      items: [calendar(), calendar({ id: 2, slug: 'b', name: 'B' })],
      next_cursor: null,
    })
    const pinia = createPinia()
    setActivePinia(pinia)
    useCalendarFilterStore().setVisible(1, false)
    const router = createRouter({ history: createMemoryHistory(), routes: [appRoutes] })
    await router.push({ name: 'app-tasks', query: { view: 'all' } })
    await router.isReady()
    const queryClient = createQueryClient()
    queryClient.setDefaultOptions({ queries: { retry: false } })
    const wrapper = mount(
      {
        components: { TasksView, TooltipProvider },
        template: '<TooltipProvider><TasksView /></TooltipProvider>',
      },
      { global: { plugins: [pinia, router, [VueQueryPlugin, { queryClient }]] } },
    )
    await vi.waitFor(() => {
      const query = fetchTasksMock.mock.calls.map((item) => item[0]).find((item) => item?.calendars)
      expect(query?.calendars).toEqual([2])
    })
    wrapper.unmount()
  })
})
