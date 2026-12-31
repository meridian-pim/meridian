import type { TimeType } from '@/api/events'
import type { AlarmComplexity, RecurrenceScope, TaskPatchIn } from '@/api/tasks'
import { taskDateValueForPatch } from '@/components/tasks/dates'
import { reminderPatchField } from '@/lib/reminder'
import type { AlarmSpec } from '@/lib/alarms'

export interface TaskPatchDraft {
  projectId?: number | null
  originalProjectId?: number | null
  projectRevision?: string | null
  summary: string
  originalSummary: string | null
  description: string
  originalDescription: string | null
  dtstart: string | null
  originalDtstart: string | null
  originalDtstartRaw: string | null
  due: string | null
  originalDue: string | null
  originalDueRaw: string | null
  allDay: boolean
  originalAllDay: boolean
  tzid: string
  originalTzid: string | null
  timeType: TimeType | null
  priority: number | null
  originalPriority: number | null
  percentComplete: number | null
  originalPercentComplete: number | null
  tags: string[]
  originalTags: string[]
  calendarId: number
  originalCalendarId: number
  rrule: string | null
  originalRrule: string | null
  reminderDirty: boolean
  reminderMinutes: number | null
  alarms: AlarmSpec[]
  alarmComplexity: AlarmComplexity
  scope: RecurrenceScope
  recurrenceId: string | null
}

export function sameTags(a: string[], b: string[]): boolean {
  if (a.length !== b.length) return false
  const left = [...a].map((item) => item.toLowerCase()).sort()
  const right = [...b].map((item) => item.toLowerCase()).sort()
  return left.every((item, index) => item === right[index])
}

function datesChanged(draft: TaskPatchDraft): boolean {
  return (
    (draft.dtstart ?? null) !== (draft.originalDtstart ?? null) ||
    (draft.due ?? null) !== (draft.originalDue ?? null) ||
    draft.allDay !== draft.originalAllDay ||
    (!draft.allDay && (draft.tzid ?? '') !== (draft.originalTzid ?? ''))
  )
}

function samePercent(a: number | null, b: number | null): boolean {
  return (a ?? 0) === (b ?? 0)
}

/**
 * 组装 PATCH。`reminder_minutes` 只在用户动过提醒控件、且不是 complex 时出现。
 */
export function buildTaskPatch(draft: TaskPatchDraft): TaskPatchIn {
  const body: TaskPatchIn = {
    scope: draft.scope,
  }
  if (draft.recurrenceId && draft.scope !== 'all') {
    body.recurrence_id = draft.recurrenceId
  }
  if (draft.summary.trim() && draft.summary.trim() !== (draft.originalSummary ?? '').trim()) {
    body.summary = draft.summary.trim()
  }

  if ((draft.description || '') !== (draft.originalDescription ?? '')) {
    body.description = draft.description.trim() ? draft.description : null
  }
  if (datesChanged(draft)) {
    const tzid = draft.tzid || 'UTC'
    body.dtstart = taskDateValueForPatch(draft.dtstart, draft.allDay, tzid)
    body.due = taskDateValueForPatch(draft.due, draft.allDay, tzid)
    if (draft.allDay !== draft.originalAllDay) {
      body.time_type = draft.allDay ? 'date' : 'zoned'
    } else if (!draft.allDay) {
      body.time_type = 'zoned'
    } else if (body.dtstart != null || body.due != null) {
      body.time_type = 'date'
    }
    if (!draft.allDay) body.tzid = draft.tzid
  }
  if (draft.priority !== draft.originalPriority) body.priority = draft.priority
  if (!samePercent(draft.percentComplete, draft.originalPercentComplete)) {
    body.percent_complete = draft.percentComplete ?? 0
  }
  if (!sameTags(draft.tags, draft.originalTags)) body.categories = draft.tags
  if (draft.calendarId !== draft.originalCalendarId) body.calendar_id = draft.calendarId
  if ((draft.rrule ?? null) !== (draft.originalRrule ?? null)) body.rrule = draft.rrule

  if (draft.reminderDirty) body.alarms = draft.alarms
  else Object.assign(body, reminderPatchField(false, draft.reminderMinutes, draft.alarmComplexity))
  return body
}

export function patchHasWritableFields(body: TaskPatchIn): boolean {
  return Object.keys(body).some((key) => key !== 'scope' && key !== 'recurrence_id')
}
