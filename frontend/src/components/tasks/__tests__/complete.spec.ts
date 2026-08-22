import { computed, defineComponent, h, nextTick, onMounted } from 'vue'
import { mount, flushPromises } from '@vue/test-utils'
import { useQuery, VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import { completeTask } from '@/api/tasks'
import type { TaskOccurrenceOut } from '@/api/tasks'
import TaskRow from '@/components/tasks/TaskRow.vue'
import {
  applyCompleteOptimistic,
  type CompleteVariables,
  type TaskInfiniteData,
} from '@/components/tasks/complete'
import { useOptimisticMutation } from '@/composables/useOptimisticMutation'
import { createQueryClient } from '@/lib/query'

vi.mock('@/api/tasks', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/tasks')>()
  return {
    ...actual,
    completeTask: vi.fn(),
    patchTask: vi.fn(),
  }
})

const listKey = queryKeys.tasks.list({ view: 'all', filters: {} })

function sampleTask(overrides: Partial<TaskOccurrenceOut> = {}): TaskOccurrenceOut {
  return {
    id: 4,
    uid: 't1',
    collection_id: 2,
    recurrence_id: null,
    instance_start: '2026-08-19T00:00:00+00:00',
    instance_end: '2026-08-20T00:00:00+00:00',
    summary: 'Write homework',
    status: 'NEEDS-ACTION',
    tags: [],
    etag: '"e1"',
    location: null,
    time_type: 'date',
    is_all_day: true,
    tzid: null,
    is_recurring: false,
    has_alarms: false,
    due: '2026-08-19T00:00:00+00:00',
    priority: 5,
    percent_complete: 0,
    collection_name: 'Calendar',
    collection_color: null,
    undated: false,
    ...overrides,
  }
}

function seededData(item: TaskOccurrenceOut): TaskInfiniteData {
  return {
    pages: [{ items: [item], next_cursor: null }],
    pageParams: [undefined],
  }
}

describe('optimistic task completion', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.mocked(completeTask).mockReset()
  })

  afterEach(() => {
    vi.clearAllMocks()
  })

  it('applyCompleteOptimistic 立刻把行标成 COMPLETED', () => {
    const current = seededData(sampleTask())
    const next = applyCompleteOptimistic(current, {
      id: 4,
      recurrenceId: null,
      completed: true,
      scope: 'all',
      etag: '"e1"',
    })
    expect(next?.pages[0]?.items[0]?.status).toBe('COMPLETED')
    expect(next?.pages[0]?.items[0]?.percent_complete).toBe(100)
    expect(next?.pages[0]?.items).toHaveLength(1)
    expect(current.pages[0]?.items[0]?.status).toBe('NEEDS-ACTION')
  })

  it('TaskRow 勾选发出 toggle，完成态立刻变灰', async () => {
    const queryClient = createQueryClient()
    queryClient.setQueryData(queryKeys.tags.all, { items: [], next_cursor: null })
    const wrapper = mount(TaskRow, {
      props: { item: sampleTask(), readonly: false },
      global: { plugins: [[VueQueryPlugin, { queryClient }]] },
    })
    expect(wrapper.attributes('data-completed')).toBe('false')
    // 点真的 checkbox，不要手动 $emit：手动 emit 连 prop/事件名写错都测不出来。
    await wrapper.get('[role="checkbox"]').trigger('click')
    expect(wrapper.emitted('toggle')?.[0]).toEqual([true])
    await wrapper.setProps({
      item: sampleTask({ status: 'COMPLETED', percent_complete: 100 }),
    })
    expect(wrapper.attributes('data-completed')).toBe('true')
    expect(wrapper.classes().join(' ')).toContain('opacity-50')
    wrapper.unmount()
  })

  it('勾选后立刻变灰，失败时回滚并保持未完成', async () => {
    const queryClient = createQueryClient()
    queryClient.setDefaultOptions({ queries: { retry: false }, mutations: { retry: false } })
    const initial = seededData(sampleTask())
    queryClient.setQueryData(listKey, initial)
    queryClient.setQueryData(queryKeys.tags.all, { items: [], next_cursor: null })

    let rejectComplete: (reason: unknown) => void = () => {}
    vi.mocked(completeTask).mockImplementation(
      () =>
        new Promise((_resolve, reject) => {
          rejectComplete = reject
        }),
    )

    const wrapper = mount(
      defineComponent({
        setup() {
          const query = useQuery({
            queryKey: listKey,
            queryFn: () => Promise.resolve(queryClient.getQueryData<TaskInfiniteData>(listKey) ?? initial),
            initialData: initial,
            staleTime: Number.POSITIVE_INFINITY,
          })
          const mutation = useOptimisticMutation<unknown, CompleteVariables, TaskInfiniteData>({
            mutationFn: (variables) =>
              completeTask(variables.id, {
                scope: variables.scope,
                recurrenceId: variables.recurrenceId,
                etag: variables.etag,
              }),
            queryKey: listKey,
            updater: applyCompleteOptimistic,
          })
          const item = computed(() => query.data.value?.pages[0]?.items[0] ?? sampleTask())
          onMounted(() => {
            mutation.mutate({
              id: 4,
              recurrenceId: null,
              completed: true,
              scope: 'all',
              etag: '"e1"',
            })
          })
          return () => h(TaskRow, { item: item.value, readonly: false })
        },
      }),
      {
        global: {
          plugins: [createPinia(), [VueQueryPlugin, { queryClient }]],
        },
      },
    )

    await nextTick()
    await flushPromises()
    expect(wrapper.attributes('data-completed')).toBe('true')
    expect(wrapper.classes().join(' ')).toContain('opacity-50')
    expect(vi.mocked(completeTask)).toHaveBeenCalled()

    rejectComplete(new ApiError(500, 'server_error', '保存失败'))
    await flushPromises()
    await nextTick()
    expect(wrapper.attributes('data-completed')).toBe('false')
    expect(wrapper.classes().join(' ')).not.toContain('opacity-50')
    wrapper.unmount()
  })
})
