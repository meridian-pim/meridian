import { afterEach, describe, expect, it } from 'vitest'

import {
  readTaskSort,
  sortTaskItems,
  TASK_SORT_STORAGE_KEY,
  type TaskSortKey,
  type TaskSortable,
} from '@/components/tasks/sort'

function item(over: Partial<TaskSortable> & Pick<TaskSortable, 'id'>): TaskSortable {
  return {
    id: over.id,
    summary: over.summary ?? 'Item',
    priority: over.priority ?? null,
    instance_start: over.instance_start ?? null,
    instance_end: over.instance_end ?? null,
    due: over.due ?? null,
  }
}

const stack: TaskSortKey[] = [
  { field: 'priority', dir: 'asc' },
  { field: 'start', dir: 'asc' },
  { field: 'end', dir: 'asc' },
]

describe('task sort', () => {
  afterEach(() => {
    localStorage.removeItem(TASK_SORT_STORAGE_KEY)
  })

  it('优先级 → 开始 → 结束：高优先在前，同优先开始早的在前，开始空排后，开始相同比 end', () => {
    const highLate = item({
      id: 1,
      priority: 1,
      instance_start: '2026-08-20T00:00:00+00:00',
      instance_end: '2026-08-21T00:00:00+00:00',
    })
    const highEarlyLateEnd = item({
      id: 2,
      priority: 1,
      instance_start: '2026-08-19T00:00:00+00:00',
      instance_end: '2026-08-21T00:00:00+00:00',
    })
    const low = item({
      id: 3,
      priority: 9,
      instance_start: '2026-08-01T00:00:00+00:00',
    })
    const highNoStart = item({
      id: 4,
      priority: 1,
      instance_start: null,
      instance_end: '2026-08-10T00:00:00+00:00',
    })
    const highEarlyEarlyEnd = item({
      id: 5,
      priority: 1,
      instance_start: '2026-08-19T00:00:00+00:00',
      instance_end: '2026-08-20T00:00:00+00:00',
    })
    expect(
      sortTaskItems([low, highNoStart, highLate, highEarlyLateEnd, highEarlyEarlyEnd], stack).map(
        (row) => row.id,
      ),
    ).toEqual([5, 2, 1, 4, 3])
  })

  it('空值最后（priority null/0、start null）', () => {
    const mid = item({ id: 1, priority: 5, instance_start: '2026-08-19T00:00:00+00:00' })
    const noPriority = item({ id: 2, priority: null, instance_start: '2026-08-01T00:00:00+00:00' })
    const zeroPriority = item({ id: 3, priority: 0, instance_start: '2026-08-01T00:00:00+00:00' })
    const noStart = item({ id: 4, priority: 5, instance_start: null })
    expect(
      sortTaskItems([noPriority, mid], [{ field: 'priority', dir: 'asc' }]).map((row) => row.id),
    ).toEqual([1, 2])
    expect(
      sortTaskItems([zeroPriority, mid], [{ field: 'priority', dir: 'asc' }]).map((row) => row.id),
    ).toEqual([1, 3])
    expect(sortTaskItems([noStart, mid], [{ field: 'start', dir: 'asc' }]).map((row) => row.id)).toEqual([
      1, 4,
    ])
  })

  it('desc 反转非空项顺序，空仍最后', () => {
    const high = item({ id: 1, priority: 1 })
    const low = item({ id: 2, priority: 9 })
    const empty = item({ id: 3, priority: null })
    expect(
      sortTaskItems([empty, high, low], [{ field: 'priority', dir: 'desc' }]).map((row) => row.id),
    ).toEqual([2, 1, 3])
  })

  it('readTaskSort 坏数据回落', () => {
    localStorage.setItem(TASK_SORT_STORAGE_KEY, '{')
    expect(readTaskSort()).toEqual({ keys: [], presetId: null })
    localStorage.setItem(
      TASK_SORT_STORAGE_KEY,
      JSON.stringify({ keys: [{ field: 'nope', dir: 'asc' }], presetId: 1 }),
    )
    expect(readTaskSort()).toEqual({ keys: [], presetId: null })
    localStorage.setItem(
      TASK_SORT_STORAGE_KEY,
      JSON.stringify({ keys: [{ field: 'priority', dir: 'up' }] }),
    )
    expect(readTaskSort()).toEqual({ keys: [], presetId: null })
  })
})
