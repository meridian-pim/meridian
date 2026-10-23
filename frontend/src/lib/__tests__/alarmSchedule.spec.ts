import { describe, expect, it } from 'vitest'

import { alarmNotificationKey, alarmTriggerAt, type AlarmOccurrence } from '../alarmSchedule'
import type { AlarmSpec } from '../alarms'

const occurrence: AlarmOccurrence = {
  kind: 'event',
  id: 12,
  recurrenceId: '2026-03-09T09:00:00-04:00',
  start: '2026-03-09T09:00:00-04:00',
  end: '2026-03-09T10:30:00-04:00',
}

describe('calendar alarm scheduling', () => {
  it('applies signed offsets to the selected start or end instant', () => {
    const startAlarm: AlarmSpec = { trigger_type: 'relative', related: 'START', offset_minutes: -15 }
    const endAlarm: AlarmSpec = { trigger_type: 'relative', related: 'END', offset_minutes: 10 }
    expect(alarmTriggerAt(startAlarm, occurrence, 'America/New_York')).toBe(Date.parse('2026-03-09T08:45:00-04:00'))
    expect(alarmTriggerAt(endAlarm, occurrence, 'America/New_York')).toBe(Date.parse('2026-03-09T10:40:00-04:00'))
  })

  it('resolves date-only occurrences in the calendar timezone', () => {
    const allDay: AlarmOccurrence = { ...occurrence, start: '2026-03-09', end: '2026-03-10' }
    const alarm: AlarmSpec = { trigger_type: 'relative', related: 'START', offset_minutes: 0 }
    expect(alarmTriggerAt(alarm, allDay, 'America/New_York')).toBe(Date.parse('2026-03-09T04:00:00Z'))
  })

  it('uses absolute instants and deduplicates them across recurrence instances', () => {
    const alarm: AlarmSpec = { trigger_type: 'absolute', related: 'START', at: '2026-03-09T12:00:00Z' }
    const otherInstance = { ...occurrence, recurrenceId: '2026-03-10T09:00:00-04:00' }
    const at = alarmTriggerAt(alarm, occurrence, 'America/New_York')!
    expect(at).toBe(Date.parse('2026-03-09T12:00:00Z'))
    expect(alarmNotificationKey(occurrence, alarm, 0, at)).toBe(alarmNotificationKey(otherInstance, alarm, 0, at))
  })
})
