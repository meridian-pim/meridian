<script setup lang="ts">
import { computed } from 'vue'
import { keepPreviousData, useQuery } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'

import type { EventOccurrenceOut } from '@/api/events'
import { fetchTimeRecordSummary } from '@/api/time'
import { queryKeys } from '@/api/queryKeys'
import { useTimeDuration } from '@/composables/useTimeDuration'
import { cn } from '@/lib/utils'

const props = defineProps<{
  start: string
  end: string
  events: EventOccurrenceOut[]
}>()

const { t } = useI18n()
const { format } = useTimeDuration()

const summaryQuery = useQuery({
  queryKey: computed(() => queryKeys.time.summary({ start: props.start, end: props.end })),
  queryFn: ({ signal }) => fetchTimeRecordSummary({ start: props.start, end: props.end }, signal),
  placeholderData: keepPreviousData,
})

const summary = computed(() => summaryQuery.data.value)

const plannedMs = computed(() => {
  let total = 0
  for (const event of props.events) {
    if (event.is_all_day) continue
    const start = Date.parse(event.instance_start)
    const end = Date.parse(event.instance_end)
    if (Number.isFinite(start) && Number.isFinite(end) && end > start) total += end - start
  }
  return total
})

const actualMs = computed(() => (summaryQuery.data.value?.total_seconds ?? 0) * 1000)
const deltaMs = computed(() => actualMs.value - plannedMs.value)
const maxBar = computed(() => Math.max(plannedMs.value, actualMs.value, 1))
</script>

<template>
  <div class="flex flex-col gap-6">
    <section class="flex flex-col gap-2">
      <h3 class="text-content text-sm font-medium">{{ t('app.time.reportPage.delta') }}</h3>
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
    <section class="flex flex-col gap-2">
      <h3 class="text-content text-sm font-medium">{{ t('app.time.reportPage.byTag') }}</h3>
      <p v-if="!summary?.by_tag?.length" class="text-content-muted text-sm">
        {{ t('app.time.reportPage.empty') }}
      </p>
      <ul v-else class="flex flex-col gap-1 text-sm">
        <li
          v-for="row in summary.by_tag"
          :key="row.name ?? ''"
          class="flex items-center justify-between gap-2"
        >
          <span>{{ row.name ? `#${row.name}` : t('app.time.reportPage.untagged') }}</span>
          <span class="tabular-nums">{{ format(row.seconds * 1000) }}</span>
        </li>
      </ul>
    </section>
    <section class="flex flex-col gap-2">
      <h3 class="text-content text-sm font-medium">{{ t('app.time.reportPage.byLink') }}</h3>
      <ul class="flex flex-col gap-1 text-sm">
        <li
          v-for="row in summary?.by_link ?? []"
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
  </div>
</template>
