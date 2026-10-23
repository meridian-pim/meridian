import { defineComponent, h, nextTick, ref } from 'vue'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { fetchCalendars } from '@/api/collections'
import { queryKeys } from '@/api/queryKeys'
import { createTask, fetchTask, type TaskOut } from '@/api/tasks'
import type { TaskPatchDraft } from '@/components/tasks/patch'
import TaskEditPanel from '@/components/tasks/TaskEditPanel.vue'
import { resolveConfirm, resolveUnsaved, unsavedState } from '@/composables/useConfirm'
import { createQueryClient } from '@/lib/query'

vi.mock('@/api/collections', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/collections')>()
  return { ...actual, fetchCalendars: vi.fn() }
})

vi.mock('@/api/tasks', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/tasks')>()
  return { ...actual, createTask: vi.fn(), fetchTask: vi.fn() }
})

const fetchCalendarsMock = vi.mocked(fetchCalendars)
const createTaskMock = vi.mocked(createTask)
const fetchTaskMock = vi.mocked(fetchTask)

const formDirty = ref(false)

function sampleDraft(): Omit<TaskPatchDraft, 'scope'> {
  return {
    summary: 'New',
    originalSummary: null,
    description: '',
    originalDescription: null,
    dtstart: null,
    originalDtstart: null,
    originalDtstartRaw: null,
    due: null,
    originalDue: null,
    originalDueRaw: null,
    allDay: true,
    originalAllDay: true,
    tzid: 'UTC',
    originalTzid: null,
    timeType: null,
    priority: null,
    originalPriority: null,
    percentComplete: null,
    originalPercentComplete: null,
    tags: [],
    originalTags: [],
    calendarId: 1,
    originalCalendarId: 1,
    rrule: null,
    originalRrule: null,
    reminderDirty: false,
    reminderMinutes: null,
    alarms: [],
    alarmComplexity: 'none',
    recurrenceId: null,
  }
}

const FormStub = defineComponent({
  setup(_, { expose }) {
    expose({
      isDirty: () => formDirty.value,
      getDraft: () => sampleDraft(),
    })
    return () => h('div', { 'data-testid': 'form-stub' })
  },
})

function sampleTask(overrides: Partial<TaskOut> = {}): TaskOut {
  return {
    id: 1,
    href: '/tasks/1',
    etag: '"e"',
    uid: 'uid-1',
    collection_id: 1,
    component_type: 'VTODO',
    summary: 'Read only',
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
    alarms: [],
    unsupported_alarm_count: 0,
    alarm_complexity: 'none',
    raw_data: 'BEGIN:VTODO',
    ...overrides,
  }
}

type Exposed = {
  maybeClose: () => Promise<void>
  isDirty: () => boolean
  save: () => Promise<boolean>
}

function mountPanel(
  props: Record<string, unknown> = {},
  seed?: (queryClient: ReturnType<typeof createQueryClient>) => void,
) {
  const queryClient = createQueryClient()
  queryClient.setDefaultOptions({ queries: { retry: false }, mutations: { retry: false } })
  seed?.(queryClient)
  const wrapper = mount(TaskEditPanel, {
    props: {
      open: true,
      taskId: null,
      occurrence: null,
      writable: true,
      split: false,
      intent: 'edit',
      ...props,
    },
    global: {
      plugins: [[VueQueryPlugin, { queryClient }]],
      stubs: {
        ResponsiveDetailPanel: { props: ['open', 'split'], template: '<div><slot /></div>' },
        HistoryDrawer: true,
        TaskEditForm: FormStub,
        TaskDetailSummary: true,
      },
    },
  })
  return { wrapper, queryClient, exposed: wrapper.vm as unknown as Exposed }
}

describe('TaskEditPanel maybeClose / 守卫', () => {
  beforeEach(() => {
    formDirty.value = false
    resolveConfirm(false)
    resolveUnsaved('cancel')
    fetchCalendarsMock.mockReset()
    createTaskMock.mockReset()
    fetchTaskMock.mockReset()
    fetchCalendarsMock.mockResolvedValue({ items: [], next_cursor: null })
    createTaskMock.mockResolvedValue({
      id: 9,
      href: '/tasks/9',
      etag: '"n"',
      uid: 'uid-9',
      collection_id: 1,
    })
  })

  it('干净直接关整栏，不弹未保存', async () => {
    const { wrapper, exposed } = mountPanel()
    await flushPromises()
    await exposed.maybeClose()
    expect(unsavedState.open).toBe(false)
    expect(wrapper.emitted('update:open')).toContainEqual([false])
    wrapper.unmount()
  })

  it('脏时取消不关栏', async () => {
    formDirty.value = true
    const { wrapper, exposed } = mountPanel()
    await flushPromises()
    const pending = exposed.maybeClose()
    await nextTick()
    expect(unsavedState.open).toBe(true)
    resolveUnsaved('cancel')
    await pending
    expect(wrapper.emitted('update:open')).toBeFalsy()
    wrapper.unmount()
  })

  it('脏时选放弃：关整栏，不保存', async () => {
    formDirty.value = true
    const { wrapper, exposed } = mountPanel()
    await flushPromises()
    const pending = exposed.maybeClose()
    await nextTick()
    expect(unsavedState.open).toBe(true)
    resolveUnsaved('discard')
    await pending
    expect(createTaskMock).not.toHaveBeenCalled()
    expect(wrapper.emitted('update:open')).toContainEqual([false])
    wrapper.unmount()
  })

  it('脏时选保存：save 走 createTask，成功后关整栏', async () => {
    formDirty.value = true
    const { wrapper, exposed } = mountPanel()
    await flushPromises()
    const pending = exposed.maybeClose()
    await nextTick()
    resolveUnsaved('save')
    await pending
    await flushPromises()
    expect(createTaskMock).toHaveBeenCalledOnce()
    expect(wrapper.emitted('update:open')).toContainEqual([false])
    wrapper.unmount()
  })

  it('save 暴露 mutateAsync：成功 true，失败 false，自己不关栏', async () => {
    formDirty.value = true
    const { wrapper, exposed } = mountPanel()
    await flushPromises()
    await expect(exposed.save()).resolves.toBe(true)
    expect(createTaskMock).toHaveBeenCalledOnce()
    expect(wrapper.emitted('update:open')).toBeFalsy()

    createTaskMock.mockRejectedValueOnce(new Error('boom'))
    await expect(exposed.save()).resolves.toBe(false)
    wrapper.unmount()
  })

  it('只读详情 isDirty=false，maybeClose 直接关', async () => {
    const { wrapper, exposed } = mountPanel(
      {
        taskId: 1,
        writable: false,
        intent: 'detail',
      },
      (queryClient) => {
        queryClient.setQueryData(queryKeys.tasks.detail(1), sampleTask())
      },
    )
    await flushPromises()
    expect(exposed.isDirty()).toBe(false)
    await exposed.maybeClose()
    expect(unsavedState.open).toBe(false)
    expect(wrapper.emitted('update:open')).toContainEqual([false])
    wrapper.unmount()
  })
})
