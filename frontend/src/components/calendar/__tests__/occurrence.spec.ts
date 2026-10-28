import { describe, expect, it } from 'vitest'

import type { EventOut } from '@/api/events'

import {
  canOverlayEdit,
  calendarOccurrenceRange,
  eventToOccurrence,
  isOccurrenceCompleted,
  isTimedEventLive,
  occurrenceRangesOverlap,
  relatedOccurrenceWindow,
  occurrenceToCalendarEvent,
  parseOccurrenceEventId,
} from '../occurrence'

function event(over: Partial<EventOut> = {}): EventOut {
  return {
    id: 12,
    href: '/events/12',
    etag: '"e12"',
    uid: 'uid-12',
    collection_id: 3,
    component_type: 'VEVENT',
    summary: 'Lunch',
    description: null,
    location: 'Cafe',
    status: 'CONFIRMED',
    classification: null,
    categories: ['food'],
    rrule: null,
    time_type: 'zoned',
    tzid: 'Asia/Shanghai',
    dtstart: '2026-08-21T04:00:00+00:00',
    dtend: '2026-08-21T05:00:00+00:00',
    tags: ['food'],
    is_recurring: false,
    undated: false,
    reminder_minutes: 15,
    alarms: [],
    unsupported_alarm_count: 0,
    priority: null,
    alarm_complexity: 'simple',
    raw_data: 'BEGIN:VEVENT',
    ...over,
  }
}

describe('eventToOccurrence', () => {
  it('把详情主组件映射成抽屉详情用的 occurrence', () => {
    const occ = eventToOccurrence(event())
    expect(occ).toMatchObject({
      id: 12,
      collection_id: 3,
      summary: 'Lunch',
      location: 'Cafe',
      tags: ['food'],
      is_all_day: false,
      has_alarms: true,
      recurrence_id: null,
    })
  })

  it('全天事件用 date time_type', () => {
    const occ = eventToOccurrence(
      event({
        time_type: 'date',
        dtstart: '2026-08-21',
        dtend: '2026-08-22',
        tzid: null,
        reminder_minutes: null,
        alarm_complexity: 'none',
      }),
    )
    expect(occ.is_all_day).toBe(true)
    expect(occ.has_alarms).toBe(false)
    expect(occ.instance_end).toBe('2026-08-22')
  })
})

describe('occurrenceToCalendarEvent', () => {
  it('全天纯 DATE 用日历日，未知日历只读', () => {
    const occ = eventToOccurrence(
      event({
        time_type: 'date',
        dtstart: '2026-08-20',
        dtend: '2026-08-21',
        tzid: null,
      }),
    )
    const mapped = occurrenceToCalendarEvent(occ, undefined, 'Asia/Shanghai')
    expect(mapped.start).toBe('2026-08-20')
    expect(mapped.end).toBe('2026-08-21')
    expect(mapped.allDay).toBe(true)
    expect(mapped.readOnly).toBe(true)
    expect(mapped.tags).toEqual(['food'])
  })

  it('上海全天 UTC 瞬间画在 21 日，不是 20 日', () => {
    const occ = eventToOccurrence(
      event({
        time_type: 'date',
        dtstart: '2026-08-20T16:00:00.000Z',
        dtend: '2026-08-21T16:00:00.000Z',
        tzid: null,
      }),
    )
    const mapped = occurrenceToCalendarEvent(occ, undefined, 'Asia/Shanghai')
    expect(mapped.start).toBe('2026-08-21')
    expect(mapped.end).toBe('2026-08-22')
    expect(mapped.allDay).toBe(true)
  })

  it('COMPLETED 或 100% 算已完成，并带上日历名', () => {
    const doneOcc = eventToOccurrence(event({ status: 'COMPLETED' }))
    doneOcc.collection_name = 'Work'
    const done = occurrenceToCalendarEvent(doneOcc, undefined, 'Asia/Shanghai')
    expect(done.completed).toBe(true)
    expect(done.calendarName).toBe('Work')
    const occ = eventToOccurrence(event())
    occ.percent_complete = 100
    expect(occurrenceToCalendarEvent(occ, undefined, 'UTC').completed).toBe(true)
    expect(isOccurrenceCompleted({ status: 'CONFIRMED', percent_complete: null })).toBe(false)
  })

  it('带上 overlay / overlay_hidden，CANCELLED 仍是 cancelled 而不是 hidden', () => {
    const patched = eventToOccurrence(event())
    patched.overlay = 'patch'
    patched.overlay_hidden = false
    const mapped = occurrenceToCalendarEvent(patched, undefined, 'UTC')
    expect(mapped.overlay).toBe('patch')
    expect(mapped.overlayHidden).toBe(false)
    expect(mapped.cancelled).toBe(false)

    const hidden = eventToOccurrence(event({ status: 'CONFIRMED' }))
    hidden.overlay = 'hide'
    hidden.overlay_hidden = true
    const hiddenMapped = occurrenceToCalendarEvent(hidden, undefined, 'UTC')
    expect(hiddenMapped.overlay).toBe('hide')
    expect(hiddenMapped.overlayHidden).toBe(true)
    expect(hiddenMapped.cancelled).toBe(false)

    const cancelled = eventToOccurrence(event({ status: 'CANCELLED' }))
    cancelled.overlay = 'none'
    const cancelledMapped = occurrenceToCalendarEvent(cancelled, undefined, 'UTC')
    expect(cancelledMapped.cancelled).toBe(true)
    expect(cancelledMapped.overlayHidden).toBe(false)
  })

  it('parse overlay-add uid 与 canOverlayEdit', () => {
    expect(parseOccurrenceEventId('uid:abc')).toEqual({ resourceId: 'uid:abc', recurrenceId: null })
    expect(parseOccurrenceEventId('12::rid')).toEqual({ resourceId: 12, recurrenceId: 'rid' })
    const add = eventToOccurrence(event({ id: 'uid:abc' }))
    add.overlay = 'add'
    expect(canOverlayEdit(add, undefined)).toBe(true)
    expect(canOverlayEdit(eventToOccurrence(event()), undefined)).toBe(false)
  })
})

