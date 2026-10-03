/** 周/日时间轴离散缩放档位：同时驱动 slotDuration 与 slotMinHeight。 */

export type TimeZoomLevel = {
  slotDuration: string
  slotMinHeight: number
  /** 15 分钟刻度时标签仍按 30 分钟，避免过密。 */
  slotLabelInterval: string
}

export const TIME_ZOOM_LEVELS: readonly TimeZoomLevel[] = [
  { slotDuration: '01:00:00', slotMinHeight: 18, slotLabelInterval: '01:00:00' },
  { slotDuration: '00:30:00', slotMinHeight: 22, slotLabelInterval: '00:30:00' },
  { slotDuration: '00:30:00', slotMinHeight: 24, slotLabelInterval: '00:30:00' },
  { slotDuration: '00:30:00', slotMinHeight: 32, slotLabelInterval: '00:30:00' },
  { slotDuration: '00:15:00', slotMinHeight: 40, slotLabelInterval: '00:30:00' },
  { slotDuration: '00:15:00', slotMinHeight: 48, slotLabelInterval: '00:30:00' },
] as const

/** 桌面默认：30min / 24px，贴近改前行为。 */
export const DESKTOP_DEFAULT_ZOOM_INDEX = 2
/** 窄屏默认：30min / 32px，贴近改前窄屏 slotMinHeight。 */
export const NARROW_DEFAULT_ZOOM_INDEX = 3

export function clampZoomIndex(index: number): number {
  if (!Number.isFinite(index)) return DESKTOP_DEFAULT_ZOOM_INDEX
  return Math.min(TIME_ZOOM_LEVELS.length - 1, Math.max(0, Math.trunc(index)))
}

export function defaultZoomIndex(isNarrow: boolean): number {
  return isNarrow ? NARROW_DEFAULT_ZOOM_INDEX : DESKTOP_DEFAULT_ZOOM_INDEX
}

export function zoomLevelAt(index: number): TimeZoomLevel {
  return TIME_ZOOM_LEVELS[clampZoomIndex(index)]!
}

/** 默认档及更概览铺满视口；放大后关掉，让行高真正生效。 */
export function expandRowsForZoom(index: number, defaultIndex: number): boolean {
  return clampZoomIndex(index) <= clampZoomIndex(defaultIndex)
}

export function canZoomIn(index: number): boolean {
  return clampZoomIndex(index) < TIME_ZOOM_LEVELS.length - 1
}

export function canZoomOut(index: number): boolean {
  return clampZoomIndex(index) > 0
}
