<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useInfiniteQuery, useQueryClient } from '@tanstack/vue-query'

import {
  fetchAdminPluginApiTokens,
  revokeAdminPluginApiToken,
  type AdminPluginApiTokenOut,
} from '@/api/admin'
import { cursorPagination, flattenPages } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import { apiErrorMessage } from '@/components/admin/errors'
import { formatDateTime } from '@/components/admin/format'
import type { DataTableColumnDef, DataTableRowAction } from '@/components/common/dataTable'
import DataTable from '@/components/common/DataTable.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import RefreshingFrame from '@/components/common/RefreshingFrame.vue'
import { Checkbox } from '@/components/ui/checkbox'
import { confirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'

const { t, locale } = useI18n()
const queryClient = useQueryClient()
const toasts = useToast()
const includeRevoked = ref(true)
const listQuery = useInfiniteQuery({
  queryKey: computed(() =>
    queryKeys.admin.pluginApiTokens.list({ includeRevoked: includeRevoked.value }),
  ),
  queryFn: ({ pageParam, signal }) =>
    fetchAdminPluginApiTokens({ cursor: pageParam, include_revoked: includeRevoked.value }, signal),
  ...cursorPagination<AdminPluginApiTokenOut>(),
})
const rows = computed(() => flattenPages(listQuery.data.value?.pages))
const columns = computed<DataTableColumnDef<AdminPluginApiTokenOut>[]>(() => [
  { accessorKey: 'username', header: t('admin.credentials.user') },
  { accessorKey: 'label', header: t('admin.common.label') },
  { accessorKey: 'prefix', header: t('admin.credentials.tokenPrefix') },
  {
    accessorKey: 'scopes',
    header: t('admin.credentials.pluginApiScopes'),
    cell: ({ row }) => row.original.scopes.join(', '),
  },
  {
    accessorKey: 'created_at',
    header: t('admin.credentials.created'),
    meta: { tabular: true },
    cell: ({ row }) => formatDateTime(row.original.created_at, locale.value),
  },
  {
    accessorKey: 'expires_at',
    header: t('admin.credentials.pluginApiExpires'),
    meta: { tabular: true },
    cell: ({ row }) =>
      row.original.expires_at
        ? formatDateTime(row.original.expires_at, locale.value)
        : t('admin.credentials.pluginApiNeverExpires'),
  },
  {
    accessorKey: 'last_used_at',
    header: t('admin.credentials.lastUsed'),
    meta: { tabular: true },
    cell: ({ row }) => formatDateTime(row.original.last_used_at, locale.value),
  },
  {
    accessorKey: 'revoked_at',
    header: t('admin.credentials.revoked'),
    meta: { tabular: true },
    cell: ({ row }) => formatDateTime(row.original.revoked_at, locale.value),
  },
])

function invalidate(): void {
  void queryClient.invalidateQueries({ queryKey: queryKeys.admin.pluginApiTokens.all })
}

function rowActions(row: AdminPluginApiTokenOut): DataTableRowAction[] {
  if (row.revoked_at) return []
  return [
    {
      id: 'revoke',
      label: t('admin.action.revoke'),
      destructive: true,
      onSelect: () => void onRevoke(row),
    },
  ]
}

async function onRevoke(row: AdminPluginApiTokenOut): Promise<void> {
  const ok = await confirm({
    title: t('app.settings.credentials.adminRevokeTitle', { label: row.label }),
    description: t('app.settings.credentials.adminRevokeDescription', {
      kind: t('admin.users.tabs.pluginApi'),
    }),
    confirmLabel: t('admin.action.revoke'),
    destructive: true,
  })
  if (!ok) return
  try {
    await revokeAdminPluginApiToken(row.id)
    toasts.success(t('admin.credentials.revokedToast'))
    invalidate()
  } catch (error) {
    toasts.error(apiErrorMessage(error, t('common.error.generic')))
  }
}
</script>

<template>
  <div>
    <div class="mb-3 flex flex-wrap items-center justify-between gap-3">
      <p class="text-content-muted text-sm">
        {{ t('app.settings.credentials.adminReadOnlyHint') }}
      </p>
      <label class="inline-flex items-center gap-2 text-sm">
        <Checkbox
          :model-value="includeRevoked"
          @update:model-value="includeRevoked = $event === true"
        />
        {{ t('admin.credentials.includeRevoked') }}
      </label>
    </div>
    <p class="text-content-muted mb-3 text-xs">
      {{ t('admin.credentials.pluginApiTokenPrefixHint') }}
    </p>
    <ErrorState
      v-if="listQuery.isError.value"
      :message="apiErrorMessage(listQuery.error.value, t('common.error.generic'))"
      @retry="listQuery.refetch()"
    />
    <RefreshingFrame v-else :refreshing="listQuery.isFetching.value && !listQuery.isPending.value">
      <DataTable
        :columns="columns"
        :data="rows"
        :get-row-id="(row) => String(row.id)"
        :get-row-actions="rowActions"
        :has-more="Boolean(listQuery.hasNextPage.value)"
        :loading-more="listQuery.isFetchingNextPage.value"
        :loading="listQuery.isPending.value"
        :empty-description="t('admin.credentials.pluginApiEmpty')"
        @load-more="listQuery.fetchNextPage()"
      />
    </RefreshingFrame>
  </div>
</template>
