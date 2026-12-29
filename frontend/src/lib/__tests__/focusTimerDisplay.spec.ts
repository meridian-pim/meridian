import { describe, expect, it } from 'vitest'

import {
  elapsedMs,
  focusCountdownMs,
  formatFocusClock,
  formatFocusTimer,
  remainingMs,
} from '@/lib/focusTimerDisplay'

describe('focusTimerDisplay', () => {
  const now = new Date('2026-10-03T12:00:00.000Z')

  it('remainingMs / elapsedMs', () => {
    expect(remainingMs('2026-10-03T12:05:00.000Z', now)).toBe(5 * 60_000)
    expect(remainingMs('2026-10-03T11:59:00.000Z', now)).toBe(-60_000)
    expect(elapsedMs('2026-10-03T11:50:00.000Z', now)).toBe(10 * 60_000)
    expect(elapsedMs('2026-10-03T12:10:00.000Z', now)).toBe(0)
  })

  it('focusCountdownMs prefers target remaining, else elapsed', () => {
    expect(
      focusCountdownMs(
        { started_at: '2026-10-03T11:50:00.000Z', target_ended_at: '2026-10-03T12:30:00.000Z' },
        now,
      ),
    ).toBe(30 * 60_000)
    expect(
      focusCountdownMs({ started_at: '2026-10-03T11:50:00.000Z', target_ended_at: null }, now),
    ).toBe(10 * 60_000)
  })

  it('切换或重载后用记录原时间恢复正计时、到点和超时', () => {
    const elapsed = { started_at: '2026-10-03T11:58:55Z' }
    const timer = { ...elapsed, target_ended_at: '2026-10-03T12:00:04Z' }
    for (const [seconds, up, down] of [
      [0, '1:05', '0:04'],
      [4, '1:09', '0:00'],
      [6, '1:11', '-0:02'],
    ] as const) {
      const at = new Date(now.getTime() + seconds * 1000)
      expect(formatFocusTimer(focusCountdownMs({ ...elapsed }, at))).toBe(up)
      expect(formatFocusTimer(focusCountdownMs({ ...timer }, at))).toBe(down)
    }
  })

  it('formatFocusTimer includes seconds and overrun sign', () => {
    expect(formatFocusTimer(65_000)).toBe('1:05')
    expect(formatFocusTimer(3_661_000)).toBe('1:01:01')
    expect(formatFocusTimer(-5_000)).toBe('-0:05')
    expect(formatFocusTimer(0)).toBe('0:00')
  })

  it('formatFocusClock shows wall time with seconds', () => {
    const text = formatFocusClock(now, 'en-GB')
    expect(text).toMatch(/\d{2}:\d{2}:\d{2}/)
  })
})
