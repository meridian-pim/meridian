<script setup lang="ts">
import { readOnly } from '@/lib/offlineAccess'
import { offlineState } from '@/lib/offlineState'
import { computed } from 'vue'
import { keepPreviousData, useInfiniteQuery, useQuery } from '@tanstack/vue-query'
import { storeToRefs } from 'pinia'
import { useI18n } from 'vue-i18n'
import { RouterLink, useRouter } from 'vue-router'

import { fetchPlugins } from '@/api/plugins'
import { fetchCalendars } from '@/api/collections'
import { ApiError, cursorPagination, flattenPages } from '@/api/client'
import { fetchEventOccurrences, type EventOccurrenceOut } from '@/api/events'
import { fetchHighlights, type HighlightOccurrenceOut } from '@/api/highlights'
import { queryKeys } from '@/api/queryKeys'
import { fetchTasks, type TaskOccurrenceOut } from '@/api/tasks'
import OverviewPanel from '@/components/overview/OverviewPanel.vue'
import OverviewRow from '@/components/overview/OverviewRow.vue'
import { selectRecentTasks } from '@/components/overview/recentTasks'
import { addDaysYmd, dayBoundsIso, eventDayKey, todayInZone } from '@/components/overview/window'
import ContentToolbar from '@/components/shell/ContentToolbar.vue'
import { overdueWindowStart, isCancelledStatus } from '@/components/tasks/dates'
import {
  useTaskClock,
  useOverdueLabel,
  overdueMs,
  occurrenceDueIso,
  occurrenceDueKey,
} from '@/components/tasks/deadline'
import { isTaskCompleted, isTaskOverdue } from '@/components/tasks/grouping'
import { Button } from '@/components/ui/button'
import { Spinner } from '@/components/ui/spinner'
import { useAuthStore } from '@/stores/auth'
import { formatCivilDateLabel, formatDateTimeLabel } from '@/lib/datetime'
import {
  calendarIdAllowed,
  rangeDayCount,
  sectionAllowsCompleted,
  useOverviewPrefsStore,
} from '@/stores/overviewPrefs'

const { t, locale } = useI18n()
const auth = useAuthStore()
const router = useRouter()
const pages = useQuery({
  queryKey: queryKeys.plugins.all,
  queryFn: ({ signal }) => fetchPlugins(signal),
  select: (data) => data.items.filter((item) => item.enabled && item.project_page),
  retry: false,
})
const overviewPrefs = useOverviewPrefsStore()
const { prefs, anySectionEnabled } = storeToRefs(overviewPrefs)

const timeZone = computed(() => auth.user?.default_tzid || 'UTC')
const clock = useTaskClock()
const formatLate = useOverdueLabel()
const todayYmd = computed(() => todayInZone(timeZone.value, clock.value))

const eventsDays = computed(() => rangeDayCount(prefs.value.events))
const tasksDays = computed(() => rangeDayCount(prefs.value.tasks))
const highlightsDays = computed(() => rangeDayCount(prefs.value.highlights))

const eventsWindow = computed(() => dayBoundsIso(todayYmd.value, timeZone.value, eventsDays.value))
const tasksEndWindow = computed(() => dayBoundsIso(todayYmd.value, timeZone.value, tasksDays.value))
const highlightWindow = computed(() =>
  dayBoundsIso(todayYmd.value, timeZone.value, highlightsDays.value),
)

const eventsDayKeys = computed(() =>
  Array.from({ length: eventsDays.value }, (_, offset) => addDaysYmd(todayYmd.value, offset)),
)
const tasksDayKeys = computed(() =>
  Array.from({ length: tasksDays.value }, (_, offset) => addDaysYmd(todayYmd.value, offset)),
)

const calendarsQuery = useQuery({
  queryKey: queryKeys.collections.calendar,
  queryFn: ({ signal }) => fetchCalendars(signal),
})

const generatedIds = computed(() => {
  const ids = new Set<number>()
  for (const item of calendarsQuery.data.value?.items ?? []) {
    if (item.source_type === 'generated') ids.add(item.id)
  }
  return ids
})

const eventsEnabled = computed(() => prefs.value.events.enabled)
const tasksEnabled = computed(() => prefs.value.tasks.enabled)
const highlightsEnabled = computed(() => prefs.value.highlights.enabled)

