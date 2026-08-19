<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'

import {
  createAdminDavCredential,
  createAdminMcpToken,
  fetchAdminDavCredentials,
  fetchAdminMcpTokens,
  fetchAdminUsers,
  revokeAdminDavCredential,
  revokeAdminMcpToken,
  type AdminDavCredentialOut,
  type AdminMcpTokenOut,
  type AdminUserOut,
} from '@/api/admin'
import { cursorPagination, flattenPages } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import SecretOnceDialog from '@/components/admin/SecretOnceDialog.vue'
import { apiErrorMessage } from '@/components/admin/errors'
import { formatDateTime } from '@/components/admin/format'
import {
  issuedSecretFromDav,
  issuedSecretFromMcp,
  withoutOneTimeSecret,
  type IssuedSecret,
} from '@/components/admin/secrets'
import type { DataTableColumnDef, DataTableRowAction } from '@/components/common/dataTable'
import DataTable from '@/components/common/DataTable.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import RefreshingFrame from '@/components/common/RefreshingFrame.vue'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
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
  kind: 'dav' | 'mcp'
}>()

const { t, locale } = useI18n()
const toasts = useToast()
const queryClient = useQueryClient()

const includeRevoked = ref(true)
const issueOpen = ref(false)
const issued = ref<IssuedSecret | null>(null)
const form = reactive({ userId: '', label: '' })
const fieldError = reactive({ userId: '', label: '' })

const listKey = computed(() =>
  props.kind === 'dav'
    ? queryKeys.admin.davCredentials.list({ includeRevoked: includeRevoked.value })
    : queryKeys.admin.mcpTokens.list({ includeRevoked: includeRevoked.value }),
)

const listQuery = useInfiniteQuery({
  queryKey: listKey,
  queryFn: ({ pageParam, signal }) => {
    const query = { cursor: pageParam, include_revoked: includeRevoked.value }
    return props.kind === 'dav' ? fetchAdminDavCredentials(query, signal) : fetchAdminMcpTokens(query, signal)
  },
  ...cursorPagination<AdminDavCredentialOut | AdminMcpTokenOut>(),
})

const usersQuery = useQuery({
  queryKey: queryKeys.admin.users.list({ picker: true }),
  queryFn: ({ signal }) => fetchAdminUsers({ limit: 100 }, signal),
})

const rows = computed(() => flattenPages(listQuery.data.value?.pages))
const listPending = computed(() => listQuery.isPending.value)
const listError = computed(() => listQuery.isError.value)
const listFetching = computed(() => listQuery.isFetching.value)
const listHasMore = computed(() => Boolean(listQuery.hasNextPage.value))
const listLoadingMore = computed(() => listQuery.isFetchingNextPage.value)
const users = computed(() => usersQuery.data.value?.items ?? [])

const columns = computed<DataTableColumnDef<AdminDavCredentialOut | AdminMcpTokenOut>[]>(() => {
  const base: DataTableColumnDef<AdminDavCredentialOut | AdminMcpTokenOut>[] = [
    { accessorKey: 'username', header: t('admin.credentials.user') },
    { accessorKey: 'label', header: t('admin.common.label') },
  ]
  if (props.kind === 'dav') {
    base.push({
      accessorKey: 'display_id',
      header: t('admin.credentials.displayId'),
      cell: ({ row }) => {
        const item = row.original as AdminDavCredentialOut
        return item.display_id
      },
    })
  } else {
    base.push({
      accessorKey: 'prefix',
      header: t('admin.credentials.tokenPrefix'),
      cell: ({ row }) => {
        const item = row.original as AdminMcpTokenOut
        return item.prefix
      },
    })
  }
  base.push(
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
  )
  if (props.kind === 'dav') {
    base.push({
      accessorKey: 'last_user_agent',
      header: t('admin.credentials.userAgent'),
      cell: ({ row }) => (row.original as AdminDavCredentialOut).last_user_agent ?? '—',
    })
  }
  base.push({
    accessorKey: 'revoked_at',
    header: t('admin.credentials.revoked'),
    meta: { tabular: true },
    cell: ({ row }) => formatDateTime(row.original.revoked_at, locale.value),
  })
  return base
})

