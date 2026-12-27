import { describe, expect, it } from 'vitest'

import {
  addDaysYmd,
  dayBoundsIso,
  eventDayKey,
  formatYmdInZone,
  shouldRefreshForNewDay,
  todayInZone,
  weekStartToFirstDay,
} from '@/lib/datetime'

describe('weekStartToFirstDay', () => {
  it('ISO 周一 1 对应 FullCalendar 1', () => {
    expect(weekStartToFirstDay(1)).toBe(1)
  })

  it('ISO 周日 7 对应 FullCalendar 0', () => {
    expect(weekStartToFirstDay(7)).toBe(0)
  })

  it('ISO 周六 6 对应 FullCalendar 6', () => {
    expect(weekStartToFirstDay(6)).toBe(6)
  })

  it('越界值回落到周一', () => {
    expect(weekStartToFirstDay(0)).toBe(1)
    expect(weekStartToFirstDay(8)).toBe(1)
    expect(weekStartToFirstDay(-1)).toBe(1)
  })
})

describe('timezone date helpers', () => {
  const shanghai = 'Asia/Shanghai'
  const beforeMidnightUtc = new Date('2026-08-19T15:59:59.000Z')
  const afterMidnightUtc = new Date('2026-08-19T16:30:00.000Z')

  it('切换时区和跨年时按当前时区取日期，非法时区不会污染上一次的结果', () => {
    const instant = new Date('2026-12-31T12:00:00Z')
    expect(formatYmdInZone(instant, 'UTC')).toBe('2026-12-31')
    expect(formatYmdInZone(instant, 'Pacific/Kiritimati')).toBe('2027-01-01')
    expect(() => formatYmdInZone(instant, 'Invalid/Zone')).toThrow(RangeError)
    expect(formatYmdInZone(instant, 'Pacific/Kiritimati')).toBe('2027-01-01')
    expect(formatYmdInZone(instant, 'UTC')).toBe('2026-12-31')
  })

  it('formatYmdInZone / todayInZone 按 Asia/Shanghai 切日', () => {
    expect(formatYmdInZone(beforeMidnightUtc, shanghai)).toBe('2026-08-19')
    expect(formatYmdInZone(afterMidnightUtc, shanghai)).toBe('2026-08-20')
    expect(todayInZone(shanghai, afterMidnightUtc)).toBe('2026-08-20')
  })

  it('shouldRefreshForNewDay 在用户时区跨过午夜后为 true', () => {
    expect(shouldRefreshForNewDay('2026-08-19', shanghai, beforeMidnightUtc)).toBe(false)
    expect(shouldRefreshForNewDay('2026-08-19', shanghai, afterMidnightUtc)).toBe(true)
  })

  it('addDaysYmd 跨月', () => {
    expect(addDaysYmd('2026-08-20', 1)).toBe('2026-08-21')
    expect(addDaysYmd('2026-08-31', 1)).toBe('2026-09-01')
    expect(addDaysYmd('2026-08-20', -1)).toBe('2026-08-19')
  })

  it('dayBoundsIso 给出上海时区当天的半开区间', () => {
    expect(dayBoundsIso('2026-08-20', shanghai, 1)).toEqual({
      start: '2026-08-19T16:00:00.000Z',
      end: '2026-08-20T16:00:00.000Z',
    })
    expect(dayBoundsIso('2026-08-20', shanghai, 7)).toEqual({
      start: '2026-08-19T16:00:00.000Z',
      end: '2026-08-26T16:00:00.000Z',
    })
  })

  it('eventDayKey 全天纯 DATE 用日历日，瞬间按时区，定时事件按时区', () => {
    expect(eventDayKey('2026-08-20', true, shanghai)).toBe('2026-08-20')
    expect(eventDayKey('2026-08-20T16:00:00.000Z', true, shanghai)).toBe('2026-08-21')
    expect(eventDayKey('2026-08-19T16:30:00.000Z', false, shanghai)).toBe('2026-08-20')
    expect(eventDayKey('2026-08-19T15:59:59.000Z', false, shanghai)).toBe('2026-08-19')
  })
})
