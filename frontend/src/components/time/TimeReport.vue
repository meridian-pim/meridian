<script setup lang="ts">
import TimerActions from './TimerActions.vue'
import { computed, ref } from 'vue'
import { useNow } from '@vueuse/core'
import { useQuery } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'

import type { EventOccurrenceOut } from '@/api/events'
import {
  fetchTimeRecords,
  fetchTimeRecordSummary,
  type GoalPolarity,
  type TimeRecordOut,
} from '@/api/time'
import { queryKeys } from '@/api/queryKeys'
import { Input } from '@/components/ui/input'
import { useTimeDuration } from '@/composables/useTimeDuration'
import { recordDurationMs } from '@/lib/timeDuration'
import { tagsFromDescription } from '@/lib/timeTags'
import { cn } from '@/lib/utils'

import { overlapMs } from './timeTracks'

const props = defineProps<{
  start: string
  end: string
  events: EventOccurrenceOut[]
  projectId?: number
  overview?: TimeRecordOut[]
}>()

const emit = defineEmits<{ locate: [row: TimeRecordOut] }>()
const { t } = useI18n()
const { format } = useTimeDuration()
const now = useNow({ interval: 1000 })
const search = ref('')
const overviewLimit = ref(50)

const summaryQuery = useQuery({
  meta: { syncReplaySafe: true },
  queryKey: computed(() =>
    queryKeys.time.summary({
      start: props.start,
      end: props.end,
      ...(props.projectId ? { project_id: props.projectId } : {}),
    }),
  ),
  queryFn: ({ queryKey, signal }) => fetchTimeRecordSummary(queryKey[2], signal),
  enabled: computed(() => !props.overview),
})

const recordsQuery = useQuery({
  meta: { syncReplaySafe: true },
  queryKey: computed(() =>
    queryKeys.time.list({
      start: props.start,
      end: props.end,
      ...(props.projectId ? { project_id: props.projectId } : {}),
    }),
  ),
  queryFn: ({ queryKey, signal }) => fetchTimeRecords(queryKey[1], signal),
  enabled: computed(() => !props.overview),
})

const summary = computed(() => summaryQuery.data.value)
const needle = computed(() => search.value.trim().toLowerCase())

function recordHits(row: TimeRecordOut): boolean {
  const q = needle.value
  if (!q) return true
  if (row.description.toLowerCase().includes(q)) return true
  if ((row.linked_summary ?? '').toLowerCase().includes(q)) return true
  return tagsFromDescription(row.description).some((tag) => tag.toLowerCase().includes(q))
}

const visibleRecords = computed(() =>
  (props.overview ?? recordsQuery.data.value ?? []).filter(recordHits),
)
const visibleByTag = computed(() => {
  const rows = summary.value?.by_tag ?? []
  const q = needle.value
  if (!q) return rows
  return rows.filter((row) => (row.name ?? '').toLowerCase().includes(q))
})
const visibleByLink = computed(() => {
  const rows = summary.value?.by_link ?? []
  const q = needle.value
  if (!q) return rows
  return rows.filter((row) => (row.summary ?? '').toLowerCase().includes(q))
})

const plannedMs = computed(() => {
  let total = 0
  for (const event of props.events) {
    if (event.is_all_day) continue
    const start = Date.parse(event.instance_start)
    const end = Date.parse(event.instance_end)
    if (Number.isFinite(start) && Number.isFinite(end) && end > start)
      total += overlapMs(start, end, Date.parse(props.start), Date.parse(props.end))
  }
  return total
})

function elapsed(row: TimeRecordOut) {
  if (!props.overview) return recordDurationMs(row.started_at, row.ended_at, now.value)
  return overlapMs(
    Date.parse(row.started_at),
    row.ended_at ? Date.parse(row.ended_at) : now.value.getTime(),
    Date.parse(props.start),
    Date.parse(props.end),
  )
}
const actualMs = computed(
  () =>
    props.overview?.reduce((sum, row) => sum + elapsed(row), 0) ??
    (summary.value?.total_seconds ?? 0) * 1000,
)
const deltaMs = computed(() => actualMs.value - plannedMs.value)
const maxBar = computed(() => Math.max(plannedMs.value, actualMs.value, 1))

function targetDurationMs(row: TimeRecordOut): number | null {
  if (!row.target_ended_at) return null
  const start = Date.parse(row.started_at)
  const end = Date.parse(row.target_ended_at)
  if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start) return null
  return end - start
}

function polarityTone(
  polarity: GoalPolarity | null | undefined,
  actual: number,
  target: number,
): string {
  if (polarity === 'shorter') {
    return actual > target ? 'text-danger' : 'text-content-muted'
  }
  if (polarity === 'longer') {
    return actual >= target ? 'text-brand' : 'text-content-muted'
  }
  return 'text-content-muted'
}
</script>

