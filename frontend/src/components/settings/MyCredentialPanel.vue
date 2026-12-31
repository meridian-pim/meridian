<script setup lang="ts">
import { computed, h, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useInfiniteQuery, useMutation, useQueryClient } from '@tanstack/vue-query'

import {
  createMyCredential,
  updateMcpScopes,
  fetchMyCredentials,
  fetchMyTokenUsage,
  rotateMyToken,
  patchMyCredentialShowOriginal,
  revokeMyCredential,
  type MeCredentialKind,
  type MeCredentialOut,
  type MePluginApiPermissionOut,
  type MeTokenUsage,
} from '@/api/meCredentials'
import { cursorPagination, flattenPages } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import McpScopes from './McpScopes.vue'
import { readOnly } from '@/lib/offlineAccess'
import RevokeCredentialDialog from '@/components/settings/RevokeCredentialDialog.vue'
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
import { SESSION_CHANGED_KEY, sessionIsCurrent, sessionToken } from '@/lib/sessionGuard'
import { useAuthStore } from '@/stores/auth'
import { presetPluginScopes } from '@/components/settings/patPermissions'
import { activeSecretOperation } from '@/components/settings/secretOperation'

const props = defineProps<{
  kind: MeCredentialKind
  permissions?: MePluginApiPermissionOut[]
  permissionsLoading?: boolean
  permissionsError?: string
  presetPluginId?: string
  issueOnly?: boolean
}>()

const { t, locale } = useI18n()
const queryClient = useQueryClient()
const toasts = useToast()
const auth = useAuthStore()
const secretOperationPending = ref(false)
const secretOwner = Symbol('credential-panel')
function acquireSecretOperation(): boolean {
  if (activeSecretOperation.value !== null) return false
  activeSecretOperation.value = secretOwner
  secretOperationPending.value = true
  return true
}
function releaseSecretOperation(): void {
  if (activeSecretOperation.value === secretOwner) activeSecretOperation.value = null
}

const includeRevoked = ref(true)
const issueOpen = ref(false)
const issued = ref<IssuedSecret | null>(null)
watch(
  issued,
  (value) => {
    if (!value && !secretOperationPending.value) releaseSecretOperation()
  },
  { flush: 'sync' },
)
const usageOpen = ref(false)
const usageLoading = ref(false)
const usageError = ref('')
const usageItems = ref<MeTokenUsage[]>([])
const usageRow = ref<MeCredentialOut | null>(null)
let usageRequest = 0
let disposed = false
watch(usageOpen, (open) => {
  if (!open) {
    usageRequest++
    usageItems.value = []
    usageRow.value = null
  }
})
onBeforeUnmount(() => {
  disposed = true
  usageRequest++
  issued.value = null
  releaseSecretOperation()
})
const permissionGroups = computed(() => {
  const groups = new Map<string, MePluginApiPermissionOut[]>()
  for (const permission of props.permissions ?? []) {
    const group = groups.get(permission.plugin_id) ?? []
    group.push(permission)
    groups.set(permission.plugin_id, group)
  }
  return [...groups.entries()]
})
function permissionTitle(permission: MePluginApiPermissionOut): string {
  return permission.plugin_id === '@host'
    ? t(`app.settings.credentials.hostPermissions.${permission.key}`)
    : permission.title
}
type ExpiryOption = '30' | '90' | '365' | 'never' | 'custom'
const form = reactive({
  label: '',
  expiry: props.kind === 'dav' ? ('never' as ExpiryOption) : ('90' as ExpiryOption),
  customDays: '180',
  showOriginal: false,
  allowedCidrs: '',
  scopes: [] as string[],
})
const scopesReady = ref(false)
const scopeTarget = ref<MeCredentialOut>()
const selectedScopes = ref<string[]>([])
const savingScopes = ref(false)
function editScopes(row: MeCredentialOut) {
  scopesReady.value = false
  selectedScopes.value = [...(row.scopes ?? [])]
  scopeTarget.value = row
}
async function saveScopes() {
  const target = scopeTarget.value
  if (
    !target ||
    readOnly.value ||
    !scopesReady.value ||
    savingScopes.value ||
    !stillCurrent(target) ||
    !sessionIsCurrent() ||
    props.kind !== 'mcp'
  )
    return
  const session = sessionToken()
  savingScopes.value = true
  try {
    await updateMcpScopes(target, [...selectedScopes.value])
    credentialChanges?.postMessage('mcp')
    if (!disposed && session === sessionToken())
      toasts.success(t('app.settings.credentials.mcpAccess.saved'))
  } catch (error) {
    if (!disposed && session === sessionToken())
      toasts.error(apiErrorMessage(error, t('app.settings.credentials.changed')))
  } finally {
    savingScopes.value = false
    if (scopeTarget.value === target) scopeTarget.value = undefined
    invalidate()
  }
}

