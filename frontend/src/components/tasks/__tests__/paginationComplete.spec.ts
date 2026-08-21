import { flushPromises, mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { fetchCalendars, type Collection } from '@/api/collections'
import { fetchTags } from '@/api/tags'
import {
  completeTask,
  createTask,
  fetchTask,
  fetchTasks,
  patchTask,
  type TaskOccurrenceOut,
  type TaskOut,
} from '@/api/tasks'
import TaskList from '@/components/tasks/TaskList.vue'
import { todayKey } from '@/components/tasks/dates'
import { ALL_FUTURE_DAYS } from '@/components/tasks/grouping'
import { addDaysYmd } from '@/lib/datetime'
import { createQueryClient } from '@/lib/query'
import { appRoutes } from '@/router/app.routes'
import TasksView from '@/views/app/TasksView.vue'

const { toastSuccess, toastUndo } = vi.hoisted(() => ({
  toastSuccess: vi.fn(),
  toastUndo: vi.fn(),
}))

vi.mock('@/api/tasks', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/tasks')>()
  return {
    ...actual,
    fetchTasks: vi.fn(),
    createTask: vi.fn(),
    completeTask: vi.fn(),
    patchTask: vi.fn(),
    fetchTask: vi.fn(),
  }
})

vi.mock('@/api/collections', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/collections')>()
  return { ...actual, fetchCalendars: vi.fn() }
})

vi.mock('@/api/tags', () => ({
  fetchTags: vi.fn(),
}))

vi.mock('@/composables/useToast', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/composables/useToast')>()
  return {
    ...actual,
    useToast: () => ({
      success: toastSuccess,
      error: vi.fn(),
      warning: vi.fn(),
      info: vi.fn(),
      conflict: vi.fn(),
      undo: toastUndo,
    }),
  }
})

const fetchTasksMock = vi.mocked(fetchTasks)
const fetchCalendarsMock = vi.mocked(fetchCalendars)
const fetchTagsMock = vi.mocked(fetchTags)
const createTaskMock = vi.mocked(createTask)
const completeTaskMock = vi.mocked(completeTask)
const patchTaskMock = vi.mocked(patchTask)
const fetchTaskMock = vi.mocked(fetchTask)

function task(overrides: Partial<TaskOccurrenceOut> = {}): TaskOccurrenceOut {
  return {
    id: 1,
    uid: 'u',
    collection_id: 1,
    recurrence_id: null,
    instance_start: '2026-08-01T00:00:00+00:00',
    instance_end: '2026-08-02T00:00:00+00:00',
    summary: 'Late homework',
    status: 'NEEDS-ACTION',
    tags: [],
    etag: '"e"',
    location: null,
    time_type: 'date',
    is_all_day: true,
    tzid: null,
    is_recurring: false,
    has_alarms: false,
    due: '2026-08-01T00:00:00+00:00',
    priority: null,
    percent_complete: 0,
    collection_name: 'Cal',
    collection_color: null,
    undated: false,
    ...overrides,
  }
}

function calendar(overrides: Partial<Collection> = {}): Collection {
  return {
    id: 1,
    type: 'calendar',
    slug: 'personal',
    name: 'Personal',
    description: null,
    color: null,
    display_order: 0,
    source_type: 'local',
    supported_components: ['VTODO'],
    calendar_timezone: 'Asia/Shanghai',
    writable: true,
    etag: '"c"',
    sync_seq: 1,
    dav_url: '/dav/calendars/u/personal/',
    compat_url: '/caldav/u/personal/',
    resource_count: 0,
    ...overrides,
  }
}

function sampleTaskOut(overrides: Partial<TaskOut> = {}): TaskOut {
  return {
    id: 42,
    href: '/tasks/42',
    etag: '"n"',
    uid: 'uid-42',
    collection_id: 1,
    component_type: 'VTODO',
    summary: 'Inbox item',
    description: null,
    location: null,
    status: 'NEEDS-ACTION',
    classification: null,
    categories: [],
    rrule: null,
    time_type: 'date',
    tzid: null,
    dtstart: null,
    dtend: null,
    tags: [],
    is_recurring: false,
    undated: true,
    due: null,
    percent_complete: 0,
    completed: null,
    priority: null,
    reminder_minutes: null,
    alarm_complexity: 'none',
    raw_data: 'BEGIN:VTODO',
    ...overrides,
  }
}

