<script setup lang="ts">
import { computed } from 'vue'
import { keepPreviousData, useInfiniteQuery, useQuery } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'

import { fetchCalendars } from '@/api/collections'
import { ApiError, cursorPagination, flattenPages } from '@/api/client'
import { fetchEventOccurrences, type EventOccurrenceOut } from '@/api/events'
import { fetchHighlights, type HighlightOccurrenceOut } from '@/api/highlights'
import { queryKeys } from '@/api/queryKeys'
import { fetchTasks, type TaskOccurrenceOut } from '@/api/tasks'
import OverviewPanel from '@/components/overview/OverviewPanel.vue'
import { addDaysYmd, dayBoundsIso, eventDayKey, todayInZone } from '@/components/overview/window'
import { isTaskCompleted, occurrenceDueKey } from '@/components/tasks/grouping'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Spinner } from '@/components/ui/spinner'
import { useAuthStore } from '@/stores/auth'

const HIGHLIGHT_DAYS = 7
const RECENT_DAYS = 3

const { t, locale } = useI18n()
const auth = useAuthStore()
const router = useRouter()

const timeZone = computed(() => auth.user?.default_tzid || 'UTC')
const todayYmd = computed(() => todayInZone(timeZone.value))
const highlightWindow = computed(() => dayBoundsIso(todayYmd.value, timeZone.value, HIGHLIGHT_DAYS))
const weekWindow = computed(() => dayBoundsIso(todayYmd.value, timeZone.value, HIGHLIGHT_DAYS))
const recentWindow = computed(() => dayBoundsIso(todayYmd.value, timeZone.value, RECENT_DAYS))
const recentDayKeys = computed(() =>
  Array.from({ length: RECENT_DAYS }, (_, offset) => addDaysYmd(todayYmd.value, offset)),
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

const eventsQuery = useQuery({
  queryKey: computed(() => queryKeys.events.list({ start: weekWindow.value.start, end: weekWindow.value.end })),
  queryFn: ({ signal }) =>
    fetchEventOccurrences({ start: weekWindow.value.start, end: weekWindow.value.end }, signal),
  placeholderData: keepPreviousData,
})

const tasksQuery = useQuery({
  queryKey: computed(() =>
    queryKeys.tasks.list({
      view: 'all',
      start: recentWindow.value.start,
      end: recentWindow.value.end,
      filters: {},
    }),
  ),
  queryFn: ({ signal }) =>
    fetchTasks(
      { view: 'all', start: recentWindow.value.start, end: recentWindow.value.end, limit: 200 },
      signal,
    ),
  placeholderData: keepPreviousData,
})

const highlightsQuery = useInfiniteQuery({
  queryKey: computed(() =>
    queryKeys.highlights.window({ start: highlightWindow.value.start, end: highlightWindow.value.end }),
  ),
  queryFn: ({ pageParam, signal }) =>
    fetchHighlights(
      { start: highlightWindow.value.start, end: highlightWindow.value.end, cursor: pageParam },
      signal,
    ),
  placeholderData: keepPreviousData,
  ...cursorPagination<HighlightOccurrenceOut>(),
})

const allEvents = computed(() => eventsQuery.data.value ?? [])
function firstPopulatedDay<T>(items: T[], dayKey: (item: T) => string | null) {
  for (const [offset, date] of recentDayKeys.value.entries()) {
    const matches = items.filter((item) => dayKey(item) === date)
    if (matches.length > 0) return { offset, date, items: matches }
  }
  return { offset: 0, date: todayYmd.value, items: [] as T[] }
}

const recentEvents = computed(() =>
  firstPopulatedDay(
    allEvents.value.filter((item) => !generatedIds.value.has(item.collection_id)),
    (item) => eventDayKey(item.instance_start, item.is_all_day, timeZone.value),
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

const allTasks = computed(() =>
  (tasksQuery.data.value?.items ?? []).filter(
    (item) => !isTaskCompleted(item) && (item.status ?? '').toUpperCase() !== 'CANCELLED',
  ),
)
const recentTasks = computed(() =>
  firstPopulatedDay(allTasks.value, (item) => {
    const due = item.due ?? item.instance_start
    if (!due || item.undated) return null
    return item.is_all_day
      ? occurrenceDueKey(item)
      : eventDayKey(due, false, timeZone.value)
  }),
)
const highlights = computed(() => flattenPages(highlightsQuery.data.value?.pages))

function relativeDayLabel(offset: number): string {
  if (offset === 1) return t('app.overview.tomorrow')
  if (offset === 2) return t('app.overview.dayAfterTomorrow')
  return t('app.overview.today')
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
const highlightsError = computed(() => queryError(highlightsQuery.error.value, highlightsQuery.isError.value))

const eventsPending = computed(() => eventsQuery.isPending.value || calendarsQuery.isPending.value)
const tasksPending = computed(() => tasksQuery.isPending.value)
const highlightsPending = computed(() => highlightsQuery.isPending.value)
const eventsRefreshing = computed(() => eventsQuery.isFetching.value && !eventsPending.value)
const tasksRefreshing = computed(() => tasksQuery.isFetching.value && !tasksPending.value)
const highlightsRefreshing = computed(() => highlightsQuery.isFetching.value && !highlightsPending.value)
const highlightsHasMore = computed(() => Boolean(highlightsQuery.hasNextPage.value))
const highlightsLoadingMore = computed(() => highlightsQuery.isFetchingNextPage.value)

function formatWhen(item: EventOccurrenceOut): string {
  if (item.is_all_day) return t('app.overview.allDay')
  const date = new Date(item.instance_start)
  if (Number.isNaN(date.getTime())) return ''
  return new Intl.DateTimeFormat(locale.value, {
    timeZone: timeZone.value,
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(date)
}

function formatHighlightWhen(item: HighlightOccurrenceOut): string {
  const date = new Date(item.instance_start)
  if (Number.isNaN(date.getTime())) return item.instance_start
  return new Intl.DateTimeFormat(locale.value, {
    timeZone: timeZone.value,
    month: 'short',
    day: 'numeric',
  }).format(date)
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
  <div class="flex min-h-0 flex-1 flex-col overflow-y-auto">
    <div class="mx-auto flex w-full max-w-3xl flex-col gap-6 px-4 py-6">
      <h1 class="text-content px-0 text-xl font-semibold">{{ t('app.overview.title') }}</h1>

      <OverviewPanel
        :title="eventsTitle"
        :pending="eventsPending"
        :refreshing="eventsRefreshing"
        :error-message="eventsError"
        :empty="recentEvents.items.length === 0"
        :empty-description="t('app.overview.emptyRecentEvents')"
        :empty-action-label="t('app.overview.emptyEventsAction')"
        :empty-to="{ name: 'app-calendar', query: { new: '1' } }"
        @retry="eventsQuery.refetch()"
      >
        <li
          v-for="item in recentEvents.items"
          :key="`${item.id}:${item.recurrence_id ?? ''}`"
          class="border-border-subtle flex h-10 items-center gap-3 border-b px-4 last:border-b-0"
        >
          <span class="text-content-muted w-12 shrink-0 text-xs tabular-nums">{{ formatWhen(item) }}</span>
          <button
            type="button"
            class="text-content min-w-0 flex-1 truncate text-left text-sm"
            @click="openEvent(item)"
          >
            {{ eventTitle(item) }}
          </button>
          <Badge v-if="nextEvent && nextEvent.id === item.id" variant="outline">
            {{ t('app.overview.nextEvent') }}
          </Badge>
        </li>
      </OverviewPanel>

      <OverviewPanel
        :title="tasksTitle"
        :pending="tasksPending"
        :refreshing="tasksRefreshing"
        :error-message="tasksError"
        :empty="recentTasks.items.length === 0"
        :empty-description="t('app.overview.emptyRecentTasks')"
        :empty-action-label="t('app.overview.emptyTasksAction')"
        :empty-to="{ name: 'app-tasks', query: { new: '1' } }"
        @retry="tasksQuery.refetch()"
      >
        <li
          v-for="item in recentTasks.items"
          :key="`${item.id}:${item.recurrence_id ?? ''}`"
          class="border-border-subtle flex h-10 items-center gap-3 border-b px-4 last:border-b-0"
        >
          <button
            type="button"
            class="text-content min-w-0 flex-1 truncate text-left text-sm"
            :class="item.status === 'COMPLETED' && 'text-content-muted line-through'"
            @click="openTask(item)"
          >
            {{ item.summary?.trim() || t('app.overview.untitled') }}
          </button>
        </li>
      </OverviewPanel>

      <OverviewPanel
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
        <li
          v-for="item in highlights"
          :key="`${item.resource_id}:${item.recurrence_id ?? ''}`"
          class="border-border-subtle flex h-10 items-center gap-3 border-b px-4 last:border-b-0"
        >
          <span class="text-content-muted w-16 shrink-0 text-xs tabular-nums">
            {{ formatHighlightWhen(item) }}
          </span>
          <button
            type="button"
            class="text-content min-w-0 flex-1 truncate text-left text-sm"
            @click="openHighlight(item)"
          >
            {{ highlightTitle(item) }}
          </button>
        </li>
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
    </div>
  </div>
</template>
