<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'

import {
  createAdminPluginApiToken,
  fetchAdminPluginApiPermissions,
  fetchAdminPluginApiTokens,
  fetchAdminUsers,
  revokeAdminPluginApiToken,
  type AdminPluginApiTokenOut,
  type AdminUserOut,
} from '@/api/admin'
import { cursorPagination, flattenPages } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import { apiErrorMessage } from '@/components/admin/errors'
import { formatDateTime } from '@/components/admin/format'
import { issuedSecretFromPluginApi, type IssuedSecret } from '@/components/admin/secrets'
import SecretOnceDialog from '@/components/admin/SecretOnceDialog.vue'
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

const { t, locale } = useI18n()
const queryClient = useQueryClient()
const toasts = useToast()
const includeRevoked = ref(true)
const issueOpen = ref(false)
const issued = ref<IssuedSecret | null>(null)
type TokenExpiryOption = '30' | '90' | '365' | 'never'
const form = reactive({
  userId: '',
  label: '',
  scopes: [] as string[],
  expiry: '90' as TokenExpiryOption,
})
const fieldError = reactive({ userId: '', label: '', scopes: '' })

const listQuery = useInfiniteQuery({
  queryKey: computed(() =>
    queryKeys.admin.pluginApiTokens.list({ includeRevoked: includeRevoked.value }),
  ),
  queryFn: ({ pageParam, signal }) =>
    fetchAdminPluginApiTokens({ cursor: pageParam, include_revoked: includeRevoked.value }, signal),
  ...cursorPagination<AdminPluginApiTokenOut>(),
})
const permissionsQuery = useQuery({
  queryKey: queryKeys.admin.pluginApiPermissions,
  queryFn: ({ signal }) => fetchAdminPluginApiPermissions(signal),
})
const usersQuery = useInfiniteQuery({
  queryKey: queryKeys.admin.users.list({ picker: true }),
  queryFn: ({ pageParam, signal }) =>
    fetchAdminUsers({ cursor: pageParam, is_active: true }, signal),
  ...cursorPagination<AdminUserOut>(),
})

const rows = computed(() => flattenPages(listQuery.data.value?.pages))
const users = computed(() => flattenPages(usersQuery.data.value?.pages))
const usersHasMore = computed(() => Boolean(usersQuery.hasNextPage.value))
const usersLoadingMore = computed(() => usersQuery.isFetchingNextPage.value)
const permissions = computed(() => permissionsQuery.data.value?.items ?? [])
const listPending = computed(() => listQuery.isPending.value)
const listError = computed(() => listQuery.isError.value)
const listFetching = computed(() => listQuery.isFetching.value)
const issueLabel = computed(() => t('admin.credentials.issuePluginApi'))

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

const issueMutation = useMutation({
  mutationFn: async () => {
    const expiresAt = tokenExpiresAt()
    const created = await createAdminPluginApiToken({
      user_id: Number(form.userId),
      label: form.label.trim(),
      scopes: [...form.scopes],
      ...(expiresAt ? { expires_at: expiresAt } : {}),
    })
    issued.value = issuedSecretFromPluginApi(created)
  },
  onSuccess: () => {
    issueOpen.value = false
    form.label = ''
    form.scopes = []
    form.expiry = '90'
    toasts.success(t('admin.credentials.issued'))
    invalidate()
    issueMutation.reset()
  },
  onError: (error) => toasts.error(apiErrorMessage(error, t('common.error.generic'))),
})

const issuing = computed(() => issueMutation.isPending.value)

function userLabel(user: AdminUserOut): string {
  return user.display_name ? `${user.display_name} (${user.username})` : user.username
}

function toggleScope(scope: string, checked: boolean | 'indeterminate'): void {
  const next = checked === true
  if (next && !form.scopes.includes(scope)) form.scopes.push(scope)
  if (!next) form.scopes = form.scopes.filter((item) => item !== scope)
  fieldError.scopes = ''
}

