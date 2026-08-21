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
  type TaskOccurrenceOut,
  type TaskOut,
} from '@/api/tasks'
import TaskList from '@/components/tasks/TaskList.vue'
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

  it('空分组但还有下一页时仍显示加载更多，点击会发出 loadMore', async () => {
    const wrapper = mount(TaskList, {
      props: { ...listProps, hasMore: true },
    })
    expect(wrapper.text()).toContain('还没有待办')
    expect(wrapper.text()).toContain('加载更多')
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

  it('勾选完成逾期待办会弹出带撤销的完成提示', async () => {
    fetchTasksMock.mockResolvedValue({ items: [task()], next_cursor: null })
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
    wrapper.unmount()
  })
})
