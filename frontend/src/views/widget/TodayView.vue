<script setup lang="ts">
import { Cake, CalendarHeart, Heart } from '@lucide/vue'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import { isApiError } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import { completeTask } from '@/api/tasks'
import { fetchWidgetToday } from '@/api/widget'
import { resolveLocalePreference } from '@/i18n'
import BoardColumn from '@/components/widget/BoardColumn.vue'
import DateRow from '@/components/widget/DateRow.vue'
import EventRow from '@/components/widget/EventRow.vue'
import NextEventHero from '@/components/widget/NextEventHero.vue'
import TaskRow from '@/components/widget/TaskRow.vue'
import WidgetMenu from '@/components/widget/WidgetMenu.vue'
import { isTaskCompleted, occurrenceDueKey } from '@/components/widget/status'
import type { WidgetOccurrence, WidgetToday } from '@/components/widget/types'
import { shouldRefreshForNewDay, todayInZone } from '@/lib/datetime'
import { useUiStore, type Theme } from '@/stores/ui'

const POLL_MS = 5 * 60_000

const route = useRoute()
const router = useRouter()
const { t, locale } = useI18n()
const ui = useUiStore()
const queryClient = useQueryClient()

const clock = ref(new Date())
let tickTimer: number | undefined

function scheduleTick(): void {
  const msToNextMinute = 60_000 - (Date.now() % 60_000)
  tickTimer = window.setTimeout(() => {
    clock.value = new Date()
    scheduleTick()
  }, msToNextMinute)
}

const DATE_KIND_ICON = {
  birthday: Cake,
  anniversary: Heart,
  custom_date: CalendarHeart,
} as const

const sectionsQuery = computed(() => {
  const raw = route.query.sections
  if (typeof raw !== 'string' || raw.length === 0) return null
  return raw.split(',').filter(Boolean)
})

const visibleSections = computed(() => sectionsQuery.value ?? ['events', 'tasks'])

const fetchSections = computed(() =>
  (sectionsQuery.value ?? ['events', 'tasks', 'dates']).join(','),
)

const days = computed(() => {
  const raw = route.query.days
  const parsed = typeof raw === 'string' ? Number(raw) : 7
  if (!Number.isFinite(parsed)) return 7
  return Math.min(31, Math.max(1, Math.trunc(parsed)))
})

const chromeHidden = computed(() => route.query.chrome === '0')
const forceReadonly = computed(() => route.query.interactive === '0')

const todayQuery = useQuery({
  queryKey: computed(() =>
    queryKeys.widget.today({ days: days.value, sections: fetchSections.value }),
  ),
  queryFn: async ({ signal }) => {
    try {
      return await fetchWidgetToday({ days: days.value, sections: fetchSections.value, signal })
    } catch (error) {
      // 未授权是独立状态。用空快照替换旧查询值，后续网络错误也不能恢复旧账号内容。
      if (isApiError(error) && (error.status === 401 || error.status === 403)) return null
      throw error
    }
  },
  refetchInterval: POLL_MS,
  refetchIntervalInBackground: false,
  retry: 2,
})

const data = todayQuery.data
const signedOut = computed(() => data.value === null && !todayQuery.isError.value)
watch(
  signedOut,
  (denied) => {
    if (denied) queryClient.removeQueries({ queryKey: queryKeys.widget.all, type: 'inactive' })
  },
  { immediate: true },
)
const offline = computed(() => todayQuery.isError.value || todayQuery.isPaused.value)
const loading = todayQuery.isFetching
watch(
  () => data.value?.locale_preference,
  (preference) => {
    if (preference == null) return
    const resolved = resolveLocalePreference(preference)
    locale.value = resolved
    document.documentElement.lang = resolved
  },
  { immediate: true },
)
const tzid = computed(() => data.value?.tzid || 'UTC')
const boardDate = computed(() => data.value?.date ?? todayInZone(tzid.value, clock.value))
const writable = computed(() => Boolean(data.value?.writable) && !forceReadonly.value)
const allDayEvents = computed(() => (data.value?.events ?? []).filter((item) => item.is_all_day))
const timedEvents = computed(() => (data.value?.events ?? []).filter((item) => !item.is_all_day))
const nextEvent = computed(() => {
  const id = data.value?.next_event_id
  if (id == null) return null
  return timedEvents.value.find((item) => item.id === id) ?? null
})
const currentIds = computed(() => new Set(data.value?.current_event_ids ?? []))

