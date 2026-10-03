import { describe, expect, it } from 'vitest'

import {
  TIME_ZOOM_LEVELS,
  canZoomIn,
  canZoomOut,
  clampZoomIndex,
  defaultZoomIndex,
  DESKTOP_DEFAULT_ZOOM_INDEX,
  expandRowsForZoom,
  NARROW_DEFAULT_ZOOM_INDEX,
  zoomLevelAt,
} from '../timeZoom'

describe('timeZoom', () => {
  it('clamps index to valid range', () => {
    expect(clampZoomIndex(-2)).toBe(0)
    expect(clampZoomIndex(99)).toBe(TIME_ZOOM_LEVELS.length - 1)
    expect(clampZoomIndex(2.9)).toBe(2)
    expect(clampZoomIndex(Number.NaN)).toBe(DESKTOP_DEFAULT_ZOOM_INDEX)
  })

  it('uses different defaults for desktop and narrow', () => {
    expect(defaultZoomIndex(false)).toBe(DESKTOP_DEFAULT_ZOOM_INDEX)
    expect(defaultZoomIndex(true)).toBe(NARROW_DEFAULT_ZOOM_INDEX)
    expect(zoomLevelAt(DESKTOP_DEFAULT_ZOOM_INDEX)).toMatchObject({
      slotDuration: '00:30:00',
      slotMinHeight: 24,
    })
    expect(zoomLevelAt(NARROW_DEFAULT_ZOOM_INDEX)).toMatchObject({
      slotDuration: '00:30:00',
      slotMinHeight: 32,
    })
  })

  it('reports zoom boundaries', () => {
    expect(canZoomOut(0)).toBe(false)
    expect(canZoomIn(0)).toBe(true)
    expect(canZoomIn(TIME_ZOOM_LEVELS.length - 1)).toBe(false)
    expect(canZoomOut(TIME_ZOOM_LEVELS.length - 1)).toBe(true)
  })

  it('enables expandRows at or below the default index', () => {
    expect(expandRowsForZoom(0, DESKTOP_DEFAULT_ZOOM_INDEX)).toBe(true)
    expect(expandRowsForZoom(DESKTOP_DEFAULT_ZOOM_INDEX, DESKTOP_DEFAULT_ZOOM_INDEX)).toBe(true)
    expect(expandRowsForZoom(DESKTOP_DEFAULT_ZOOM_INDEX + 1, DESKTOP_DEFAULT_ZOOM_INDEX)).toBe(
      false,
    )
    expect(expandRowsForZoom(NARROW_DEFAULT_ZOOM_INDEX, NARROW_DEFAULT_ZOOM_INDEX)).toBe(true)
    expect(expandRowsForZoom(NARROW_DEFAULT_ZOOM_INDEX + 1, NARROW_DEFAULT_ZOOM_INDEX)).toBe(false)
  })

  it('pairs finer durations with taller slots at high zoom', () => {
    const finest = zoomLevelAt(TIME_ZOOM_LEVELS.length - 1)
    expect(finest.slotDuration).toBe('00:15:00')
    expect(finest.slotMinHeight).toBeGreaterThan(zoomLevelAt(0).slotMinHeight)
    expect(zoomLevelAt(0).slotDuration).toBe('01:00:00')
  })
})
