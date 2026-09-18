<script setup lang="ts">
import { computed } from 'vue'
import { useNow } from '@vueuse/core'
import { keepPreviousData, useQuery } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'

import { fetchTimeRecords } from '@/api/time'
import { queryKeys } from '@/api/queryKeys'
import { useTimeDuration } from '@/composables/useTimeDuration'
import { recordDurationMs } from '@/lib/timeDuration'
import { cn } from '@/lib/utils'

const props = defineProps<{
  resourceId: number | string
  plannedMs?: number | null
}>()

const { t } = useI18n()
const { format } = useTimeDuration()
const now = useNow({ interval: 1000 })

const linkedResourceId = computed(() =>
  typeof props.resourceId === 'number' ? props.resourceId : undefined,
)

const recordsQuery = useQuery({
  queryKey: computed(() => queryKeys.time.list({ linked_resource_id: linkedResourceId.value })),
  queryFn: ({ signal }) =>
    fetchTimeRecords({ linked_resource_id: linkedResourceId.value }, signal),
  enabled: computed(() => linkedResourceId.value != null),
  placeholderData: keepPreviousData,
})

const records = computed(() => recordsQuery.data.value ?? [])

const totalMs = computed(() =>
  records.value.reduce(
    (sum, row) => sum + recordDurationMs(row.started_at, row.ended_at, now.value),
    0,
  ),
)

const over = computed(
  () => props.plannedMs != null && props.plannedMs > 0 && totalMs.value > props.plannedMs,
)
</script>

<template>
  <section class="flex flex-col gap-2">
    <p
      class="text-sm"
      :class="over ? 'text-danger' : 'text-content'"
    >
      <template v-if="plannedMs">
        {{ t('app.time.tracked', { actual: format(totalMs), planned: format(plannedMs) }) }}
      </template>
      <template v-else>
        {{ t('app.time.trackedOnly', { actual: format(totalMs) }) }}
      </template>
    </p>
    <p v-if="!records.length" class="text-content-muted text-sm">
      {{ t('app.time.noRecords') }}
    </p>
    <ul v-else class="flex flex-col gap-1">
      <li
        v-for="row in records"
        :key="row.id"
        class="text-content flex items-center justify-between gap-2 text-sm"
      >
        <span class="min-w-0 truncate">
          {{ row.description || row.linked_summary || t('app.time.untitled') }}
          <span
            v-if="!row.linked_resource_id && row.linked_summary"
            class="text-content-muted"
          >
            · {{ t('app.time.sourceDeleted') }}
          </span>
        </span>
        <span
          :class="cn('tabular-nums', row.ended_at ? 'text-content-muted' : 'text-brand')"
        >
          {{ format(recordDurationMs(row.started_at, row.ended_at, now)) }}
        </span>
      </li>
    </ul>
  </section>
</template>
