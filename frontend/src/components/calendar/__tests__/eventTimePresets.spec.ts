import { describe, expect, it } from 'vitest'

import { firstVisibleWritableCalendarId } from '../eventCreate'
import { hasEventAdvancedValues, type EventEditorDraft } from '../eventForm'
import { dateTimeLocalToOffsetIso, snappedCreateTimes } from '../eventTime'
import { eventTimePresetValue, eventTimePresetValueForDate, isYmdToday } from '../eventTimePresets'

function draft(over: Partial<EventEditorDraft> = {}): EventEditorDraft {
  return {
    summary: '',
    allDay: false,
    start: '2026-08-21T14:30',
    end: '2026-08-21T16:00',
    tzid: 'Asia/Shanghai',
    calendarId: null,
    rrule: null,
    reminderMinutes: null,
    alarms: [],
    location: '',
    tags: [],
    description: '',
    status: 'CONFIRMED',
    priority: null,
    ...over,
  }
}

describe('eventTimePresetValueForDate', () => {
  it('keeps the selected civil day instead of system today', () => {
    expect(eventTimePresetValueForDate('todayMorning', '2026-08-28')).toEqual({
      start: '2026-08-28T09:00',
      end: '2026-08-28T10:00',
    })
    expect(eventTimePresetValueForDate('todayAfternoon', '2026-08-28')).toEqual({
      start: '2026-08-28T14:00',
      end: '2026-08-28T15:00',
    })
    expect(eventTimePresetValueForDate('tomorrowMorning', '2026-08-28')).toEqual({
      start: '2026-08-29T09:00',
      end: '2026-08-29T10:00',
    })
  })
})

describe('eventTimePresetValue', () => {
  it('uses the instant’s civil date in the given zone', () => {
    const now = new Date('2026-08-21T16:30:00.000Z')
    expect(eventTimePresetValue('todayMorning', now, 'Asia/Shanghai')).toEqual({
      start: '2026-08-22T09:00',
      end: '2026-08-22T10:00',
    })
  })
})

describe('isYmdToday', () => {
  it('compares civil dates in the zone', () => {
    const now = new Date('2026-08-21T16:30:00.000Z')
    expect(isYmdToday('2026-08-22', 'Asia/Shanghai', now)).toBe(true)
    expect(isYmdToday('2026-08-21', 'Asia/Shanghai', now)).toBe(false)
  })
})

describe('snappedCreateTimes', () => {
  it('keeps 09:00–10:00 when the anchor day is not today', () => {
    const now = new Date('2026-08-21T07:07:00.000Z')
    expect(snappedCreateTimes('2026-08-28', 'Asia/Shanghai', now)).toEqual({
      start: '2026-08-28T09:00',
      end: '2026-08-28T10:00',
    })
  })

  it('ceils now to the next 30 minutes for a one-hour slot on today', () => {
    const now = new Date('2026-08-21T07:07:00.000Z')
    expect(snappedCreateTimes('2026-08-21', 'Asia/Shanghai', now)).toEqual({
      start: '2026-08-21T15:30',
      end: '2026-08-21T16:30',
    })
  })

  it('keeps an exact 30-minute boundary', () => {
    const now = new Date('2026-08-21T07:00:00.000Z')
    expect(snappedCreateTimes('2026-08-21', 'Asia/Shanghai', now)).toEqual({
      start: '2026-08-21T15:00',
      end: '2026-08-21T16:00',
    })
  })

  it('falls back to 09:00 when the hour would cross midnight', () => {
    const now = new Date('2026-08-21T15:10:00.000Z')
    expect(snappedCreateTimes('2026-08-21', 'Asia/Shanghai', now)).toEqual({
      start: '2026-08-21T09:00',
      end: '2026-08-21T10:00',
    })
  })
})

describe('dateTimeLocalToOffsetIso', () => {
  it.each([
    ['America/New_York', '2026-03-08T02:30', '2026-03-08T03:30:00-04:00'],
    ['Australia/Lord_Howe', '2026-10-04T02:15', '2026-10-04T02:45:00+11:00'],
    ['America/New_York', '2026-11-01T01:30', '2026-11-01T01:30:00-04:00'],
  ])('夏令时切换时使用 %s 在解析后瞬间的实际钟点和偏移', (zone, input, expected) => {
    expect(dateTimeLocalToOffsetIso(input, zone)).toBe(expected)
  })

  it('历史秒级偏移仍能被提醒和日历选区解析为同一瞬间', () => {
    const iso = dateTimeLocalToOffsetIso('1900-01-01T09:00', 'Europe/Paris')
    expect(Date.parse(iso)).toBe(Date.parse('1900-01-01T08:50:39Z'))
  })

  it('keeps the wall clock at the front so slice(0, 16) still works', () => {
    expect(dateTimeLocalToOffsetIso('2026-08-28T14:00', 'Asia/Shanghai')).toBe(
      '2026-08-28T14:00:00+08:00',
    )
    expect(dateTimeLocalToOffsetIso('2026-08-21T09:00', 'America/New_York')).toBe(
      '2026-08-21T09:00:00-04:00',
    )
  })
})

describe('firstVisibleWritableCalendarId', () => {
  it('prefers the first visible id over list order', () => {
    expect(firstVisibleWritableCalendarId([1, 2, 3], (id) => id === 3)).toBe(3)
    expect(firstVisibleWritableCalendarId([1, 2, 3], () => false)).toBe(1)
    expect(firstVisibleWritableCalendarId([], () => true)).toBeNull()
  })
})

describe('hasEventAdvancedValues', () => {
  it('is true for rrule, tags, and other folded fields', () => {
    expect(hasEventAdvancedValues(draft())).toBe(false)
    expect(hasEventAdvancedValues(draft({ rrule: 'FREQ=WEEKLY' }))).toBe(true)
    expect(hasEventAdvancedValues(draft({ tags: ['work'] }))).toBe(true)
    expect(hasEventAdvancedValues(draft({ location: 'Zoom' }))).toBe(true)
    expect(hasEventAdvancedValues(draft({ priority: 1 }))).toBe(true)
  })
})
