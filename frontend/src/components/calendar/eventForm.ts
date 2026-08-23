import { priorityBand } from '@/components/tasks/priority'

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
  priority: number | null
}

export function hasEventAdvancedValues(
  form: Pick<
    EventEditorDraft,
    'rrule' | 'tags' | 'location' | 'description' | 'reminderMinutes' | 'status' | 'priority'
  >,
): boolean {
  return (
    Boolean(form.rrule) ||
    form.tags.length > 0 ||
    Boolean(form.location.trim()) ||
    Boolean(form.description.trim()) ||
    form.reminderMinutes !== null ||
    (form.status !== '' && form.status !== 'CONFIRMED') ||
    priorityBand(form.priority) !== 'none'
  )
}
