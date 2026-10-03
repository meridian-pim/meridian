import { computed, watch } from 'vue'
import { useNow, useWebNotification } from '@vueuse/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'

import { fetchRunningTimeRecords, patchTimeRecord, type TimeRecordOut } from '@/api/time'
import { queryKeys } from '@/api/queryKeys'
import { useToast } from '@/composables/useToast'
import { useAuthStore } from '@/stores/auth'

const inFlight = new Set<string>()

export async function ensureNotificationPermission(): Promise<boolean> {
  if (typeof Notification === 'undefined') return false
  if (Notification.permission === 'granted') return true
  if (Notification.permission === 'denied') return false
  return (await Notification.requestPermission()) === 'granted'
}

/** Prefer explicit countdown target; fall back to linked-event planned end. */
function reminderClockEnd(record: TimeRecordOut): string | null {
  return record.target_ended_at ?? record.planned_end_at
}

export function useTimeReminders() {
  const { t, locale } = useI18n()
  const auth = useAuthStore()
  const toasts = useToast()
  const now = useNow({ interval: 1000 })
  const queryClient = useQueryClient()
  const notification = useWebNotification({ title: 'Meridian' })

  const runningQuery = useQuery({
    queryKey: queryKeys.time.running,
    queryFn: ({ signal }) => fetchRunningTimeRecords(signal),
    enabled: computed(() => auth.isAuthenticated),
    refetchInterval: 30_000,
    refetchIntervalInBackground: false,
  })

  const mark = useMutation({
    mutationFn: ({ id, body }: { id: number; body: { reminded_at?: string; overrun_reminded_at?: string } }) =>
      patchTimeRecord(id, body),
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.time.all })
    },
  })

  function leadMs(): number {
    return (auth.user?.time_reminder_lead_minutes ?? 10) * 60_000
  }

  function formatHm(iso: string): string {
    const date = new Date(iso)
    if (Number.isNaN(date.getTime())) return iso
    return new Intl.DateTimeFormat(locale.value, {
      timeZone: auth.user?.default_tzid ?? 'UTC',
      hour: '2-digit',
      minute: '2-digit',
    }).format(date)
  }

  function fire(record: TimeRecordOut, kind: 'soon' | 'overrun', endIso: string): void {
    const key = `${record.id}:${kind}`
    if (inFlight.has(key)) return
    inFlight.add(key)
    const title =
      kind === 'soon'
        ? t('app.time.reminder.soon', {
            time: formatHm(endIso),
            minutes: auth.user?.time_reminder_lead_minutes ?? 10,
          })
        : t('app.time.reminder.overrun')
    toasts.warning(title)
    if (notification.isSupported.value && Notification.permission === 'granted') {
      void notification.show({ title: 'Meridian', body: title, tag: key })
    }
    const stamped = now.value.toISOString()
    void mark
      .mutateAsync({
        id: record.id,
        body: kind === 'soon' ? { reminded_at: stamped } : { overrun_reminded_at: stamped },
      })
      .finally(() => {
        inFlight.delete(key)
      })
  }

  watch(
    [now, () => runningQuery.data.value],
    () => {
      const current = now.value.getTime()
      for (const record of runningQuery.data.value ?? []) {
        const endIso = reminderClockEnd(record)
        if (!endIso) continue
        const end = Date.parse(endIso)
        if (!Number.isFinite(end)) continue
        if (current >= end && !record.overrun_reminded_at) {
          fire(record, 'overrun', endIso)
          continue
        }
        if (current >= end - leadMs() && !record.reminded_at && current < end) {
          fire(record, 'soon', endIso)
        }
      }
    },
    { immediate: true },
  )
}
