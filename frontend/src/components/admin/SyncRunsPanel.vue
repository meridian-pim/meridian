<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useInfiniteQuery } from '@tanstack/vue-query'

import { fetchAdminSyncRuns } from '@/api/admin'
import {
  fetchSourceRuns,
  type SyncRunOutcome,
  type SyncRunOut,
  type SourceRunsQuery,
} from '@/api/externalSources'
import { cursorPagination, flattenPages } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import { apiErrorMessage } from '@/components/admin/errors'
import { formatDateTime, formatInteger } from '@/components/admin/format'
import type { DataTableColumnDef } from '@/components/common/dataTable'
import DataTable from '@/components/common/DataTable.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import RefreshingFrame from '@/components/common/RefreshingFrame.vue'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'

const props = defineProps<{
  source?: { id: number; name: string }
}>()

const { t, locale } = useI18n()
const outcome = ref<string>('all')

const filters = computed<SourceRunsQuery>(() =>
  outcome.value === 'all' ? {} : { outcome: outcome.value as SyncRunOutcome },
)

const listQuery = useInfiniteQuery({
  queryKey: computed(() =>
    props.source
      ? queryKeys.externalSources.runs(props.source.id, { ...filters.value })
      : queryKeys.admin.syncRuns.list({ ...filters.value }),
  ),
  queryFn: ({ pageParam, signal }) => {
    const query = { ...filters.value, cursor: pageParam }
    return props.source
      ? fetchSourceRuns(props.source.id, query, signal)
      : fetchAdminSyncRuns(query, signal)
  },
  ...cursorPagination<SyncRunOut>(),
})

const rows = computed(() => flattenPages(listQuery.data.value?.pages))
const listPending = computed(() => listQuery.isPending.value)
const listError = computed(() => listQuery.isError.value)
const listFetching = computed(() => listQuery.isFetching.value)
const listHasMore = computed(() => Boolean(listQuery.hasNextPage.value))
const listLoadingMore = computed(() => listQuery.isFetchingNextPage.value)

const heading = computed(() =>
  props.source ? t('admin.sync.runsFor', { name: props.source.name }) : t('admin.sync.runs'),
)

const columns = computed<DataTableColumnDef<SyncRunOut>[]>(() => {
  const fields: DataTableColumnDef<SyncRunOut>[] = [
    {
      accessorKey: 'started_at',
      header: t('admin.sync.started'),
      meta: { tabular: true },
      cell: ({ row }) => formatDateTime(row.original.started_at, locale.value),
    },
    {
      accessorKey: 'finished_at',
      header: t('admin.sync.finished'),
      meta: { tabular: true },
      cell: ({ row }) => formatDateTime(row.original.finished_at, locale.value),
    },
    {
      accessorKey: 'source_id',
      header: t('admin.sync.sourceId'),
      meta: { tabular: true },
    },
    {
      accessorKey: 'outcome',
      header: t('admin.sync.outcome'),
      cell: ({ row }) => t(`admin.sync.outcomeValue.${row.original.outcome}`),
    },
    {
      accessorKey: 'created_count',
      header: t('admin.sync.createdCount'),
      meta: { tabular: true },
      cell: ({ row }) => formatInteger(row.original.created_count, locale.value),
    },
    {
      accessorKey: 'updated_count',
      header: t('admin.sync.updatedCount'),
      meta: { tabular: true },
      cell: ({ row }) => formatInteger(row.original.updated_count, locale.value),
    },
    {
      accessorKey: 'deleted_count',
      header: t('admin.sync.deletedCount'),
      meta: { tabular: true },
      cell: ({ row }) => formatInteger(row.original.deleted_count, locale.value),
    },
  ]
  if (props.source) {
    fields.push({
      accessorKey: 'error',
      header: t('app.settings.externalSync.lastError'),
      cell: ({ row }) => row.original.error ?? '—',
    })
  }
  return fields
})

const outcomes: Array<'all' | SyncRunOutcome> = ['all', 'success', 'failure', 'incomplete']
</script>

<template>
  <section>
    <div class="mb-3 flex flex-wrap items-end justify-between gap-3">
      <h2 class="text-content text-base font-medium">{{ heading }}</h2>
      <div class="flex flex-col gap-1">
        <Label>{{ t('admin.sync.outcome') }}</Label>
        <Select :model-value="outcome" @update:model-value="outcome = String($event ?? 'all')">
          <SelectTrigger>
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem v-for="item in outcomes" :key="item" :value="item">
              {{ item === 'all' ? t('admin.history.all') : t(`admin.sync.outcomeValue.${item}`) }}
            </SelectItem>
          </SelectContent>
        </Select>
      </div>
    </div>
    <ErrorState
      v-if="listError"
      :message="apiErrorMessage(listQuery.error.value, t('common.error.generic'))"
      @retry="listQuery.refetch()"
    />
    <RefreshingFrame v-else :refreshing="listFetching && !listPending">
      <DataTable
        :columns="columns"
        :data="rows"
        :get-row-id="(row) => String(row.id)"
        :has-more="listHasMore"
        :loading-more="listLoadingMore"
        :loading="listPending"
        :empty-description="t('admin.sync.runsEmpty')"
        :empty-action-label="t('admin.common.emptyRefresh')"
        @load-more="listQuery.fetchNextPage()"
        @empty-action="listQuery.refetch()"
      />
    </RefreshingFrame>
  </section>
</template>
