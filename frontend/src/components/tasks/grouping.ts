import type { TaskOccurrenceOut } from '@/api/tasks'
import { calendarDateKey, isCancelledStatus, isCompletedStatus, todayKey } from '@/components/tasks/dates'
import type { TaskView } from '@/components/tasks/urlState'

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
}

export function occurrenceDueKey(
  item: Pick<TaskOccurrenceOut, 'due' | 'instance_start' | 'is_all_day' | 'undated'>,
): string | null {
  if (item.undated) return null
  return calendarDateKey(item.due ?? item.instance_start, item.is_all_day)
}

export function isTaskCompleted(item: Pick<TaskOccurrenceOut, 'status' | 'percent_complete'>): boolean {
  return isCompletedStatus(item.status) || item.percent_complete === 100
}

export function isTaskOverdue(
  item: Pick<
    TaskOccurrenceOut,
    'due' | 'instance_start' | 'is_all_day' | 'status' | 'percent_complete' | 'undated'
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

function applyView(items: TaskOccurrenceOut[], view: TaskView, today: string): TaskOccurrenceOut[] {
  if (view === 'completed') return items.filter((item) => isTaskCompleted(item))
  if (view === 'today') {
    return items.filter(
      (item) => inTodayWindow(item, today) || (isTaskCompleted(item) && occurrenceDueKey(item) === today),
    )
  }
  if (view === 'upcoming') return items.filter((item) => !isTaskCompleted(item))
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

/**
 * 逾期一组（默认展开）；按到期日分组；无日期一组；已完成默认折叠。
 * 已完成视图里按日期分组，不做逾期强调。
 */
export function groupTasks(items: TaskOccurrenceOut[], options: GroupTasksOptions): TaskGroup[] {
  const now = options.now ?? new Date()
  const today = todayKey(now)
  const overdueOnly = options.overdueFilter === true

  let filtered = applyView(items, options.view, today)
  if (overdueOnly) filtered = filtered.filter((item) => isTaskOverdue(item, today))

  if (options.view === 'completed') {
    const byDate = new Map<string, TaskOccurrenceOut[]>()
    const undated: TaskOccurrenceOut[] = []
    for (const item of sortItems(filtered)) {
      const key = occurrenceDueKey(item)
      if (!key) {
        undated.push(item)
        continue
      }
      const list = byDate.get(key) ?? []
      list.push(item)
      byDate.set(key, list)
    }
    const groups: TaskGroup[] = [...byDate.entries()].map(([dateKey, groupItems]) => ({
      id: `dated:${dateKey}`,
      kind: 'dated',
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

  for (const item of sortItems(filtered)) {
    if (isTaskCompleted(item)) {
      completed.push(item)
      continue
    }
    if (isTaskOverdue(item, today)) {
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
  for (const [dateKey, groupItems] of byDate) {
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
    groups.push({
      id: 'completed',
      kind: 'completed',
      dateKey: null,
      items: completed,
      defaultCollapsed: true,
    })
  }
  return groups
}
