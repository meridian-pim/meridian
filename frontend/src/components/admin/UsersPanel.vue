<script setup lang="ts">
import { computed, h, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useInfiniteQuery, useMutation, useQueryClient } from '@tanstack/vue-query'

import {
  createAdminUser,
  deleteAdminUser,
  fetchAdminUsers,
  patchAdminUser,
  resetAdminUserPassword,
  type AdminUserCreateIn,
  type AdminUserOut,
  type AdminUserPatchIn,
} from '@/api/admin'
import { cursorPagination, flattenPages } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import { apiErrorMessage } from '@/components/admin/errors'
import { formatDateTime } from '@/components/admin/format'
import { adminCount, userGuards, type UserGuardContext } from '@/components/admin/selfUser'
import UserEditorDialog from '@/components/admin/UserEditorDialog.vue'
import type { DataTableColumnDef, DataTableRowAction } from '@/components/common/dataTable'
import DataTable from '@/components/common/DataTable.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import RefreshingFrame from '@/components/common/RefreshingFrame.vue'
import { Button } from '@/components/ui/button'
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
import { confirm } from '@/composables/useConfirm'
import { useHotkeys } from '@/composables/useHotkeys'
import { useToast } from '@/composables/useToast'
import { useAuthStore } from '@/stores/auth'

const { t, locale } = useI18n()
const toasts = useToast()
const auth = useAuthStore()
const queryClient = useQueryClient()

const editorOpen = ref(false)
const editing = ref<AdminUserOut | null>(null)
const passwordUser = ref<AdminUserOut | null>(null)
const newPassword = ref('')

const usersQuery = useInfiniteQuery({
  queryKey: queryKeys.admin.users.list({}),
  queryFn: ({ pageParam, signal }) => fetchAdminUsers({ cursor: pageParam }, signal),
  ...cursorPagination<AdminUserOut>(),
})

const users = computed(() => flattenPages(usersQuery.data.value?.pages))
const soleAdmin = computed(() => !usersQuery.hasNextPage.value && adminCount(users.value) === 1)
const usersPending = computed(() => usersQuery.isPending.value)
const usersError = computed(() => usersQuery.isError.value)
const usersFetching = computed(() => usersQuery.isFetching.value)
const usersHasMore = computed(() => Boolean(usersQuery.hasNextPage.value))
const usersLoadingMore = computed(() => usersQuery.isFetchingNextPage.value)
const guardContext = computed<UserGuardContext>(() => ({
  currentUserId: auth.user?.id,
  soleAdmin: soleAdmin.value,
}))

const columns = computed<DataTableColumnDef<AdminUserOut>[]>(() => [
  { accessorKey: 'username', header: t('admin.common.username') },
  { accessorKey: 'display_name', header: t('admin.users.displayName') },
  {
    accessorKey: 'is_admin',
    header: t('admin.users.isAdmin'),
    cell: ({ row }) => (row.original.is_admin ? t('admin.common.yes') : t('admin.common.no')),
  },
  {
    accessorKey: 'is_active',
    header: t('admin.users.isActive'),
    cell: ({ row }) => (row.original.is_active ? t('admin.common.yes') : t('admin.common.no')),
  },
  {
    accessorKey: 'dav_credential_count',
    header: t('admin.users.davCount'),
    meta: { tabular: true },
  },
  {
    accessorKey: 'mcp_token_count',
    header: t('admin.users.mcpCount'),
    meta: { tabular: true },
  },
  {
    accessorKey: 'created_at',
    header: t('admin.users.created'),
    meta: { tabular: true },
    cell: ({ row }) => formatDateTime(row.original.created_at, locale.value),
  },
  {
    id: 'edit',
    cell: ({ row }) =>
      h(Button, { size: 'sm', variant: 'outline', onClick: () => openEdit(row.original) }, () =>
        t('admin.action.edit'),
      ),
  },
])

function openCreate(): void {
  editing.value = null
  editorOpen.value = true
}

function openEdit(user: AdminUserOut): void {
  editing.value = user
  editorOpen.value = true
}

function rowActions(user: AdminUserOut): DataTableRowAction[] {
  const guards = userGuards(user, guardContext.value)
  return [
    {
      id: 'password',
      label: t('admin.action.resetPassword'),
      onSelect: () => {
        passwordUser.value = user
        newPassword.value = ''
      },
    },
    {
      id: 'toggle-active',
      label: user.is_active ? t('admin.action.disable') : t('admin.action.enable'),
      disabled: Boolean(guards.disable),
      onSelect: () => void onToggleActive(user),
    },
    {
      id: 'delete',
      label: t('admin.action.delete'),
      destructive: true,
      disabled: Boolean(guards.delete),
      onSelect: () => void onDelete(user),
    },
  ]
}

function invalidateUsers(): void {
  void queryClient.invalidateQueries({ queryKey: queryKeys.admin.users.all })
}