<template>
  <div class="flex flex-col gap-6">
    <p v-if="!overview && (summaryQuery.isError.value || recordsQuery.isError.value)" role="alert">
      {{ t('common.error.generic') }}
    </p>
    <Input
      v-if="!overview"
      v-model="search"
      type="search"
      :placeholder="t('app.time.reportPage.search')"
      :aria-label="t('app.time.reportPage.search')"
    />
    <section class="flex flex-col gap-2">
      <h3 class="text-content text-sm font-medium">
        {{ overview ? t('app.time.eventsOnly') : t('app.time.reportPage.delta') }}
      </h3>
      <div class="grid gap-2 text-sm">
        <div class="flex items-center gap-3">
          <span class="text-content-muted w-16">{{ t('app.time.reportPage.planned') }}</span>
          <div class="bg-surface-sunken h-2 flex-1 rounded-full">
            <div
              class="bg-content-muted h-2 rounded-full"
              :style="{ width: `${(plannedMs / maxBar) * 100}%` }"
            />
          </div>
          <span class="tabular-nums">{{ format(plannedMs) }}</span>
        </div>
        <div class="flex items-center gap-3">
          <span class="text-content-muted w-16">{{ t('app.time.reportPage.actual') }}</span>
          <div class="bg-surface-sunken h-2 flex-1 rounded-full">
            <div
              class="bg-brand h-2 rounded-full"
              :style="{ width: `${(actualMs / maxBar) * 100}%` }"
            />
          </div>
          <span class="tabular-nums">{{ format(actualMs) }}</span>
        </div>
        <p :class="cn('tabular-nums', deltaMs > 0 ? 'text-danger' : 'text-content-muted')">
          {{ deltaMs >= 0 ? '+' : '−' }}{{ format(Math.abs(deltaMs)) }}
        </p>
      </div>
    </section>
    <section v-if="!overview" class="flex flex-col gap-2">
      <h3 class="text-content text-sm font-medium">{{ t('app.time.reportPage.byTag') }}</h3>
      <p v-if="!visibleByTag.length" class="text-content-muted text-sm">
        {{ t('app.time.reportPage.empty') }}
      </p>
      <ul v-else class="flex flex-col gap-1 text-sm">
        <li
          v-for="row in visibleByTag"
          :key="row.name ?? ''"
          class="flex items-center justify-between gap-2"
        >
          <span>{{ row.name ? `#${row.name}` : t('app.time.reportPage.untagged') }}</span>
          <span class="tabular-nums">{{ format(row.seconds * 1000) }}</span>
        </li>
      </ul>
    </section>
    <section v-if="!overview" class="flex flex-col gap-2">
      <h3 class="text-content text-sm font-medium">{{ t('app.time.reportPage.byLink') }}</h3>
      <ul class="flex flex-col gap-1 text-sm">
        <li
          v-for="row in visibleByLink"
          :key="`${row.resource_id ?? 'none'}-${row.summary ?? ''}`"
          class="flex items-center justify-between gap-2"
        >
          <span class="min-w-0 truncate">
            {{ row.summary || t('app.time.reportPage.unlinked') }}
          </span>
          <span class="tabular-nums">{{ format(row.seconds * 1000) }}</span>
        </li>
      </ul>
    </section>
    <section class="flex flex-col gap-2">
      <h3 class="text-content text-sm font-medium">{{ t('app.time.reportPage.records') }}</h3>
      <p v-if="!visibleRecords.length" class="text-content-muted text-sm">
        {{ t('app.time.reportPage.empty') }}
      </p>
      <ul v-else class="flex flex-col gap-1 text-sm">
        <li
          v-for="row in overview ? visibleRecords.slice(0, overviewLimit) : visibleRecords"
          :key="row.id"
          class="flex flex-wrap items-center justify-between gap-2"
        >
          <button
            v-if="overview"
            type="button"
            class="min-w-0 truncate py-1 text-left hover:underline"
            @click="emit('locate', row)"
          >
            {{ row.description || row.linked_summary || t('app.time.untitled') }}
          </button>
          <button
            v-else
            type="button"
            class="min-w-0 flex-1 truncate text-left hover:underline"
            @click="emit('locate', row)"
          >
            {{ row.description || row.linked_summary || t('app.time.untitled') }}
          </button>
          <span
            v-if="!overview && targetDurationMs(row) != null"
            :class="
              cn(
                'shrink-0 tabular-nums',
                polarityTone(
                  row.goal_polarity,
                  recordDurationMs(row.started_at, row.ended_at, now),
                  targetDurationMs(row)!,
                ),
              )
            "
          >
            {{
              t('app.time.reportPage.vsTarget', {
                actual: format(recordDurationMs(row.started_at, row.ended_at, now)),
                target: format(targetDurationMs(row)!),
              })
            }}
          </span>
          <span v-else class="text-content-muted shrink-0 tabular-nums">
            {{ format(elapsed(row)) }}
          </span>
          <TimerActions v-if="!overview && row.ended_at && !row.paused" :record="row" compact />
        </li>
      </ul>
      <button
        v-if="overview && visibleRecords.length > overviewLimit"
        type="button"
        class="text-brand text-sm"
        @click="overviewLimit += 50"
      >
        {{ t('app.time.moreRecords', { count: visibleRecords.length - overviewLimit }) }}
      </button>
    </section>
  </div>
</template>
