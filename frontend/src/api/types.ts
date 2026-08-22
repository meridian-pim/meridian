/**
 * 当前用户与登录会话的最小形状。
 * 将被 OpenAPI 生成的 `src/api/generated/schema.d.ts` 替换。
 */

export interface CurrentUser {
  id: number
  username: string
  display_name: string
  email: string | null
  is_admin: boolean
  default_tzid: string
  /** ISO 1=周一 … 7=周日。喂给 FullCalendar 前用 `weekStartToFirstDay`。 */
  week_start: number
  /** 关联事件计划结束前提醒的分钟数。缺省按 10。 */
  time_reminder_lead_minutes?: number
}

export interface AuthSession {
  user: CurrentUser
  csrf_token: string
}
