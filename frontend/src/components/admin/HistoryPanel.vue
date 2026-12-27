<script setup lang="ts">
import { computed, h, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useInfiniteQuery, useMutation, useQueryClient } from '@tanstack/vue-query'

import {
  fetchOwnedHistory,
  restoreOwnedHistory,
  type AdminHistoryChangeType,
  type AdminHistoryEntryOut,
  type AdminHistoryQuery,
  type AdminHistorySource,
  type AdminResourceKind,
} from '@/api/admin'
import { cursorPagination, flattenPages } from '@/api/client'
import { invalidatePersonalData, queryKeys } from '@/api/queryKeys'
import { apiErrorMessage } from '@/components/admin/errors'
import { formatDateTime } from '@/components/admin/format'
import ResourceViewerDialog from '@/components/admin/ResourceViewerDialog.vue'
import type { DataTableColumnDef } from '@/components/common/dataTable'
import DataTable from '@/components/common/DataTable.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import RefreshingFrame from '@/components/common/RefreshingFrame.vue'
import { Button } from '@/components/ui/button'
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

const props = defineProps<{
  deletedOnly?: boolean
}>()

const { t, locale } = useI18n()
const toasts = useToast()
const queryClient = useQueryClient()

const source = ref<string>('all')
const kind = ref<string>('all')
const changeType = ref<string>(props.deletedOnly ? 'delete' : 'all')
const viewerOpen = ref(false)
const viewerResourceId = ref<number | null>(null)

const filters = computed<AdminHistoryQuery>(() => {
  const query: AdminHistoryQuery = {}
  if (source.value !== 'all') query.source = source.value as AdminHistorySource
  if (kind.value !== 'all') query.kind = kind.value as AdminResourceKind
  if (props.deletedOnly) query.change_type = 'delete'
  else if (changeType.value !== 'all')
    query.change_type = changeType.value as AdminHistoryChangeType
  return query
})

const historyQuery = useInfiniteQuery({
  queryKey: computed(() =>
    queryKeys.personal.history.list({ ...filters.value, deletedOnly: props.deletedOnly }),
  ),
  queryFn: ({ pageParam, signal }) =>
    fetchOwnedHistory({ ...filters.value, cursor: pageParam }, signal),
  ...cursorPagination<AdminHistoryEntryOut>(),
})

const rows = computed(() => flattenPages(historyQuery.data.value?.pages))
const historyPending = computed(() => historyQuery.isPending.value)
const historyError = computed(() => historyQuery.isError.value)
const historyFetching = computed(() => historyQuery.isFetching.value)
const historyHasMore = computed(() => Boolean(historyQuery.hasNextPage.value))
const historyLoadingMore = computed(() => historyQuery.isFetchingNextPage.value)

const restoreMutation = useMutation({
  mutationFn: ({ resourceId, versionNo }: { resourceId: number; versionNo: number }) =>
    restoreOwnedHistory(resourceId, versionNo),
  onSuccess: () => {
    toasts.success(t('admin.history.restored'))
    invalidatePersonalData(queryClient)
  },
  onError: (error) => toasts.error(apiErrorMessage(error, t('common.error.generic'))),
})

async function onRestore(row: AdminHistoryEntryOut): Promise<void> {
  const title = row.title || row.href
  const ok = await confirm({
    title: t('admin.history.restoreTitle', { title, version: row.version_no }),
    description: t('admin.history.restoreBody'),
    confirmLabel: t('common.action.restore'),
    destructive: true,
  })
  if (ok) restoreMutation.mutate({ resourceId: row.resource_id, versionNo: row.version_no })
}

function openResource(row: AdminHistoryEntryOut): void {
  viewerResourceId.value = row.resource_id
  viewerOpen.value = true
}