function clearSensitiveState(): void {
  scopeTarget.value = undefined
  selectedScopes.value = []
  cancelRevoke()
  issued.value = null
  issueOpen.value = false
  usageOpen.value = false
  usageRequest++
  usageItems.value = []
  usageRow.value = null
  form.label = ''
  form.scopes = []
  form.allowedCidrs = ''
}
watch(
  () => auth.user?.id,
  (next, previous) => {
    if (next !== previous) clearSensitiveState()
  },
  { flush: 'sync' },
)
function onSessionStorage(event: StorageEvent): void {
  if (event.key === SESSION_CHANGED_KEY) clearSensitiveState()
}
onMounted(() => window.addEventListener('storage', onSessionStorage))
onBeforeUnmount(() => window.removeEventListener('storage', onSessionStorage))
watch(
  () => props.presetPluginId,
  (next, previous) => {
    if (next !== previous) clearSensitiveState()
  },
  { flush: 'sync' },
)

const fieldErrors = reactive({ label: '', expiry: '', scopes: '' })

const key = computed(() => queryKeys.meCredentials.list(props.kind, {}))
const listQuery = useInfiniteQuery({
  queryKey: computed(() => [...key.value, { includeRevoked: includeRevoked.value }]),
  enabled: computed(() => !props.issueOnly),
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
    {
      accessorKey: 'label',
      header: t('app.settings.credentials.label'),
      cell: ({ row }) => {
        const item = row.original
        return h('div', { class: 'space-y-1' }, [
          h('div', { class: 'max-w-52 whitespace-normal break-words' }, item.label),
          h(
            'div',
            { class: 'font-mono text-xs text-content-muted' },
            t('app.settings.credentials.number') +
              ' · ' +
              item.public_id +
              ' · v' +
              item.key_version,
          ),
          h(
            'div',
            { class: 'flex gap-1' },
            rowActions(item)
              .filter((a) => a.id === 'rotate' || a.id === 'revoke')
              .map((a) =>
                h(
                  Button,
                  {
                    variant: a.destructive ? 'destructive' : 'outline',
                    size: 'sm',
                    type: 'button',
                    onClick: () => a.onSelect?.(),
                  },
                  () => a.label,
                ),
              ),
          ),
        ])
      },
    },
  ]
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

let credentialChanges: BroadcastChannel | undefined
onMounted(() => {
  if (!props.issueOnly && typeof BroadcastChannel !== 'undefined') {
    credentialChanges = new BroadcastChannel('meridian-personal-credentials')
    credentialChanges.onmessage = ({ data }) => {
      if (data !== props.kind) return
      cancelRevoke()
      invalidate()
    }
  }
})
onBeforeUnmount(() => {
  credentialChanges?.close()
  credentialChanges = undefined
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
    ...(props.kind === 'pluginApi' || props.kind === 'mcp' ? { scopes: [...form.scopes] } : {}),
  }
  return body
}

const issueMutation = useMutation({
  mutationFn: async () => {
    const session = sessionToken()
    const created = await createMyCredential(props.kind, credentialBody())
    if (disposed || session !== sessionToken() || !sessionIsCurrent()) return
    showIssued(created)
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
  onSettled: () => {
    secretOperationPending.value = false
    if (!issued.value) releaseSecretOperation()
  },
})

function rowActions(row: MeCredentialOut): DataTableRowAction[] {
  const actions: DataTableRowAction[] = []
  if (props.kind === 'pluginApi') {
    actions.push({
      id: 'usage',
      label: t('app.settings.credentials.usage'),
      onSelect: () => void onUsage(row),
    })
  }
  if (!row.revoked_at && (!row.expires_at || Date.parse(row.expires_at) > Date.now())) {
    if (props.kind === 'mcp') {
      actions.push({
        id: 'scopes',
        label: t('app.settings.credentials.scopes'),
        onSelect: () => editScopes(row),
      })
    }
    actions.push({
      id: 'rotate',
      label: t('app.settings.credentials.rotate'),
      onSelect: () => void onRotate(row),
    })
  }
  if (row.revoked_at) return actions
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
    label: t('app.settings.credentials.revoke'),
    destructive: true,
    onSelect: () => void onRevoke(row),
  })
  return actions
}

