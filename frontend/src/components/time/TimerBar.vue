<script setup lang="ts">
import { computed } from 'vue'
import { useNow } from '@vueuse/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { Square } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import { isApiError } from '@/api/client'
import { fetchRunningTimeRecords, patchTimeRecord, type TimeRecordOut } from '@/api/time'
import { queryKeys } from '@/api/queryKeys'
import { Button } from '@/components/ui/button'
import { useTimeDuration } from '@/composables/useTimeDuration'
import { useToast } from '@/composables/useToast'
import { recordDurationMs } from '@/lib/timeDuration'

const { t } = useI18n()
const toasts = useToast()
const { format } = useTimeDuration()
const now = useNow({ interval: 1000 })
const queryClient = useQueryClient()

const runningQuery = useQuery({
  queryKey: queryKeys.time.running,
  queryFn: ({ signal }) => fetchRunningTimeRecords(signal),
})

const running = computed(() => runningQuery.data.value ?? [])

function invalidate(): void {
  void queryClient.invalidateQueries({ queryKey: queryKeys.time.all })
}

const stop = useMutation({
  mutationFn: (row: TimeRecordOut) =>
    patchTimeRecord(row.id, { ended_at: new Date().toISOString() }),
  onSuccess: invalidate,
  onError: (error) => {
    toasts.error(isApiError(error) ? error.message : t('common.error.generic'))
  },
})
</script>

<template>
  <ul v-if="running.length" class="flex flex-col gap-1">
    <li
      v-for="row in running"
      :key="row.id"
      class="bg-surface-sunken flex items-center justify-between gap-2 rounded-md px-3 py-2"
    >
      <span class="text-content min-w-0 truncate text-sm">
        {{ row.description || row.linked_summary || t('app.time.untitled') }}
      </span>
      <span class="text-brand tabular-nums text-sm">
        {{ format(recordDurationMs(row.started_at, row.ended_at, now)) }}
      </span>
      <Button type="button" size="sm" variant="outline" @click="stop.mutate(row)">
        <Square class="size-4" />
        {{ t('app.time.stop') }}
      </Button>
    </li>
  </ul>
</template>
