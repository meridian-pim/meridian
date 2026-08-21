import { describe, expect, it } from 'vitest'

import { inclusiveEndToExclusive } from '../eventTime'
import { buildEventPatch, fcRangeToFormTimes, fcRangeToTimeFields } from '../eventPatch'

describe('buildEventPatch reminder_minutes', () => {
  it('omits reminder_minutes when the control was not touched', () => {
    const body = buildEventPatch({
      summary: 'new title',
      reminderDirty: false,
      reminderMinutes: 15,
      alarmComplexity: 'simple',
      scope: 'all',
      recurrenceId: null,
    })
    expect(body.reminder_minutes).toBeUndefined()
    expect(body.summary).toBe('new title')
    expect(body.scope).toBe('all')
  })

  it('omits reminder_minutes for complex alarms even when dirty', () => {
    const body = buildEventPatch({
      reminderDirty: true,
      reminderMinutes: 0,
      alarmComplexity: 'complex',
      scope: 'all',
      recurrenceId: null,
    })
    expect(body.reminder_minutes).toBeUndefined()
  })

  it('includes reminder_minutes when the user changed a simple alarm on the whole series', () => {
    const body = buildEventPatch({
      reminderDirty: true,
      reminderMinutes: 0,
      alarmComplexity: 'simple',
      scope: 'all',
      recurrenceId: null,
    })
    expect(body.reminder_minutes).toBe(0)
  })

  it('includes reminder_minutes for this_and_future when the user changed a simple alarm', () => {
    const body = buildEventPatch({
      reminderDirty: true,
      reminderMinutes: 10,
      alarmComplexity: 'simple',
      scope: 'this_and_future',
      recurrenceId: '20260819T010000Z',
    })
    expect(body.reminder_minutes).toBe(10)
    expect(body.recurrence_id).toBe('20260819T010000Z')
    expect(body.scope).toBe('this_and_future')
  })
})

describe('fcRangeToFormTimes all-day exclusive end', () => {
  it('one-day FullCalendar selection becomes a single inclusive date', () => {
    expect(fcRangeToFormTimes('2026-08-21', '2026-08-22', true)).toEqual({
      start: '2026-08-21',
      end: '2026-08-21',
    })
    expect(fcRangeToTimeFields('2026-08-21', '2026-08-22', true, 'UTC')).toMatchObject({
      dtstart: '2026-08-21',
      dtend: '2026-08-22',
    })
    const form = fcRangeToFormTimes('2026-08-21', '2026-08-22', true)
    expect(inclusiveEndToExclusive(form.end, true)).toBe('2026-08-22')
  })

  it('two-day FullCalendar selection keeps both inclusive dates', () => {
    expect(fcRangeToFormTimes('2026-08-21', '2026-08-23', true)).toEqual({
      start: '2026-08-21',
      end: '2026-08-22',
    })
    const form = fcRangeToFormTimes('2026-08-21', '2026-08-23', true)
    expect(inclusiveEndToExclusive(form.end, true)).toBe('2026-08-23')
    expect(fcRangeToTimeFields('2026-08-21', '2026-08-23', true, 'UTC').dtend).toBe('2026-08-23')
  })
})
