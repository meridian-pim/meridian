import type { TaskOccurrenceOut } from '@/api/tasks'
import { isCancelledStatus } from '@/components/tasks/dates'
import { inTodayWindow, isTaskCompleted, occurrenceDueKey } from '@/components/tasks/grouping'

export interface OverviewRecentTasks {
  offset: number
  date: string
  items: TaskOccurrenceOut[]
}

function isActiveIncomplete(item: TaskOccurrenceOut): boolean {
  return !isTaskCompleted(item) && !isCancelledStatus(item.status)
}

function sortByDueThenSummary(items: TaskOccurrenceOut[]): TaskOccurrenceOut[] {
  return [...items].sort((a, b) => {
    const dueA = occurrenceDueKey(a) ?? '9999-99-99'
    const dueB = occurrenceDueKey(b) ?? '9999-99-99'
    if (dueA !== dueB) return dueA.localeCompare(dueB)
    return (a.summary ?? '').localeCompare(b.summary ?? '', 'zh')
  })
}

export function selectRecentTasks(
  items: readonly TaskOccurrenceOut[],
  todayYmd: string,
  recentDayKeys: readonly string[],
  options: { includeCompleted?: boolean } = {},
): OverviewRecentTasks {
  const pool = options.includeCompleted
    ? items.filter((item) => !isCancelledStatus(item.status))
    : items.filter(isActiveIncomplete)
  const todayItems = pool.filter((item) => inTodayWindow(item, todayYmd))
  if (todayItems.length > 0) {
    return { offset: 0, date: todayYmd, items: sortByDueThenSummary(todayItems) }
  }

  for (let offset = 1; offset < recentDayKeys.length; offset += 1) {
    const date = recentDayKeys[offset]
    if (!date) continue
    const matches = pool.filter((item) => occurrenceDueKey(item) === date)
    if (matches.length > 0) {
      return { offset, date, items: sortByDueThenSummary(matches) }
    }
  }

  return { offset: 0, date: todayYmd, items: [] }
}
