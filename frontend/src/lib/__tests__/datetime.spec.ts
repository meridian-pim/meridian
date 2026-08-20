import { describe, expect, it } from 'vitest'

import { weekStartToFirstDay } from '@/lib/datetime'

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
