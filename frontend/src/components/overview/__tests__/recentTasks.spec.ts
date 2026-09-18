import { describe, expect, it } from 'vitest'

import type { TaskOccurrenceOut } from '@/api/tasks'
import { selectRecentTasks } from '@/components/overview/recentTasks'

function task(overrides: Partial<TaskOccurrenceOut> = {}): TaskOccurrenceOut {
  const due = overrides.due ?? '2026-08-19T00:00:00+00:00'
  return {
    id: 1,
    uid: 'u',
    collection_id: 1,
    recurrence_id: null,
    instance_start: due,
    instance_end: due,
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
    due,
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

const today = '2026-08-19'
const recentDayKeys = ['2026-08-19', '2026-08-20', '2026-08-21']

describe('selectRecentTasks', () => {
  it('昨天到期的未完成出现在今日，而不是明日', () => {
    const overdue = task({ id: 1, summary: 'Late', due: '2026-08-18T00:00:00+00:00' })
    const tomorrow = task({ id: 2, summary: 'Soon', due: '2026-08-20T00:00:00+00:00' })
    const result = selectRecentTasks([overdue, tomorrow], today, recentDayKeys)
    expect(result.offset).toBe(0)
    expect(result.date).toBe(today)
    expect(result.items.map((item) => item.id)).toEqual([1])
  })

  it('无日期待办不上今日列', () => {
    const undated = task({
      id: 3,
      summary: 'Inbox',
      due: null,
      instance_start: null,
      instance_end: null,
      undated: true,
      is_all_day: false,
    })
    const dueToday = task({ id: 2, summary: 'Today', due: '2026-08-19T00:00:00+00:00' })
    expect(selectRecentTasks([undated], today, recentDayKeys).items).toEqual([])
    expect(selectRecentTasks([undated, dueToday], today, recentDayKeys).items.map((item) => item.id)).toEqual([2])
  })

  it('今天到期的未完成出现在今日', () => {
    const dueToday = task({ id: 4, summary: 'Today', due: '2026-08-19T00:00:00+00:00' })
    const result = selectRecentTasks([dueToday], today, recentDayKeys)
    expect(result.offset).toBe(0)
    expect(result.items.map((item) => item.id)).toEqual([4])
  })

  it('没有逾期也没有今日时，标题落到明日', () => {
    const tomorrow = task({ id: 5, summary: 'Soon', due: '2026-08-20T00:00:00+00:00' })
    const result = selectRecentTasks([tomorrow], today, recentDayKeys)
    expect(result.offset).toBe(1)
    expect(result.date).toBe('2026-08-20')
    expect(result.items.map((item) => item.id)).toEqual([5])
  })

  it('逾期排在今日到期之前', () => {
    const dueToday = task({ id: 2, summary: 'Today', due: '2026-08-19T00:00:00+00:00' })
    const overdue = task({ id: 1, summary: 'Late', due: '2026-08-01T00:00:00+00:00' })
    const result = selectRecentTasks([dueToday, overdue], today, recentDayKeys)
    expect(result.offset).toBe(0)
    expect(result.items.map((item) => item.id)).toEqual([1, 2])
  })
})
