/**
 * 日历引擎入口。FullCalendar 体积大，必须走路由级动态 import，
 * 不要从 layout / main.ts / App.vue 静态引入 CalendarEngine.vue。
 */
export type {
  CalendarDatesSet,
  CalendarEvent,
  CalendarEventChange,
  CalendarEventClick,
  CalendarSelectRange,
  CalendarToolbarController,
  CalendarToolbarLabels,
  CalendarViewName,
} from './types'
export { DEFAULT_CALENDAR_TOOLBAR_LABELS } from './types'
export { clampEventColor, fallbackEventColor } from './eventColor'
export { fromFcView, toFcView, CALENDAR_FC_VIEWS } from './views'
export {
  calendarQuery,
  formatYmdInZone,
  parseCalendarEventId,
  parseCalendarQuery,
  resolveUrlDate,
  resolveUrlDateFromDatesSet,
  todayInZone,
} from './date'
export { resolveEventDeepLink } from './deepLink'

export function loadCalendarEngine() {
  return import('./CalendarEngine.vue')
}
