import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import {
  convertDateTimeLocalBetweenZones,
  dateTimeLocalToIso,
  eventFormTimesForAllDay,
  exclusiveEndToInclusive,
  formatCalendarRange,
  formatDragEdge,
  formatEventWhen,
  inclusiveEndToExclusive,
  isAllDayMultiDay,
  isoToDateTimeLocal,
} from '../eventTime'

describe('all-day exclusive / inclusive ends', () => {
  it('round-trips a single day', () => {
    expect(exclusiveEndToInclusive('2026-08-22', true)).toBe('2026-08-21')
    expect(inclusiveEndToExclusive('2026-08-21', true)).toBe('2026-08-22')
  })

  it('round-trips a two-day span', () => {
    expect(exclusiveEndToInclusive('2026-08-23', true)).toBe('2026-08-22')
    expect(inclusiveEndToExclusive('2026-08-22', true)).toBe('2026-08-23')
  })

  it('leaves timed values unchanged', () => {
    expect(exclusiveEndToInclusive('2026-08-21T10:00', false)).toBe('2026-08-21T10:00')
    expect(inclusiveEndToExclusive('2026-08-21T10:00', false)).toBe('2026-08-21T10:00')
  })

  it('does not subtract when end is already inclusive', () => {
    expect(exclusiveEndToInclusive('2026-08-21', true, '2026-08-21')).toBe('2026-08-21')
    expect(exclusiveEndToInclusive('2026-08-20', true, '2026-08-21')).toBe('2026-08-21')
  })
})

describe('formatEventWhen all-day', () => {
  const shanghai = 'Asia/Shanghai'

  it('UTC 瞬间不要画成 21–20', () => {
    expect(
      formatEventWhen(
        '2026-08-20T16:00:00.000Z',
        '2026-08-21T16:00:00.000Z',
        true,
        shanghai,
        'zh-CN',
      ),
    ).toBe(formatEventWhen('2026-08-21', '2026-08-22', true, shanghai, 'zh-CN'))
  })

  it.each(['Pacific/Auckland', 'Pacific/Kiritimati'])(
    '全天事件详情在 %s 与日历格显示相同的民用日期',
    (zone) => {
      const label = (start: string, end: string) => formatEventWhen(start, end, true, zone, 'en-US')
      expect(label('2026-12-31', '2027-01-01')).toBe('Dec 31, 2026')
      expect(label('2026-12-31', '2027-01-02')).toBe('Dec 31, 2026 – Jan 1, 2027')
    },
  )

  it('already-inclusive same day stays one day', () => {
    const one = formatEventWhen('2026-08-21', '2026-08-21', true, shanghai, 'zh-CN')
    const exclusive = formatEventWhen('2026-08-21', '2026-08-22', true, shanghai, 'zh-CN')
    expect(one).toBe(exclusive)
    expect(one).not.toMatch(/20日/)
  })
})

describe('eventFormTimesForAllDay', () => {
  it('datetime-local → date keeps the civil day', () => {
    expect(eventFormTimesForAllDay('2026-08-21T14:30', '2026-08-21T16:00', true)).toEqual({
      start: '2026-08-21',
      end: '2026-08-21',
    })
  })

  it('date → datetime-local fills 09:00–10:00', () => {
    expect(eventFormTimesForAllDay('2026-08-21', '2026-08-21', false)).toEqual({
      start: '2026-08-21T09:00',
      end: '2026-08-21T10:00',
    })
  })

  it('date → datetime-local can restore a previous clock', () => {
    expect(
      eventFormTimesForAllDay('2026-08-21', '2026-08-22', false, {
        start: '14:30',
        end: '16:00',
      }),
    ).toEqual({
      start: '2026-08-21T14:30',
      end: '2026-08-22T16:00',
    })
  })

  it('leaves empty fields empty', () => {
    expect(eventFormTimesForAllDay('', '', true)).toEqual({ start: '', end: '' })
    expect(eventFormTimesForAllDay('', '', false)).toEqual({ start: '', end: '' })
  })
})