describe('isTimedEventLive', () => {
  const start = new Date('2026-08-21T01:00:00.000Z')
  const end = new Date('2026-08-21T02:00:00.000Z')

  it('now ∈ [start, end) 且非全天才算进行中', () => {
    expect(isTimedEventLive(false, start, end, new Date('2026-08-21T01:00:00.000Z'))).toBe(true)
    expect(isTimedEventLive(false, start, end, new Date('2026-08-21T01:30:00.000Z'))).toBe(true)
    expect(isTimedEventLive(false, start, end, new Date('2026-08-21T02:00:00.000Z'))).toBe(false)
    expect(isTimedEventLive(true, start, end, new Date('2026-08-21T01:30:00.000Z'))).toBe(false)
    expect(isTimedEventLive(false, start, null, new Date('2026-08-21T01:30:00.000Z'))).toBe(false)
  })
})

describe('详情关联项时间窗口', () => {
  it('定时事件查询窗口覆盖开始前和结束后一小时', () => {
    const occurrence = eventToOccurrence(
      event({
        dtstart: '2026-08-21T01:00:00.000Z',
        dtend: '2026-08-21T02:00:00.000Z',
      }),
    )

    expect(relatedOccurrenceWindow(occurrence, 'UTC')).toEqual({
      start: '2026-08-21T00:00:00.000Z',
      end: '2026-08-21T03:00:00.000Z',
    })
  })

  it('全天事件按当前日历时区只查询同一民用日', () => {
    const occurrence = eventToOccurrence(
      event({
        time_type: 'date',
        dtstart: '2026-08-20T16:00:00.000Z',
        dtend: '2026-08-21T16:00:00.000Z',
        tzid: null,
      }),
    )

    expect(relatedOccurrenceWindow(occurrence, 'Asia/Shanghai')).toEqual({
      start: '2026-08-20T16:00:00.000Z',
      end: '2026-08-21T16:00:00.000Z',
    })
  })

  it('跨日全天候选按完整排他结束日判断重叠，查询窗口仍只取开始日', () => {
    const multiDay = eventToOccurrence(
      event({
        time_type: 'date',
        dtstart: '2026-08-20',
        dtend: '2026-08-24',
        tzid: null,
      }),
    )
    const selectedDay = eventToOccurrence(
      event({
        time_type: 'date',
        dtstart: '2026-08-22',
        dtend: '2026-08-23',
        tzid: null,
      }),
    )
    const multiDayRange = calendarOccurrenceRange(multiDay, 'UTC')
    const selectedRange = calendarOccurrenceRange(selectedDay, 'UTC')

    expect(multiDayRange).toEqual({
      start: Date.parse('2026-08-20T00:00:00.000Z'),
      end: Date.parse('2026-08-24T00:00:00.000Z'),
      allDay: true,
    })
    expect(occurrenceRangesOverlap(multiDayRange, selectedRange)).toBe(true)
    expect(relatedOccurrenceWindow(multiDay, 'UTC')).toEqual({
      start: '2026-08-20T00:00:00.000Z',
      end: '2026-08-21T00:00:00.000Z',
    })
  })

  it('非重复全天待办按截止日包含在实际区间内', () => {
    const range = calendarOccurrenceRange(
      {
        instance_start: '2026-08-20',
        instance_end: '2026-08-21',
        due: '2026-08-22',
        is_all_day: true,
        time_type: 'date',
        recurrence_id: null,
      },
      'UTC',
    )

    expect(range).toEqual({
      start: Date.parse('2026-08-20T00:00:00.000Z'),
      end: Date.parse('2026-08-23T00:00:00.000Z'),
      allDay: true,
    })
  })

  it('重叠按左闭右开区间判断', () => {
    const first = calendarOccurrenceRange(
      eventToOccurrence(
        event({
          dtstart: '2026-08-21T01:00:00.000Z',
          dtend: '2026-08-21T02:00:00.000Z',
        }),
      ),
      'UTC',
    )
    const touching = calendarOccurrenceRange(
      eventToOccurrence(
        event({
          dtstart: '2026-08-21T02:00:00.000Z',
          dtend: '2026-08-21T03:00:00.000Z',
        }),
      ),
      'UTC',
    )
    const overlapping = calendarOccurrenceRange(
      eventToOccurrence(
        event({
          dtstart: '2026-08-21T01:59:59.000Z',
          dtend: '2026-08-21T03:00:00.000Z',
        }),
      ),
      'UTC',
    )

    expect(occurrenceRangesOverlap(first, touching)).toBe(false)
    expect(occurrenceRangesOverlap(first, overlapping)).toBe(true)
  })
})
