<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useInfiniteQuery, useMutation, useQueryClient } from '@tanstack/vue-query'

import {
  createMyCredential,
  fetchMyCredentials,
  patchMyCredentialShowOriginal,
  revokeMyCredential,
  type MeCredentialKind,
  type MeCredentialOut,
  type MePluginApiPermissionOut,
} from '@/api/meCredentials'
import { cursorPagination, flattenPages } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import SecretOnceDialog from '@/components/admin/SecretOnceDialog.vue'
import { apiErrorMessage } from '@/components/admin/errors'
import { formatDateTime } from '@/components/admin/format'
import type { IssuedSecret } from '@/components/admin/secrets'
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
  kind: MeCredentialKind
  permissions?: MePluginApiPermissionOut[]
  permissionsLoading?: boolean
  permissionsError?: string
}>()

const { t, locale } = useI18n()
const queryClient = useQueryClient()
const toasts = useToast()
const includeRevoked = ref(true)
const issueOpen = ref(false)
const issued = ref<IssuedSecret | null>(null)
type ExpiryOption = '30' | '90' | '365' | 'never' | 'custom'
const form = reactive({
  label: '',
  expiry: props.kind === 'dav' ? ('never' as ExpiryOption) : ('90' as ExpiryOption),
  customDays: '180',
  showOriginal: false,
  allowedCidrs: '',
  scopes: [] as string[],
})
const fieldErrors = reactive({ label: '', expiry: '', scopes: '' })

const key = computed(() => queryKeys.meCredentials.list(props.kind, {}))
const listQuery = useInfiniteQuery({
  queryKey: computed(() => [...key.value, { includeRevoked: includeRevoked.value }]),
  queryFn: ({ pageParam, signal }) =>
    fetchMyCredentials(
      props.kind,
      { cursor: pageParam, include_revoked: includeRevoked.value },
      signal,
    ),
  ...cursorPagination<MeCredentialOut>(),
})

const rows = computed(() => flattenPages(listQuery.data.value?.pages))
const label = computed(() => t(`app.settings.credentials.kind.${props.kind}`))
const columns = computed<DataTableColumnDef<MeCredentialOut>[]>(() => {
  const result: DataTableColumnDef<MeCredentialOut>[] = [
    { accessorKey: 'label', header: t('app.settings.credentials.label') },
  ]
  if (props.kind === 'dav') {
    result.push({
      accessorKey: 'display_id',
      header: t('admin.credentials.displayId'),
      cell: ({ row }) => row.original.display_id ?? '—',
    })
  } else {
    result.push({
      accessorKey: 'prefix',
      header: t('admin.credentials.tokenPrefix'),
      cell: ({ row }) => row.original.prefix ?? '—',
    })
  }
  if (props.kind === 'pluginApi') {
    result.push({
      accessorKey: 'scopes',
      header: t('app.settings.credentials.scopes'),
      cell: ({ row }) => row.original.scopes?.join(', ') ?? '—',
    })
  }
  result.push(
    {
      accessorKey: 'created_at',
      header: t('app.settings.credentials.created'),
      meta: { tabular: true },
      cell: ({ row }) => formatDateTime(row.original.created_at, locale.value),
    },
    {
      accessorKey: 'last_used_at',
      header: t('app.settings.credentials.lastUsed'),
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
      header: t('app.settings.credentials.status'),
      cell: ({ row }) =>
        row.original.revoked_at
          ? t('app.settings.credentials.revoked')
          : row.original.expires_at && Date.parse(row.original.expires_at) <= Date.now()
            ? t('app.settings.credentials.expired')
            : t('app.settings.credentials.active'),
    },
  )
  return result
})

function invalidate(): void {
  void queryClient.invalidateQueries({ queryKey: key.value })
}

function expiryDate(): string | null | undefined {
  if (form.expiry === 'never') return null
  const days = form.expiry === 'custom' ? Number(form.customDays) : Number(form.expiry)
  if (!Number.isSafeInteger(days) || days < 1) return undefined
  const expiresAt = new Date(Date.now() + days * 24 * 60 * 60 * 1000)
  return Number.isNaN(expiresAt.getTime()) ? undefined : expiresAt.toISOString()
}

function credentialBody() {
  const body = {
    label: form.label.trim(),
    expires_at: expiryDate() ?? null,
    ...(props.kind === 'dav' || props.kind === 'mcp' ? { show_original: form.showOriginal } : {}),
    ...(props.kind === 'widget'
      ? {
          allowed_cidrs: form.allowedCidrs
            .split(',')
            .map((cidr) => cidr.trim())
            .filter(Boolean)
            .join(', '),
        }
      : {}),
    ...(props.kind === 'pluginApi' ? { scopes: [...form.scopes] } : {}),
  }
  return body
}

