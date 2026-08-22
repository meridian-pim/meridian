import { describe, expect, it } from 'vitest'

import type { EventOut } from '@/api/events'

import { eventToOccurrence, occurrenceToCalendarEvent } from '../occurrence'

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
  it('全天开始结束用 DATE 前缀，未知日历只读', () => {
    const occ = eventToOccurrence(
      event({
        time_type: 'date',
        dtstart: '2026-08-20T00:00:00.000Z',
        dtend: '2026-08-21T00:00:00.000Z',
        tzid: null,
      }),
    )
    const mapped = occurrenceToCalendarEvent(occ, undefined)
    expect(mapped.start).toBe('2026-08-20')
    expect(mapped.end).toBe('2026-08-21')
    expect(mapped.allDay).toBe(true)
    expect(mapped.readOnly).toBe(true)
    expect(mapped.tags).toEqual(['food'])
  })
})
