import { describe, expect, it } from 'vitest'

import { formatRRule, parseRRule } from '@/lib/rrule'

describe('parseRRule / formatRRule', () => {
  it('空值是不重复', () => {
    expect(parseRRule(null).freq).toBe('none')
    expect(parseRRule('').freq).toBe('none')
    expect(formatRRule(parseRRule(null))).toBeNull()
  })

  it('每天往返', () => {
    const parsed = parseRRule('FREQ=DAILY')
    expect(parsed.freq).toBe('daily')
    expect(formatRRule(parsed)).toBe('FREQ=DAILY')
  })

  it('每周带星期往返', () => {
    const parsed = parseRRule('FREQ=WEEKLY;BYDAY=MO,WE')
    expect(parsed.freq).toBe('weekly')
    expect(parsed.byDay).toEqual(['MO', 'WE'])
    expect(formatRRule(parsed)).toBe('FREQ=WEEKLY;BYDAY=MO,WE')
  })

  it('每周未选星期仍是 FREQ=WEEKLY，不编 BYDAY', () => {
    const parsed = parseRRule('FREQ=WEEKLY')
    expect(parsed.freq).toBe('weekly')
    expect(parsed.byDay).toEqual([])
    expect(formatRRule(parsed)).toBe('FREQ=WEEKLY')
  })

  it('每月带日期往返', () => {
    const parsed = parseRRule('FREQ=MONTHLY;BYMONTHDAY=7')
    expect(parsed.freq).toBe('monthly')
    expect(parsed.byMonthDay).toBe(7)
    expect(formatRRule(parsed)).toBe('FREQ=MONTHLY;BYMONTHDAY=7')
  })

  it('每年往返', () => {
    expect(formatRRule(parseRRule('FREQ=YEARLY'))).toBe('FREQ=YEARLY')
  })

  it('带 COUNT 的每天仍是预设，且不丢 COUNT', () => {
    const parsed = parseRRule('FREQ=DAILY;COUNT=5')
    expect(parsed.freq).toBe('daily')
    expect(parsed.count).toBe(5)
    expect(formatRRule(parsed)).toBe('FREQ=DAILY;COUNT=5')
  })

  it('带 UNTIL 往返，日期连字符会被去掉', () => {
    const parsed = parseRRule('FREQ=WEEKLY;UNTIL=20260820')
    expect(parsed.until).toBe('20260820')
    expect(formatRRule(parsed)).toBe('FREQ=WEEKLY;UNTIL=20260820')
  })

  it('INTERVAL≠1 仍是预设；序数 BYDAY 落进自定义', () => {
    const interval = parseRRule('FREQ=DAILY;INTERVAL=2')
    expect(interval.freq).toBe('daily')
    expect(interval.interval).toBe(2)
    expect(formatRRule(interval)).toBe('FREQ=DAILY;INTERVAL=2')

    const ordinal = parseRRule('FREQ=MONTHLY;BYDAY=1MO')
    expect(ordinal.freq).toBe('custom')
    expect(ordinal.raw).toBe('FREQ=MONTHLY;BYDAY=1MO')
    expect(formatRRule(ordinal)).toBe('FREQ=MONTHLY;BYDAY=1MO')
  })

  it('HOURLY 以及未知参数是自定义', () => {
    expect(parseRRule('FREQ=HOURLY').freq).toBe('custom')
    expect(parseRRule('FREQ=WEEKLY;BYSETPOS=1').freq).toBe('custom')
  })
})
