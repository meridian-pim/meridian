import { describe, expect, it } from 'vitest'

import {
  calendarQuery,
  parseCalendarDate,
  parseCalendarEventId,
  parseCalendarQuery,
  parseCalendarView,
  resolveUrlDate,
  resolveUrlDateFromDatesSet,
  todayInZone,
} from '../date'

describe('calendar URL date is an anchor day, not a range start', () => {
  const shanghaiMonday = new Date('2026-08-16T16:00:00.000Z')
  const shanghaiWednesday = new Date('2026-08-18T16:00:00.000Z')

  it('formats the Shanghai calendar date from a UTC instant', () => {
    expect(todayInZone('Asia/Shanghai', new Date('2026-08-19T16:30:00.000Z'))).toBe('2026-08-20')
  })

  it('parses view and date from the query string, defaulting view to week', () => {
    expect(parseCalendarView('day')).toBe('day')
    expect(parseCalendarView('nope')).toBe('week')
    expect(parseCalendarDate('2026-08-19')).toBe('2026-08-19')
    expect(parseCalendarDate('19/08/2026')).toBeNull()
    expect(parseCalendarQuery({ view: 'week', date: '2026-08-19' }, 'Asia/Shanghai')).toEqual({
      view: 'week',
      date: '2026-08-19',
      eventId: null,
    })
    expect(calendarQuery('week', '2026-08-19')).toEqual({ view: 'week', date: '2026-08-19' })
  })

  it.each(['2026-02-29', '2026-02-30', '2026-04-31', '2026-13-01', '2026-01-00', '0000-01-01'])(
    '不存在的日期 %s 回退到用户时区的今天，并保留视图和事件编号',
    (date) => {
      expect(parseCalendarDate(date)).toBeNull()
      expect(
        parseCalendarQuery({ view: 'day', date, id: '42' }, 'Asia/Shanghai', shanghaiMonday),
      ).toEqual({ view: 'day', date: '2026-08-17', eventId: 42 })
    },
  )

  it('多值路由以第一项为准，保留有效闰日', () => {
    expect(parseCalendarDate(['2028-02-29', '2026-02-28'])).toBe('2028-02-29')
    expect(parseCalendarDate(['2026-02-29', '2026-02-28'])).toBeNull()
  })

  it('keeps 2026-08-19 when switching week → day even if getDate() is Monday the 17th', () => {
    expect(
      resolveUrlDate({
        previousView: 'week',
        nextView: 'day',
        urlDate: '2026-08-19',
        fcDate: shanghaiMonday,
        timeZone: 'Asia/Shanghai',
      }),
    ).toBe('2026-08-19')
  })

  it('does not rewrite the URL date on the first week-view datesSet (getDate is range start)', () => {
    expect(
      resolveUrlDateFromDatesSet({
        isInitial: true,
        previousView: 'week',
        nextView: 'week',
        urlDate: '2026-08-19',
        fcDate: shanghaiMonday,
        timeZone: 'Asia/Shanghai',
      }),
    ).toBe('2026-08-19')
  })

  it('writes getDate() when paging within the same view', () => {
    expect(
      resolveUrlDate({
        previousView: 'week',
        nextView: 'week',
        urlDate: '2026-08-19',
        fcDate: shanghaiMonday,
        timeZone: 'Asia/Shanghai',
      }),
    ).toBe('2026-08-17')
    expect(
      resolveUrlDate({
        previousView: 'day',
        nextView: 'day',
        urlDate: '2026-08-19',
        fcDate: shanghaiWednesday,
        timeZone: 'Asia/Shanghai',
      }),
    ).toBe('2026-08-19')
  })
})

describe('calendar URL event id', () => {
  it('round-trips query.id next to the unchanged anchor date', () => {
    const written = calendarQuery('day', '2026-08-19', 42)
    expect(written).toEqual({ view: 'day', date: '2026-08-19', id: '42' })
    expect(parseCalendarQuery(written, 'Asia/Shanghai')).toEqual({
      view: 'day',
      date: '2026-08-19',
      eventId: 42,
    })
  })

  it('does not treat date as a range start when an event id is present', () => {
    const query = calendarQuery('week', '2026-08-19', 7)
    expect(query.date).toBe('2026-08-19')
    expect(
      resolveUrlDate({
        previousView: 'week',
        nextView: 'day',
        urlDate: query.date,
        fcDate: new Date('2026-08-16T16:00:00.000Z'),
        timeZone: 'Asia/Shanghai',
      }),
    ).toBe('2026-08-19')
    expect(parseCalendarQuery(query, 'UTC').date).toBe('2026-08-19')
  })

  it('rejects malformed ids without throwing', () => {
    expect(parseCalendarEventId(undefined)).toBeNull()
    expect(parseCalendarEventId('')).toBeNull()
    expect(parseCalendarEventId('foo')).toBeNull()
    expect(parseCalendarEventId('1.5')).toBeNull()
    expect(parseCalendarEventId('0')).toBeNull()
    expect(parseCalendarEventId('-3')).toBeNull()
    expect(parseCalendarEventId('01')).toBeNull()
    expect(parseCalendarEventId('1e2')).toBeNull()
    expect(parseCalendarEventId(0)).toBeNull()
    expect(parseCalendarEventId(-1)).toBeNull()
    expect(parseCalendarEventId(1.5)).toBeNull()
    expect(
      parseCalendarQuery({ view: 'day', date: '2026-08-19', id: 'nope' }, 'UTC').eventId,
    ).toBeNull()
    expect(parseCalendarQuery({ view: 'day', date: '2026-08-19', id: ['12'] }, 'UTC').eventId).toBe(
      12,
    )
  })
})
