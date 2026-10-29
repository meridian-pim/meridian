import type { TaskOccurrenceOut } from '@/api/tasks'
import { occurrenceRowKey } from '@/components/tasks/complete'
import { calendarDateKey, isCancelledStatus, isCompletedStatus, todayKey } from '@/components/tasks/dates'
import { sortTaskItems, type TaskSortKey } from '@/components/tasks/sort'
import type { TaskView } from '@/components/tasks/urlState'
import { addDaysYmd } from '@/lib/datetime'

export type TaskGroupKind = 'overdue' | 'dated' | 'undated' | 'completed'

export interface TaskGroup {
  id: string
  kind: TaskGroupKind
  dateKey: string | null
  items: TaskOccurrenceOut[]
  defaultCollapsed: boolean
}

export interface GroupTasksOptions {
  view: TaskView
  now?: Date
  overdueFilter?: boolean
  heldKeys?: ReadonlySet<string>
  sortKeys?: readonly TaskSortKey[]
}

/** 将至视图的前瞻天数（含第 N 天）。 */
export const UPCOMING_DAYS = 90
/** 「全部」相对今天的过去窗口（天）。 */
export const ALL_PAST_DAYS = 30
/** 「全部」相对今天的未来窗口（天）。 */
export const ALL_FUTURE_DAYS = 730

type OccurrenceDueFields = Pick<
  TaskOccurrenceOut,
  'due' | 'instance_start' | 'is_all_day' | 'undated' | 'recurrence_id'
>

/** 截止语义：有 due 用 due；重复实例用实例时间，不用母件 due。 */
export function occurrenceDueIso(item: OccurrenceDueFields): string | null {
  if (item.undated) return null
  if (item.recurrence_id) return item.instance_start ?? item.due
  return item.due ?? item.instance_start
}

export function occurrenceDueKey(item: OccurrenceDueFields): string | null {
  const iso = occurrenceDueIso(item)
  if (!iso) return null
  return calendarDateKey(iso, item.is_all_day)
}

export function isTaskCompleted(item: Pick<TaskOccurrenceOut, 'status' | 'percent_complete'>): boolean {
  return isCompletedStatus(item.status) || item.percent_complete === 100
}

export function isTaskOverdue(
  item: Pick<
    TaskOccurrenceOut,
    'due' | 'instance_start' | 'is_all_day' | 'status' | 'percent_complete' | 'undated' | 'recurrence_id'
  >,
  today: string,
): boolean {
  if (item.undated) return false
  if (isTaskCompleted(item) || isCancelledStatus(item.status)) return false
  const due = occurrenceDueKey(item)
  return due != null && due < today
}

export function inTodayWindow(
  item: TaskOccurrenceOut,
  today: string,
): boolean {
  if (isTaskOverdue(item, today)) return true
  const due = occurrenceDueKey(item)
  return due === today
}

function createdDueDateKey(due: string | null): string | null {
  if (due == null || due === '') return null
  const isDateOnly = /^\d{4}-\d{2}-\d{2}$/.test(due)
  return calendarDateKey(due, isDateOnly)
}

export function createdTaskVisibleInView(view: TaskView, due: string | null, now: Date): boolean {
  if (view === 'completed') return false
  const today = todayKey(now)
  const dueKey = createdDueDateKey(due)
  if (view === 'today') {
    return dueKey == null || dueKey <= today
  }
  if (view === 'upcoming') {
    if (dueKey == null || dueKey <= today) return false
    return dueKey <= addDaysYmd(today, UPCOMING_DAYS)
  }
  if (dueKey == null) return true
  const start = addDaysYmd(today, -ALL_PAST_DAYS)
  const end = addDaysYmd(today, ALL_FUTURE_DAYS)
  return dueKey >= start && dueKey <= end
}

export function viewForCreatedTask(current: TaskView, due: string | null, now: Date): TaskView {
  if (createdTaskVisibleInView(current, due, now)) return current
  const dueKey = createdDueDateKey(due)
  const today = todayKey(now)
  if (dueKey == null || dueKey <= today) return 'today'
  return 'all'
}

function isHeld(item: Pick<TaskOccurrenceOut, 'id' | 'recurrence_id'>, heldKeys: ReadonlySet<string>): boolean {
  return heldKeys.has(occurrenceRowKey(item))
}

function applyView(
  items: TaskOccurrenceOut[],
  view: TaskView,
  today: string,
  heldKeys: ReadonlySet<string>,
): TaskOccurrenceOut[] {
  if (view === 'completed') return items.filter((item) => isTaskCompleted(item))
  if (view === 'today') {
    return items.filter((item) => {
      if (isHeld(item, heldKeys)) return true
      if (inTodayWindow(item, today)) return true
      if (isTaskCompleted(item) && occurrenceDueKey(item) === today) return true
      if (!isTaskCompleted(item) && occurrenceDueKey(item) == null) return true
      return false
    })
  }
  if (view === 'upcoming') {
    return items.filter((item) => !isTaskCompleted(item) || isHeld(item, heldKeys))
  }
  return items
}

function sortItems(items: TaskOccurrenceOut[]): TaskOccurrenceOut[] {
  return [...items].sort((a, b) => {
    const dueA = occurrenceDueKey(a) ?? '9999-99-99'
    const dueB = occurrenceDueKey(b) ?? '9999-99-99'
    if (dueA !== dueB) return dueA.localeCompare(dueB)
    return (a.summary ?? '').localeCompare(b.summary ?? '', 'zh')
  })
}