async function onUsage(row: MeCredentialOut): Promise<void> {
  if (activeSecretOperation.value || issued.value) return
  const requestId = ++usageRequest
  const session = sessionToken()
  const current = () =>
    !disposed && requestId === usageRequest && session === sessionToken() && sessionIsCurrent()
  usageItems.value = []
  usageRow.value = row
  usageError.value = ''
  usageOpen.value = true
  usageLoading.value = true
  try {
    const result = await fetchMyTokenUsage(row.public_id)
    if (current()) usageItems.value = result.items
  } catch (error) {
    if (current()) usageError.value = apiErrorMessage(error, t('common.error.generic'))
  } finally {
    if (current()) usageLoading.value = false
  }
}

function showIssued(created: Awaited<ReturnType<typeof createMyCredential>>) {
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
}

function stillCurrent(row: MeCredentialOut) {
  return rows.value.some(
    (r) => r.public_id === row.public_id && r.key_version === row.key_version && !r.revoked_at,
  )
}

async function onRotate(row: MeCredentialOut): Promise<void> {
  if (issued.value || issueOpen.value || !acquireSecretOperation()) return
  const session = sessionToken()
  const kind = props.kind
  const target = { ...row }
  try {
    const ok = await confirm({
      title: t('app.settings.credentials.rotateTitle', { label: target.label }),
      description:
        label.value +
        ' · ' +
        target.public_id +
        ' · ' +
        t('app.settings.credentials.rotateDescription'),
      confirmLabel: t('app.settings.credentials.rotate'),
      destructive: false,
    })
    if (!ok || disposed || session !== sessionToken() || !sessionIsCurrent() || kind !== props.kind)
      return
    if (!stillCurrent(target)) {
      toasts.error(t('app.settings.credentials.changed'))
      return
    }
    try {
      const created = await rotateMyToken(kind, target.public_id, target.key_version)
      if (disposed || session !== sessionToken() || !sessionIsCurrent() || kind !== props.kind)
        return
      showIssued(created)
      toasts.success(t('app.settings.credentials.updateClients'))
    } catch {
      if (!disposed && session === sessionToken() && sessionIsCurrent())
        toasts.error(t('app.settings.credentials.uncertain'))
    } finally {
      credentialChanges?.postMessage(kind)
      invalidate()
    }
  } finally {
    secretOperationPending.value = false
    if (!issued.value) releaseSecretOperation()
  }
}

