<script setup lang="ts">
import { computed } from 'vue'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { Square, Timer } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import { isApiError } from '@/api/client'
import {
  createTimeRecord,
  fetchRunningTimeRecords,
  patchTimeRecord,
  type TimeRecordOut,
} from '@/api/time'
import { queryKeys } from '@/api/queryKeys'
import { Button } from '@/components/ui/button'
import { ensureNotificationPermission } from '@/composables/useTimeReminders'
import { useToast } from '@/composables/useToast'

const props = defineProps<{
  resourceId: number | string
  description?: string
}>()

const { t } = useI18n()
const toasts = useToast()
const queryClient = useQueryClient()

const runningQuery = useQuery({
  queryKey: queryKeys.time.running,
  queryFn: ({ signal }) => fetchRunningTimeRecords(signal),
})

const linkedResourceId = computed(() =>
  typeof props.resourceId === 'number' ? props.resourceId : null,
)

const linked = computed(
  () =>
    (runningQuery.data.value ?? []).find(
      (row) => row.linked_resource_id === linkedResourceId.value,
    ) ?? null,
)

function invalidate(): void {
  void queryClient.invalidateQueries({ queryKey: queryKeys.time.all })
}

const start = useMutation({
  mutationFn: async () => {
    await ensureNotificationPermission()
    return createTimeRecord({
      description: props.description ?? '',
      linked_resource_id: linkedResourceId.value,
    })
  },
  onSuccess: invalidate,
  onError: (error) => {
    toasts.error(isApiError(error) ? error.message : t('common.error.generic'))
  },
})

const stop = useMutation({
  mutationFn: (row: TimeRecordOut) =>
    patchTimeRecord(row.id, { ended_at: new Date().toISOString() }),
  onSuccess: invalidate,
  onError: (error) => {
    toasts.error(isApiError(error) ? error.message : t('common.error.generic'))
  },
})

function onClick(): void {
  const current = linked.value
  if (current) {
    stop.mutate(current)
    return
  }
  start.mutate()
}

const busy = computed(() => start.isPending.value || stop.isPending.value)
</script>

<template>
  <Button
    type="button"
    variant="outline"
    :disabled="busy"
    @click="onClick"
  >
    <Square v-if="linked" class="size-4" />
    <Timer v-else class="size-4" />
    {{ linked ? t('app.time.stop') : t('app.time.start') }}
  </Button>
</template>
