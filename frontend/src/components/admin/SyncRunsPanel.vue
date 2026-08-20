<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useInfiniteQuery } from '@tanstack/vue-query'

import {
  fetchAdminSyncRuns,
  type AdminSyncRunOutcome,
  type AdminSyncRunOut,
  type AdminSyncRunsQuery,
} from '@/api/admin'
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
  sourceId?: number | null
  sourceName?: string | null
}>()

const { t, locale } = useI18n()
const outcome = ref<string>('all')

const filters = computed<AdminSyncRunsQuery>(() => {
  const query: AdminSyncRunsQuery = {}
  if (props.sourceId != null) query.source_id = props.sourceId
  if (outcome.value !== 'all') query.outcome = outcome.value as AdminSyncRunOutcome
  return query
})

const listQuery = useInfiniteQuery({
  queryKey: computed(() => queryKeys.admin.syncRuns.list({ ...filters.value })),
  queryFn: ({ pageParam, signal }) => fetchAdminSyncRuns({ ...filters.value, cursor: pageParam }, signal),
  ...cursorPagination<AdminSyncRunOut>(),
})

const rows = computed(() => flattenPages(listQuery.data.value?.pages))
const listPending = computed(() => listQuery.isPending.value)
const listError = computed(() => listQuery.isError.value)
const listFetching = computed(() => listQuery.isFetching.value)
const listHasMore = computed(() => Boolean(listQuery.hasNextPage.value))
const listLoadingMore = computed(() => listQuery.isFetchingNextPage.value)

const heading = computed(() =>
  props.sourceName ? t('admin.sync.runsFor', { name: props.sourceName }) : t('admin.sync.runs'),
)

const columns = computed<DataTableColumnDef<AdminSyncRunOut>[]>(() => [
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
  {
    accessorKey: 'error',
    header: t('admin.sync.lastError'),
    cell: ({ row }) => row.original.error ?? '—',
  },
])

const outcomes: Array<'all' | AdminSyncRunOutcome> = ['all', 'success', 'failure', 'incomplete']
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
