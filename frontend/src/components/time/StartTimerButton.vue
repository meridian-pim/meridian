<script setup lang="ts">
import { computed, ref } from 'vue'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { Square, Timer } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import { isApiError } from '@/api/client'
import {
  createTimeRecord,
  fetchRunningTimeRecords,
  patchTimeRecord,
  type GoalPolarity,
  type TimeRecordOut,
} from '@/api/time'
import { queryKeys } from '@/api/queryKeys'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { ensureNotificationPermission } from '@/composables/useTimeReminders'
import { useToast } from '@/composables/useToast'

type PolarityChoice = '' | GoalPolarity

const props = defineProps<{
  resourceId: number | string
  description?: string
  plannedDurationMs?: number | null
}>()

const { t } = useI18n()
const toasts = useToast()
const queryClient = useQueryClient()

const dialogOpen = ref(false)
const goalPolarity = ref<PolarityChoice>('')
const countdownEnabled = ref(false)
const targetMinutes = ref(25)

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
  mutationFn: async (opts: {
    goal_polarity: GoalPolarity | null
    target_duration_ms?: number
  }) => {
    await ensureNotificationPermission()
    return createTimeRecord({
      description: props.description ?? '',
      linked_resource_id: linkedResourceId.value,
      goal_polarity: opts.goal_polarity,
      ...(opts.target_duration_ms != null
        ? { target_duration_ms: opts.target_duration_ms }
        : {}),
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

function openStartDialog(): void {
  const planned = props.plannedDurationMs
  const hasPlanned = planned != null && planned > 0
  goalPolarity.value = hasPlanned ? 'shorter' : ''
  countdownEnabled.value = hasPlanned
  targetMinutes.value = hasPlanned ? Math.max(1, Math.round(planned / 60_000)) : 25
  dialogOpen.value = true
}

function onClick(): void {
  const current = linked.value
  if (current) {
    stop.mutate(current)
    return
  }
  openStartDialog()
}

function confirmStart(): void {
  const minutes = Math.max(1, Math.round(Number(targetMinutes.value) || 1))
  dialogOpen.value = false
  start.mutate({
    goal_polarity: goalPolarity.value || null,
    ...(countdownEnabled.value ? { target_duration_ms: minutes * 60_000 } : {}),
  })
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

  <Dialog v-model:open="dialogOpen">
    <DialogContent class="z-overlay sm:max-w-sm">
      <DialogHeader>
        <DialogTitle>{{ t('app.time.startDialog.title') }}</DialogTitle>
        <DialogDescription class="sr-only">
          {{ t('app.time.startDialog.title') }}
        </DialogDescription>
      </DialogHeader>
      <div class="flex flex-col gap-3">
        <div class="flex flex-col gap-1">
          <Label for="start-timer-polarity">{{ t('app.time.startDialog.polarity') }}</Label>
          <select
            id="start-timer-polarity"
            v-model="goalPolarity"
            class="border-input bg-background text-content h-9 rounded-md border px-3 text-sm"
          >
            <option value="">{{ t('app.time.polarity.unset') }}</option>
            <option value="longer">{{ t('app.time.polarity.longer') }}</option>
            <option value="shorter">{{ t('app.time.polarity.shorter') }}</option>
          </select>
        </div>
        <label class="text-content flex items-center gap-2 text-sm">
          <input v-model="countdownEnabled" type="checkbox" />
          {{ t('app.time.startDialog.countdown') }}
        </label>
        <div v-if="countdownEnabled" class="flex flex-col gap-1">
          <Label for="start-timer-minutes">{{ t('app.time.startDialog.minutes') }}</Label>
          <Input
            id="start-timer-minutes"
            v-model.number="targetMinutes"
            type="number"
            min="1"
            step="1"
          />
        </div>
      </div>
      <DialogFooter>
        <Button type="button" variant="ghost" @click="dialogOpen = false">
          {{ t('app.time.startDialog.cancel') }}
        </Button>
        <Button type="button" data-testid="start-timer-confirm" @click="confirmStart">
          {{ t('app.time.startDialog.confirm') }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
