import { isReadonlyCollection, type Collection } from '@/api/collections'
import { fetchTasks, type TaskOccurrenceOut } from '@/api/tasks'
import type { PriorityBand } from '@/components/tasks/priority'
import { addDaysYmd, eventDayKey } from '@/lib/datetime'

import { isOccurrenceCompleted } from './occurrence'
import type { CalendarEvent } from './types'

const TASK_ID_PREFIX = 'task:'

export function taskCalendarEventId(task: Pick<TaskOccurrenceOut, 'id' | 'recurrence_id'>): string {
  return task.recurrence_id
    ? `${TASK_ID_PREFIX}${task.id}:${task.recurrence_id}`
    : `${TASK_ID_PREFIX}${task.id}`
}

export function parseTaskCalendarEventId(
  eventId: string,
): { resourceId: number | string; recurrenceId: string | null } | null {
  if (!eventId.startsWith(TASK_ID_PREFIX)) return null
  const rest = eventId.slice(TASK_ID_PREFIX.length)
  if (!rest) return null
  if (rest.startsWith('uid:')) {
    const recSep = rest.lastIndexOf(':')
    if (recSep > 3) {
      return { resourceId: rest.slice(0, recSep), recurrenceId: rest.slice(recSep + 1) || null }
    }
    return { resourceId: rest, recurrenceId: null }
  }
  const sep = rest.indexOf(':')
  if (sep === -1) {
    const resourceId = Number(rest)
    return Number.isFinite(resourceId) ? { resourceId, recurrenceId: null } : null
  }
  const resourceId = Number(rest.slice(0, sep))
  if (!Number.isFinite(resourceId)) return null
  return { resourceId, recurrenceId: rest.slice(sep + 1) || null }
}

function taskIsAllDay(task: TaskOccurrenceOut): boolean {
  if (task.is_all_day || task.time_type === 'date') return true
  if (task.time_type === 'floating' || task.time_type === 'zoned' || task.time_type === 'utc') {
    return false
  }
  return !task.instance_start
}

function sameTaskTime(left: string, right: string): boolean {
  if (left === right) return true
  const leftTime = Date.parse(left)
  const rightTime = Date.parse(right)
  return Number.isFinite(leftTime) && leftTime === rightTime
}

/** 无日期待办不画上日历；全天按日期显示，定时待办按起止瞬间显示。 */
export function taskToCalendarEvent(
  task: TaskOccurrenceOut,
  collection: Collection | undefined,
  timeZone: string,
): CalendarEvent | null {
  if (task.undated) return null
  const startRaw = task.instance_start ?? task.due
  if (!startRaw) return null
  const readOnly = collection ? isReadonlyCollection(collection) : true
  const allDay = taskIsAllDay(task)
  const recurring = Boolean(task.recurrence_id)
  const endRaw = recurring
    ? (task.instance_end ?? startRaw)
    : (task.due ?? task.instance_end ?? startRaw)
  const isPointTask = sameTaskTime(startRaw, endRaw)
  const taskTimeRole = isPointTask ? (task.due ? 'end' : 'start') : undefined
  let start: string
  let end: string
  if (allDay) {
    start = eventDayKey(startRaw, true, timeZone)
    if (!recurring && task.due) {
      end = addDaysYmd(eventDayKey(task.due, true, timeZone), 1)
    } else if (task.instance_end) {
      end = eventDayKey(task.instance_end, true, timeZone)
    } else {
      end = addDaysYmd(start, 1)
    }
    if (end <= start) end = addDaysYmd(start, 1)
  } else {
    start = task.instance_start ?? startRaw
    end = recurring ? (task.instance_end ?? start) : (task.due ?? task.instance_end ?? start)
  }
  return {
    id: taskCalendarEventId(task),
    title: task.summary ?? '',
    start,
    end,
    allDay,
    color: task.collection_color ?? collection?.color ?? undefined,
    calendarId: String(task.collection_id),
    calendarName: task.collection_name ?? collection?.name ?? undefined,
    readOnly,
    overlay: task.overlay,
    overlayHidden: task.overlay_hidden === true,
    status: task.status,
    cancelled: task.status?.toUpperCase() === 'CANCELLED',
    completed: isOccurrenceCompleted(task),
    hasReminder: task.has_alarms,
    tags: [...task.tags],
    kind: 'task',
    location: task.location ?? undefined,
    previewResourceId: task.is_recurring || task.recurrence_id ? undefined : task.id,
    taskTimeRole,
  }
}

/** 按时间窗分页查询待办 occurrence；可选择是否保留无日期待办。 */
export async function fetchTaskOccurrencesInWindow(
  window: { start: string; end: string },
  signal?: AbortSignal,
  options: {
    projectId?: number
    includeUndated?: boolean
    includeCompleted?: boolean
    calendars?: number[]
    tags?: string[]
    q?: string
    priority?: PriorityBand[]
  } = {},
): Promise<TaskOccurrenceOut[]> {
  const items: TaskOccurrenceOut[] = []
  let cursor: string | null | undefined
  do {
    const page = await fetchTasks(
      {
        view: 'all',
        start: window.start,
        end: window.end,
        limit: 200,
        ...(options.projectId ? { project_id: options.projectId } : {}),
        cursor,
        ...(options.includeCompleted ? { include_completed: true } : {}),
        ...(options.includeUndated === undefined
          ? {}
          : { include_undated: options.includeUndated }),
        ...(options.calendars && options.calendars.length > 0
          ? { calendars: options.calendars }
          : {}),
        ...(options.tags && options.tags.length > 0 ? { tags_any: options.tags } : {}),
        ...(options.q ? { q: options.q } : {}),
        ...(options.priority && options.priority.length > 0 ? { priority: options.priority } : {}),
      },
      signal,
    )
    items.push(...page.items)
    cursor = page.next_cursor
  } while (cursor)
  return items
}