const columns = computed<DataTableColumnDef<AdminHistoryEntryOut>[]>(() => [
  {
    accessorKey: 'created_at',
    header: t('admin.common.time'),
    meta: { tabular: true },
    cell: ({ row }) => formatDateTime(row.original.created_at, locale.value),
  },
  {
    accessorKey: 'title',
    header: t('admin.history.resource'),
    cell: ({ row }) => {
      const title = row.original.title || row.original.href
      return h('span', { class: 'block max-w-56 truncate', title }, title)
    },
  },
  {
    accessorKey: 'kind',
    header: t('admin.history.kind'),
    cell: ({ row }) =>
      row.original.kind
        ? t(`admin.history.kindLabels.${row.original.kind}`)
        : row.original.component_type,
  },
  {
    accessorKey: 'change_type',
    header: t('admin.history.change'),
    cell: ({ row }) => t(`admin.history.changeLabels.${row.original.change_type}`),
  },
  {
    accessorKey: 'source',
    header: t('admin.common.source'),
    cell: ({ row }) => t(`admin.history.sourceLabels.${row.original.source}`),
  },
  { accessorKey: 'collection_name', header: t('admin.history.collection') },
  {
    accessorKey: 'version_no',
    header: t('admin.history.version'),
    meta: { tabular: true },
  },
  {
    id: 'view-raw',
    cell: ({ row }) =>
      h(Button, { size: 'xs', variant: 'outline', onClick: () => openResource(row.original) }, () =>
        t('admin.action.viewResource'),
      ),
  },
  {
    id: 'restore',
    cell: ({ row }) =>
      h(Button, { size: 'xs', onClick: () => void onRestore(row.original) }, () =>
        t('common.action.restore'),
      ),
  },
])

const sources: Array<'all' | AdminHistorySource> = [
  'all',
  'dav',
  'compat',
  'rest',
  'mcp',
  'sync',
  'job',
  'import',
]
const kinds: Array<'all' | AdminResourceKind> = ['all', 'event', 'task', 'contact']
const changes: Array<'all' | AdminHistoryChangeType> = [
  'all',
  'create',
  'update',
  'delete',
  'restore',
]
</script>

<template>
  <div>
    <div v-if="!deletedOnly" class="mb-3 flex flex-wrap gap-3">
      <div class="flex flex-col gap-1">
        <Label>{{ t('admin.common.source') }}</Label>
        <Select :model-value="source" @update:model-value="source = String($event ?? 'all')">
          <SelectTrigger>
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem v-for="item in sources" :key="item" :value="item">{{
              item === 'all' ? t('admin.history.all') : t(`admin.history.sourceLabels.${item}`)
            }}</SelectItem>
          </SelectContent>
        </Select>
      </div>
      <div class="flex flex-col gap-1">
        <Label>{{ t('admin.history.kind') }}</Label>
        <Select :model-value="kind" @update:model-value="kind = String($event ?? 'all')">
          <SelectTrigger>
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem v-for="item in kinds" :key="item" :value="item">{{
              item === 'all' ? t('admin.history.all') : t(`admin.history.kindLabels.${item}`)
            }}</SelectItem>
          </SelectContent>
        </Select>
      </div>
      <div class="flex flex-col gap-1">
        <Label>{{ t('admin.history.changeType') }}</Label>
        <Select
          :model-value="changeType"
          @update:model-value="changeType = String($event ?? 'all')"
        >
          <SelectTrigger>
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem v-for="item in changes" :key="item" :value="item">{{
              item === 'all' ? t('admin.history.all') : t(`admin.history.changeLabels.${item}`)
            }}</SelectItem>
          </SelectContent>
        </Select>
      </div>
    </div>
    <ErrorState
      v-if="historyError"
      :message="apiErrorMessage(historyQuery.error.value, t('common.error.generic'))"
      @retry="historyQuery.refetch()"
    />
    <RefreshingFrame v-else :refreshing="historyFetching && !historyPending">
      <DataTable
        :columns="columns"
        :data="rows"
        :get-row-id="(row) => String(row.id)"
        :has-more="historyHasMore"
        :loading-more="historyLoadingMore"
        :loading="historyPending"
        :empty-description="
          deletedOnly ? t('admin.history.deletedEmpty') : t('admin.history.empty')
        "
        :empty-action-label="t('admin.common.emptyRefresh')"
        @load-more="historyQuery.fetchNextPage()"
        @empty-action="historyQuery.refetch()"
      />
    </RefreshingFrame>
    <ResourceViewerDialog
      :open="viewerOpen"
      :resource-id="viewerResourceId"
      @update:open="viewerOpen = $event"
    />
  </div>
</template>
