import type { components } from '@/api/generated/schema'

type OverlayFields = Pick<components['schemas']['TaskOccurrenceOut'], 'overlay' | 'overlay_hidden'>

export interface WidgetOccurrence extends OverlayFields {
  id: number | string
  uid: string | null
  collection_id: number
  recurrence_id: string | null
  instance_start: string | null
  instance_end: string | null
  summary: string | null
  status: string | null
  tags: string[]
  etag: string | null
  location: string | null
  time_type: string | null
  is_all_day: boolean
  tzid: string | null
  is_recurring: boolean
  has_alarms: boolean
  due: string | null
  priority: number | null
  percent_complete: number | null
  collection_name: string | null
  collection_color: string | null
  undated?: boolean
  generated_kind?: string | null
}

export type WidgetToday = components['schemas']['WidgetTodayOut']