function completedSortValue(item: TaskOccurrenceOut): number {
  if (item.undated) return Number.NEGATIVE_INFINITY
  const value = item.instance_start ?? item.instance_end ?? item.due
  if (!value) return Number.NEGATIVE_INFINITY
  const timestamp = Date.parse(value)
  return Number.isNaN(timestamp) ? Number.NEGATIVE_INFINITY : timestamp
}

function sortCompletedItems(items: TaskOccurrenceOut[]): TaskOccurrenceOut[] {
  return [...items].sort((a, b) => {
    const dateA = completedSortValue(a)
    const dateB = completedSortValue(b)
    if (dateA !== dateB) {
      if (dateA === Number.NEGATIVE_INFINITY) return 1
      if (dateB === Number.NEGATIVE_INFINITY) return -1
      return dateB - dateA
    }
    return (a.summary ?? '').localeCompare(b.summary ?? '', 'zh')
  })
}

function isPastDue(
  item: Pick<
    TaskOccurrenceOut,
    'due' | 'instance_start' | 'is_all_day' | 'undated' | 'recurrence_id'
  >,
  today: string,
): boolean {
  const due = occurrenceDueKey(item)
  return due != null && due < today
}

/**
 * 逾期一组（默认展开）；按到期日分组；无日期一组；已完成默认折叠。
 * 已完成视图里按日期分组，不做逾期强调。
 * 刚勾选完成的行（heldKeys）仍按到期日落在逾期/按日/无日期组，不进折叠的已完成组。
 */
export function groupTasks(items: TaskOccurrenceOut[], options: GroupTasksOptions): TaskGroup[] {
  const now = options.now ?? new Date()
  const today = todayKey(now)
  const overdueOnly = options.overdueFilter === true
  const heldKeys = options.heldKeys ?? new Set<string>()

  let filtered = applyView(items, options.view, today, heldKeys)
  if (overdueOnly) {
    filtered = filtered.filter((item) => {
      if (isTaskOverdue(item, today)) return true
      return isHeld(item, heldKeys) && isPastDue(item, today)
    })
  }

  const sorted = options.sortKeys?.length
    ? sortTaskItems(filtered, options.sortKeys)
    : options.view === 'completed'
      ? sortCompletedItems(filtered)
      : sortItems(filtered)

  if (options.view === 'completed') {
    const byDate = new Map<string, TaskOccurrenceOut[]>()
    const undated: TaskOccurrenceOut[] = []
    for (const item of sorted) {
      const key = occurrenceDueKey(item)
      if (!key) {
        undated.push(item)
        continue
      }
      const list = byDate.get(key) ?? []
      list.push(item)
      byDate.set(key, list)
    }
    const groups: TaskGroup[] = [...byDate.entries()]
      .sort(([a], [b]) =>
        options.sortKeys?.length ? a.localeCompare(b) : b.localeCompare(a),
      )
      .map(([dateKey, groupItems]) => ({
        id: `dated:${dateKey}`,
        kind: 'dated' as const,
        dateKey,
        items: groupItems,
        defaultCollapsed: false,
      }))
    if (undated.length > 0) {
      groups.push({
        id: 'undated',
        kind: 'undated',
        dateKey: null,
        items: undated,
        defaultCollapsed: false,
      })
    }
    return groups
  }

  const overdue: TaskOccurrenceOut[] = []
  const undated: TaskOccurrenceOut[] = []
  const completed: TaskOccurrenceOut[] = []
  const byDate = new Map<string, TaskOccurrenceOut[]>()

  for (const item of sorted) {
    if (isTaskCompleted(item) && !isHeld(item, heldKeys)) {
      completed.push(item)
      continue
    }
    if (isTaskOverdue(item, today) || (isHeld(item, heldKeys) && isPastDue(item, today))) {
      overdue.push(item)
      continue
    }
    const key = occurrenceDueKey(item)
    if (!key) {
      undated.push(item)
      continue
    }
    const list = byDate.get(key) ?? []
    list.push(item)
    byDate.set(key, list)
  }

  const groups: TaskGroup[] = []
  if (overdue.length > 0) {
    groups.push({
      id: 'overdue',
      kind: 'overdue',
      dateKey: null,
      items: overdue,
      defaultCollapsed: false,
    })
  }
  for (const [dateKey, groupItems] of [...byDate.entries()].sort(([a], [b]) => a.localeCompare(b))) {
    groups.push({
      id: `dated:${dateKey}`,
      kind: 'dated',
      dateKey,
      items: groupItems,
      defaultCollapsed: false,
    })
  }
  if (undated.length > 0) {
    groups.push({
      id: 'undated',
      kind: 'undated',
      dateKey: null,
      items: undated,
      defaultCollapsed: false,
    })
  }
  if (completed.length > 0 && options.view !== 'upcoming') {
    const completedItems = options.sortKeys?.length ? completed : sortCompletedItems(completed)
    groups.push({
      id: 'completed',
      kind: 'completed',
      dateKey: null,
      items: completedItems,
      defaultCollapsed: true,
    })
  }
  return groups
}
