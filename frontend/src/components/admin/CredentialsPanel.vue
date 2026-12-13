<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useInfiniteQuery, useQueryClient } from '@tanstack/vue-query'

import {
  fetchAdminDavCredentials,
  fetchAdminMcpTokens,
  fetchAdminWidgetTokens,
  revokeAdminDavCredential,
  revokeAdminMcpToken,
  revokeAdminWidgetToken,
  type AdminDavCredentialOut,
  type AdminMcpTokenOut,
  type AdminWidgetTokenOut,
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

type CredentialKind = 'dav' | 'mcp' | 'widget'
type CredentialRow = (AdminDavCredentialOut | AdminMcpTokenOut | AdminWidgetTokenOut) & {
  expires_at?: string | null
}

const props = defineProps<{ kind: CredentialKind }>()
const { t, locale } = useI18n()
const queryClient = useQueryClient()
const toasts = useToast()
const includeRevoked = ref(true)

const listKey = computed(() => {
  const params = { includeRevoked: includeRevoked.value }
  if (props.kind === 'dav') return queryKeys.admin.davCredentials.list(params)
  if (props.kind === 'widget') return queryKeys.admin.widgetTokens.list(params)
  return queryKeys.admin.mcpTokens.list(params)
})
const listQuery = useInfiniteQuery({
  queryKey: listKey,
  queryFn: ({ pageParam, signal }) => {
    const query = { cursor: pageParam, include_revoked: includeRevoked.value }
    if (props.kind === 'dav') return fetchAdminDavCredentials(query, signal)
    if (props.kind === 'widget') return fetchAdminWidgetTokens(query, signal)
    return fetchAdminMcpTokens(query, signal)
  },
  ...cursorPagination<CredentialRow>(),
})
const rows = computed(() => flattenPages(listQuery.data.value?.pages))
const label = computed(() => t(`admin.users.tabs.${props.kind}`))

const columns = computed<DataTableColumnDef<CredentialRow>[]>(() => {
  const result: DataTableColumnDef<CredentialRow>[] = [
    { accessorKey: 'username', header: t('admin.credentials.user') },
    { accessorKey: 'label', header: t('admin.common.label') },
  ]
  if (props.kind === 'dav') {
    result.push({
      accessorKey: 'display_id',
      header: t('admin.credentials.displayId'),
      cell: ({ row }) => (row.original as AdminDavCredentialOut).display_id,
    })
  } else {
    result.push({
      accessorKey: 'prefix',
      header: t('admin.credentials.tokenPrefix'),
      cell: ({ row }) => (row.original as AdminMcpTokenOut | AdminWidgetTokenOut).prefix,
    })
  }
  if (props.kind !== 'widget') {
    result.push({
      accessorKey: 'show_original',
      header: t('admin.credentials.showOriginal'),
      cell: ({ row }) =>
        (row.original as AdminDavCredentialOut | AdminMcpTokenOut).show_original
          ? t('admin.credentials.showOriginalYes')
          : t('admin.credentials.showOriginalNo'),
    })
  }
  result.push(
    {
      accessorKey: 'created_at',
      header: t('admin.credentials.created'),
      meta: { tabular: true },
      cell: ({ row }) => formatDateTime(row.original.created_at, locale.value),
    },
    {
      accessorKey: 'last_used_at',
      header: t('admin.credentials.lastUsed'),
      meta: { tabular: true },
      cell: ({ row }) => formatDateTime(row.original.last_used_at, locale.value),
    },
    {
      accessorKey: 'expires_at',
      header: t('app.settings.credentials.expires'),
      meta: { tabular: true },
      cell: ({ row }) =>
        row.original.expires_at
          ? formatDateTime(row.original.expires_at, locale.value)
          : t('app.settings.credentials.never'),
    },
    {
      accessorKey: 'revoked_at',
      header: t('admin.credentials.revoked'),
      meta: { tabular: true },
      cell: ({ row }) => formatDateTime(row.original.revoked_at, locale.value),
    },
  )
  return result
})

function invalidate(): void {
  const key =
    props.kind === 'dav'
      ? queryKeys.admin.davCredentials.all
      : props.kind === 'widget'
        ? queryKeys.admin.widgetTokens.all
        : queryKeys.admin.mcpTokens.all
  void queryClient.invalidateQueries({ queryKey: key })
}

function rowActions(row: CredentialRow): DataTableRowAction[] {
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

async function onRevoke(row: CredentialRow): Promise<void> {
  const ok = await confirm({
    title: t('app.settings.credentials.adminRevokeTitle', { label: row.label }),
    description: t('app.settings.credentials.adminRevokeDescription', { kind: label.value }),
    confirmLabel: t('admin.action.revoke'),
    destructive: true,
  })
  if (!ok) return
  try {
    if (props.kind === 'dav') await revokeAdminDavCredential(row.id)
    else if (props.kind === 'widget') await revokeAdminWidgetToken(row.id)
    else await revokeAdminMcpToken(row.id)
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
    <p v-if="kind === 'dav'" class="text-content-muted mb-3 text-xs">
      {{ t('admin.credentials.displayIdHint') }}
    </p>
    <p v-else class="text-content-muted mb-3 text-xs">
      {{
        kind === 'widget'
          ? t('admin.credentials.widgetTokenPrefixHint')
          : t('admin.credentials.tokenPrefixHint')
      }}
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
        :empty-description="t(`admin.credentials.${kind}Empty`)"
        @load-more="listQuery.fetchNextPage()"
      />
    </RefreshingFrame>
  </div>
</template>
