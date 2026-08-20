import type { CalendarViewName } from './types'

export const CALENDAR_FC_VIEWS = {
  month: 'dayGridMonth',
  week: 'timeGridWeek',
  day: 'timeGridDay',
  agenda: 'listWeek',
} as const satisfies Record<CalendarViewName, string>

const FC_TO_VIEW: Record<string, CalendarViewName> = {
  dayGridMonth: 'month',
  timeGridWeek: 'week',
  timeGridDay: 'day',
  listWeek: 'agenda',
  listDay: 'agenda',
  listMonth: 'agenda',
}

export function toFcView(view: CalendarViewName): string {
  return CALENDAR_FC_VIEWS[view]
}

export function fromFcView(fcView: string): CalendarViewName {
  return FC_TO_VIEW[fcView] ?? 'week'
}
