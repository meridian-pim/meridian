<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useInfiniteQuery } from '@tanstack/vue-query'

import { fetchAdminDavClients, type AdminDavClientOut } from '@/api/admin'
import { cursorPagination, flattenPages } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import { apiErrorMessage } from '@/components/admin/errors'
import { formatDateTime, formatInteger } from '@/components/admin/format'
import type { DataTableColumnDef } from '@/components/common/dataTable'
import DataTable from '@/components/common/DataTable.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import RefreshingFrame from '@/components/common/RefreshingFrame.vue'

const { t, locale } = useI18n()

const listQuery = useInfiniteQuery({
  queryKey: computed(() => queryKeys.admin.davClients.list({})),
  queryFn: ({ pageParam, signal }) => fetchAdminDavClients({ cursor: pageParam }, signal),
  ...cursorPagination<AdminDavClientOut>(),
})

const rows = computed(() => flattenPages(listQuery.data.value?.pages))
const listPending = computed(() => listQuery.isPending.value)
const listError = computed(() => listQuery.isError.value)
const listFetching = computed(() => listQuery.isFetching.value)
const listHasMore = computed(() => Boolean(listQuery.hasNextPage.value))
const listLoadingMore = computed(() => listQuery.isFetchingNextPage.value)

function userAgentLabel(value: string): string {
  if (value === '') return t('admin.dav.clients.emptyUa')
  return value
}

const columns = computed<DataTableColumnDef<AdminDavClientOut>[]>(() => [
  {
    accessorKey: 'user_agent',
    header: t('admin.dav.clients.userAgent'),
    cell: ({ row }) => userAgentLabel(row.original.user_agent),
  },
  {
    accessorKey: 'request_count',
    header: t('admin.dav.clients.requestCount'),
    meta: { tabular: true },
    cell: ({ row }) => formatInteger(row.original.request_count, locale.value),
  },
  {
    accessorKey: 'last_seen_at',
    header: t('admin.dav.clients.lastSeen'),
    meta: { tabular: true },
    cell: ({ row }) => formatDateTime(row.original.last_seen_at, locale.value),
  },
  {
    accessorKey: 'client_profile',
    header: t('admin.dav.clients.profile'),
    cell: ({ row }) => row.original.client_profile,
  },
])
</script>

<template>
  <section>
    <h2 class="text-content text-base font-medium">{{ t('admin.dav.clients.title') }}</h2>
    <p class="text-content-muted mt-1 mb-3 text-xs">{{ t('admin.dav.clients.hint') }}</p>
    <ErrorState
      v-if="listError"
      :message="apiErrorMessage(listQuery.error.value, t('common.error.generic'))"
      @retry="listQuery.refetch()"
    />
    <RefreshingFrame v-else :refreshing="listFetching && !listPending">
      <DataTable
        :columns="columns"
        :data="rows"
        :get-row-id="(row) => (row.user_agent === '' ? '__empty__' : row.user_agent)"
        :has-more="listHasMore"
        :loading-more="listLoadingMore"
        :loading="listPending"
        :empty-description="t('admin.dav.clients.empty')"
        :empty-action-label="t('admin.common.emptyRefresh')"
        @load-more="listQuery.fetchNextPage()"
        @empty-action="listQuery.refetch()"
      />
    </RefreshingFrame>
  </section>
</template>
