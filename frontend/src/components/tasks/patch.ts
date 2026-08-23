import type { TimeType } from '@/api/events'
import type { AlarmComplexity, RecurrenceScope, TaskPatchIn } from '@/api/tasks'
import { dueValueForPatch } from '@/components/tasks/dates'
import { reminderPatchField } from '@/lib/reminder'

export interface TaskPatchDraft {
  summary: string
  originalSummary: string | null
  description: string
  originalDescription: string | null
  due: string | null
  originalDue: string | null
  originalDueRaw: string | null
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

function dueChanged(draft: TaskPatchDraft): boolean {
  return (draft.due ?? null) !== (draft.originalDue ?? null)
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
  if (dueChanged(draft)) {
    const next = dueValueForPatch(draft.due, draft.originalDueRaw, draft.timeType)
    body.due = next.due
    if (next.time_type) body.time_type = next.time_type
  }
  if (draft.priority !== draft.originalPriority) body.priority = draft.priority
  if (!samePercent(draft.percentComplete, draft.originalPercentComplete)) {
    body.percent_complete = draft.percentComplete ?? 0
  }
  if (!sameTags(draft.tags, draft.originalTags)) body.categories = draft.tags
  if (draft.calendarId !== draft.originalCalendarId) body.calendar_id = draft.calendarId
  if ((draft.rrule ?? null) !== (draft.originalRrule ?? null)) body.rrule = draft.rrule

  Object.assign(body, reminderPatchField(draft.reminderDirty, draft.reminderMinutes, draft.alarmComplexity))
  return body
}

export function patchHasWritableFields(body: TaskPatchIn): boolean {
  return Object.keys(body).some((key) => key !== 'scope' && key !== 'recurrence_id')
}