const listProps = {
  items: [] as TaskOccurrenceOut[],
  view: 'all' as const,
  pending: false,
  refreshing: false,
  errorMessage: null,
  readonlyIds: new Set<number>(),
  overdueFilter: false,
  hasActiveFilters: false,
  loadingMore: false,
}

async function mountTasksView(query: Record<string, string>) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const router = createRouter({ history: createMemoryHistory(), routes: [appRoutes] })
  await router.push({ name: 'app-tasks', query })
  await router.isReady()
  const queryClient = createQueryClient()
  queryClient.setDefaultOptions({ queries: { retry: false }, mutations: { retry: false } })
  const wrapper = mount(TasksView, {
    global: { plugins: [pinia, router, [VueQueryPlugin, { queryClient }]] },
  })
  await flushPromises()
  return { wrapper, router }
}

describe('task list pagination / complete / create visibility', () => {
  beforeEach(() => {
    fetchTasksMock.mockReset()
    fetchCalendarsMock.mockReset()
    fetchTagsMock.mockReset()
    createTaskMock.mockReset()
    completeTaskMock.mockReset()
    patchTaskMock.mockReset()
    fetchTaskMock.mockReset()
    toastSuccess.mockReset()
    toastUndo.mockReset()
    fetchCalendarsMock.mockResolvedValue({ items: [calendar()], next_cursor: null })
    fetchTagsMock.mockResolvedValue({ items: [], next_cursor: null })
    fetchTasksMock.mockResolvedValue({ items: [], next_cursor: null })
    createTaskMock.mockResolvedValue({
      id: 42,
      href: '/tasks/42',
      etag: '"n"',
      uid: 'uid-42',
      collection_id: 1,
    })
    completeTaskMock.mockResolvedValue({
      id: 1,
      href: '/tasks/1',
      etag: '"n"',
      uid: 'u',
      collection_id: 1,
    })
    fetchTaskMock.mockResolvedValue(sampleTaskOut())
  })

  it('空分组但还有下一页时不显示假空文案，仍显示加载更多', async () => {
    const wrapper = mount(TaskList, {
      props: { ...listProps, hasMore: true },
    })
    expect(wrapper.text()).not.toContain('还没有待办')
    expect(wrapper.text()).toContain('加载更多')
    expect(wrapper.get('[aria-busy="true"]').attributes('aria-label')).toBe('加载中')
    const loadMore = wrapper.findAll('button').find((btn) => btn.text().includes('加载更多'))
    expect(loadMore).toBeTruthy()
    const before = wrapper.emitted('loadMore')?.length ?? 0
    await loadMore?.trigger('click')
    expect(wrapper.emitted('loadMore')?.length).toBe(before + 1)
    wrapper.unmount()
  })

  it('空分组且 hasMore 时自动发出 loadMore', async () => {
    const wrapper = mount(TaskList, {
      props: { ...listProps, hasMore: true },
    })
    await flushPromises()
    expect(wrapper.emitted('loadMore')?.length).toBeGreaterThanOrEqual(1)
    wrapper.unmount()
  })

  it('没有下一页的空列表才显示空态文案', () => {
    const wrapper = mount(TaskList, {
      props: { ...listProps, hasMore: false },
    })
    expect(wrapper.text()).toContain('还没有待办')
    expect(wrapper.text()).not.toContain('加载更多')
    wrapper.unmount()
  })

  it('今天空态说明含逾期与未设日期', () => {
    const wrapper = mount(TaskList, {
      props: { ...listProps, view: 'today', hasMore: false },
    })
    expect(wrapper.text()).toContain('今天没有到期、逾期或未设日期的待办')
    wrapper.unmount()
  })

  it('今天视图请求不带 start / end', async () => {
    const { wrapper } = await mountTasksView({ view: 'today' })
    expect(fetchTasksMock).toHaveBeenCalled()
    const query = fetchTasksMock.mock.calls[0]?.[0]
    expect(query?.view).toBe('today')
    expect(query).not.toHaveProperty('start')
    expect(query).not.toHaveProperty('end')
    wrapper.unmount()
  })

  it('在将至添加无日期待办后切到今天并打开该条', async () => {
    const { wrapper, router } = await mountTasksView({ view: 'upcoming' })
    await wrapper.get('input[aria-label="添加待办"]').setValue('Inbox item')
    await wrapper.get('form').trigger('submit')
    await flushPromises()

    expect(createTaskMock).toHaveBeenCalled()
    expect(createTaskMock.mock.calls[0]?.[0]).not.toHaveProperty('due')
    expect(toastSuccess).toHaveBeenCalledWith('已添加待办')
    expect(router.currentRoute.value.query.view).toBe('today')
    expect(router.currentRoute.value.query.id).toBe('42')
    wrapper.unmount()
  })

  it('在今天添加无日期待办后留在今天，不因看不见而跳走', async () => {
    const { wrapper, router } = await mountTasksView({ view: 'today' })
    await wrapper.get('input[aria-label="添加待办"]').setValue('Inbox item')
    await wrapper.get('form').trigger('submit')
    await flushPromises()

    expect(createTaskMock).toHaveBeenCalled()
    expect(toastSuccess).toHaveBeenCalledWith('已添加待办')
    expect(router.currentRoute.value.query.view).toBe('today')
    expect(router.currentRoute.value.query.id).toBeUndefined()
    wrapper.unmount()
  })

  it('在今天添加远期截止后切到全部并打开该条', async () => {
    const due = addDaysYmd(todayKey(), 400)
    const { wrapper, router } = await mountTasksView({ view: 'today' })
    await wrapper.get('input[aria-label="添加待办"]').setValue('Far future')
    await wrapper.get('input[type="date"]').setValue(due)
    await wrapper.get('form').trigger('submit')
    await flushPromises()

    expect(createTaskMock.mock.calls[0]?.[0]).toMatchObject({
      due,
      time_type: 'date',
    })
    expect(router.currentRoute.value.query.view).toBe('all')
    expect(router.currentRoute.value.query.id).toBe('42')
    wrapper.unmount()
  })

  it('在全部添加超出窗口的远期截止时仍打开该条，不只 toast', async () => {
    const due = addDaysYmd(todayKey(), ALL_FUTURE_DAYS + 40)
    const { wrapper, router } = await mountTasksView({ view: 'all' })
    await wrapper.get('input[aria-label="添加待办"]').setValue('Too far')
    await wrapper.get('input[type="date"]').setValue(due)
    await wrapper.get('form').trigger('submit')
    await flushPromises()

    expect(createTaskMock.mock.calls[0]?.[0]).toMatchObject({ due })
    expect(toastSuccess).toHaveBeenCalledWith('已添加待办')
    expect(router.currentRoute.value.query.view).toBe('all')
    expect(router.currentRoute.value.query.id).toBe('42')
    wrapper.unmount()
  })

  it('勾选完成逾期待办会弹出带撤销的完成提示，撤销会标回未完成', async () => {
    fetchTasksMock.mockResolvedValue({ items: [task()], next_cursor: null })
    patchTaskMock.mockResolvedValue({
      id: 1,
      href: '/tasks/1',
      etag: '"n2"',
      uid: 'u',
      collection_id: 1,
    })
    const { wrapper } = await mountTasksView({ view: 'today' })
    expect(wrapper.text()).toContain('Late homework')
    await wrapper.get('[data-overdue="true"] [role="checkbox"]').trigger('click')
    await flushPromises()
    expect(completeTaskMock).toHaveBeenCalled()
    expect(toastUndo).toHaveBeenCalledWith(
      '已完成',
      expect.objectContaining({
        label: '撤销',
        onClick: expect.any(Function),
      }),
    )
    const undo = toastUndo.mock.calls[0]?.[1] as { onClick: () => void }
    undo.onClick()
    await flushPromises()
    expect(patchTaskMock).toHaveBeenCalledWith(
      1,
      expect.objectContaining({
        status: 'NEEDS-ACTION',
        percent_complete: 0,
        completed: null,
      }),
      '"e"',
    )
    wrapper.unmount()
  })
})
