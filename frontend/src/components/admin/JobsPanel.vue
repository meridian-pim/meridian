<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'

import {
  cancelAdminJob,
  enqueueAdminJob,
  fetchAdminJobs,
  retryAdminJob,
  type AdminJobQueueItemOut,
  type AdminJobRunOut,
} from '@/api/admin'
import { queryKeys } from '@/api/queryKeys'
import { apiErrorMessage } from '@/components/admin/errors'
import { formatDateTime, formatDurationMs } from '@/components/admin/format'
import type { DataTableColumnDef, DataTableRowAction } from '@/components/common/dataTable'
import DataTable from '@/components/common/DataTable.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import RefreshingFrame from '@/components/common/RefreshingFrame.vue'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { confirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'

const { t, locale } = useI18n()
const toasts = useToast()
const queryClient = useQueryClient()
const includeHidden = ref(false)

const jobsQuery = useQuery({
  queryKey: computed(() => queryKeys.admin.jobs.list({ includeHidden: includeHidden.value })),
  queryFn: ({ signal }) => fetchAdminJobs({ include_hidden: includeHidden.value }, signal),
})

const extraQueue = ref<AdminJobQueueItemOut[]>([])
const extraRuns = ref<AdminJobRunOut[]>([])
const queueCursor = ref<string | null>(null)
const runsCursor = ref<string | null>(null)
const loadingQueue = ref(false)
const loadingRuns = ref(false)

watch(
  () => jobsQuery.data.value,
  (data) => {
    extraQueue.value = []
    extraRuns.value = []
    queueCursor.value = data?.next_cursor ?? null
    runsCursor.value = data?.runs.next_cursor ?? null
  },
)

const queueRows = computed(() => [...(jobsQuery.data.value?.items ?? []), ...extraQueue.value])
const runRows = computed(() => [...(jobsQuery.data.value?.runs.items ?? []), ...extraRuns.value])
const descriptors = computed(() => jobsQuery.data.value?.descriptors ?? [])
const counts = computed(() => jobsQuery.data.value?.queue_counts)
const jobsPending = computed(() => jobsQuery.isPending.value)
const jobsError = computed(() => jobsQuery.isError.value)
const jobsFetching = computed(() => jobsQuery.isFetching.value)

async function loadMoreQueue(): Promise<void> {
  if (!queueCursor.value) return
  loadingQueue.value = true
  try {
    const page = await fetchAdminJobs({
      include_hidden: includeHidden.value,
      cursor: queueCursor.value,
    })
    extraQueue.value = [...extraQueue.value, ...page.items]
    queueCursor.value = page.next_cursor ?? null
  } catch (error) {
    toasts.error(apiErrorMessage(error, t('common.error.generic')))
  } finally {
    loadingQueue.value = false
  }
}

async function loadMoreRuns(): Promise<void> {
  if (!runsCursor.value) return
  loadingRuns.value = true
  try {
    const page = await fetchAdminJobs({
      include_hidden: includeHidden.value,
      runs_cursor: runsCursor.value,
    })
    extraRuns.value = [...extraRuns.value, ...page.runs.items]
    runsCursor.value = page.runs.next_cursor ?? null
  } catch (error) {
    toasts.error(apiErrorMessage(error, t('common.error.generic')))
  } finally {
    loadingRuns.value = false
  }
}

function invalidate(): void {
  void queryClient.invalidateQueries({ queryKey: queryKeys.admin.jobs.all })
}

const enqueueMutation = useMutation({
  mutationFn: (name: string) => enqueueAdminJob({ name, dedupe_key: `manual:${name}` }),
  onSuccess: () => {
    toasts.success(t('admin.jobs.queued'))
    invalidate()
  },
  onError: (error) => toasts.error(apiErrorMessage(error, t('common.error.generic'))),
})

async function onRun(name: string): Promise<void> {
  const ok = await confirm({
    title: t('admin.jobs.enqueueTitle', { name }),
    description: t('admin.jobs.enqueueBody'),
    confirmLabel: t('admin.jobs.run'),
  })
  if (ok) enqueueMutation.mutate(name)
}

async function onCancel(item: AdminJobQueueItemOut): Promise<void> {
  const ok = await confirm({
    title: t('admin.jobs.cancelTitle', { name: item.job_name, id: item.id }),
    description: t('admin.jobs.cancelBody'),
    confirmLabel: t('admin.action.cancel'),
    destructive: true,
  })
  if (!ok) return
  try {
    await cancelAdminJob(item.id)
    toasts.success(t('admin.jobs.cancelled'))
    invalidate()
  } catch (error) {
    toasts.error(apiErrorMessage(error, t('common.error.generic')))
  }
}

async function onRetry(item: AdminJobQueueItemOut): Promise<void> {
  const ok = await confirm({
    title: t('admin.jobs.retryTitle', { name: item.job_name, id: item.id }),
    description: t('admin.jobs.retryBody'),
    confirmLabel: t('admin.action.retry'),
  })
  if (!ok) return
  try {
    await retryAdminJob(item.id)
    toasts.success(t('admin.jobs.retried'))
    invalidate()
  } catch (error) {
    toasts.error(apiErrorMessage(error, t('common.error.generic')))
  }
}

