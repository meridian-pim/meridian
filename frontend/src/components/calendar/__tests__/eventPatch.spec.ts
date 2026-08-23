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
  const shanghai = 'Asia/Shanghai'

  it('点 12 日 → 表单 12–12、API DTEND=13', () => {
    expect(fcRangeToFormTimes('2026-08-12', '2026-08-13', true, shanghai)).toEqual({
      start: '2026-08-12',
      end: '2026-08-12',
    })
    expect(fcRangeToTimeFields('2026-08-12', '2026-08-13', true, shanghai)).toMatchObject({
      dtstart: '2026-08-12',
      dtend: '2026-08-13',
    })
    const form = fcRangeToFormTimes('2026-08-12', '2026-08-13', true, shanghai)
    expect(inclusiveEndToExclusive(form.end, true)).toBe('2026-08-13')
  })

  it('one-day FullCalendar selection becomes a single inclusive date', () => {
    expect(fcRangeToFormTimes('2026-08-21', '2026-08-22', true, shanghai)).toEqual({
      start: '2026-08-21',
      end: '2026-08-21',
    })
    expect(fcRangeToTimeFields('2026-08-21', '2026-08-22', true, shanghai)).toMatchObject({
      dtstart: '2026-08-21',
      dtend: '2026-08-22',
    })
    const form = fcRangeToFormTimes('2026-08-21', '2026-08-22', true, shanghai)
    expect(inclusiveEndToExclusive(form.end, true)).toBe('2026-08-22')
  })

  it('two-day FullCalendar selection keeps both inclusive dates', () => {
    expect(fcRangeToFormTimes('2026-08-21', '2026-08-23', true, shanghai)).toEqual({
      start: '2026-08-21',
      end: '2026-08-22',
    })
    const form = fcRangeToFormTimes('2026-08-21', '2026-08-23', true, shanghai)
    expect(inclusiveEndToExclusive(form.end, true)).toBe('2026-08-23')
    expect(fcRangeToTimeFields('2026-08-21', '2026-08-23', true, shanghai).dtend).toBe('2026-08-23')
  })

  it('上海全天 UTC 瞬间点 21 日 → 表单 21–21，不是 21–20', () => {
    expect(
      fcRangeToFormTimes('2026-08-20T16:00:00.000Z', '2026-08-21T16:00:00.000Z', true, shanghai),
    ).toEqual({
      start: '2026-08-21',
      end: '2026-08-21',
    })
    expect(
      fcRangeToTimeFields('2026-08-20T16:00:00.000Z', '2026-08-21T16:00:00.000Z', true, shanghai),
    ).toMatchObject({
      dtstart: '2026-08-21',
      dtend: '2026-08-22',
    })
  })

  it('已经是闭区间的同一天不再减一天', () => {
    expect(fcRangeToFormTimes('2026-08-12', '2026-08-12', true, shanghai)).toEqual({
      start: '2026-08-12',
      end: '2026-08-12',
    })
    expect(fcRangeToTimeFields('2026-08-12', '2026-08-12', true, shanghai).dtend).toBe('2026-08-13')
  })
})
