import { createSharedComposable, useNow } from '@vueuse/core'
import { useI18n } from 'vue-i18n'

import { isCancelledStatus, isCompletedStatus } from './dates'
import { useTimeDuration } from '@/composables/useTimeDuration'
import { dayBoundsIso, formatYmdInZone } from '@/lib/datetime'

/** 列表、详情和看板共用一个时钟，最后一个使用者退出时停止。 */
export const useTaskClock = createSharedComposable(() => useNow({ interval: 1000 }))

interface Deadline {
  due: string | null
  is_all_day: boolean
  status?: string | null
  percent_complete?: number | null
  undated?: boolean
  instance_start?: string | null
}

export function occurrenceDueIso(item: Deadline): string | null {
  if (item.undated || !item.due) return null
  return item.due
}

/** 列表返回民用日期，看板返回账号当地零点对应的 UTC 时间戳。 */
export function occurrenceDueKey(
  item: Deadline,
  zone = Intl.DateTimeFormat().resolvedOptions().timeZone,
): string | null {
  // 只有开始时间也参与今日窗口与排序，但不参与截止判断。
  const iso = item.undated ? null : (item.due ?? item.instance_start)
  if (!iso) return null
  if (iso.length === 10) return iso
  const date = new Date(iso)
  if (!Number.isFinite(date.getTime())) return null
  return formatYmdInZone(date, zone)
}

export function deadlineMs(item: Deadline, zone: string): number | null {
  const iso = occurrenceDueIso(item)
  if (!iso) return null
  if (!item.is_all_day && iso.length !== 10) return Date.parse(iso)
  const key = occurrenceDueKey(item, zone)
  if (!key || !/^\d{4}-\d{2}-\d{2}$/.test(key)) return null
  return Date.parse(dayBoundsIso(key, zone).end)
}

export function overdueMs(item: Deadline, now: Date, zone: string): number | null {
  if (
    isCompletedStatus(item.status) ||
    item.percent_complete === 100 ||
    isCancelledStatus(item.status)
  )
    return null
  const deadline = deadlineMs(item, zone)
  if (deadline == null || !Number.isFinite(deadline)) return null
  const elapsed = now.getTime() - deadline
  return elapsed > 0 || (elapsed === 0 && (item.is_all_day || item.due?.length === 10))
    ? elapsed
    : null
}

export function useOverdueLabel() {
  const { format } = useTimeDuration()
  const { t } = useI18n()
  return (elapsed: number | null) => {
    if (elapsed == null) return ''
    if (elapsed < 60000) return '−' + t('app.tasks.lessThanMinute')
    return '−' + format(Math.floor(elapsed / 60000) * 60000)
  }
}
