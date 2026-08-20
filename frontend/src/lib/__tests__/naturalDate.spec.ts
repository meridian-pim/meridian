import { describe, expect, it } from 'vitest'

import { parseNaturalDate } from '@/lib/naturalDate'

const WED = new Date(2026, 7, 19) // 2026-08-19 Wednesday

describe('parseNaturalDate', () => {
  it('今天明天昨天', () => {
    expect(parseNaturalDate('今天', { now: WED })).toBe('2026-08-19')
    expect(parseNaturalDate('明天', { now: WED })).toBe('2026-08-20')
    expect(parseNaturalDate('昨天', { now: WED })).toBe('2026-08-18')
    expect(parseNaturalDate('后天', { now: WED })).toBe('2026-08-21')
    expect(parseNaturalDate('today', { now: WED })).toBe('2026-08-19')
    expect(parseNaturalDate('tomorrow', { now: WED })).toBe('2026-08-20')
  })

  it('下周一是下一周的星期一', () => {
    expect(parseNaturalDate('下周一', { now: WED })).toBe('2026-08-24')
    expect(parseNaturalDate('本周一', { now: WED })).toBe('2026-08-17')
  })

  it('9月7日：今年已过则滚到明年', () => {
    expect(parseNaturalDate('9月7日', { now: WED })).toBe('2026-09-07')
    expect(parseNaturalDate('8月1日', { now: WED })).toBe('2027-08-01')
  })

  it('ISO 与相对天数', () => {
    expect(parseNaturalDate('2026-09-07', { now: WED })).toBe('2026-09-07')
    expect(parseNaturalDate('3天后', { now: WED })).toBe('2026-08-22')
    expect(parseNaturalDate('2天前', { now: WED })).toBe('2026-08-17')
  })

  it('无法识别返回 null', () => {
    expect(parseNaturalDate('', { now: WED })).toBeNull()
    expect(parseNaturalDate('foo bar', { now: WED })).toBeNull()
  })
})
