import { createPinia, setActivePinia } from 'pinia'
import { effectScope, ref } from 'vue'
import { expect, it, vi } from 'vitest'

import { invalidRange, useDateRange, type DateRange } from '@/composables/useDateRange'
import { dayBoundsIso } from '@/lib/datetime'
import { useAuthStore } from '@/stores/auth'

it.each([
  ['2026-03-09T02:00:00Z', '2026-03-02', '2026-03-08', 167],
  ['2026-11-02T02:00:00Z', '2026-10-26', '2026-11-01', 169],
])('用户时区跨日与夏令时 %s', (instant, from, to, hours) => {
  vi.useFakeTimers()
  vi.setSystemTime(new Date(instant))
  const scope = effectScope()
  try {
    setActivePinia(createPinia())
    useAuthStore().$patch({ user: { default_tzid: 'America/New_York' } })
    const selection = ref<DateRange>({ mode: 'week', from: '', to: '' })
    const { days, zone } = scope.run(() => useDateRange(() => selection.value))!
    expect(days.value).toEqual({ from, to })
    const start = dayBoundsIso(days.value.from, zone.value).start
    const end = dayBoundsIso(days.value.to, zone.value).end
    expect((Date.parse(end) - Date.parse(start)) / 3600000).toBe(hours)
    vi.setSystemTime(new Date(Date.now() + 4 * 3600000))
    vi.advanceTimersByTime(30000)
    expect(days.value.to).not.toBe(to)
    selection.value = { mode: 'all', from, to }
    expect(days.value).toEqual({ from: '', to: '' })
    selection.value = { mode: 'custom', from: to, to: from }
    expect(invalidRange(selection.value)).toBe(true)
    selection.value.from = from
    expect(invalidRange(selection.value)).toBe(false)
    expect(days.value).toEqual({ from, to: from })
  } finally {
    scope.stop()
    vi.useRealTimers()
  }
})