const eventsQuery = useQuery({
  meta: { syncReplaySafe: true },
  queryKey: computed(() =>
    queryKeys.events.list({ start: eventsWindow.value.start, end: eventsWindow.value.end }),
  ),
  queryFn: ({ queryKey, signal }) =>
    fetchEventOccurrences({ start: queryKey[1].start!, end: queryKey[1].end! }, signal),
  placeholderData: keepPreviousData,
  enabled: eventsEnabled,
})

const tasksWindow = computed(() => {
  const window = readOnly.value && offlineState.snapshot?.taskWindow
  const start = overdueWindowStart()
  const end = tasksEndWindow.value.end
  if (
    !window ||
    Date.parse(window.start) >= Date.parse(end) ||
    Date.parse(window.end) <= Date.parse(start)
  )
    return { start, end }
  return {
    start: Date.parse(start) < Date.parse(window.start) ? window.start : start,
    end: Date.parse(end) > Date.parse(window.end) ? window.end : end,
  }
})

const tasksQuery = useQuery({
  meta: { syncReplaySafe: true },
  queryKey: computed(() =>
    queryKeys.tasks.list({
      view: 'all',
      start: tasksWindow.value.start,
      end: tasksWindow.value.end,
      filters: {},
    }),
  ),
  queryFn: ({ queryKey, signal }) =>
    fetchTasks({ view: 'all', start: queryKey[1].start, end: queryKey[1].end, limit: 200 }, signal),
  placeholderData: keepPreviousData,
  enabled: tasksEnabled,
})

const highlightsQuery = useInfiniteQuery({
  meta: { syncReplaySafe: true },
  queryKey: computed(() =>
    queryKeys.highlights.window({
      start: highlightWindow.value.start,
      end: highlightWindow.value.end,
    }),
  ),
  queryFn: ({ queryKey, pageParam, signal }) =>
    fetchHighlights(
      {
        start: queryKey[1].start,
        end: queryKey[1].end,
        cursor: pageParam,
      },
      signal,
    ),
  placeholderData: keepPreviousData,
  enabled: highlightsEnabled,
  ...cursorPagination<HighlightOccurrenceOut>(),
})

const allEvents = computed(() => eventsQuery.data.value ?? [])

function firstPopulatedDay<T>(items: T[], dayKey: (item: T) => string | null, dayKeys: string[]) {
  for (const [offset, date] of dayKeys.entries()) {
    const matches = items.filter((item) => dayKey(item) === date)
    if (matches.length > 0) return { offset, date, items: matches }
  }
  return { offset: 0, date: todayYmd.value, items: [] as T[] }
}

function eventIncluded(item: EventOccurrenceOut): boolean {
  if (generatedIds.value.has(item.collection_id)) return false
  if (!calendarIdAllowed(item.collection_id, prefs.value.events.calendarIds)) return false
  if (!sectionAllowsCompleted(prefs.value.events) && isCancelledStatus(item.status)) return false
  return true
}

const recentEvents = computed(() =>
  firstPopulatedDay(
    allEvents.value.filter(eventIncluded),
    (item) => eventDayKey(item.instance_start, item.is_all_day, timeZone.value),
    eventsDayKeys.value,
  ),
)

const eventTitleByKey = computed(() => {
  const map = new Map<string, string>()
  for (const item of allEvents.value) {
    const summary = item.summary?.trim()
    if (!summary) continue
    map.set(`${item.id}:${item.recurrence_id ?? ''}`, summary)
  }
  return map
})

const nextEvent = computed(() => {
  const now = Date.now()
  const upcoming = recentEvents.value.items
    .filter((item) => !item.is_all_day && new Date(item.instance_start).getTime() >= now)
    .sort((a, b) => new Date(a.instance_start).getTime() - new Date(b.instance_start).getTime())
  return upcoming[0] ?? null
})

const filteredTasks = computed(() => {
  const items = tasksQuery.data.value?.items ?? []
  return items.filter((item) =>
    calendarIdAllowed(item.collection_id, prefs.value.tasks.calendarIds),
  )
})

const recentTasks = computed(() =>
  selectRecentTasks(filteredTasks.value, todayYmd.value, tasksDayKeys.value, {
    timeZone: timeZone.value,
    includeCompleted: sectionAllowsCompleted(prefs.value.tasks),
  }),
)
const highlights = computed(() => flattenPages(highlightsQuery.data.value?.pages))

