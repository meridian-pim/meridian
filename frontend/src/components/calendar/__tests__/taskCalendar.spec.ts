import { describe, expect, it, vi } from 'vitest'

import { fetchTasks, type TaskOccurrenceOut } from '@/api/tasks'

import {
  fetchTaskOccurrencesInWindow,
  parseTaskCalendarEventId,
  taskCalendarEventId,
  taskToCalendarEvent,
} from '../taskCalendar'

vi.mock('@/api/tasks', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/tasks')>()
  return { ...actual, fetchTasks: vi.fn() }
})

const fetchTasksMock = vi.mocked(fetchTasks)

function task(over: Partial<TaskOccurrenceOut> = {}): TaskOccurrenceOut {
  return {
    id: 7,
    uid: 'todo-7',
    collection_id: 3,
    recurrence_id: null,
    instance_start: '2026-08-21',
    instance_end: '2026-08-22',
    summary: 'Buy milk',
    status: 'NEEDS-ACTION',
    tags: ['errand'],
    etag: '"t7"',
    location: null,
    time_type: 'date',
    is_all_day: true,
    tzid: null,
    is_recurring: false,
    has_alarms: false,
    due: '2026-08-21',
    priority: null,
    percent_complete: 0,
    collection_name: 'Home',
    collection_color: '#336699',
    undated: false,
    overlay: 'none',
    overlay_hidden: false,
    ...over,
  }
}

describe('taskCalendarEventId', () => {
  it('加 task: 前缀，避免和事件 id 撞 parseOccurrenceEventId', () => {
    expect(taskCalendarEventId(task())).toBe('task:7')
    expect(taskCalendarEventId(task({ recurrence_id: '20260821T000000Z' }))).toBe(
      'task:7:20260821T000000Z',
    )
    expect(parseTaskCalendarEventId('task:7')).toEqual({ resourceId: 7, recurrenceId: null })
    expect(parseTaskCalendarEventId('task:7:20260821T000000Z')).toEqual({
      resourceId: 7,
      recurrenceId: '20260821T000000Z',
    })
    expect(parseTaskCalendarEventId('7')).toBeNull()
    expect(parseTaskCalendarEventId('7::rid')).toBeNull()
  })
})