const queueColumns = computed<DataTableColumnDef<AdminJobQueueItemOut>[]>(() => [
  { accessorKey: 'id', header: '#', meta: { tabular: true } },
  { accessorKey: 'job_name', header: t('admin.jobs.job') },
  { accessorKey: 'state', header: t('admin.jobs.state') },
  { accessorKey: 'attempts', header: t('admin.jobs.attempts'), meta: { tabular: true } },
  {
    accessorKey: 'created_at',
    header: t('admin.common.time'),
    meta: { tabular: true },
    cell: ({ row }) => formatDateTime(row.original.created_at, locale.value),
  },
  {
    accessorKey: 'last_error',
    header: t('admin.jobs.error'),
    cell: ({ row }) => row.original.last_error ?? '—',
  },
])

function queueActions(item: AdminJobQueueItemOut): DataTableRowAction[] {
  const actions: DataTableRowAction[] = []
  if (item.state === 'pending' || item.state === 'running') {
    actions.push({
      id: 'cancel',
      label: t('admin.action.cancel'),
      destructive: true,
      onSelect: () => void onCancel(item),
    })
  }
  if (item.state === 'failed' || item.state === 'cancelled') {
    actions.push({
      id: 'retry',
      label: t('admin.action.retry'),
      onSelect: () => void onRetry(item),
    })
  }
  return actions
}

const runColumns = computed<DataTableColumnDef<AdminJobRunOut>[]>(() => [
  { accessorKey: 'job_name', header: t('admin.jobs.job') },
  { accessorKey: 'status', header: t('admin.common.status') },
  { accessorKey: 'trigger', header: t('admin.jobs.trigger') },
  {
    accessorKey: 'started_at',
    header: t('admin.jobs.lastRun'),
    meta: { tabular: true },
    cell: ({ row }) => formatDateTime(row.original.started_at, locale.value),
  },
  {
    accessorKey: 'duration_ms',
    header: t('admin.jobs.duration'),
    meta: { tabular: true },
    cell: ({ row }) => formatDurationMs(row.original.duration_ms, locale.value),
  },
  {
    accessorKey: 'error',
    header: t('admin.jobs.error'),
    cell: ({ row }) => row.original.error ?? '—',
  },
])
</script>

<template>
  <div class="flex flex-col gap-6">
    <label class="inline-flex items-center gap-2 text-sm">
      <Checkbox :model-value="includeHidden" @update:model-value="includeHidden = $event === true" />
      {{ t('admin.jobs.includeHidden') }}
    </label>
    <ErrorState
      v-if="jobsError"
      :message="apiErrorMessage(jobsQuery.error.value, t('common.error.generic'))"
      @retry="jobsQuery.refetch()"
    />
    <template v-else>
      <section v-if="counts" class="text-xs">
        <h2 class="text-content text-base font-medium">{{ t('admin.jobs.counts') }}</h2>
        <p class="text-content-muted mt-2 tabular-nums">
          {{
            t('admin.jobs.countsLine', {
              pending: counts.pending,
              running: counts.running,
              done: counts.done,
              failed: counts.failed,
              cancelled: counts.cancelled,
            })
          }}
        </p>
      </section>
      <section>
        <h2 class="text-content text-base font-medium">{{ t('admin.jobs.descriptors') }}</h2>
        <ul class="mt-3 divide-y border-border-subtle overflow-hidden rounded-lg border">
          <li v-for="item in descriptors" :key="item.name" class="flex flex-wrap items-center gap-3 px-4 py-3">
            <div class="min-w-0 flex-1">
              <p class="text-sm font-medium">{{ item.title }}</p>
              <p class="text-content-muted font-mono text-xs">{{ item.name }}</p>
              <p class="text-content-muted mt-1 text-xs">{{ item.description }}</p>
              <p class="text-content-muted mt-1 text-xs tabular-nums">
                {{ t('admin.jobs.lastRun') }}:
                {{ formatDateTime(item.last_run?.started_at, locale) }}
                · {{ t('admin.jobs.nextRun') }}:
                {{ formatDateTime(item.next_run_at, locale) }}
              </p>
            </div>
            <Button
              v-if="item.name !== 'system.restart'"
              type="button"
              size="sm"
              variant="outline"
              @click="onRun(item.name)"
            >
              {{ t('admin.jobs.run') }}
            </Button>
          </li>
        </ul>
      </section>
      <section>
        <h2 class="text-content mb-3 text-base font-medium">{{ t('admin.jobs.queue') }}</h2>
        <RefreshingFrame :refreshing="jobsFetching && !jobsPending">
          <DataTable
            :columns="queueColumns"
            :data="queueRows"
            :get-row-id="(row) => String(row.id)"
            :get-row-actions="queueActions"
            :has-more="Boolean(queueCursor)"
            :loading-more="loadingQueue"
            :loading="jobsPending"
            :empty-description="t('admin.jobs.emptyQueue')"
            :empty-action-label="t('admin.common.emptyRefresh')"
            @load-more="loadMoreQueue"
            @empty-action="jobsQuery.refetch()"
          />
        </RefreshingFrame>
      </section>
      <section>
        <h2 class="text-content mb-3 text-base font-medium">{{ t('admin.jobs.runs') }}</h2>
        <RefreshingFrame :refreshing="jobsFetching && !jobsPending">
          <DataTable
            :columns="runColumns"
            :data="runRows"
            :get-row-id="(row) => String(row.id)"
            :has-more="Boolean(runsCursor)"
            :loading-more="loadingRuns"
            :loading="jobsPending"
            :empty-description="t('admin.jobs.emptyRuns')"
            :empty-action-label="t('admin.common.emptyRefresh')"
            @load-more="loadMoreRuns"
            @empty-action="jobsQuery.refetch()"
          />
        </RefreshingFrame>
      </section>
    </template>
  </div>
</template>