function relativeDayLabel(offset: number): string {
  if (offset === 1) return t('app.overview.tomorrow')
  if (offset === 2) return t('app.overview.dayAfterTomorrow')
  if (offset <= 0) return t('app.overview.today')
  const date = addDaysYmd(todayYmd.value, offset)
  return formatCivilDateLabel(date, locale.value, timeZone.value)
}

const eventsTitle = computed(() =>
  t('app.overview.eventsForDay', { day: relativeDayLabel(recentEvents.value.offset) }),
)
const tasksTitle = computed(() =>
  t('app.overview.tasksForDay', { day: relativeDayLabel(recentTasks.value.offset) }),
)

function queryError(error: unknown, isError: boolean): string | null {
  if (!isError) return null
  return error instanceof ApiError ? error.message : t('common.error.generic')
}

const eventsError = computed(() => queryError(eventsQuery.error.value, eventsQuery.isError.value))
const tasksError = computed(() => queryError(tasksQuery.error.value, tasksQuery.isError.value))
const highlightsError = computed(() =>
  queryError(highlightsQuery.error.value, highlightsQuery.isError.value),
)

const eventsPending = computed(
  () => eventsEnabled.value && (eventsQuery.isPending.value || calendarsQuery.isPending.value),
)
const tasksPending = computed(() => tasksEnabled.value && tasksQuery.isPending.value)
const highlightsPending = computed(() => highlightsEnabled.value && highlightsQuery.isPending.value)
const eventsRefreshing = computed(() => eventsQuery.isFetching.value && !eventsPending.value)
const tasksRefreshing = computed(() => tasksQuery.isFetching.value && !tasksPending.value)
const highlightsRefreshing = computed(
  () => highlightsQuery.isFetching.value && !highlightsPending.value,
)
const highlightsHasMore = computed(() => Boolean(highlightsQuery.hasNextPage.value))
const highlightsLoadingMore = computed(() => highlightsQuery.isFetchingNextPage.value)