const issueMutation = useMutation({
  mutationFn: async () => {
    const created = await createMyCredential(props.kind, credentialBody())
    const secret = created.password ?? created.token
    if (!secret) throw new Error(t('app.settings.credentials.missingSecret'))
    const kind = props.kind
    issued.value = {
      kind,
      secret,
      label: created.label,
      ...(created.display_id ? { displayId: created.display_id } : {}),
      ...(created.prefix ? { prefix: created.prefix } : {}),
      ...(kind === 'widget'
        ? {
            boardUrl: `${window.location.origin}/widget#token=${encodeURIComponent(secret)}&theme=dark`,
          }
        : {}),
    }
  },
  onSuccess: () => {
    issueOpen.value = false
    form.label = ''
    form.showOriginal = false
    form.allowedCidrs = ''
    form.scopes = []
    fieldErrors.label = ''
    fieldErrors.expiry = ''
    fieldErrors.scopes = ''
    toasts.success(t('app.settings.credentials.issued'))
    invalidate()
    issueMutation.reset()
  },
  onError: (error) => toasts.error(apiErrorMessage(error, t('common.error.generic'))),
})

function rowActions(row: MeCredentialOut): DataTableRowAction[] {
  if (row.revoked_at) return []
  const actions: DataTableRowAction[] = []
  if ((props.kind === 'dav' || props.kind === 'mcp') && row.show_original != null) {
    actions.push({
      id: 'toggle-original',
      label: row.show_original
        ? t('admin.credentials.useOverlayView')
        : t('admin.credentials.useOriginalView'),
      onSelect: () => void onToggleOriginal(row, !row.show_original),
    })
  }
  actions.push({
    id: 'revoke',
    label: t('admin.action.revoke'),
    destructive: true,
    onSelect: () => void onRevoke(row),
  })
  return actions
}

async function onToggleOriginal(row: MeCredentialOut, showOriginal: boolean): Promise<void> {
  try {
    if (props.kind === 'dav' || props.kind === 'mcp') {
      await patchMyCredentialShowOriginal(props.kind, row.id, showOriginal)
    }
    invalidate()
  } catch (error) {
    toasts.error(apiErrorMessage(error, t('common.error.generic')))
  }
}

async function onRevoke(row: MeCredentialOut): Promise<void> {
  const ok = await confirm({
    title: t('app.settings.credentials.revokeTitle', { label: row.label }),
    description: t('app.settings.credentials.revokeDescription', { kind: label.value }),
    confirmLabel: t('admin.action.revoke'),
    destructive: true,
  })
  if (!ok) return
  try {
    await revokeMyCredential(props.kind, row.id)
    toasts.success(t('app.settings.credentials.revokedToast'))
    invalidate()
  } catch (error) {
    toasts.error(apiErrorMessage(error, t('common.error.generic')))
  }
}

function openIssue(): void {
  fieldErrors.label = ''
  fieldErrors.expiry = ''
  fieldErrors.scopes = ''
  if (props.kind === 'dav') form.expiry = 'never'
  else form.expiry = '90'
  issueOpen.value = true
}

function submitIssue(): void {
  fieldErrors.label = form.label.trim() ? '' : t('app.settings.credentials.labelRequired')
  const expiresAt = expiryDate()
  fieldErrors.expiry = expiresAt === undefined ? t('app.settings.credentials.invalidExpiry') : ''
  fieldErrors.scopes =
    props.kind === 'pluginApi' && form.scopes.length === 0
      ? t('app.settings.credentials.scopesRequired')
      : ''
  if (fieldErrors.label || fieldErrors.expiry || fieldErrors.scopes) return
  issueMutation.mutate()
}

function toggleScope(scope: string, value: boolean | 'indeterminate'): void {
  if (value === true && !form.scopes.includes(scope)) form.scopes.push(scope)
  if (value !== true) form.scopes = form.scopes.filter((item) => item !== scope)
  fieldErrors.scopes = ''
}
</script>

