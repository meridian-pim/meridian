import { describe, expect, it } from 'vitest'

import {
  parseTaskSearch,
  serializeTaskSearch,
  taskApiQuery,
  taskListFilters,
} from '@/components/tasks/urlState'

function repeatedKeys(query: Record<string, string | string[]>): URLSearchParams {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query)) {
    if (Array.isArray(value)) {
      for (const item of value) params.append(key, item)
    } else {
      params.set(key, value)
    }
  }
  return params
}

describe('task URL state', () => {
  it('缺省与非法 view 回落到 all，显式 view 保留', () => {
    expect(parseTaskSearch({}).view).toBe('all')
    expect(parseTaskSearch({ view: 'nope' }).view).toBe('all')
    expect(parseTaskSearch({ view: 'today' }).view).toBe('today')
  })

  it('单值筛选写入 query 且不含 new', () => {
    const parsed = parseTaskSearch({
      view: 'upcoming',
      calendar: '3',
      tag: 'study',
      overdue: '1',
      id: '9',
      rid: '20260820T090000Z',
      new: '1',
    })
    expect(parsed.view).toBe('upcoming')
    expect(parsed.calendarIds).toEqual([3])
    expect(parsed.tags).toEqual(['study'])
    expect(parsed.priorities).toEqual([])
    expect(parsed.overdue).toBe(true)
    expect(parsed.taskId).toBe(9)
    expect(parsed.recurrenceId).toBe('20260820T090000Z')
    expect(parsed.focusQuickAdd).toBe(true)
    expect(serializeTaskSearch({ ...parsed, focusQuickAdd: false })).toEqual({
      view: 'upcoming',
      calendar: ['3'],
      tag: ['study'],
      overdue: '1',
      id: '9',
      rid: '20260820T090000Z',
    })
  })

  it('多日历 + 多标签 + 多优先级以重复键 round-trip，与 view/overdue 共存', () => {
    const parsed = parseTaskSearch({
      view: 'all',
      calendar: ['7', '3', '7'],
      tag: ['work', 'home'],
      priority: ['none', 'high', 'high'],
      overdue: '1',
    })
    expect(parsed.calendarIds).toEqual([3, 7])
    expect(parsed.tags).toEqual(['home', 'work'])
    expect(parsed.priorities).toEqual(['high', 'none'])

    const serialized = serializeTaskSearch(parsed)
    expect(serialized.view).toBe('all')
    expect(serialized.overdue).toBe('1')
    expect(serialized.calendar).toEqual(['3', '7'])
    expect(serialized.tag).toEqual(['home', 'work'])
    expect(serialized.priority).toEqual(['high', 'none'])

    const params = repeatedKeys(serialized)
    expect(params.toString()).toBe(
      'view=all&calendar=3&calendar=7&tag=home&tag=work&priority=high&priority=none&overdue=1',
    )
    expect(params.getAll('calendar')).toEqual(['3', '7'])
    expect(params.getAll('tag')).toEqual(['home', 'work'])
    expect(params.getAll('priority')).toEqual(['high', 'none'])
    expect(params.get('view')).toBe('all')
    expect(params.get('overdue')).toBe('1')

    const roundTrip = parseTaskSearch({
      view: params.get('view'),
      calendar: params.getAll('calendar'),
      tag: params.getAll('tag'),
      priority: params.getAll('priority'),
      overdue: params.get('overdue'),
    })
    expect(roundTrip).toEqual(parsed)
  })

  it('none 是「未设置」档位，写入 priority=none，不是省略参数', () => {
    const parsed = parseTaskSearch({ view: 'all', priority: 'none' })
    expect(parsed.priorities).toEqual(['none'])
    const serialized = serializeTaskSearch(parsed)
    expect(serialized.priority).toEqual(['none'])
    expect(serialized).not.toHaveProperty('overdue')
    const params = repeatedKeys(serialized)
    expect(params.getAll('priority')).toEqual(['none'])
    expect(params.has('priority')).toBe(true)
  })

  it('空选择省略 priority 参数', () => {
    const parsed = parseTaskSearch({ view: 'all', priority: [] })
    expect(parsed.priorities).toEqual([])
    expect(serializeTaskSearch(parsed)).toEqual({ view: 'all' })
    expect(taskApiQuery(parsed)).toEqual({ view: 'all' })
    expect(taskListFilters(parsed)).toEqual({})
  })

  it('非法档位丢掉，合法档位按 high/medium/low/none 稳定排序', () => {
    const parsed = parseTaskSearch({
      view: 'today',
      priority: ['low', 'nope', 'medium', 'high', 'none', ''],
    })
    expect(parsed.priorities).toEqual(['high', 'medium', 'low', 'none'])
  })

  it('列表请求带上档位，空选择不传 priority', () => {
    const withBands = parseTaskSearch({
      view: 'all',
      calendar: '3',
      tag: 'work',
      priority: ['high', 'none'],
    })
    expect(taskApiQuery(withBands)).toEqual({
      view: 'all',
      calendars: [3],
      tags_any: ['work'],
      priority: ['high', 'none'],
    })
    expect(taskListFilters(withBands).priority).toEqual(['high', 'none'])
    expect(taskApiQuery(parseTaskSearch({ view: 'all' }))).not.toHaveProperty('priority')
  })
})