function formatHm(iso: string | null | undefined): string {
  if (!iso) return ''
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  return new Intl.DateTimeFormat(locale.value, {
    timeZone: timeZone.value,
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(date)
}

function formatWhen(item: EventOccurrenceOut): string {
  if (item.is_all_day) return t('app.overview.allDay')
  return formatHm(item.instance_start)
}

function formatTaskWhen(item: TaskOccurrenceOut): string {
  const iso = occurrenceDueIso(item)
  if (!iso) return ''
  const key = occurrenceDueKey(item, timeZone.value)
  const label =
    item.is_all_day || key !== todayYmd.value
      ? formatDateTimeLabel(iso, locale.value, timeZone.value)
      : formatHm(iso)
  return [label, formatLate(overdueMs(item, clock.value, timeZone.value))].filter(Boolean).join(' ')
}

function formatHighlightWhen(item: HighlightOccurrenceOut): string {
  return formatDateTimeLabel(item.instance_start, locale.value, timeZone.value, false)
}

function eventTitle(item: EventOccurrenceOut): string {
  const summary = item.summary?.trim()
  return summary && summary.length > 0 ? summary : t('app.overview.untitled')
}

function highlightTitle(item: HighlightOccurrenceOut): string {
  const fromEvent = eventTitleByKey.value.get(`${item.resource_id}:${item.recurrence_id ?? ''}`)
  if (fromEvent) return fromEvent
  return t('app.overview.untitled')
}

function openEvent(item: EventOccurrenceOut): void {
  const date = eventDayKey(item.instance_start, item.is_all_day, timeZone.value)
  void router.push({ name: 'app-calendar', query: { view: 'day', date, id: String(item.id) } })
}

function openTask(item: TaskOccurrenceOut): void {
  void router.push({
    name: 'app-tasks',
    query: {
      id: String(item.id),
      ...(item.recurrence_id ? { rid: item.recurrence_id } : {}),
    },
  })
}

function openHighlight(item: HighlightOccurrenceOut): void {
  const date = eventDayKey(item.instance_start, true, timeZone.value)
  void router.push({
    name: 'app-calendar',
    query: { view: 'day', date, id: String(item.resource_id) },
  })
}
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col">
    <ContentToolbar>
      <h1 class="text-sm font-semibold">{{ t('app.overview.title') }}</h1>
      <Button v-for="page in pages.data.value" :key="page.id" as-child size="sm" variant="outline">
        <RouterLink :to="{ name: 'app-project-page', params: { plugin: page.id } }">{{
          page.project_page
        }}</RouterLink>
      </Button>
    </ContentToolbar>
    <div class="min-h-0 flex-1 overflow-y-auto">
      <p v-if="readOnly && offlineState.snapshot" class="px-4 py-2 text-sm" role="status">
        {{
          t('app.shell.sync.stale', {
            time: new Date(offlineState.snapshot.savedAt).toLocaleString(),
          })
        }}
      </p>
      <div
        v-if="!anySectionEnabled"
        class="text-content-muted flex flex-col items-start gap-3 px-4 py-8 text-sm"
      >
        <p>{{ t('app.settings.overview.allDisabled') }}</p>
        <Button as-child variant="outline" size="sm">
          <RouterLink :to="{ name: 'app-settings' }">{{
            t('app.settings.overview.openSettings')
          }}</RouterLink>
        </Button>
      </div>

      <template v-else>
        <OverviewPanel
          v-if="eventsEnabled"
          :title="eventsTitle"
          :pending="eventsPending"
          :refreshing="eventsRefreshing"
          :error-message="eventsError"
          :empty="recentEvents.items.length === 0"
          :empty-description="t('app.overview.emptyRecentEvents')"
          :empty-action-label="readOnly ? undefined : t('app.overview.emptyEventsAction')"
          :empty-to="readOnly ? undefined : { name: 'app-calendar', query: { new: '1' } }"
          @retry="eventsQuery.refetch()"
        >
          <OverviewRow
            v-for="item in recentEvents.items"
            :key="`${item.id}:${item.recurrence_id ?? ''}`"
            :title="eventTitle(item)"
            :when="formatWhen(item)"
            :color="item.collection_color"
            :tags="item.tags"
            :badge="nextEvent && nextEvent.id === item.id ? t('app.overview.nextEvent') : undefined"
            @click="openEvent(item)"
          />
        </OverviewPanel>

        <OverviewPanel
          v-if="tasksEnabled"
          :title="tasksTitle"
          :pending="tasksPending"
          :refreshing="tasksRefreshing"
          :error-message="tasksError"
          :empty="recentTasks.items.length === 0"
          :empty-description="t('app.overview.emptyRecentTasks')"
          :empty-action-label="readOnly ? undefined : t('app.overview.emptyTasksAction')"
          :empty-to="readOnly ? undefined : { name: 'app-tasks', query: { new: '1' } }"
          @retry="tasksQuery.refetch()"
        >
          <OverviewRow
            v-for="item in recentTasks.items"
            :key="`${item.id}:${item.recurrence_id ?? ''}`"
            :title="item.summary?.trim() || t('app.overview.untitled')"
            :when="formatTaskWhen(item)"
            :color="item.collection_color"
            :tags="item.tags"
            :completed="isTaskCompleted(item)"
            :overdue="isTaskOverdue(item, clock, timeZone)"
            @click="openTask(item)"
          />
        </OverviewPanel>

        <OverviewPanel
          v-if="highlightsEnabled"
          :title="t('app.overview.highlights')"
          :pending="highlightsPending"
          :refreshing="highlightsRefreshing"
          :error-message="highlightsError"
          :empty="highlights.length === 0"
          :empty-description="t('app.overview.emptyHighlights')"
          :empty-action-label="t('app.overview.emptyHighlightsAction')"
          :empty-to="{ name: 'app-contacts' }"
          @retry="highlightsQuery.refetch()"
        >
          <OverviewRow
            v-for="item in highlights"
            :key="`${item.resource_id}:${item.recurrence_id ?? ''}`"
            :title="highlightTitle(item)"
            :when="formatHighlightWhen(item)"
            :tags="item.tags"
            @click="openHighlight(item)"
          />
          <li v-if="highlightsHasMore" class="flex justify-center py-3">
            <Button
              type="button"
              variant="outline"
              :disabled="highlightsLoadingMore"
              @click="() => highlightsQuery.fetchNextPage()"
            >
              <Spinner v-if="highlightsLoadingMore" class="size-4" />
              {{ t('common.action.loadMore') }}
            </Button>
          </li>
        </OverviewPanel>
      </template>
    </div>
  </div>
</template>