function rowActions(row: AdminDavCredentialOut | AdminMcpTokenOut): DataTableRowAction[] {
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

function invalidate(): void {
  const key = props.kind === 'dav' ? queryKeys.admin.davCredentials.all : queryKeys.admin.mcpTokens.all
  void queryClient.invalidateQueries({ queryKey: key })
  void queryClient.invalidateQueries({ queryKey: queryKeys.admin.users.all })
}

const issueMutation = useMutation({
  mutationFn: async () => {
    const userId = Number(form.userId)
    const label = form.label.trim()
    if (props.kind === 'dav') {
      const created = await createAdminDavCredential({ user_id: userId, label })
      issued.value = issuedSecretFromDav(created)
      withoutOneTimeSecret(created)
      return
    }
    const created = await createAdminMcpToken({ user_id: userId, label })
    issued.value = issuedSecretFromMcp(created)
    withoutOneTimeSecret(created)
  },
  onSuccess: () => {
    issueOpen.value = false
    form.label = ''
    toasts.success(t('admin.credentials.issued'))
    invalidate()
    issueMutation.reset()
  },
  onError: (error) => toasts.error(apiErrorMessage(error, t('common.error.generic'))),
})

const issuing = computed(() => issueMutation.isPending.value)

async function onRevoke(row: AdminDavCredentialOut | AdminMcpTokenOut): Promise<void> {
  const ok = await confirm({
    title:
      props.kind === 'dav'
        ? t('admin.credentials.revokeDavTitle', { label: row.label })
        : t('admin.credentials.revokeMcpTitle', { label: row.label }),
    description:
      props.kind === 'dav' ? t('admin.credentials.revokeDavBody') : t('admin.credentials.revokeMcpBody'),
    confirmLabel: t('admin.action.revoke'),
    destructive: true,
  })
  if (!ok) return
  try {
    if (props.kind === 'dav') await revokeAdminDavCredential(row.id)
    else await revokeAdminMcpToken(row.id)
    toasts.success(t('admin.credentials.revokedToast'))
    invalidate()
  } catch (error) {
    toasts.error(apiErrorMessage(error, t('common.error.generic')))
  }
}

function openIssue(): void {
  fieldError.userId = ''
  fieldError.label = ''
  if (!form.userId && users.value[0]) form.userId = String(users.value[0].id)
  issueOpen.value = true
}

function submitIssue(): void {
  fieldError.userId = ''
  fieldError.label = ''
  if (!form.userId) {
    fieldError.userId = t('admin.credentials.userRequired')
    return
  }
  if (!form.label.trim()) {
    fieldError.label = t('admin.credentials.labelRequired')
    return
  }
  issueMutation.mutate()
}

function userLabel(user: AdminUserOut): string {
  return user.display_name ? `${user.display_name} (${user.username})` : user.username
}
</script>

<template>
  <div>
    <div class="mb-3 flex flex-wrap items-center justify-between gap-3">
      <label class="inline-flex items-center gap-2 text-sm">
        <Checkbox :model-value="includeRevoked" @update:model-value="includeRevoked = $event === true" />
        {{ t('admin.credentials.includeRevoked') }}
      </label>
      <Button type="button" size="sm" @click="openIssue">
        {{ kind === 'dav' ? t('admin.credentials.issueDav') : t('admin.credentials.issueMcp') }}
      </Button>
    </div>
    <p v-if="kind === 'dav'" class="text-content-muted mb-3 text-xs">{{ t('admin.credentials.displayIdHint') }}</p>
    <p v-else class="text-content-muted mb-3 text-xs">{{ t('admin.credentials.tokenPrefixHint') }}</p>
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
        :get-row-actions="rowActions"
        :has-more="listHasMore"
        :loading-more="listLoadingMore"
        :loading="listPending"
        :empty-description="kind === 'dav' ? t('admin.credentials.davEmpty') : t('admin.credentials.mcpEmpty')"
        :empty-action-label="kind === 'dav' ? t('admin.credentials.issueDav') : t('admin.credentials.issueMcp')"
        @load-more="listQuery.fetchNextPage()"
        @empty-action="openIssue"
      />
    </RefreshingFrame>
    <Dialog v-model:open="issueOpen">
      <DialogContent class="z-overlay sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>
            {{ kind === 'dav' ? t('admin.credentials.issueDav') : t('admin.credentials.issueMcp') }}
          </DialogTitle>
          <DialogDescription>{{ t('admin.secret.warning') }}</DialogDescription>
        </DialogHeader>
        <div class="flex flex-col gap-3">
          <div class="flex flex-col gap-1">
            <Label>{{ t('admin.credentials.user') }}</Label>
            <Select :model-value="form.userId" @update:model-value="form.userId = String($event ?? '')">
              <SelectTrigger class="w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem v-for="user in users" :key="user.id" :value="String(user.id)">
                  {{ userLabel(user) }}
                </SelectItem>
              </SelectContent>
            </Select>
            <p v-if="fieldError.userId" class="text-danger text-xs">{{ fieldError.userId }}</p>
          </div>
          <div class="flex flex-col gap-1">
            <Label for="credential-label">{{ t('admin.common.label') }}</Label>
            <Input id="credential-label" v-model="form.label" :aria-invalid="Boolean(fieldError.label)" />
            <p v-if="fieldError.label" class="text-danger text-xs">{{ fieldError.label }}</p>
          </div>
        </div>
        <DialogFooter>
          <Button type="button" variant="outline" @click="issueOpen = false">{{ t('common.action.cancel') }}</Button>
          <Button type="button" :disabled="issuing" @click="submitIssue">
            {{ t('admin.action.issue') }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
    <SecretOnceDialog v-model="issued" />
  </div>
</template>