describe('zoned datetime-local conversion', () => {
  it('round-trips a New York wall clock in the event zone', () => {
    const local = '2026-08-21T09:00'
    const iso = dateTimeLocalToIso(local, 'America/New_York')
    expect(isoToDateTimeLocal(iso, 'America/New_York')).toBe(local)
    expect(isoToDateTimeLocal(iso, 'Asia/Shanghai')).toBe('2026-08-21T21:00')
  })

  it('converts a New York 09:00 instant to Shanghai 21:00', () => {
    expect(
      convertDateTimeLocalBetweenZones('2026-08-21T09:00', 'America/New_York', 'Asia/Shanghai'),
    ).toBe('2026-08-21T21:00')
  })

  it('is a no-op when the zone does not change', () => {
    expect(
      convertDateTimeLocalBetweenZones('2026-08-21T09:00', 'America/New_York', 'America/New_York'),
    ).toBe('2026-08-21T09:00')
  })
})

// 固定同年日期省略年份的前提，避免测试随运行年份改变。
function useFixtureYear() {
  beforeEach(() => {
    vi.setSystemTime(new Date('2026-08-21T01:30:00Z'))
  })
  afterEach(() => {
    vi.useRealTimers()
  })
}

describe('formatDragEdge', () => {
  useFixtureYear()
  const shanghai = 'Asia/Shanghai'

  it('timed uses default_tzid clock', () => {
    expect(formatDragEdge('2026-08-21T01:00:00.000Z', false, shanghai, 'zh-CN', 'start')).toBe(
      '09:00',
    )
    expect(formatDragEdge('2026-08-21T02:00:00.000Z', false, shanghai, 'zh-CN', 'end')).toBe(
      '10:00',
    )
  })

  it('all-day shows inclusive civil dates', () => {
    expect(formatDragEdge('2026-08-21', true, shanghai, 'zh-CN', 'start')).toBe('8月21日')
    expect(formatDragEdge('2026-08-22', true, shanghai, 'zh-CN', 'end')).toBe('8月21日')
    expect(formatDragEdge('2026-08-23', true, shanghai, 'zh-CN', 'end')).toBe('8月22日')
  })
})

describe('formatCalendarRange', () => {
  useFixtureYear()
  const shanghai = 'Asia/Shanghai'

  it('all-day single day is start date only', () => {
    expect(formatCalendarRange('2026-08-21', '2026-08-22', true, shanghai, 'zh-CN')).toBe('8月21日')
    expect(formatCalendarRange('2026-08-21', '2026-08-21', true, shanghai, 'zh-CN')).toBe('8月21日')
    expect(isAllDayMultiDay('2026-08-21', '2026-08-22', shanghai)).toBe(false)
  })

  it('all-day multi-day uses inclusive ends', () => {
    expect(formatCalendarRange('2026-08-21', '2026-08-23', true, shanghai, 'zh-CN')).toBe(
      '8月21日 - 8月22日',
    )
    expect(isAllDayMultiDay('2026-08-21', '2026-08-23', shanghai)).toBe(true)
  })

  it('timed same day is clock range only', () => {
    expect(
      formatCalendarRange(
        '2026-08-21T01:00:00.000Z',
        '2026-08-21T02:00:00.000Z',
        false,
        shanghai,
        'zh-CN',
      ),
    ).toBe('09:00 - 10:00')
  })

  it('timed cross-day includes dates', () => {
    expect(
      formatCalendarRange(
        '2026-08-21T01:00:00.000Z',
        '2026-08-22T02:00:00.000Z',
        false,
        shanghai,
        'zh-CN',
      ),
    ).toBe('8月21日 09:00 - 8月22日 10:00')
  })

  it('missing end shows start side only; empty start is blank', () => {
    expect(formatCalendarRange('2026-08-21T01:00:00.000Z', null, false, shanghai, 'zh-CN')).toBe(
      '09:00',
    )
    expect(formatCalendarRange('2026-08-21', null, true, shanghai, 'zh-CN')).toBe('8月21日')
    expect(formatCalendarRange('', '2026-08-22', true, shanghai, 'zh-CN')).toBe('')
  })
})
