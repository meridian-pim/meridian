import { parseDate, parseDateTime } from '@internationalized/date'
import { createContact } from '@/api/contacts'
import { createEvent } from '@/api/events'
import { createTask } from '@/api/tasks'
import { createTimeRecord } from '@/api/time'
import {
  dateTimeLocalToIso,
  dateTimeLocalToOffsetIso,
  isoToDateTimeLocal,
} from '@/components/calendar/eventTime'
import { repeats, type Fields, type Kind } from './quickLine'

export interface QuickDraft extends Fields {
  kind: Kind
  title: string
  target: number
  description: string
  location: string
  phone: string
  email: string
  parent?: { id: number; revision: string }
}

export function suggestedEnd(start: string) {
  if (!start) return ''
  return start.includes('T')
    ? parseDateTime(start).add({ hours: 1 }).toString().slice(0, 16)
    : parseDate(start).add({ days: 1 }).toString()
}

// 只在各自的分支构造白名单载荷。时间段必须完整，不能走隐式启动计时路径。
export function writeQuick(d: QuickDraft, zone: string, invalid: string) {
  const summary = d.title
  if (!summary.trim() || (!d.target && d.kind !== 'time')) throw new Error(invalid)
  const categories = [...new Set(d.tags)]
  if (d.kind === 'contact')
    return createContact({
      addressbook_id: d.target,
      fn: summary,
      notes: d.description || null,
      categories,
      phones: d.phone ? [{ value: d.phone, preferred: true }] : [],
      emails: d.email ? [{ value: d.email, preferred: true }] : [],
    })
  function instant(v: string) {
    if (!v.includes('T')) throw new Error(invalid)
    const value = dateTimeLocalToIso(v, zone)
    if (isoToDateTimeLocal(value, zone) !== v) throw new Error(invalid)
    return value
  }
  if (d.kind === 'time') {
    const started_at = instant(d.start),
      ended_at = instant(d.end)
    if (ended_at <= started_at || Date.parse(ended_at) > Date.now()) throw new Error(invalid)
    return createTimeRecord({ description: summary, started_at, ended_at, project_id: d.project })
  }
  const finish = d.kind === 'event' ? d.end : d.due
  if (
    (d.kind === 'event' && (!d.start || !finish)) ||
    (d.start &&
      finish &&
      (d.start.includes('T') !== finish.includes('T') ||
        finish < d.start ||
        (d.kind === 'event' && finish === d.start)))
  )
    throw new Error(invalid)
  if ((d.repeat || d.reminder) && !d.start) throw new Error(invalid)
  const timed = (d.start || finish).includes('T')
  function value(v: string) {
    if (!v) return null
    if (!timed) return v
    instant(v)
    return dateTimeLocalToOffsetIso(v, zone)
  }
  const base = {
    summary,
    calendar_id: d.target,
    categories,
    description: d.description || null,
    location: d.location || null,
    priority: d.priority || null,
    rrule: repeats[d.repeat] ?? null,
    reminder_minutes: d.reminder ? Number(d.reminder) : null,
    tzid: timed ? zone : null,
  }
  const type = timed ? 'zoned' : 'date'
  if (d.kind === 'event')
    return createEvent({
      ...base,
      project_id: d.project,
      time_type: type,
      dtstart: value(d.start)!,
      dtend: value(finish),
    })
  return createTask({
    ...base,
    dtstart: value(d.start),
    due: value(finish),
    time_type: d.start || finish ? type : null,
    organization:
      d.project || d.parent
        ? {
            project_id: d.project,
            ...(d.parent ? { parent_id: d.parent.id, parent_revision: d.parent.revision } : {}),
          }
        : null,
  })
}
