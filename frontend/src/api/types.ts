/** 认证会话和前端常用用户资料形状。 */

import type { components } from '@/api/generated/schema'

/** 当前账号的日历事件重叠排布偏好。 */
export type CalendarOverlapMode = components['schemas']['CalendarOverlapMode']
export type LocalePreference = components['schemas']['LocalePreference']
export type SyncSettings = components['schemas']['SyncSettings']

export interface CurrentUser {
  id: number
  username: string
  display_name: string
  email: string | null
  is_admin: boolean
  default_tzid: string
  /** ISO 1=周一 … 7=周日。喂给 FullCalendar 前用 `weekStartToFirstDay`。 */
  week_start: number
  calendar_overlap_mode: CalendarOverlapMode
  locale_preference?: LocalePreference
  sync_settings?: SyncSettings
  /** 关联事件计划结束前提醒的分钟数。缺省按 10。 */
  time_reminder_lead_minutes?: number
}

export interface AuthSession {
  user: CurrentUser
  csrf_token: string
}
