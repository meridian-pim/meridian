import type { AlarmSpec } from './alarms'
import { dateTimeLocalToOffsetIso } from '@/components/calendar/eventTime'

export interface AlarmOccurrence {
  kind: 'event' | 'task'
  id: number | string
  recurrenceId: string | null
  start: string | null
  end: string | null
}

export function alarmTriggerAt(
  alarm: AlarmSpec,
  occurrence: AlarmOccurrence,
  timezone: string,
): number | null {
  if (alarm.trigger_type === 'absolute') {
    const absolute = alarm.at ? Date.parse(alarm.at) : NaN
    return Number.isFinite(absolute) ? absolute : null
  }
  // nosemgrep: nodejs_scan.javascript-dos-rule-regex_dos
  const value = alarm.related === 'END' ? occurrence.end : occurrence.start
  if (!value) return null
  const iso = /^\d{4}-\d{2}-\d{2}$/.test(value)
    ? dateTimeLocalToOffsetIso(`${value}T00:00`, timezone)
    : value
  const anchor = Date.parse(iso)
  if (!Number.isFinite(anchor) || !Number.isSafeInteger(alarm.offset_minutes)) return null
  return anchor + (alarm.offset_minutes ?? 0) * 60_000
}

export function alarmNotificationKey(
  occurrence: AlarmOccurrence,
  alarm: AlarmSpec,
  index: number,
  trigger: number,
): string {
  const resource = `${occurrence.kind}:${occurrence.id}`
  const instance = alarm.trigger_type === 'absolute' ? 'absolute' : occurrence.recurrenceId ?? 'master'
  return `${resource}:${instance}:${index}:${trigger}`
}
