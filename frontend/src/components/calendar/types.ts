/**
 * FullCalendar 的对外契约。视图名走产品侧的 month/week/day/agenda，
 * 引擎内部再映射到 dayGrid/timeGrid/list。见 docs/11-ui-design.md 第 9 节。
 */

export type CalendarViewName = 'month' | 'week' | 'day' | 'agenda'

export interface CalendarEvent {
  id: string
  title: string
  /** 定时项用 UTC ISO；全天项用 `YYYY-MM-DD` 民用日期，避免时区换算改日。 */
  start: string
  /** 全天项的结束日期沿用 iCalendar 排他边界。 */
  end?: string
  allDay?: boolean
  /** 集合颜色，任意 hex / oklch；上屏前会夹到当前主题的 OKLCH 带。 */
  color?: string
  /** 无颜色时按这个 id 从 12 色相序列取稳定色。通常是 collection_id。 */
  calendarId?: string
  readOnly?: boolean
  /** 覆盖层状态；`none` 可省略。 */
  overlay?: 'none' | 'patch' | 'hide' | 'add'
  overlayHidden?: boolean
  cancelled?: boolean
  /** STATUS=COMPLETED 或待办 100%。 */
  completed?: boolean
  hasReminder?: boolean
  status?: string | null
  calendarName?: string
  /** 搜索深链命中；只标锚点日上的那一条 occurrence，不是整个系列。 */
  highlighted?: boolean
  /** 详情/编辑/待办侧栏当前打开的那条，网格描边。 */
  selected?: boolean
  /** 归一化标签名。颜色从 `['tags']` 目录查，不进集合色。 */
  tags?: string[]
  location?: string
  /** 只在悬浮预览单项时读取已授权的详情。 */
  previewResourceId?: number | string
  linkedTitle?: string
  /** 待办与工时禁止在日历上拖动，工时以独立只读区间展示。 */
  kind?: 'event' | 'task' | 'time'
  /** 只有一个时间边界的待办：在实际边界定位，角色决定时间标签方向。 */
  taskTimeRole?: 'start' | 'end'
  /** 工时仍在计时；end 用当前时刻占位，由日历时钟更新。 */
  running?: boolean
}

export interface CalendarEventChange {
  id: string
  /** FullCalendar 在当前 `timeZone` 下给出的 ISO（可能带偏移，不一定是 `Z`）。 */
  start: string
  end: string
  allDay: boolean
  revert: () => void
}

export interface CalendarDatesSet {
  view: CalendarViewName
  /** FullCalendar getDate() 格式化后的值；写 URL 前要经 `resolveUrlDate*`。 */
  date: string
  activeStart: string
  activeEnd: string
}

export interface CalendarSelectRange {
  start: string
  end: string
  allDay: boolean
  jsEvent: MouseEvent | null
}

export interface CalendarEventClick {
  id: string
  el: HTMLElement
  jsEvent: MouseEvent
}

export interface CalendarToolbarLabels {
  today: string
  prev: string
  next: string
  month: string
  week: string
  day: string
  agenda: string
  views: string
}

/** Toolbar 只需要标题和翻页按钮状态，不要把 FullCalendar 的 controller 类型泄漏到页面层。 */
export interface CalendarToolbarController {
  view?: { title?: string; type?: string }
  getButtonState: () => Record<string, { isDisabled?: boolean } | undefined>
}

export const DEFAULT_CALENDAR_TOOLBAR_LABELS: CalendarToolbarLabels = {
  today: 'Today',
  prev: 'Previous period',
  next: 'Next period',
  month: 'Month',
  week: 'Week',
  day: 'Day',
  agenda: 'Agenda',
  views: 'View',
}