<template>
  <section class="flex flex-col gap-3">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <div>
        <h3 class="text-content text-base font-medium">{{ label }}</h3>
        <p class="text-content-muted mt-1 text-xs">
          {{ t(`app.settings.credentials.hint.${kind}`) }}
        </p>
      </div>
      <div class="flex items-center gap-3">
        <label class="inline-flex items-center gap-2 text-sm">
          <Checkbox
            :model-value="includeRevoked"
            @update:model-value="includeRevoked = $event === true"
          />
          {{ t('app.settings.credentials.includeRevoked') }}
        </label>
        <Button type="button" size="sm" @click="openIssue">
          {{ t('app.settings.credentials.create') }}
        </Button>
      </div>
    </div>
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
        :empty-description="t('app.settings.credentials.empty', { kind: label })"
        :empty-action-label="t('app.settings.credentials.create')"
        @load-more="listQuery.fetchNextPage()"
        @empty-action="openIssue"
      />
    </RefreshingFrame>

    <Dialog v-model:open="issueOpen">
      <DialogContent class="sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>{{
            t('app.settings.credentials.createTitle', { kind: label })
          }}</DialogTitle>
          <DialogDescription>{{ t('admin.secret.warning') }}</DialogDescription>
        </DialogHeader>
        <div class="flex flex-col gap-4">
          <div class="flex flex-col gap-1">
            <Label for="my-credential-label">{{ t('app.settings.credentials.label') }}</Label>
            <Input
              id="my-credential-label"
              v-model="form.label"
              :aria-invalid="Boolean(fieldErrors.label)"
            />
            <p v-if="fieldErrors.label" class="text-danger text-xs">{{ fieldErrors.label }}</p>
          </div>
          <div class="flex flex-col gap-1">
            <Label>{{ t('app.settings.credentials.expiry') }}</Label>
            <Select
              :model-value="form.expiry"
              @update:model-value="form.expiry = String($event ?? '90') as ExpiryOption"
            >
              <SelectTrigger class="w-full"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="30">{{
                  t('app.settings.credentials.days', { count: 30 })
                }}</SelectItem>
                <SelectItem value="90">{{ t('app.settings.credentials.default90') }}</SelectItem>
                <SelectItem value="365">{{
                  t('app.settings.credentials.days', { count: 365 })
                }}</SelectItem>
                <SelectItem value="custom">{{ t('app.settings.credentials.custom') }}</SelectItem>
                <SelectItem value="never">{{ t('app.settings.credentials.never') }}</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div v-if="form.expiry === 'custom'" class="flex flex-col gap-1">
            <Label for="my-credential-days">{{ t('app.settings.credentials.customDays') }}</Label>
            <Input
              id="my-credential-days"
              v-model="form.customDays"
              type="number"
              min="1"
              step="1"
            />
            <p v-if="fieldErrors.expiry" class="text-danger text-xs">{{ fieldErrors.expiry }}</p>
          </div>
          <label
            v-if="kind === 'dav' || kind === 'mcp'"
            class="inline-flex items-center gap-2 text-sm"
          >
            <Checkbox
              :model-value="form.showOriginal"
              @update:model-value="form.showOriginal = $event === true"
            />
            {{ t('admin.credentials.showOriginal') }}
          </label>
          <div v-if="kind === 'widget'" class="flex flex-col gap-1">
            <Label for="my-widget-cidrs">{{ t('admin.credentials.allowedCidrs') }}</Label>
            <Input
              id="my-widget-cidrs"
              v-model="form.allowedCidrs"
              :placeholder="t('admin.credentials.allowedCidrsPlaceholder')"
            />
            <p class="text-content-muted text-xs">{{ t('admin.credentials.allowedCidrsHint') }}</p>
          </div>
          <fieldset v-if="kind === 'pluginApi'" class="flex flex-col gap-2">
            <legend class="text-sm font-medium">{{ t('app.settings.credentials.scopes') }}</legend>
            <p v-if="permissionsLoading" class="text-content-muted text-xs">
              {{ t('common.loading') }}
            </p>
            <p v-else-if="permissionsError" class="text-danger text-xs">{{ permissionsError }}</p>
            <p v-else-if="!permissions?.length" class="text-content-muted text-xs">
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
            <p v-if="fieldErrors.scopes" class="text-danger text-xs">{{ fieldErrors.scopes }}</p>
          </fieldset>
        </div>
        <DialogFooter>
          <Button type="button" variant="outline" @click="issueOpen = false">
            {{ t('common.action.cancel') }}
          </Button>
          <Button
            type="button"
            :disabled="
              issueMutation.isPending.value || (kind === 'pluginApi' && !permissions?.length)
            "
            @click="submitIssue"
          >
            {{ t('app.settings.credentials.create') }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
    <SecretOnceDialog v-model="issued" />
  </section>
</template>
