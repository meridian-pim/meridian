<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuery } from '@tanstack/vue-query'

import {
  fetchAdminJobQueueItem,
  fetchAdminJobRun,
  type AdminJobQueueItemOut,
  type AdminJobRunOut,
} from '@/api/admin'
import { queryKeys } from '@/api/queryKeys'
import CopyButton from '@/components/admin/CopyButton.vue'
import { apiErrorMessage } from '@/components/admin/errors'
import { formatDateTime, formatDurationMs } from '@/components/admin/format'
import ErrorState from '@/components/common/ErrorState.vue'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'

export type JobDetailKind = 'queue' | 'run'

const props = defineProps<{
  open: boolean
  kind: JobDetailKind | null
  id: number | null
  includeHidden?: boolean
}>()

const emit = defineEmits<{
  'update:open': [open: boolean]
}>()

const { t, locale } = useI18n()

const queryEnabled = computed(() => props.open && props.kind != null && props.id != null)

const detailQueryParams = computed(() =>
  props.includeHidden ? { include_hidden: true } : undefined,
)

const detailQuery = useQuery({
  queryKey: computed(() => {
    const hidden = props.includeHidden === true
    if (props.kind === 'run' && props.id != null) {
      return [...queryKeys.admin.jobs.run(props.id), { includeHidden: hidden }] as const
    }
    if (props.kind === 'queue' && props.id != null) {
      return [...queryKeys.admin.jobs.queue(props.id), { includeHidden: hidden }] as const
    }
    return [...queryKeys.admin.jobs.run(0), { includeHidden: false }] as const
  }),
  queryFn: async ({ signal }): Promise<AdminJobQueueItemOut | AdminJobRunOut> => {
    const id = props.id as number
    const query = detailQueryParams.value
    if (props.kind === 'run') return fetchAdminJobRun(id, query, signal)
    return fetchAdminJobQueueItem(id, query, signal)
  },
  enabled: queryEnabled,
  staleTime: Infinity,
  gcTime: 0,
  refetchOnWindowFocus: false,
  refetchOnReconnect: false,
})

const queueItem = computed((): AdminJobQueueItemOut | null => {
  if (props.kind !== 'queue') return null
  return (detailQuery.data.value as AdminJobQueueItemOut | undefined) ?? null
})
const runItem = computed((): AdminJobRunOut | null => {
  if (props.kind !== 'run') return null
  return (detailQuery.data.value as AdminJobRunOut | undefined) ?? null
})

const pending = computed(() => detailQuery.isPending.value && queryEnabled.value)
const errored = computed(() => detailQuery.isError.value && queryEnabled.value)

const title = computed(() => {
  if (queueItem.value)
    return t('admin.jobs.detailQueueTitle', {
      name: queueItem.value.job_name,
      id: queueItem.value.id,
    })
  if (runItem.value)
    return t('admin.jobs.detailRunTitle', { name: runItem.value.job_name, id: runItem.value.id })
  return t('admin.jobs.detailTitle')
})

const subtitle = computed(() => {
  if (queueItem.value) {
    return [
      queueStateLabel(queueItem.value.state),
      formatDateTime(queueItem.value.created_at, locale.value),
    ]
  }
  if (runItem.value) {
    return [
      runItem.value.status,
      runItem.value.trigger,
      formatDurationMs(runItem.value.duration_ms, locale.value),
      formatDateTime(runItem.value.started_at, locale.value),
    ]
  }
  return []
})

const errorText = computed(() => {
  if (queueItem.value) return queueItem.value.last_error
  if (runItem.value) return runItem.value.error
  return null
})

const waitingReason = computed(() => {
  if (!queueItem.value || queueItem.value.state !== 'waiting') return null
  const reason = queueItem.value.waiting_reason
  if (!reason) return null
  const knownReasons = ['global_exclusive', 'max_concurrent_runs']
  return knownReasons.includes(reason) ? t(`admin.jobs.waitingReasons.${reason}`) : reason
})

function queueStateLabel(state: string): string {
  const states = ['pending', 'waiting', 'running', 'done', 'failed', 'cancelled']
  return states.includes(state) ? t(`admin.jobs.queueStates.${state}`) : state
}

function formatJson(value: unknown): string {
  return JSON.stringify(value, null, 2)
}

function onOpenChange(open: boolean): void {
  emit('update:open', open)
}
</script>

