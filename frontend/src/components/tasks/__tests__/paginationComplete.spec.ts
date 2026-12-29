import { flushPromises, mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { fetchCalendars, type Collection } from '@/api/collections'
import { fetchTags } from '@/api/tags'
import {
  completeTask,
  fetchTasks,
  patchTask,
  type TaskOccurrenceOut,
} from '@/api/tasks'
import TaskList from '@/components/tasks/TaskList.vue'
import { TooltipProvider } from '@/components/ui/tooltip'
import { createQueryClient } from '@/lib/query'
import { appRoutes } from '@/router/app.routes'
import TasksView from '@/views/app/TasksView.vue'

const { toastUndo } = vi.hoisted(() => ({
  toastUndo: vi.fn(),
}))

vi.mock('@/api/tasks', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/tasks')>()
  return {
    ...actual,
    fetchTasks: vi.fn(),
    completeTask: vi.fn(),
    patchTask: vi.fn(),
  }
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

vi.mock('@/composables/useToast', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/composables/useToast')>()
  return {
    ...actual,
    useToast: () => ({
      success: vi.fn(),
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
const completeTaskMock = vi.mocked(completeTask)
const patchTaskMock = vi.mocked(patchTask)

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
    overlay: 'none',
    overlay_hidden: false,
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

const listProps = {
  items: [] as TaskOccurrenceOut[],
  view: 'all' as const,
  pending: false,
  refreshing: false,
  errorMessage: null,
  readonlyIds: new Set<number>(),
  collectionsById: new Map(),
  overdueFilter: false,
  hasActiveFilters: false,
  hasMore: false,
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
  const wrapper = mount(
    {
      components: { TasksView, TooltipProvider },
      template: '<TooltipProvider><TasksView /></TooltipProvider>',
    },
    { global: { plugins: [pinia, router, [VueQueryPlugin, { queryClient }]] } },
  )
  await flushPromises()
  return { wrapper, router }
}

describe('task list pagination / complete', () => {
  beforeEach(() => {
    fetchTasksMock.mockReset()
    fetchCalendarsMock.mockReset()
    fetchTagsMock.mockReset()
    completeTaskMock.mockReset()
    patchTaskMock.mockReset()
    toastUndo.mockReset()
    fetchCalendarsMock.mockResolvedValue({ items: [calendar()], next_cursor: null })
    fetchTagsMock.mockResolvedValue({ items: [], next_cursor: null })
    fetchTasksMock.mockResolvedValue({ items: [], next_cursor: null })
    completeTaskMock.mockResolvedValue({
      id: 1,
      href: '/tasks/1',
      etag: '"n"',
      uid: 'u',
      collection_id: 1,
    })
  })

  it('空分组但还有下一页时不显示假空文案，仍显示加载更多', async () => {
    const wrapper = mount(TaskList, {
      props: { ...listProps, hasMore: true },
      global: { plugins: [createPinia(), [VueQueryPlugin, { queryClient: createQueryClient() }]] },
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
      global: { plugins: [createPinia(), [VueQueryPlugin, { queryClient: createQueryClient() }]] },
    })
    await flushPromises()
    expect(wrapper.emitted('loadMore')?.length).toBeGreaterThanOrEqual(1)
    wrapper.unmount()
  })

  it('没有下一页的空列表才显示空态文案', () => {
    const wrapper = mount(TaskList, {
      props: { ...listProps, hasMore: false },
      global: { plugins: [createPinia(), [VueQueryPlugin, { queryClient: createQueryClient() }]] },
    })
    expect(wrapper.text()).toContain('还没有待办')
    expect(wrapper.text()).not.toContain('加载更多')
    wrapper.unmount()
  })

  it('今天空态说明含逾期与未设日期', () => {
    const wrapper = mount(TaskList, {
      props: { ...listProps, view: 'today', hasMore: false },
      global: { plugins: [createPinia(), [VueQueryPlugin, { queryClient: createQueryClient() }]] },
    })
    expect(wrapper.text()).toContain('今天没有到期、逾期或未设日期的待办')
    wrapper.unmount()
  })

  it('全部视图不把折叠占位、加载失败或未取完的完成项显示为总数', async () => {
    const wrapper = mount(TaskList, {
      props: { ...listProps, view: 'all', items: [task()] },
      global: { plugins: [createPinia(), [VueQueryPlugin, { queryClient: createQueryClient() }]] },
    })
    const completed = () => wrapper.findAll('button').find((b) => b.text().startsWith('已完成'))
    expect(completed()?.text()).toBe('已完成')
    expect(wrapper.emitted('completedToggled')).toBeUndefined()
    await completed()?.trigger('click')
    await wrapper.setProps({ completedPending: true })
    expect(completed()?.text()).toBe('已完成')
    await wrapper.setProps({ completedPending: false, completedErrorMessage: '未加载' })
    expect(completed()?.text()).toBe('已完成')
    await wrapper.setProps({
      completedErrorMessage: null,
      items: [
        task(),
        task({ id: 2, summary: '检查回归', status: 'COMPLETED', percent_complete: 100 }),
      ],
      completedHasMore: true,
    })
    expect(completed()?.text()).toBe('已完成')
    await wrapper.setProps({ completedHasMore: false, completedLoaded: true })
    expect(completed()?.text()).toBe('已完成1')
    await wrapper.setProps({ items: [task()] })
    expect(completed()?.text()).toBe('已完成0')
    wrapper.unmount()
  })

  it('已完成分组保持折叠，展开时才请求完成项', async () => {
    const wrapper = mount(TaskList, {
      props: { ...listProps, items: [task({ status: 'COMPLETED', percent_complete: 100 })] },
      global: { plugins: [createPinia(), [VueQueryPlugin, { queryClient: createQueryClient() }]] },
    })
    expect(wrapper.emitted('completedToggled')).toBeUndefined()
    const trigger = wrapper.findAll('button').find((button) => button.text().includes('已完成'))
    expect(trigger).toBeTruthy()
    await trigger?.trigger('click')
    expect(wrapper.emitted('completedToggled')).toEqual([[true]])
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

  it('只读集合待办勾选仍打 complete，集合保持 external', async () => {
    fetchCalendarsMock.mockResolvedValue({
      items: [calendar({ source_type: 'external', writable: false })],
      next_cursor: null,
    })
    fetchTasksMock.mockResolvedValue({ items: [task()], next_cursor: null })
    const { wrapper } = await mountTasksView({ view: 'today' })
    expect(wrapper.find('[role="checkbox"]').exists()).toBe(true)
    await wrapper.get('[data-overdue="true"] [role="checkbox"]').trigger('click')
    await flushPromises()
    expect(completeTaskMock).toHaveBeenCalled()
    expect(fetchCalendarsMock.mock.results[0]?.value).toBeTruthy()
    const calendars = await fetchCalendarsMock.mock.results[0]?.value
    expect(calendars?.items[0]?.source_type).toBe('external')
    wrapper.unmount()
  })
})
