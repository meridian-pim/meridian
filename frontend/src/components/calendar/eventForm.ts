export interface EventEditorDraft {
  summary: string
  allDay: boolean
  start: string
  end: string
  tzid: string
  calendarId: number | null
  rrule: string | null
  reminderMinutes: number | null
  location: string
  tags: string[]
  description: string
  status: string
}