<template>
  <Dialog :open="open" @update:open="onOpenChange">
    <DialogContent class="z-overlay sm:max-w-3xl max-h-[90dvh] overflow-y-auto">
      <DialogHeader>
        <DialogTitle>{{ title }}</DialogTitle>
        <DialogDescription class="flex flex-wrap gap-2">
          <span v-for="(part, index) in subtitle" :key="index">{{ part }}</span>
          <span v-if="pending">{{ t('admin.jobs.detailSubtitle') }}</span>
        </DialogDescription>
      </DialogHeader>
      <ErrorState
        v-if="errored"
        :message="apiErrorMessage(detailQuery.error.value, t('common.error.generic'))"
        @retry="detailQuery.refetch()"
      />
      <p v-else-if="pending" class="text-content-muted text-sm">{{ t('admin.common.loading') }}</p>
      <div v-else-if="queueItem || runItem" class="flex flex-col gap-4">
        <section v-if="queueItem?.state === 'waiting'" class="flex flex-col gap-1">
          <h3 class="text-content text-sm font-medium">{{ t('admin.jobs.waitingReason') }}</h3>
          <p class="text-content-muted text-sm">
            {{ waitingReason || t('admin.jobs.waitingReasonUnavailable') }}
          </p>
        </section>
        <section class="flex min-h-0 flex-col gap-2">
          <div class="flex items-center justify-between gap-2">
            <h3 class="text-content text-sm font-medium">{{ t('admin.jobs.error') }}</h3>
            <CopyButton v-if="errorText" :value="errorText" :label="t('admin.action.copy')" />
          </div>
          <p v-if="!errorText" class="text-content-muted text-xs">{{ t('admin.jobs.noError') }}</p>
          <pre
            v-else
            class="bg-surface-sunken text-content max-h-80 overflow-auto rounded-md p-3 font-mono text-xs whitespace-pre-wrap break-all"
            >{{ errorText }}</pre>
          <p class="text-content-muted text-xs">{{ t('admin.jobs.errorHint') }}</p>
        </section>

        <template v-if="runItem">
          <section class="flex min-h-0 flex-col gap-2">
            <div class="flex items-center justify-between gap-2">
              <h3 class="text-content text-sm font-medium">{{ t('admin.jobs.progress') }}</h3>
              <CopyButton :value="formatJson(runItem.progress)" :label="t('admin.action.copy')" />
            </div>
            <pre
              class="bg-surface-sunken text-content max-h-80 overflow-auto rounded-md p-3 font-mono text-xs whitespace-pre-wrap break-all"
              >{{ formatJson(runItem.progress) }}</pre>
          </section>
          <section class="flex min-h-0 flex-col gap-2">
            <div class="flex items-center justify-between gap-2">
              <h3 class="text-content text-sm font-medium">{{ t('admin.jobs.checkpoint') }}</h3>
              <CopyButton
                v-if="runItem.checkpoint != null"
                :value="formatJson(runItem.checkpoint)"
                :label="t('admin.action.copy')"
              />
            </div>
            <p v-if="runItem.checkpoint == null" class="text-content-muted text-xs">
              {{ t('admin.jobs.noCheckpoint') }}
            </p>
            <pre
              v-else
              class="bg-surface-sunken text-content max-h-80 overflow-auto rounded-md p-3 font-mono text-xs whitespace-pre-wrap break-all"
              >{{ formatJson(runItem.checkpoint) }}</pre>
          </section>
          <section class="flex min-h-0 flex-col gap-2">
            <div class="flex items-center justify-between gap-2">
              <h3 class="text-content text-sm font-medium">{{ t('admin.jobs.stats') }}</h3>
              <CopyButton :value="formatJson(runItem.stats)" :label="t('admin.action.copy')" />
            </div>
            <pre
              class="bg-surface-sunken text-content max-h-80 overflow-auto rounded-md p-3 font-mono text-xs whitespace-pre-wrap break-all"
              >{{ formatJson(runItem.stats) }}</pre>
          </section>
        </template>

        <section v-if="queueItem" class="flex min-h-0 flex-col gap-2">
          <div class="flex items-center justify-between gap-2">
            <h3 class="text-content text-sm font-medium">{{ t('admin.jobs.payload') }}</h3>
            <CopyButton :value="formatJson(queueItem.payload)" :label="t('admin.action.copy')" />
          </div>
          <pre
            class="bg-surface-sunken text-content max-h-80 overflow-auto rounded-md p-3 font-mono text-xs whitespace-pre-wrap break-all"
            >{{ formatJson(queueItem.payload) }}</pre>
        </section>
      </div>
    </DialogContent>
  </Dialog>
</template>
