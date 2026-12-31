import { taskTree } from '../tree'
import { overdueMs } from '@/components/tasks/deadline'
import { describe, expect, it } from 'vitest'

import type { TaskOccurrenceOut } from '@/api/tasks'
import { occurrenceRowKey } from '@/components/tasks/complete'
import {
  ALL_FUTURE_DAYS,
  ALL_PAST_DAYS,
  createdTaskVisibleInView,
  groupTasks,
  inTodayWindow,
  isTaskOverdue,
  occurrenceDueKey,
  UPCOMING_DAYS,
  viewForCreatedTask,
} from '@/components/tasks/grouping'
import { addDaysYmd } from '@/lib/datetime'

function task(overrides: Partial<TaskOccurrenceOut> = {}): TaskOccurrenceOut {
  const due = overrides.due !== undefined ? overrides.due : '2026-08-19T00:00:00+00:00'
  return {
    id: 1,
    uid: 'u',
    collection_id: 1,
    recurrence_id: null,
    instance_start: due,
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

const now = new Date(2026, 7, 19, 12, 0, 0)

describe('task grouping / overdue', () => {
  it('逾期未完成进入 overdue 组且默认展开', () => {
    const overdue = task({ id: 1, summary: 'Late', due: '2026-08-01T00:00:00+00:00' })
    const today = task({ id: 2, summary: 'Today', due: '2026-08-19T00:00:00+00:00' })
    const groups = groupTasks([overdue, today], { view: 'today', now })
    expect(groups[0]?.kind).toBe('overdue')
    expect(groups[0]?.defaultCollapsed).toBe(false)
    expect(groups[0]?.items.map((item) => item.id)).toEqual([1])
    expect(groups[1]?.kind).toBe('dated')
    expect(groups[1]?.dateKey).toBe('2026-08-19')
  })

  it('已完成进 completed 组且默认折叠', () => {
    const done = task({
      id: 3,
      summary: 'Done',
      status: 'COMPLETED',
      percent_complete: 100,
      due: '2026-08-19T00:00:00+00:00',
    })
    const groups = groupTasks([done], { view: 'today', now })
    expect(groups).toHaveLength(1)
    expect(groups[0]?.kind).toBe('completed')
    expect(groups[0]?.defaultCollapsed).toBe(true)
  })

  it('overdue 筛选只留逾期未完成', () => {
    const overdue = task({ id: 1, due: '2026-08-01T00:00:00+00:00' })
    const today = task({ id: 2, due: '2026-08-19T00:00:00+00:00' })
    const done = task({
      id: 3,
      status: 'COMPLETED',
      percent_complete: 100,
      due: '2026-08-01T00:00:00+00:00',
    })
    const groups = groupTasks([overdue, today, done], { view: 'all', now, overdueFilter: true })
    expect(groups).toHaveLength(1)
    expect(groups[0]?.kind).toBe('overdue')
    expect(groups[0]?.items).toHaveLength(1)
    expect(isTaskOverdue(overdue, now, 'UTC')).toBe(true)
    expect(isTaskOverdue(today, now, 'UTC')).toBe(false)
    expect(isTaskOverdue(done, now, 'UTC')).toBe(false)
  })

  it('分组不按优先级丢掉行：优先级由 GET /tasks?priority= 服务端过滤', () => {
    const high = task({ id: 1, priority: 1, due: '2026-08-19T00:00:00+00:00' })
    const mid = task({ id: 2, priority: 5, due: '2026-08-19T00:00:00+00:00' })
    const groups = groupTasks([high, mid], { view: 'all', now })
    expect(groups.flatMap((group) => group.items).map((item) => item.id)).toEqual([1, 2])
  })

  it('无日期待办进 undated 组，且不算逾期', () => {
    const inbox = task({
      id: 9,
      summary: 'Inbox',
      due: null,
      instance_start: null,
      instance_end: null,
      undated: true,
      is_all_day: false,
    })
    const today = task({ id: 2, summary: 'Today', due: '2026-08-19T00:00:00+00:00' })
    const groups = groupTasks([inbox, today], { view: 'all', now })
    expect(isTaskOverdue(inbox, now, 'UTC')).toBe(false)
    expect(groups.map((group) => group.kind)).toEqual(['dated', 'undated'])
    expect(groups[1]?.items.map((item) => item.id)).toEqual([9])
  })

  it('inTodayWindow 含逾期与今日，不含无日期、明日、已完成逾期', () => {
    const overdue = task({ id: 1, due: '2026-08-01T00:00:00+00:00' })
    const dueToday = task({ id: 2, due: '2026-08-19T00:00:00+00:00' })
    const undated = task({
      id: 3,
      due: null,
      instance_start: null,
      instance_end: null,
      undated: true,
    })
    const tomorrow = task({ id: 4, due: '2026-08-20T00:00:00+00:00' })
    const completedOverdue = task({
      id: 5,
      due: '2026-08-01T00:00:00+00:00',
      status: 'COMPLETED',
      percent_complete: 100,
    })
    expect(inTodayWindow(overdue, '2026-08-19')).toBe(true)
    expect(inTodayWindow(dueToday, '2026-08-19')).toBe(true)
    expect(inTodayWindow(undated, '2026-08-19')).toBe(false)
    expect(inTodayWindow(tomorrow, '2026-08-19')).toBe(false)
    expect(inTodayWindow(completedOverdue, '2026-08-19')).toBe(false)
  })

  it('今天视图把未完成无日期待办放进 undated 组', () => {
    const inbox = task({
      id: 9,
      summary: 'Inbox',
      due: null,
      instance_start: null,
      instance_end: null,
      undated: true,
      is_all_day: false,
    })
    const groups = groupTasks([inbox], { view: 'today', now })
    expect(groups).toHaveLength(1)
    expect(groups[0]?.kind).toBe('undated')
    expect(groups[0]?.items.map((item) => item.id)).toEqual([9])
  })

  it('今天视图不含已完成的无日期待办', () => {
    const done = task({
      id: 9,
      due: null,
      instance_start: null,
      instance_end: null,
      undated: true,
      status: 'COMPLETED',
      percent_complete: 100,
    })
    expect(groupTasks([done], { view: 'today', now })).toEqual([])
  })

  it('刚完成的逾期行在 hold 期间留在 overdue 组', () => {
    const overdue = task({
      id: 1,
      summary: 'Late',
      due: '2026-08-01T00:00:00+00:00',
      status: 'COMPLETED',
      percent_complete: 100,
    })
    const groups = groupTasks([overdue], {
      view: 'today',
      now,
      heldKeys: new Set([occurrenceRowKey(overdue)]),
    })
    expect(groups).toHaveLength(1)
    expect(groups[0]?.kind).toBe('overdue')
    expect(groups[0]?.items.map((item) => item.id)).toEqual([1])
  })

  it('没有 hold 时已完成逾期不出现在今天', () => {
    const overdue = task({
      id: 1,
      due: '2026-08-01T00:00:00+00:00',
      status: 'COMPLETED',
      percent_complete: 100,
    })
    expect(groupTasks([overdue], { view: 'today', now })).toEqual([])
  })

  it('将至丢掉已完成，hold 期间仍留在原组', () => {
    const soon = task({
      id: 8,
      summary: 'Soon',
      due: '2026-08-20T00:00:00+00:00',
      status: 'COMPLETED',
      percent_complete: 100,
    })
    expect(groupTasks([soon], { view: 'upcoming', now })).toEqual([])
    const held = groupTasks([soon], {
      view: 'upcoming',
      now,
      heldKeys: new Set([occurrenceRowKey(soon)]),
    })
    expect(held).toHaveLength(1)
    expect(held[0]?.kind).toBe('dated')
    expect(held[0]?.items.map((item) => item.id)).toEqual([8])
  })

  it('createdTaskVisibleInView / viewForCreatedTask 按视图窗口切换', () => {
    const today = '2026-08-19'
    expect(UPCOMING_DAYS).toBe(90)
    expect(ALL_PAST_DAYS).toBe(30)
    expect(ALL_FUTURE_DAYS).toBe(730)

    expect(createdTaskVisibleInView('today', null, now)).toBe(true)
    expect(viewForCreatedTask('today', null, now)).toBe('today')

    expect(createdTaskVisibleInView('upcoming', null, now)).toBe(false)
    expect(viewForCreatedTask('upcoming', null, now)).toBe('today')

    const nextYear = '2027-08-19'
    expect(createdTaskVisibleInView('today', nextYear, now)).toBe(false)
    expect(viewForCreatedTask('today', nextYear, now)).toBe('all')

    const tomorrow = addDaysYmd(today, 1)
    expect(createdTaskVisibleInView('upcoming', tomorrow, now)).toBe(true)
    expect(viewForCreatedTask('upcoming', tomorrow, now)).toBe('upcoming')

    const in400 = addDaysYmd(today, 400)
    expect(400).toBeLessThan(ALL_FUTURE_DAYS)
    expect(createdTaskVisibleInView('all', in400, now)).toBe(true)
    expect(viewForCreatedTask('all', in400, now)).toBe('all')

    const tooFar = addDaysYmd(today, ALL_FUTURE_DAYS + 1)
    expect(createdTaskVisibleInView('all', tooFar, now)).toBe(false)
    expect(viewForCreatedTask('all', tooFar, now)).toBe('all')
  })

  it('已完成视图里无日期待办进 undated 组', () => {
    const done = task({
      id: 3,
      summary: 'Done inbox',
      status: 'COMPLETED',
      percent_complete: 100,
      due: null,
      instance_start: null,
      instance_end: null,
      undated: true,
    })
    const groups = groupTasks([done], { view: 'completed', now })
    expect(groups).toHaveLength(1)
    expect(groups[0]?.kind).toBe('undated')
    expect(groups[0]?.items).toHaveLength(1)
  })

  it('重复待办按实例截止分组，保留起止差', () => {
    const weekly = task({
      id: 11,
      is_recurring: true,
      recurrence_id: '20260819',
      due: '2026-08-19T17:00:00+00:00',
      is_all_day: false,
      instance_start: '2026-08-19T00:00:00+00:00',
      instance_end: '2026-08-20T00:00:00+00:00',
    })
    expect(isTaskOverdue(weekly, new Date('2026-08-19T09:01:00Z'), 'UTC')).toBe(false)
    expect(occurrenceDueKey(weekly, 'UTC')).toBe('2026-08-19')
    const groups = groupTasks([weekly], {
      view: 'today',
      timeZone: 'UTC',
      now: new Date('2026-08-19T12:00:00Z'),
    })
    expect(groups).toHaveLength(1)
    expect(groups[0]?.kind).toBe('dated')
    expect(groups[0]?.dateKey).toBe('2026-08-19')
  })

  it('同一 overdue/dated 组内按 sortKeys 重排', () => {
    const overdueHigh = task({
      id: 1,
      summary: 'Zed',
      priority: 1,
      due: '2026-08-01T00:00:00+00:00',
    })
    const overdueLow = task({
      id: 2,
      summary: 'Aye',
      priority: 9,
      due: '2026-08-01T00:00:00+00:00',
    })
    const todayHigh = task({
      id: 3,
      summary: 'Zed',
      priority: 1,
      due: '2026-08-19T00:00:00+00:00',
    })
    const todayLow = task({
      id: 4,
      summary: 'Aye',
      priority: 9,
      due: '2026-08-19T00:00:00+00:00',
    })
    const groups = groupTasks([overdueLow, overdueHigh, todayLow, todayHigh], {
      view: 'all',
      now,
      sortKeys: [{ field: 'priority', dir: 'asc' }],
    })
    expect(groups.map((group) => group.kind)).toEqual(['overdue', 'dated'])
    expect(groups[0]?.items.map((row) => row.id)).toEqual([1, 2])
    expect(groups[1]?.items.map((row) => row.id)).toEqual([3, 4])
  })

  it('非重复待办有 due 时用截止日期分组，不用起始日', () => {
    const spanned = task({
      id: 13,
      due: '2026-08-21T00:00:00+00:00',
      instance_start: '2026-08-17T00:00:00+00:00',
      instance_end: '2026-08-18T00:00:00+00:00',
    })
    expect(occurrenceDueKey(spanned)).toBe('2026-08-21')
    expect(isTaskOverdue(spanned, now, 'UTC')).toBe(false)
    const groups = groupTasks([spanned], { view: 'all', now })
    expect(groups[0]?.kind).toBe('dated')
    expect(groups[0]?.dateKey).toBe('2026-08-21')
  })

  it('没有 instance_start 时回退到 due', () => {
    const onlyDue = task({
      id: 12,
      due: '2026-08-19T00:00:00+00:00',
      instance_start: null,
      instance_end: null,
    })
    expect(occurrenceDueKey(onlyDue)).toBe('2026-08-19')
    const groups = groupTasks([onlyDue], { view: 'today', now })
    expect(groups[0]?.kind).toBe('dated')
    expect(groups[0]?.dateKey).toBe('2026-08-19')
  })
})

describe('账号时区截止边界', () => {
  const zone = 'America/New_York'
  const timed = task({ due: '2026-03-08T01:45:00-05:00', is_all_day: false })
  it('按绝对时刻判断，跳过夏令时缺失的一小时', () => {
    for (const instant of ['2026-03-08T06:44:59Z', '2026-03-08T06:45:00Z']) {
      expect(isTaskOverdue(timed, new Date(instant), zone)).toBe(false)
    }
    expect(isTaskOverdue(timed, new Date('2026-03-08T06:45:01Z'), zone)).toBe(true)
    expect(overdueMs(timed, new Date('2026-03-08T07:15:00Z'), zone)).toBe(30 * 60_000)
  })

  it.each([
    ['2026-03-08', '2026-03-09T04:00:00Z'],
    ['2026-11-01', '2026-11-02T05:00:00Z'],
  ])('当地日期 %s 次日零点切换', (due, midnight) => {
    const item = task({ due })
    expect(isTaskOverdue(item, new Date(Date.parse(midnight) - 1), zone)).toBe(false)
    expect(overdueMs(item, new Date(midnight), zone)).toBe(0)
  })

  it('只有开始的任务保留今日分组', () => {
    const startOnly = task({ due: null, instance_start: '2026-08-19', status: 'COMPLETED' })
    expect(groupTasks([startOnly], { view: 'today', now, timeZone: 'UTC' })[0]?.kind).toBe(
      'completed',
    )
  })

  it('排除完成、取消和仅开始的待办', () => {
    for (const patch of [
      { status: 'CANCELLED' },
      { status: 'COMPLETED' },
      { percent_complete: 100 },
      { due: null },
    ]) {
      expect(isTaskOverdue({ ...timed, ...patch }, new Date('2026-03-09T07:00:00Z'), zone)).toBe(
        false,
      )
    }
  })
})

describe('项目中的多级待办', () => {
  const links = new Map([
    [2, { resource_id: 2, project_id: null, parent_id: 1 }],
    [3, { resource_id: 3, project_id: null, parent_id: 2 }],
  ])
  const root = task({ id: 1 })
  const child = task({ id: 2, due: null, undated: true })
  const leaf = task({ id: 3 })
  const groups = (items: TaskOccurrenceOut[]) => groupTasks(items, { view: 'all', now })
  it('跨日期组展开，收起后不重复显示', () => {
    const all = groups([leaf, child, root])
    const tree = taskTree(all, links, new Set())
    expect(tree.groups.flatMap((g) => g.items.map((item) => item.id))).toEqual([1, 2, 3])
    expect(tree.rows.get(3)?.depth).toBe(2)
    expect(taskTree(all, links, new Set([1])).groups.flatMap((g) => g.items)).toEqual([root])
  })
  it('父项不在当前页或已完成时，子项仍可独立显示', () => {
    const completed = { ...root, status: 'COMPLETED' }
    for (const items of [
      [leaf, child],
      [leaf, child, completed],
    ]) {
      const tree = taskTree(groups(items), links, new Set([1]))
      expect(tree.rows.get(2)?.depth).toBe(0)
      expect(tree.rows.get(3)?.depth).toBe(1)
    }
  })
})
