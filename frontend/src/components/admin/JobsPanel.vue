<script setup lang="ts">
import { computed, h, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'

import {
  cancelAdminJob,
  enqueueAdminJob,
  fetchAdminJobs,
  retryAdminJob,
  type AdminJobDescriptorOut,
  type AdminJobQueueItemOut,
  type AdminJobRunOut,
  type AdminJobsQuery,
} from '@/api/admin'
import { queryKeys } from '@/api/queryKeys'
import JobDetailDialog, { type JobDetailKind } from '@/components/admin/JobDetailDialog.vue'
import { apiErrorMessage } from '@/components/admin/errors'
import { formatDateTime, formatDurationMs } from '@/components/admin/format'
import type { DataTableColumnDef, DataTableRowAction } from '@/components/common/dataTable'
import DataTable from '@/components/common/DataTable.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import RefreshingFrame from '@/components/common/RefreshingFrame.vue'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { confirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'

const QUEUE_STATES = ['pending', 'waiting', 'running', 'done', 'failed', 'cancelled'] as const
const RUN_STATUSES = [
  'running',
  'succeeded',
  'failed',
  'interrupted',
  'cancelled',
  'skipped',
] as const

const { t, locale } = useI18n()
const toasts = useToast()
const queryClient = useQueryClient()

const jobFilter = ref('all')
const stateFilter = ref('all')
const statusFilter = ref('all')
const includeHidden = ref(false)

const detailOpen = ref(false)
const detailKind = ref<JobDetailKind | null>(null)
const detailId = ref<number | null>(null)

const filters = computed<AdminJobsQuery>(() => {
  const query: AdminJobsQuery = {}
  if (jobFilter.value !== 'all') query.job = jobFilter.value
  if (stateFilter.value !== 'all') query.state = stateFilter.value
  if (statusFilter.value !== 'all') query.status = statusFilter.value
  if (includeHidden.value) query.include_hidden = true
  return query
})

const jobsQuery = useQuery({
  queryKey: computed(() => queryKeys.admin.jobs.list({ ...filters.value })),
  queryFn: ({ signal }) => fetchAdminJobs({ ...filters.value }, signal),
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
const waitingCount = computed(() => counts.value?.waiting ?? 0)
const jobsPending = computed(() => jobsQuery.isPending.value)
const jobsError = computed(() => jobsQuery.isError.value)
const jobsFetching = computed(() => jobsQuery.isFetching.value)

const jobOptions = computed(() => {
  const names = descriptors.value.map((item) => item.name)
  if (jobFilter.value !== 'all' && !names.includes(jobFilter.value)) {
    return [jobFilter.value, ...names]
  }
  return names
})

const descriptorColumns = computed<DataTableColumnDef<AdminJobDescriptorOut>[]>(() => [
  {
    accessorKey: 'title',
    header: t('admin.common.name'),
    cell: ({ row }) =>
      h('div', { class: 'min-w-0' }, [
        h('p', { class: 'font-medium' }, row.original.title),
        h('p', { class: 'text-content-muted font-mono text-xs' }, row.original.name),
      ]),
  },
  { accessorKey: 'description', header: t('admin.common.description') },
  {
    accessorKey: 'last_run.started_at',
    header: t('admin.jobs.lastRun'),
    meta: { tabular: true },
    cell: ({ row }) => formatDateTime(row.original.last_run?.started_at, locale.value),
  },
  {
    accessorKey: 'next_run_at',
    header: t('admin.jobs.nextRun'),
    meta: { tabular: true },
    cell: ({ row }) => formatDateTime(row.original.next_run_at, locale.value),
  },
  {
    id: 'run',
    cell: ({ row }) =>
      ['system.restart', 'external_sync'].includes(row.original.name)
        ? null
        : h(
            Button,
            {
              type: 'button',
              size: 'sm',
              variant: 'outline',
              onClick: () => onRun(row.original.name),
            },
            () => t('admin.jobs.run'),
          ),
  },
])

async function loadMoreQueue(): Promise<void> {
  const cursor = queueCursor.value
  if (!cursor) return
  const requestFilters = { ...filters.value }
  loadingQueue.value = true
  try {
    const page = await fetchAdminJobs({
      ...requestFilters,
      cursor,
    })
    // 筛选已变或 cursor 已换：丢弃过期响应，避免串页。
    if (
      queueCursor.value !== cursor ||
      JSON.stringify(filters.value) !== JSON.stringify(requestFilters)
    ) {
      return
    }
    extraQueue.value = [...extraQueue.value, ...page.items]
    queueCursor.value = page.next_cursor ?? null
  } catch (error) {
    toasts.error(apiErrorMessage(error, t('common.error.generic')))
  } finally {
    loadingQueue.value = false
  }
}

async function loadMoreRuns(): Promise<void> {
  const cursor = runsCursor.value
  if (!cursor) return
  const requestFilters = { ...filters.value }
  loadingRuns.value = true
  try {
    const page = await fetchAdminJobs({
      ...requestFilters,
      runs_cursor: cursor,
    })
    if (
      runsCursor.value !== cursor ||
      JSON.stringify(filters.value) !== JSON.stringify(requestFilters)
    ) {
      return
    }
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

function openQueueDetail(item: AdminJobQueueItemOut): void {
  detailKind.value = 'queue'
  detailId.value = item.id
  detailOpen.value = true
}

function openRunDetail(item: AdminJobRunOut): void {
  detailKind.value = 'run'
  detailId.value = item.id
  detailOpen.value = true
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

function truncateError(value: string | null): string {
  if (!value) return '—'
  if (value.length <= 80) return value
  return `${value.slice(0, 80)}…`
}

function queueStateLabel(state: string): string {
  if ((QUEUE_STATES as readonly string[]).includes(state)) {
    return t(`admin.jobs.queueStates.${state}`)
  }
  return state
}

function waitingReason(item: AdminJobQueueItemOut): string | null {
  const reason = item.waiting_reason
  if (!reason) return null
  const knownReasons = ['global_exclusive', 'max_concurrent_runs']
  return knownReasons.includes(reason) ? t(`admin.jobs.waitingReasons.${reason}`) : reason
}

const queueColumns = computed<DataTableColumnDef<AdminJobQueueItemOut>[]>(() => [
  { accessorKey: 'id', header: '#', meta: { tabular: true } },
  { accessorKey: 'job_name', header: t('admin.jobs.job') },
  {
    accessorKey: 'state',
    header: t('admin.jobs.state'),
    cell: ({ row }) => {
      const reason = row.original.state === 'waiting' ? waitingReason(row.original) : null
      return h('div', { class: 'min-w-0' }, [
        h('span', queueStateLabel(row.original.state)),
        reason
          ? h(
              'p',
              { class: 'text-content-muted max-w-56 truncate text-xs', title: reason },
              `${t('admin.jobs.waitingReason')}: ${reason}`,
            )
          : null,
      ])
    },
  },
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
    cell: ({ row }) =>
      h(
        'span',
        { class: 'block max-w-64 truncate', title: row.original.last_error ?? undefined },
        truncateError(row.original.last_error),
      ),
  },
  {
    id: 'detail',
    cell: ({ row }) =>
      h(
        Button,
        { size: 'xs', variant: 'outline', onClick: () => openQueueDetail(row.original) },
        () => t('admin.jobs.viewDetail'),
      ),
  },
])

function queueActions(item: AdminJobQueueItemOut): DataTableRowAction[] {
  const actions: DataTableRowAction[] = []
  if (item.state === 'pending' || item.state === 'waiting' || item.state === 'running') {
    actions.push({
      id: 'cancel',
      label: t('admin.action.cancel'),
      destructive: true,
      onSelect: () => void onCancel(item),
    })
  }
  if (item.job_name !== 'external_sync' && ['done', 'failed', 'cancelled'].includes(item.state)) {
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
    cell: ({ row }) =>
      h(
        'span',
        { class: 'block max-w-64 truncate', title: row.original.error ?? undefined },
        truncateError(row.original.error),
      ),
  },
  {
    id: 'detail',
    cell: ({ row }) =>
      h(
        Button,
        { size: 'xs', variant: 'outline', onClick: () => openRunDetail(row.original) },
        () => t('admin.jobs.viewDetail'),
      ),
  },
])
</script>

<template>
  <div class="flex flex-col gap-6">
    <div class="flex flex-wrap items-end gap-3">
      <div class="flex flex-col gap-1">
        <Label>{{ t('admin.jobs.job') }}</Label>
        <Select :model-value="jobFilter" @update:model-value="jobFilter = String($event ?? 'all')">
          <SelectTrigger class="w-48">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">{{ t('admin.history.all') }}</SelectItem>
            <SelectItem v-for="name in jobOptions" :key="name" :value="name">{{ name }}</SelectItem>
          </SelectContent>
        </Select>
      </div>
      <div class="flex flex-col gap-1">
        <Label>{{ t('admin.jobs.state') }}</Label>
        <Select
          :model-value="stateFilter"
          @update:model-value="stateFilter = String($event ?? 'all')"
        >
          <SelectTrigger class="w-36">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">{{ t('admin.history.all') }}</SelectItem>
            <SelectItem v-for="item in QUEUE_STATES" :key="item" :value="item">
              {{ queueStateLabel(item) }}
            </SelectItem>
          </SelectContent>
        </Select>
      </div>
      <div class="flex flex-col gap-1">
        <Label>{{ t('admin.common.status') }}</Label>
        <Select
          :model-value="statusFilter"
          @update:model-value="statusFilter = String($event ?? 'all')"
        >
          <SelectTrigger class="w-36">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">{{ t('admin.history.all') }}</SelectItem>
            <SelectItem v-for="item in RUN_STATUSES" :key="item" :value="item">{{
              item
            }}</SelectItem>
          </SelectContent>
        </Select>
      </div>
      <label class="inline-flex items-center gap-2 pb-2 text-sm">
        <Checkbox
          :model-value="includeHidden"
          @update:model-value="includeHidden = $event === true"
        />
        {{ t('admin.jobs.includeHidden') }}
      </label>
    </div>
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
              waiting: waitingCount,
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
        <div class="mt-3">
          <DataTable
            :columns="descriptorColumns"
            :data="descriptors"
            :get-row-id="(row) => row.name"
            :loading="jobsPending"
            :empty-description="t('admin.jobs.emptyDescriptors')"
            :empty-action-label="t('admin.common.emptyRefresh')"
            @empty-action="jobsQuery.refetch()"
          />
        </div>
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
    <JobDetailDialog
      v-model:open="detailOpen"
      :kind="detailKind"
      :id="detailId"
      :include-hidden="includeHidden"
    />
  </div>
</template>
