import { onMounted, onUnmounted, watch } from 'vue'
import { useWebNotification } from '@vueuse/core'
import { useI18n } from 'vue-i18n'

import { fetchEvent, fetchEventOccurrences, type EventOccurrenceOut } from '@/api/events'
import { fetchTask, fetchTasks, type TaskOccurrenceOut } from '@/api/tasks'
import type { AlarmSpec } from '@/lib/alarms'
import { alarmNotificationKey, alarmTriggerAt } from '@/lib/alarmSchedule'
import { useToast } from '@/composables/useToast'
import { useAuthStore } from '@/stores/auth'

type ScheduleItem = {
  id: number | string
  recurrenceId: string | null
  start: string | null
  end: string | null
  hasAlarms: boolean
  summary: string
  kind: 'event' | 'task'
}

const SEEN_KEY = 'meridian.calendar-alarm-reminders.v1'
const HORIZON_DAYS = 366

function seenKeys(): Set<string> {
  try {
    const parsed: unknown = JSON.parse(sessionStorage.getItem(SEEN_KEY) ?? '[]')
    return new Set(Array.isArray(parsed) ? parsed.filter((item): item is string => typeof item === 'string') : [])
  } catch {
    return new Set()
  }
}

function remember(key: string): void {
  const keys = seenKeys()
  keys.add(key)
  try {
    sessionStorage.setItem(SEEN_KEY, JSON.stringify([...keys].slice(-1000)))
  } catch {
    // Storage can be unavailable in private browsing; the in-memory set still deduplicates this page.
  }
}

export function useCalendarAlarmReminders() {
  const auth = useAuthStore()
  const toast = useToast()
  const { t } = useI18n()
  const notification = useWebNotification({ title: 'Meridian' })
  const inMemorySeen = seenKeys()
  let timer: ReturnType<typeof setInterval> | undefined
  let lastCheck = Date.now() - 60_000
  let lastFetch = 0
  let cachedSchedule: ScheduleItem[] = []
  let cachedDetails = new Map<string, { alarms: AlarmSpec[] }>()
  let running = false

  async function fetchSchedule(from: Date, to: Date): Promise<ScheduleItem[]> {
    const start = from.toISOString()
    const end = to.toISOString()
    const [events, taskRows] = await Promise.all([
      fetchEventOccurrences({ start, end, limit: 500 }),
      (async () => {
        const rows: TaskOccurrenceOut[] = []
        let cursor: string | undefined
        do {
          const page = await fetchTasks({ view: 'all', start, end, limit: 500, cursor })
          rows.push(...page.items)
          cursor = page.next_cursor ?? undefined
        } while (cursor)
        return rows
      })(),
    ])
    const items: ScheduleItem[] = [
      ...events.map((item: EventOccurrenceOut) => ({
        id: item.id,
        recurrenceId: item.recurrence_id,
        start: item.instance_start,
        end: item.instance_end,
        hasAlarms: item.has_alarms,
        summary: item.summary ?? '',
        kind: 'event' as const,
      })),
      ...taskRows.map((item) => ({
        id: item.id,
        recurrenceId: item.recurrence_id,
        start: item.instance_start,
        end: item.instance_end,
        hasAlarms: item.has_alarms,
        summary: item.summary ?? '',
        kind: 'task' as const,
      })),
    ]
    return items.filter((item) => item.hasAlarms)
  }

  async function evaluate(): Promise<void> {
    if (!auth.isAuthenticated || document.visibilityState === 'hidden' || running) return
    running = true
    try {
      const now = Date.now()
      let evaluationStart = lastCheck
      const timezone = auth.user?.default_tzid ?? 'UTC'
      const from = new Date(now - HORIZON_DAYS * 86_400_000)
      const to = new Date(now + HORIZON_DAYS * 86_400_000)
      if (now - lastFetch > 5 * 60_000) {
        evaluationStart = Math.min(lastCheck, now - 5 * 60_000)
        cachedSchedule = await fetchSchedule(from, to)
        const resources = new Map<string, Promise<{ alarms: AlarmSpec[] }>>()
        for (const item of cachedSchedule) {
          const key = `${item.kind}:${item.id}`
          if (!resources.has(key)) {
            resources.set(
              key,
              item.kind === 'event'
                ? fetchEvent(item.id).then((detail) => ({ alarms: detail.alarms ?? [] }))
                : fetchTask(item.id).then((detail) => ({ alarms: detail.alarms ?? [] })),
            )
          }
        }
        const details = new Map<string, { alarms: AlarmSpec[] }>()
        await Promise.all([...resources].map(async ([key, promise]) => details.set(key, await promise)))
        cachedDetails = details
        lastFetch = now
      }
      for (const item of cachedSchedule) {
        const resourceKey = `${item.kind}:${item.id}`
        const detail = cachedDetails.get(resourceKey)
        if (!detail) continue
        for (let index = 0; index < detail.alarms.length; index += 1) {
          const alarm = detail.alarms[index]
          if (!alarm) continue
          const trigger = alarmTriggerAt(alarm, item, timezone)
          if (trigger === null || trigger > now || trigger < evaluationStart) continue
          const key = alarmNotificationKey(item, alarm, index, trigger)
          if (inMemorySeen.has(key)) continue
          inMemorySeen.add(key)
          remember(key)
          const title = item.summary || t('form.reminder.label')
          const kindLabel = t(item.kind === 'event' ? 'form.reminder.eventLabel' : 'form.reminder.taskLabel')
          const body = t('app.calendar.reminderDue', { kind: kindLabel })
          toast.warning(`${title} · ${body}`)
          if (notification.isSupported.value && typeof Notification !== 'undefined' && Notification.permission === 'granted') {
            void notification.show({ title, body, tag: key })
          }
        }
      }
      lastCheck = now
    } catch {
      // A transient list/detail error is retried on the next visible-page check.
    } finally {
      running = false
    }
  }

  const onVisibility = () => {
    if (document.visibilityState === 'visible') void evaluate()
  }

  onMounted(() => {
    void evaluate()
    timer = setInterval(() => void evaluate(), 15_000)
    document.addEventListener('visibilitychange', onVisibility)
    window.addEventListener('focus', onVisibility)
  })

  onUnmounted(() => {
    if (timer) clearInterval(timer)
    document.removeEventListener('visibilitychange', onVisibility)
    window.removeEventListener('focus', onVisibility)
  })

  watch(() => auth.isAuthenticated, (authenticated) => {
    if (authenticated) void evaluate()
  })
}
