<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useInfiniteQuery } from '@tanstack/vue-query'

import { fetchAdminRateLimitLocks, type AdminRateLimitLockOut } from '@/api/admin'
import { cursorPagination, flattenPages } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import { apiErrorMessage } from '@/components/admin/errors'
import { formatDateTime } from '@/components/admin/format'
import type { DataTableColumnDef } from '@/components/common/dataTable'
import DataTable from '@/components/common/DataTable.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import RefreshingFrame from '@/components/common/RefreshingFrame.vue'

const { t, locale } = useI18n()

const listQuery = useInfiniteQuery({
  queryKey: computed(() => queryKeys.admin.rateLimitLocks.list({})),
  queryFn: ({ pageParam, signal }) => fetchAdminRateLimitLocks({ cursor: pageParam }, signal),
  ...cursorPagination<AdminRateLimitLockOut>(),
})

const rows = computed(() => flattenPages(listQuery.data.value?.pages))
const listPending = computed(() => listQuery.isPending.value)
const listError = computed(() => listQuery.isError.value)
const listFetching = computed(() => listQuery.isFetching.value)
const listHasMore = computed(() => Boolean(listQuery.hasNextPage.value))
const listLoadingMore = computed(() => listQuery.isFetchingNextPage.value)

const columns = computed<DataTableColumnDef<AdminRateLimitLockOut>[]>(() => [
  { accessorKey: 'identity', header: t('admin.audit.identity') },
  {
    accessorKey: 'locked_until',
    header: t('admin.audit.lockedUntil'),
    meta: { tabular: true },
    cell: ({ row }) => formatDateTime(row.original.locked_until, locale.value),
  },
])
</script>

<template>
  <section>
    <h2 class="text-content text-base font-medium">{{ t('admin.audit.locksTitle') }}</h2>
    <p class="text-content-muted mt-1 mb-3 text-xs">{{ t('admin.audit.locksHint') }}</p>
    <ErrorState
      v-if="listError"
      :message="apiErrorMessage(listQuery.error.value, t('common.error.generic'))"
      @retry="listQuery.refetch()"
    />
    <RefreshingFrame v-else :refreshing="listFetching && !listPending">
      <DataTable
        :columns="columns"
        :data="rows"
        :get-row-id="(row) => row.identity"
        :has-more="listHasMore"
        :loading-more="listLoadingMore"
        :loading="listPending"
        :empty-description="t('admin.audit.locksEmpty')"
        :empty-action-label="t('admin.common.emptyRefresh')"
        @load-more="listQuery.fetchNextPage()"
        @empty-action="listQuery.refetch()"
      />
    </RefreshingFrame>
  </section>
</template>