const todayDateKinds = computed(() =>
  (data.value?.dates ?? [])
    .filter((item) => occurrenceDueKey(item, tzid.value) === boardDate.value)
    .map((item) => item.generated_kind)
    .filter((kind): kind is keyof typeof DATE_KIND_ICON => kind != null && kind in DATE_KIND_ICON),
)

const dateLabel = computed(() =>
  new Intl.DateTimeFormat(locale.value, {
    timeZone: tzid.value,
    weekday: 'short',
    month: 'short',
    day: 'numeric',
  }).format(clock.value),
)

const timeLabel = computed(() =>
  new Intl.DateTimeFormat(locale.value, {
    timeZone: tzid.value,
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(clock.value),
)

function isPast(item: WidgetOccurrence): boolean {
  if (!item.instance_end) return false
  return new Date(item.instance_end).getTime() <= clock.value.getTime()
}

const completeMutation = useMutation({
  mutationFn: (item: WidgetOccurrence) =>
    completeTask(item.id, {
      recurrenceId: item.recurrence_id,
      etag: item.etag,
    }),
  onMutate: async (item) => {
    await queryClient.cancelQueries({ queryKey: queryKeys.widget.all })
    const key = queryKeys.widget.today({ days: days.value, sections: fetchSections.value })
    const previous = queryClient.getQueryData<WidgetToday>(key)
    if (previous) {
      queryClient.setQueryData<WidgetToday>(key, {
        ...previous,
        tasks: previous.tasks.map((row) =>
          row.id === item.id ? { ...row, status: 'COMPLETED', percent_complete: 100 } : row,
        ),
      })
    }
    return { previous, key }
  },
  onError: (_error, _item, context) => {
    if (context?.previous && queryClient.getQueryData(context.key) != null) {
      queryClient.setQueryData(context.key, context.previous)
    }
  },
  onSettled: () => {
    void queryClient.invalidateQueries({ queryKey: queryKeys.widget.all })
  },
})

function onToggleTask(item: WidgetOccurrence): void {
  if (!writable.value || isTaskCompleted(item)) return
  completeMutation.mutate(item)
}

function onTheme(theme: Theme): void {
  ui.previewTheme(theme)
}

function onOpenApp(): void {
  void router.push({ name: 'app-overview' })
}

async function onCopyLink(): Promise<void> {
  try {
    await navigator.clipboard.writeText(window.location.href)
  } catch {
    // kiosk may deny clipboard; ignore
  }
}

function onVisibility(): void {
  if (document.visibilityState === 'visible') void todayQuery.refetch()
}

watch(
  () => [boardDate.value, tzid.value, clock.value] as const,
  ([served, zone, now]) => {
    if (data.value && shouldRefreshForNewDay(served, zone, now)) void todayQuery.refetch()
  },
)

onMounted(() => {
  scheduleTick()
  document.addEventListener('visibilitychange', onVisibility)
})

onUnmounted(() => {
  if (tickTimer !== undefined) window.clearTimeout(tickTimer)
  document.removeEventListener('visibilitychange', onVisibility)
})
</script>

<template>
  <div class="relative flex h-full min-h-0 flex-col" data-testid="widget-board">
    <WidgetMenu
      :hidden="chromeHidden"
      :can-open-app="writable"
      @refresh="todayQuery.refetch()"
      @theme="onTheme"
      @open-app="onOpenApp"
      @copy-link="onCopyLink"
    />

    <div
      v-if="!data"
      class="flex flex-1 flex-col items-center justify-center gap-3 p-4 text-center text-sm"
    >
      <p v-if="signedOut" role="status">{{ t('widget.empty.signedOut') }}</p>
      <p v-else-if="loading" role="status">{{ t('common.loading') }}</p>
      <p v-else role="alert">{{ t('widget.status.loadFailed') }}</p>
      <button
        v-if="!signedOut && !loading"
        type="button"
        class="text-brand px-3 py-2 underline"
        @click="todayQuery.refetch()"
      >
        {{ t('common.action.retry') }}
      </button>
    </div>
    <p v-if="offline && data" role="status" class="text-warning shrink-0 px-2 py-1 text-xs">
      {{ t('widget.status.offline') }}
    </p>

    <div
      v-if="data"
      class="grid min-h-0 flex-1 grid-cols-1 grid-rows-[auto_1fr] gap-0 @min-[480px]:grid-cols-2 @min-[900px]:grid-cols-[minmax(11rem,0.8fr)_1.4fr_1fr]"
    >
      <header
        class="border-border-subtle flex shrink-0 flex-col justify-center border-b px-3 py-2 @min-[900px]:row-span-2 @min-[900px]:border-r @min-[900px]:border-b-0"
      >
        <div
          class="flex items-baseline justify-between gap-2 @min-[900px]:flex-col @min-[900px]:items-stretch"
        >
          <span class="flex items-center gap-1 text-base font-medium @min-[900px]:text-lg">
            {{ dateLabel }}
            <component
              :is="DATE_KIND_ICON[kind]"
              v-for="(kind, index) in todayDateKinds"
              :key="`${kind}-${index}`"
              class="text-content-muted size-3.5 shrink-0"
              :aria-label="t(`widget.dateKind.${kind}`)"
            />
          </span>
          <span
            class="text-2xl font-medium tabular-nums @min-[900px]:text-5xl"
            data-testid="widget-clock"
            >{{ timeLabel }}</span
          >
        </div>
        <div v-if="nextEvent" class="mt-2 hidden @min-[900px]:block">
          <NextEventHero :item="nextEvent" :tzid="tzid" />
        </div>
        <div class="mt-1 @min-[900px]:hidden">
          <NextEventHero v-if="nextEvent" :item="nextEvent" :tzid="tzid" />
        </div>
      </header>

      <div
        class="flex min-h-0 flex-col overflow-auto @min-[480px]:col-span-2 @min-[480px]:overflow-hidden @min-[900px]:flex-row [&_h2]:hidden @min-[480px]:[&_h2]:block"
        data-testid="widget-stream"
      >
        <BoardColumn
          v-if="visibleSections.includes('events')"
          class="min-h-0 shrink-0 @min-[480px]:flex-1 @min-[480px]:shrink @min-[900px]:border-border-subtle @min-[900px]:border-r"
          :title="t('widget.sections.events')"
        >
          <p
            v-if="allDayEvents.length === 0 && timedEvents.length === 0"
            class="text-content-muted px-2 py-2 text-sm"
          >
            {{ t('widget.empty.events') }}
          </p>
          <EventRow
            v-for="item in allDayEvents"
            :key="`allday:${item.id}:${item.recurrence_id ?? ''}`"
            :item="item"
            :tzid="tzid"
            :next="false"
            :current="false"
            :past="false"
          />
          <EventRow
            v-for="item in timedEvents"
            :key="`timed:${item.id}:${item.recurrence_id ?? ''}`"
            :item="item"
            :tzid="tzid"
            :next="item.id === data.next_event_id"
            :current="currentIds.has(item.id)"
            :past="isPast(item)"
          />
        </BoardColumn>

        <div class="flex min-h-0 min-w-0 shrink-0 flex-col @min-[480px]:flex-1 @min-[480px]:shrink">
          <BoardColumn
            v-if="visibleSections.includes('tasks')"
            class="min-h-0 shrink-0 @min-[480px]:flex-1 @min-[480px]:shrink"
            :title="t('widget.sections.tasks')"
          >
            <p v-if="data.tasks.length === 0" class="text-content-muted px-2 py-2 text-sm">
              {{ t('widget.empty.tasks') }}
            </p>
            <TaskRow
              v-for="item in data.tasks"
              :key="`task:${item.id}:${item.recurrence_id ?? ''}`"
              :item="item"
              :tzid="tzid"
              :writable="writable"
              @toggle="onToggleTask"
            />
          </BoardColumn>

          <BoardColumn
            v-if="visibleSections.includes('dates')"
            class="min-h-0 shrink-0 @min-[480px]:flex-1 @min-[480px]:shrink"
            :title="t('widget.sections.dates')"
          >
            <p v-if="data.dates.length === 0" class="text-content-muted px-2 py-2 text-sm">
              {{ t('widget.empty.dates') }}
            </p>
            <DateRow
              v-for="item in data.dates"
              :key="`date:${item.id}:${item.recurrence_id ?? ''}`"
              :item="item"
              :today="boardDate"
              :tzid="tzid"
            />
          </BoardColumn>
        </div>
      </div>
    </div>
  </div>
</template>
