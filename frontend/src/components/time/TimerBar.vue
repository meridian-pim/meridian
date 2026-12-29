<script setup lang="ts">
import TimerActions from './TimerActions.vue'
import { computed } from 'vue'
import { useNow } from '@vueuse/core'
import { useQuery } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'

import { fetchPausedTimeRecords, fetchRunningTimeRecords } from '@/api/time'
import { queryKeys } from '@/api/queryKeys'
import { useTimeDuration } from '@/composables/useTimeDuration'
import { recordDurationMs } from '@/lib/timeDuration'

const { t } = useI18n()

const { format } = useTimeDuration()
const now = useNow({ interval: 1000 })

const runningQuery = useQuery({
  queryKey: queryKeys.time.running,
  queryFn: ({ signal }) => fetchRunningTimeRecords(signal),
})

const pausedQuery = useQuery({
  queryKey: queryKeys.time.paused,
  queryFn: ({ signal }) => fetchPausedTimeRecords(signal),
  retry: false,
})
const running = computed(() => [
  ...(runningQuery.data.value ?? []),
  ...(pausedQuery.data.value ?? []),
])
</script>

<template>
  <ul v-if="running.length" class="flex flex-col gap-1" data-testid="timer-list">
    <li
      v-for="row in running"
      :key="row.id"
      :data-timer-id="row.id"
      class="bg-surface-sunken flex flex-wrap items-center justify-between gap-2 rounded-md px-3 py-2"
    >
      <span class="text-content min-w-0 flex-1 truncate text-sm"
        ><strong v-if="row.paused">{{ t('app.time.segment.paused') }} · </strong>
        {{ row.description || row.linked_summary || t('app.time.untitled') }}
      </span>
      <span class="text-brand tabular-nums text-sm">
        {{ format(recordDurationMs(row.started_at, row.ended_at, now)) }}
      </span>
      <TimerActions v-if="row.timer_version" :record="row" compact />
      <span v-else class="text-content-muted text-xs">{{ t('app.time.segment.stale') }}</span>
    </li>
  </ul>
</template>
