import { describe, expect, it } from 'vitest'

import { clampEventColor, clampOklch, fallbackEventColor, srgbToOklch } from '../eventColor'
import { formatYmdInZone } from '../date'
import { fromFcView, toFcView } from '../views'

describe('toFcView / fromFcView', () => {
  it('maps product views onto FullCalendar view types', () => {
    expect(toFcView('month')).toBe('dayGridMonth')
    expect(toFcView('week')).toBe('timeGridWeek')
    expect(toFcView('day')).toBe('timeGridDay')
    expect(toFcView('agenda')).toBe('listWeek')
  })

  it('maps FullCalendar types back, defaulting unknown to week', () => {
    expect(fromFcView('dayGridMonth')).toBe('month')
    expect(fromFcView('timeGridWeek')).toBe('week')
    expect(fromFcView('listDay')).toBe('agenda')
    expect(fromFcView('unknown')).toBe('week')
  })
})

describe('clampEventColor', () => {
  it('keeps hue and clamps light-theme L/C for a neon hex', () => {
    const neon = srgbToOklch(0, 255, 0)
    const clamped = clampOklch(neon, 'light')
    expect(clamped.h).toBeGreaterThan(120)
    expect(clamped.h).toBeLessThan(160)
    expect(clamped.l).toBeGreaterThanOrEqual(0.45)
    expect(clamped.l).toBeLessThanOrEqual(0.62)
    expect(clamped.c).toBeLessThanOrEqual(0.16)
    expect(clampEventColor('#00ff00', 'light')).toMatch(/^oklch\(/)
  })

  it('raises L into the dark-theme band', () => {
    const navy = clampOklch(srgbToOklch(0, 0, 80), 'dark')
    expect(navy.l).toBeGreaterThanOrEqual(0.62)
    expect(navy.l).toBeLessThanOrEqual(0.78)
    expect(navy.c).toBeLessThanOrEqual(0.14)
  })

  it('gives a stable fallback colour for the same calendar id', () => {
    expect(fallbackEventColor('col-1', 'light')).toBe(fallbackEventColor('col-1', 'light'))
    expect(fallbackEventColor('col-1', 'light')).not.toBe(fallbackEventColor('col-2', 'light'))
  })
})

describe('formatYmdInZone', () => {
  it('formats a UTC instant as the Shanghai calendar date', () => {
    expect(formatYmdInZone(new Date('2026-08-19T16:30:00.000Z'), 'Asia/Shanghai')).toBe(
      '2026-08-20',
    )
    expect(formatYmdInZone(new Date('2026-08-19T01:00:00.000Z'), 'Asia/Shanghai')).toBe(
      '2026-08-19',
    )
  })
})