function tokenExpiresAt(): string | undefined {
  if (form.expiry === 'never') return undefined
  const expiresAt = new Date()
  expiresAt.setUTCDate(expiresAt.getUTCDate() + Number(form.expiry))
  return expiresAt.toISOString()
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
    title: t('admin.credentials.revokePluginApiTitle', { label: row.label }),
    description: t('admin.credentials.revokePluginApiBody'),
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

function openIssue(): void {
  fieldError.userId = ''
  fieldError.label = ''
  fieldError.scopes = ''
  if (!form.userId && users.value[0]) form.userId = String(users.value[0].id)
  issueOpen.value = true
}

function submitIssue(): void {
  fieldError.userId = form.userId ? '' : t('admin.credentials.userRequired')
  fieldError.label = form.label.trim() ? '' : t('admin.credentials.labelRequired')
  fieldError.scopes = form.scopes.length ? '' : t('admin.credentials.pluginApiScopesRequired')
  if (fieldError.userId || fieldError.label || fieldError.scopes) return
  issueMutation.mutate()
}

function onIssueKeydown(event: KeyboardEvent): void {
  if ((event.metaKey || event.ctrlKey) && event.key === 'Enter') {
    event.preventDefault()
    submitIssue()
  }
}
</script>

<template>
  <div>
    <div class="mb-3 flex flex-wrap items-center justify-between gap-3">
      <label class="inline-flex items-center gap-2 text-sm">
        <Checkbox
          :model-value="includeRevoked"
          @update:model-value="includeRevoked = $event === true"
        />
        {{ t('admin.credentials.includeRevoked') }}
      </label>
      <Button type="button" size="sm" @click="openIssue">{{ issueLabel }}</Button>
    </div>
    <p class="text-content-muted mb-3 text-xs">
      {{ t('admin.credentials.pluginApiTokenPrefixHint') }}
    </p>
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
        :has-more="Boolean(listQuery.hasNextPage.value)"
        :loading-more="listQuery.isFetchingNextPage.value"
        :loading="listPending"
        :empty-description="t('admin.credentials.pluginApiEmpty')"
        :empty-action-label="issueLabel"
        @load-more="listQuery.fetchNextPage()"
        @empty-action="openIssue"
      />
    </RefreshingFrame>
    <Dialog v-model:open="issueOpen">
      <DialogContent class="z-overlay sm:max-w-2xl" @keydown="onIssueKeydown">
        <DialogHeader>
          <DialogTitle>{{ issueLabel }}</DialogTitle>
          <DialogDescription>{{ t('admin.secret.warning') }}</DialogDescription>
        </DialogHeader>
        <div class="flex flex-col gap-4">
          <div class="flex flex-col gap-1">
            <Label>{{ t('admin.credentials.user') }}</Label>
            <Select
              :model-value="form.userId"
              @update:model-value="form.userId = String($event ?? '')"
            >
              <SelectTrigger class="w-full"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem v-for="user in users" :key="user.id" :value="String(user.id)">
                  {{ userLabel(user) }}
                </SelectItem>
              </SelectContent>
            </Select>
            <Button
              v-if="usersHasMore"
              type="button"
              size="sm"
              variant="outline"
              :disabled="usersLoadingMore"
              @click="usersQuery.fetchNextPage()"
            >
              {{ usersLoadingMore ? t('common.loading') : t('admin.credentials.loadMoreUsers') }}
            </Button>
            <p v-if="usersQuery.isError.value" class="text-danger text-xs">
              {{ apiErrorMessage(usersQuery.error.value, t('common.error.generic')) }}
            </p>
            <p v-if="fieldError.userId" class="text-danger text-xs">{{ fieldError.userId }}</p>
          </div>
          <div class="flex flex-col gap-1">
            <Label for="plugin-api-token-label">{{ t('admin.common.label') }}</Label>
            <Input
              id="plugin-api-token-label"
              v-model="form.label"
              :aria-invalid="Boolean(fieldError.label)"
            />
            <p v-if="fieldError.label" class="text-danger text-xs">{{ fieldError.label }}</p>
          </div>
          <div class="flex flex-col gap-1">
            <Label>{{ t('admin.credentials.pluginApiExpiry') }}</Label>
            <Select
              :model-value="form.expiry"
              @update:model-value="form.expiry = String($event ?? '90') as TokenExpiryOption"
            >
              <SelectTrigger class="w-full"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="30">{{ t('admin.credentials.pluginApiExpiry30') }}</SelectItem>
                <SelectItem value="90">{{ t('admin.credentials.pluginApiExpiry90') }}</SelectItem>
                <SelectItem value="365">{{ t('admin.credentials.pluginApiExpiry365') }}</SelectItem>
                <SelectItem value="never">{{
                  t('admin.credentials.pluginApiExpiryNever')
                }}</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <fieldset class="flex flex-col gap-2">
            <legend class="mb-1 text-sm font-medium">
              {{ t('admin.credentials.pluginApiScopes') }}
            </legend>
            <p v-if="permissionsQuery.isError.value" class="text-danger text-xs">
              {{ apiErrorMessage(permissionsQuery.error.value, t('common.error.generic')) }}
            </p>
            <p v-else-if="permissionsQuery.isPending.value" class="text-content-muted text-xs">
              {{ t('common.loading') }}
            </p>
            <p v-else-if="permissions.length === 0" class="text-content-muted text-xs">
              {{ t('admin.credentials.pluginApiScopesUnavailable') }}
            </p>
            <label
              v-for="permission in permissions"
              :key="permission.scope"
              class="border-border-subtle flex items-start gap-2 rounded-md border p-3 text-sm"
            >
              <Checkbox
                :model-value="form.scopes.includes(permission.scope)"
                @update:model-value="toggleScope(permission.scope, $event)"
              />
              <span class="flex min-w-0 flex-col gap-1">
                <span class="font-medium"
                  >{{ permission.title }} <code class="text-xs">{{ permission.scope }}</code></span
                >
                <span class="text-content-muted text-xs">{{ permission.description }}</span>
              </span>
            </label>
            <p v-if="fieldError.scopes" class="text-danger text-xs">{{ fieldError.scopes }}</p>
          </fieldset>
        </div>
        <DialogFooter>
          <Button
            type="button"
            variant="outline"
            aria-keyshortcuts="Escape"
            :title="t('admin.credentials.pluginApiCancelShortcut')"
            @click="issueOpen = false"
          >
            {{ t('common.action.cancel') }}
          </Button>
          <Button
            type="button"
            aria-keyshortcuts="Control+Enter Meta+Enter"
            :title="t('admin.credentials.pluginApiIssueShortcut')"
            :disabled="issuing || permissions.length === 0"
            @click="submitIssue"
          >
            {{ t('admin.action.issue') }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
    <SecretOnceDialog v-model="issued" />
  </div>
</template>