const createMutation = useMutation({
  mutationFn: createAdminUser,
  onSuccess: () => {
    toasts.success(t('admin.users.createdToast'))
    editorOpen.value = false
    invalidateUsers()
  },
  onError: (error) => toasts.error(apiErrorMessage(error, t('common.error.generic'))),
})

const patchMutation = useMutation({
  mutationFn: ({ id, body }: { id: number; body: AdminUserPatchIn }) => patchAdminUser(id, body),
  onSuccess: () => {
    toasts.success(t('admin.users.saved'))
    editorOpen.value = false
    invalidateUsers()
  },
  onError: (error) => toasts.error(apiErrorMessage(error, t('common.error.generic'))),
})

const passwordMutation = useMutation({
  mutationFn: ({ id, password }: { id: number; password: string }) =>
    resetAdminUserPassword(id, { password }),
  onSuccess: () => {
    toasts.success(t('admin.users.passwordReset'))
    passwordUser.value = null
    newPassword.value = ''
  },
  onError: (error) => toasts.error(apiErrorMessage(error, t('common.error.generic'))),
})

const editorSaving = computed(() => createMutation.isPending.value || patchMutation.isPending.value)
const passwordSaving = computed(() => passwordMutation.isPending.value)

async function onToggleActive(user: AdminUserOut): Promise<void> {
  const name = user.display_name || user.username
  const enabling = !user.is_active
  const ok = await confirm({
    title: enabling
      ? t('admin.users.enableTitle', { name })
      : t('admin.users.disableTitle', { name }),
    description: enabling ? t('admin.users.enableBody') : t('admin.users.disableBody'),
    confirmLabel: enabling ? t('admin.action.enable') : t('admin.action.disable'),
    destructive: !enabling,
  })
  if (!ok) return
  patchMutation.mutate({ id: user.id, body: { is_active: enabling } })
}

async function onDelete(user: AdminUserOut): Promise<void> {
  const name = user.display_name || user.username
  const ok = await confirm({
    title: t('admin.users.deleteTitle', { name }),
    description: t('admin.users.deleteBody'),
    confirmLabel: t('admin.action.delete'),
    destructive: true,
  })
  if (!ok) return
  try {
    await deleteAdminUser(user.id)
    toasts.success(t('admin.users.deleted'))
    invalidateUsers()
  } catch (error) {
    toasts.error(apiErrorMessage(error, t('common.error.generic')))
  }
}

function onCreate(body: AdminUserCreateIn): void {
  createMutation.mutate(body)
}

function onPatch(body: AdminUserPatchIn): void {
  const user = editing.value
  if (!user) return
  patchMutation.mutate({ id: user.id, body })
}

function submitPassword(): void {
  const user = passwordUser.value
  if (!user) return
  if (newPassword.value.length < 8) {
    toasts.error(t('admin.users.passwordTooShort'))
    return
  }
  passwordMutation.mutate({ id: user.id, password: newPassword.value })
}

useHotkeys({ create: () => openCreate() })
</script>

<template>
  <div>
    <div class="mb-3 flex justify-end">
      <Button type="button" size="sm" @click="openCreate">{{
        t('admin.action.createUser')
      }}</Button>
    </div>
    <ErrorState
      v-if="usersError"
      :message="apiErrorMessage(usersQuery.error.value, t('common.error.generic'))"
      @retry="usersQuery.refetch()"
    />
    <RefreshingFrame v-else :refreshing="usersFetching && !usersPending">
      <DataTable
        :columns="columns"
        :data="users"
        :get-row-id="(row) => String(row.id)"
        :get-row-actions="rowActions"
        :has-more="usersHasMore"
        :loading-more="usersLoadingMore"
        :loading="usersPending"
        :empty-description="t('admin.users.empty')"
        :empty-action-label="t('admin.action.createUser')"
        empty-kbd="c"
        @load-more="usersQuery.fetchNextPage()"
        @empty-action="openCreate"
      />
    </RefreshingFrame>
    <UserEditorDialog
      v-model:open="editorOpen"
      :user="editing"
      :guard-context="guardContext"
      :saving="editorSaving"
      @create="onCreate"
      @patch="onPatch"
    />
    <Dialog :open="passwordUser != null" @update:open="(value) => !value && (passwordUser = null)">
      <DialogContent class="z-overlay sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>
            {{
              t('admin.users.resetPasswordTitle', {
                name: passwordUser?.display_name || passwordUser?.username || '',
              })
            }}
          </DialogTitle>
          <DialogDescription>{{ t('admin.users.resetPasswordBody') }}</DialogDescription>
        </DialogHeader>
        <div class="flex flex-col gap-1">
          <Label for="admin-reset-password">{{ t('admin.users.newPassword') }}</Label>
          <Input
            id="admin-reset-password"
            v-model="newPassword"
            type="password"
            autocomplete="new-password"
          />
        </div>
        <DialogFooter>
          <Button type="button" variant="outline" @click="passwordUser = null">
            {{ t('common.action.cancel') }}
          </Button>
          <Button type="button" :disabled="passwordSaving" @click="submitPassword">
            {{ t('admin.action.resetPassword') }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  </div>
</template>
