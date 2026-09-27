import { describe, expect, it } from 'vitest'

import type { EventOccurrenceOut } from '@/api/events'

import { inclusiveEndToExclusive } from '../eventTime'
import {
  buildEventPatch,
  fcRangeToFormTimes,
  fcRangeToTimeFields,
  formTimesToFcSelect,
  timeFieldsFromOccurrence,
  undoTargetFromWrite,
} from '../eventPatch'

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

  it('includes priority when passed', () => {
    const body = buildEventPatch({
      priority: 1,
      reminderDirty: false,
      reminderMinutes: null,
      alarmComplexity: 'none',
      scope: 'all',
      recurrenceId: null,
    })
    expect(body.priority).toBe(1)
  })
})

describe('fcRangeToFormTimes all-day exclusive end', () => {
  const shanghai = 'Asia/Shanghai'

  it('formTimesToFcSelect round-trips all-day inclusive dates', () => {
    const form = fcRangeToFormTimes('2026-08-12', '2026-08-13', true, shanghai)
    expect(formTimesToFcSelect(form.start, form.end, true, shanghai)).toEqual({
      start: '2026-08-12',
      end: '2026-08-13',
      allDay: true,
    })
  })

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

describe('time change undo helpers', () => {
  it('maps an occurrence back to the PATCH time fields', () => {
    const occ = {
      id: 1,
      uid: 'u',
      collection_id: 1,
      recurrence_id: null,
      instance_start: '2026-08-21T01:00:00.000Z',
      instance_end: '2026-08-21T02:00:00.000Z',
      summary: 'Standup',
      status: 'CONFIRMED',
      tags: [],
      etag: '"e"',
      location: null,
      time_type: 'zoned',
      is_all_day: false,
      tzid: 'Asia/Shanghai',
      is_recurring: false,
      has_alarms: false,
      due: null,
      priority: null,
      percent_complete: null,
      collection_name: 'Work',
      collection_color: null,
      overlay: 'none',
      overlay_hidden: false,
    } satisfies EventOccurrenceOut
    expect(timeFieldsFromOccurrence(occ, undefined, 'Asia/Shanghai')).toMatchObject({
      dtstart: '2026-08-21T01:00:00.000Z',
      dtend: '2026-08-21T02:00:00.000Z',
      time_type: 'zoned',
    })
  })

  it('split write undoes the new exception; plain write keeps scope', () => {
    expect(
      undoTargetFromWrite(
        { id: 1, href: '/e/1', etag: '"n"', collection_id: 1 },
        1,
        'this',
        'rid',
      ),
    ).toEqual({ id: 1, etag: '"n"', scope: 'this', recurrenceId: 'rid' })
    expect(
      undoTargetFromWrite(
        {
          original: { id: 1, href: '/e/1', etag: '"o"', collection_id: 1 },
          created: { id: 9, href: '/e/9', etag: '"c"', collection_id: 1 },
        },
        1,
        'this',
        'rid',
      ),
    ).toEqual({ id: 9, etag: '"c"', scope: 'all', recurrenceId: null })
  })
})
