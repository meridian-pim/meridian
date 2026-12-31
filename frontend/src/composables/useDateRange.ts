import { parseDate } from '@internationalized/date'
import { useNow } from '@vueuse/core'
import { computed } from 'vue'

import { todayInZone } from '@/lib/datetime'
import { useAuthStore } from '@/stores/auth'

export type DateRange = { mode: 'week' | 'all' | 'custom'; from: string; to: string }

export function validDay(value: string): string {
  try {
    return parseDate(value).toString() === value && value < '9999-12-31' ? value : ''
  } catch {
    return ''
  }
}

export function invalidRange(range: DateRange): boolean {
  return (
    range.mode === 'custom' &&
    Boolean(
      (range.from && !validDay(range.from)) ||
      (range.to && !validDay(range.to)) ||
      (range.from && range.to && range.from > range.to),
    )
  )
}

/** 两端日期均包含在内，按用户的自然日滚动，跨夏令时也保持七天。 */
export function useDateRange(selection: () => DateRange) {
  const auth = useAuthStore()
  const zone = computed(() => auth.user?.default_tzid || 'UTC')
  const now = useNow({ interval: 30_000 })
  const today = computed(() => todayInZone(zone.value, now.value))
  const days = computed(() => {
    const { mode, from, to } = selection()
    if (mode === 'all') return { from: '', to: '' }
    if (mode === 'custom') return { from, to }
    return { from: parseDate(today.value).subtract({ days: 6 }).toString(), to: today.value }
  })
  return { days, zone }
}