describe('taskToCalendarEvent', () => {
  it('无日期或没有起止画不上格子', () => {
    expect(
      taskToCalendarEvent(
        task({ undated: true, instance_start: null, due: null }),
        undefined,
        'UTC',
      ),
    ).toBeNull()
    expect(
      taskToCalendarEvent(
        task({ undated: false, instance_start: null, due: null }),
        undefined,
        'UTC',
      ),
    ).toBeNull()
  })

  it('全天纯 DATE 用日历日；只有 due 也走全天槽', () => {
    const mapped = taskToCalendarEvent(task(), undefined, 'Asia/Shanghai')
    expect(mapped).toMatchObject({
      id: 'task:7',
      title: 'Buy milk',
      start: '2026-08-21',
      end: '2026-08-22',
      allDay: true,
      kind: 'task',
      calendarName: 'Home',
      tags: ['errand'],
      readOnly: true,
    })
    const dueOnly = taskToCalendarEvent(
      task({ instance_start: null, instance_end: null, due: '2026-08-21', is_all_day: false }),
      undefined,
      'Asia/Shanghai',
    )
    expect(dueOnly).toMatchObject({ start: '2026-08-21', end: '2026-08-22', allDay: true })
  })

  it('上海全天 UTC 瞬间画在 21 日，不是 20 日', () => {
    const mapped = taskToCalendarEvent(
      task({
        instance_start: '2026-08-20T16:00:00.000Z',
        instance_end: '2026-08-21T16:00:00.000Z',
        due: '2026-08-20T16:00:00.000Z',
      }),
      undefined,
      'Asia/Shanghai',
    )
    expect(mapped).toMatchObject({
      start: '2026-08-21',
      end: '2026-08-22',
      allDay: true,
    })
  })

  it('全天非重复待办条结束落到截止日期', () => {
    const mapped = taskToCalendarEvent(
      task({
        instance_start: '2026-08-17',
        instance_end: '2026-08-18',
        due: '2026-08-21',
      }),
      undefined,
      'UTC',
    )
    expect(mapped).toMatchObject({ start: '2026-08-17', end: '2026-08-22', allDay: true })
  })

  it('有开始–结束时刻走时段，完成态跟 100% / COMPLETED', () => {
    const timed = taskToCalendarEvent(
      task({
        is_all_day: false,
        time_type: 'zoned',
        instance_start: '2026-08-21T01:00:00.000Z',
        instance_end: '2026-08-21T02:00:00.000Z',
        due: '2026-08-21T02:00:00.000Z',
      }),
      undefined,
      'Asia/Shanghai',
    )
    expect(timed).toMatchObject({
      start: '2026-08-21T01:00:00.000Z',
      end: '2026-08-21T02:00:00.000Z',
      allDay: false,
      kind: 'task',
      completed: false,
    })
    expect(taskToCalendarEvent(task({ status: 'COMPLETED' }), undefined, 'UTC')?.completed).toBe(
      true,
    )
    expect(taskToCalendarEvent(task({ percent_complete: 100 }), undefined, 'UTC')?.completed).toBe(
      true,
    )
  })

  it('仅开始或仅截止画在该日/该时刻，不虚构多余跨天', () => {
    const startOnlyAllDay = taskToCalendarEvent(
      task({
        instance_start: '2026-08-21',
        instance_end: null,
        due: null,
        is_all_day: true,
        time_type: 'date',
      }),
      undefined,
      'UTC',
    )
    expect(startOnlyAllDay).toMatchObject({ start: '2026-08-21', end: '2026-08-22', allDay: true })

    const startOnlyTimed = taskToCalendarEvent(
      task({
        is_all_day: false,
        time_type: 'zoned',
        instance_start: '2026-08-21T01:00:00.000Z',
        instance_end: null,
        due: null,
      }),
      undefined,
      'Asia/Shanghai',
    )
    expect(startOnlyTimed).toMatchObject({
      start: '2026-08-21T01:00:00.000Z',
      end: '2026-08-21T01:00:00.000Z',
      allDay: false,
    })
  })

  it('带上 overlay / overlay_hidden', () => {
    const patched = taskToCalendarEvent(
      task({ overlay: 'patch', overlay_hidden: false }),
      undefined,
      'UTC',
    )
    expect(patched).toMatchObject({ overlay: 'patch', overlayHidden: false })
    const hidden = taskToCalendarEvent(
      task({ overlay: 'hide', overlay_hidden: true }),
      undefined,
      'UTC',
    )
    expect(hidden).toMatchObject({ overlay: 'hide', overlayHidden: true })
  })
})

describe('fetchTaskOccurrencesInWindow', () => {
  it('翻完所有页再返回，无日期行也会占位', async () => {
    fetchTasksMock
      .mockResolvedValueOnce({
        items: [task({ id: 1 }), task({ id: 2, undated: true, instance_start: null, due: null })],
        next_cursor: 'p2',
      })
      .mockResolvedValueOnce({ items: [task({ id: 3 })], next_cursor: null })

    const items = await fetchTaskOccurrencesInWindow({
      start: '2026-08-01T00:00:00.000Z',
      end: '2026-09-01T00:00:00.000Z',
    })
    expect(fetchTasksMock).toHaveBeenCalledTimes(2)
    expect(fetchTasksMock).toHaveBeenNthCalledWith(
      1,
      {
        view: 'all',
        start: '2026-08-01T00:00:00.000Z',
        end: '2026-09-01T00:00:00.000Z',
        limit: 200,
        cursor: undefined,
      },
      undefined,
    )
    expect(items.map((item) => item.id)).toEqual([1, 2, 3])
  })

  it('可显式排除时间窗外的无日期待办', async () => {
    fetchTasksMock.mockReset().mockResolvedValue({ items: [task()], next_cursor: null })

    const items = await fetchTaskOccurrencesInWindow(
      {
        start: '2026-08-01T00:00:00.000Z',
        end: '2026-09-01T00:00:00.000Z',
      },
      undefined,
      { includeUndated: false },
    )

    expect(fetchTasksMock).toHaveBeenCalledWith(
      {
        view: 'all',
        start: '2026-08-01T00:00:00.000Z',
        end: '2026-09-01T00:00:00.000Z',
        limit: 200,
        cursor: undefined,
        include_undated: false,
      },
      undefined,
    )
    expect(items.map((item) => item.id)).toEqual([7])
  })
})
