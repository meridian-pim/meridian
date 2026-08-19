<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useInfiniteQuery } from '@tanstack/vue-query'

import { fetchAdminAudit, type AdminAuditEntryOut, type AdminAuditQuery } from '@/api/admin'
import { cursorPagination, flattenPages } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import { apiErrorMessage } from '@/components/admin/errors'
import { formatDateTime } from '@/components/admin/format'
import type { DataTableColumnDef } from '@/components/common/dataTable'
import DataTable from '@/components/common/DataTable.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import RefreshingFrame from '@/components/common/RefreshingFrame.vue'

const props = defineProps<{
  action?: string
  emptyDescription?: string
}>()

const { t, locale } = useI18n()

const filters = computed<AdminAuditQuery>(() => (props.action ? { action: props.action } : {}))

const {
  data,
  isPending,
  isFetching,
  isError,
  error,
  hasNextPage,
  isFetchingNextPage,
  fetchNextPage,
  refetch,
} = useInfiniteQuery({
  queryKey: computed(() => queryKeys.admin.audit.list({ ...filters.value })),
  queryFn: ({ pageParam, signal }) => fetchAdminAudit({ ...filters.value, cursor: pageParam }, signal),
  ...cursorPagination<AdminAuditEntryOut>(),
})

const rows = computed(() => flattenPages(data.value?.pages))

const columns = computed<DataTableColumnDef<AdminAuditEntryOut>[]>(() => [
  {
    accessorKey: 'created_at',
    header: t('admin.common.time'),
    meta: { tabular: true },
    cell: ({ row }) => formatDateTime(row.original.created_at, locale.value),
  },
  { accessorKey: 'action', header: t('admin.audit.action') },
  { accessorKey: 'actor_type', header: t('admin.audit.actor') },
  { accessorKey: 'user_id', header: t('admin.common.username') },
  { accessorKey: 'target_type', header: t('admin.audit.target') },
  { accessorKey: 'ip', header: t('admin.audit.ip') },
  { accessorKey: 'user_agent', header: t('admin.audit.userAgent') },
])
</script>

<template>
  <div>
    <ErrorState
      v-if="isError"
      :message="apiErrorMessage(error, t('common.error.generic'))"
      @retry="refetch()"
    />
    <RefreshingFrame v-else :refreshing="isFetching && !isPending">
      <DataTable
        :columns="columns"
        :data="rows"
        :get-row-id="(row) => String(row.id)"
        :has-more="hasNextPage"
        :loading-more="isFetchingNextPage"
        :loading="isPending"
        :empty-description="emptyDescription ?? t('admin.audit.empty')"
        :empty-action-label="t('admin.common.emptyRefresh')"
        @load-more="fetchNextPage()"
        @empty-action="refetch()"
      />
    </RefreshingFrame>
  </div>
</template>