async function onToggleOriginal(row: MeCredentialOut, showOriginal: boolean): Promise<void> {
  try {
    if (props.kind === 'dav' || props.kind === 'mcp') {
      await patchMyCredentialShowOriginal(props.kind, row.public_id, showOriginal)
      toasts.success(
        t(
          showOriginal ? 'admin.credentials.originalSelected' : 'admin.credentials.overlaySelected',
        ),
      )
    }
    invalidate()
  } catch (error) {
    toasts.error(apiErrorMessage(error, t('common.error.generic')))
  }
}

const revokeTarget = ref<{
  row: MeCredentialOut
  kind: MeCredentialKind
  session: ReturnType<typeof sessionToken>
}>()
function onRevoke(row: MeCredentialOut): void {
  if (issued.value || issueOpen.value || !acquireSecretOperation()) return
  revokeTarget.value = { row: { ...row }, kind: props.kind, session: sessionToken() }
}
function cancelRevoke() {
  if (!revokeTarget.value) return
  revokeTarget.value = undefined
  secretOperationPending.value = false
  releaseSecretOperation()
}
watch([rows, () => props.kind], () => {
  const editing = scopeTarget.value
  if (
    editing &&
    !savingScopes.value &&
    (props.kind !== 'mcp' ||
      !stillCurrent(editing) ||
      !rows.value.some(
        (row) => row.public_id === editing.public_id && row.scope_version === editing.scope_version,
      ))
  ) {
    scopeTarget.value = undefined
    toasts.error(t('app.settings.credentials.changed'))
  }
  const target = revokeTarget.value
  if (target && (target.kind !== props.kind || !stillCurrent(target.row))) cancelRevoke()
})
async function submitRevoke() {
  const target = revokeTarget.value
  if (!target) return
  if (
    disposed ||
    target.kind !== props.kind ||
    target.session !== sessionToken() ||
    !sessionIsCurrent() ||
    !stillCurrent(target.row)
  ) {
    cancelRevoke()
    return
  }
  revokeTarget.value = undefined
  try {
    await revokeMyCredential(target.kind, target.row.public_id, target.row.key_version)
    if (!disposed && target.session === sessionToken())
      toasts.success(t('app.settings.credentials.revokedToast'))
  } catch (error) {
    if (!disposed && target.session === sessionToken())
      toasts.error(apiErrorMessage(error, t('app.settings.credentials.changed')))
  } finally {
    secretOperationPending.value = false
    releaseSecretOperation()
    credentialChanges?.postMessage(target.kind)
    invalidate()
  }
}
function openIssue(): void {
  if (activeSecretOperation.value || issued.value) return
  fieldErrors.label = ''
  fieldErrors.expiry = ''
  fieldErrors.scopes = ''
  scopesReady.value = false
  form.scopes = presetPluginScopes(props.permissions ?? [], props.presetPluginId)
  if (props.kind === 'dav') form.expiry = 'never'
  else form.expiry = '90'
  issueOpen.value = true
}

function submitIssue(): void {
  if (activeSecretOperation.value || issued.value || issueMutation.isPending.value) return
  const allowedScopes = new Set(
    (props.permissions ?? [])
      .filter(
        (item) =>
          !props.presetPluginId ||
          (item.plugin_id === props.presetPluginId &&
            item.plugin_id !== '@host' &&
            item.scope === `${props.presetPluginId}.${item.key}`),
      )
      .map((item) => item.scope),
  )
  if (props.kind === 'mcp' && (!scopesReady.value || !form.scopes.length || readOnly.value)) return
  if (props.kind === 'pluginApi')
    form.scopes = form.scopes.filter((scope) => allowedScopes.has(scope))
  fieldErrors.label = form.label.trim() ? '' : t('app.settings.credentials.labelRequired')
  const expiresAt = expiryDate()
  fieldErrors.expiry = expiresAt === undefined ? t('app.settings.credentials.invalidExpiry') : ''
  fieldErrors.scopes =
    props.kind === 'pluginApi' && form.scopes.length === 0
      ? t('app.settings.credentials.scopesRequired')
      : ''
  if (fieldErrors.label || fieldErrors.expiry || fieldErrors.scopes) return
  if (!acquireSecretOperation()) return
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
      <div v-if="!issueOnly">
        <h3 class="text-content text-base font-medium">{{ label }}</h3>
        <p class="text-content-muted mt-1 text-xs">
          {{ t(`app.settings.credentials.hint.${kind}`) }}
        </p>
        <p v-if="kind === 'dav' || kind === 'mcp'" class="text-content-muted mt-1 text-xs">
          {{ t('admin.credentials.showOriginalHint') }}
        </p>
      </div>
      <div class="flex items-center gap-3">
        <label v-if="!issueOnly" class="inline-flex items-center gap-2 text-sm">
          <Checkbox
            :model-value="includeRevoked"
            @update:model-value="includeRevoked = $event === true"
          />
          {{ t('app.settings.credentials.includeRevoked') }}
        </label>
        <Button
          type="button"
          size="sm"
          :disabled="readOnly || Boolean(activeSecretOperation) || Boolean(issued)"
          @click="openIssue"
        >
          {{
            t(
              issueOnly
                ? 'app.settings.credentials.createForPlugin'
                : 'app.settings.credentials.create',
            )
          }}
        </Button>
      </div>
    </div>
    <ErrorState
      v-if="!issueOnly && listQuery.isError.value"
      :message="apiErrorMessage(listQuery.error.value, t('common.error.generic'))"
      @retry="listQuery.refetch()"
    />
    <RefreshingFrame
      v-else-if="!issueOnly"
      :refreshing="listQuery.isFetching.value && !listQuery.isPending.value"
    >
      <DataTable
        :columns="columns"
        :data="rows"
        :get-row-id="(row) => row.public_id"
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
          <p v-if="kind === 'dav' || kind === 'mcp'" class="text-content-muted mt-1 text-xs">
            {{ t('admin.credentials.showOriginalHint') }}
          </p>
          <div v-if="kind === 'widget'" class="flex flex-col gap-1">
            <Label for="my-widget-cidrs">{{ t('admin.credentials.allowedCidrs') }}</Label>
            <Input
              id="my-widget-cidrs"
              v-model="form.allowedCidrs"
              :placeholder="t('admin.credentials.allowedCidrsPlaceholder')"
            />
            <p class="text-content-muted text-xs">{{ t('admin.credentials.allowedCidrsHint') }}</p>
          </div>
          <McpScopes v-if="kind === 'mcp'" v-model="form.scopes" @ready="scopesReady = true" />
          <fieldset v-if="kind === 'pluginApi'" class="flex flex-col gap-2">
            <legend class="text-sm font-medium">{{ t('app.settings.credentials.scopes') }}</legend>
            <p v-if="permissionsLoading" class="text-content-muted text-xs">
              {{ t('common.loading') }}
            </p>
            <p v-else-if="permissionsError" class="text-danger text-xs">{{ permissionsError }}</p>
            <p v-else-if="!permissions?.length" class="text-content-muted text-xs">
              {{ t('admin.credentials.pluginApiScopesUnavailable') }}
            </p>
            <div
              v-for="[group, groupPermissions] in permissionGroups"
              :key="group"
              class="flex flex-col gap-2"
            >
              <h4 class="text-sm font-medium">
                {{ group === '@host' ? t('app.settings.credentials.hostGroup') : group }}
              </h4>
              <label
                v-for="permission in groupPermissions"
                :key="permission.scope"
                class="border-border-subtle flex items-start gap-2 rounded-md border p-3 text-sm"
              >
                <Checkbox
                  :model-value="form.scopes.includes(permission.scope)"
                  @update:model-value="toggleScope(permission.scope, $event)"
                />
                <span class="flex min-w-0 flex-col gap-1">
                  <span class="font-medium"
                    >{{ permissionTitle(permission) }}
                    <code class="text-xs">{{ permission.scope }}</code></span
                  >
                  <span
                    v-if="permission.plugin_id !== '@host'"
                    class="text-content-muted text-xs"
                    >{{ permission.description }}</span
                  >
                </span>
              </label>
            </div>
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
              readOnly ||
              (kind === 'mcp' && (!scopesReady || !form.scopes.length)) ||
              issueMutation.isPending.value ||
              Boolean(activeSecretOperation) ||
              Boolean(issued) ||
              (kind === 'pluginApi' && !permissions?.length)
            "
            @click="submitIssue"
          >
            {{ t('app.settings.credentials.create') }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
    <Dialog
      :open="Boolean(scopeTarget)"
      @update:open="
        (open) => {
          if (!open) scopeTarget = undefined
        }
      "
    >
      <DialogContent v-if="scopeTarget" class="sm:max-w-xl">
        <DialogHeader>
          <DialogTitle class="break-all">{{ scopeTarget.label }}</DialogTitle>
          <DialogDescription>{{
            t(
              scopeTarget.legacy
                ? 'app.settings.credentials.mcpAccess.legacy'
                : 'app.settings.credentials.mcpAccess.edit',
            )
          }}</DialogDescription>
        </DialogHeader>
        <McpScopes v-model="selectedScopes" @ready="scopesReady = true" />
        <DialogFooter>
          <Button variant="outline" @click="scopeTarget = undefined">{{
            t('common.action.cancel')
          }}</Button>
          <Button :disabled="!scopesReady || readOnly || savingScopes" @click="saveScopes">{{
            t('common.action.save')
          }}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
    <Dialog v-model:open="usageOpen">
      <DialogContent class="sm:max-w-xl">
        <DialogHeader
          ><DialogTitle>{{ t('app.settings.credentials.usage') }}</DialogTitle
          ><DialogDescription>{{
            t('app.settings.credentials.usageDescription')
          }}</DialogDescription></DialogHeader
        >
        <dl v-if="usageRow" class="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
          <dt>{{ t('app.settings.credentials.lastUsed') }}</dt>
          <dd>{{ formatDateTime(usageRow.last_used_at, locale) }}</dd>
          <dt>{{ t('app.settings.credentials.ip') }}</dt>
          <dd>{{ usageRow.last_used_ip ?? '—' }}</dd>
          <dt>{{ t('app.settings.credentials.route') }}</dt>
          <dd>{{ usageRow.last_used_route ?? '—' }}</dd>
          <dt>{{ t('app.settings.credentials.userAgent') }}</dt>
          <dd class="break-all">{{ usageRow.last_used_user_agent ?? '—' }}</dd>
        </dl>
        <p v-if="usageLoading">{{ t('common.loading') }}</p>
        <p v-else-if="usageError" class="text-danger">{{ usageError }}</p>
        <p v-else-if="!usageItems.length">{{ t('app.settings.credentials.noUsage') }}</p>
        <ul v-else class="max-h-96 space-y-3 overflow-auto text-sm">
          <li
            v-for="(item, index) in usageItems"
            :key="index"
            class="border-border-subtle rounded-md border p-3"
          >
            <p>{{ formatDateTime(item.created_at, locale) }}</p>
            <p>{{ t('app.settings.credentials.ip') }}: {{ item.ip ?? '—' }}</p>
            <p>{{ t('app.settings.credentials.route') }}: {{ item.route ?? '—' }}</p>
            <p class="break-all">
              {{ t('app.settings.credentials.userAgent') }}: {{ item.user_agent ?? '—' }}
            </p>
          </li>
        </ul>
      </DialogContent>
    </Dialog>
    <RevokeCredentialDialog
      v-if="revokeTarget"
      :key="revokeTarget.kind + revokeTarget.row.public_id"
      :name="revokeTarget.row.label"
      :kind="label"
      :number="revokeTarget.row.public_id"
      @cancel="cancelRevoke"
      @revoke="submitRevoke"
    />
    <SecretOnceDialog v-model="issued" />
  </section>
</template>
