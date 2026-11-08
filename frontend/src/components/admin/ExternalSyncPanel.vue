<script setup lang="ts">
import { computed, h, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'

import {
  createExternalSource,
  deleteExternalSource,
  enqueueExternalSync,
  fetchExternalCollections,
  fetchExternalSources,
  patchExternalCollection,
  patchExternalSource,
  testExternalConnection,
  type ExternalCollectionOut,
  type ExternalSourceOut,
} from '@/api/admin'
import { queryKeys } from '@/api/queryKeys'
import { apiErrorMessage } from '@/components/admin/errors'
import { formatDateTime, formatInteger } from '@/components/admin/format'
import SyncRunsPanel from '@/components/admin/SyncRunsPanel.vue'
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
import { Switch } from '@/components/ui/switch'
import { confirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'

const { t, locale } = useI18n()
const toasts = useToast()
const queryClient = useQueryClient()
const editorOpen = ref(false)
const editing = ref<ExternalSourceOut | null>(null)
const selectedId = ref<number | null>(null)
const testedOk = ref(false)
const fieldError = reactive({ name: '', base_url: '' })
const form = reactive({
  name: '',
  base_url: '',
  username: '',
  password: '',
  sync_interval_seconds: '3600',
  enabled: true,
})

const listQuery = useQuery({
  queryKey: queryKeys.externalSources.all,
  queryFn: ({ signal }) => fetchExternalSources(signal),
})

const sources = computed(() => listQuery.data.value?.items ?? [])
const selected = computed(() => sources.value.find((item) => item.id === selectedId.value) ?? null)
const listPending = computed(() => listQuery.isPending.value)
const listError = computed(() => listQuery.isError.value)
const listFetching = computed(() => listQuery.isFetching.value)
const collectionItems = computed(() => collectionsQuery.data.value?.items ?? [])
const collectionsPending = computed(() => collectionsQuery.isPending.value)

const collectionsQuery = useQuery({
  queryKey: computed(() =>
    selectedId.value == null
      ? queryKeys.externalSources.collections(0)
      : queryKeys.externalSources.collections(selectedId.value),
  ),
  queryFn: ({ signal }) => fetchExternalCollections(selectedId.value as number, signal),
  enabled: computed(() => selectedId.value != null),
})

function invalidate(): void {
  void queryClient.invalidateQueries({ queryKey: queryKeys.externalSources.all })
}

const collectionColumns = computed<DataTableColumnDef<ExternalCollectionOut>[]>(() => [
  {
    accessorKey: 'remote_display_name',
    header: t('admin.sync.remoteName'),
    cell: ({ row }) => row.original.remote_display_name || row.original.remote_href,
  },
  {
    accessorKey: 'remote_href',
    header: t('admin.sync.remoteHref'),
    cell: ({ row }) =>
      h(
        'span',
        { class: 'block max-w-96 truncate font-mono text-xs', title: row.original.remote_href },
        row.original.remote_href,
      ),
  },
  {
    accessorKey: 'last_error',
    header: t('admin.sync.lastError'),
    cell: ({ row }) => row.original.last_error ?? '—',
  },
  {
    accessorKey: 'enabled',
    header: t('admin.sync.enabled'),
    cell: ({ row }) =>
      h(Switch, {
        modelValue: row.original.enabled,
        'onUpdate:modelValue': (value: unknown) =>
          void onToggleCollection(row.original.id, value === true),
      }),
  },
])

const columns = computed<DataTableColumnDef<ExternalSourceOut>[]>(() => [
  { accessorKey: 'name', header: t('admin.common.name') },
  { accessorKey: 'base_url', header: t('admin.sync.baseUrl') },
  {
    accessorKey: 'enabled',
    header: t('admin.sync.enabled'),
    cell: ({ row }) => (row.original.enabled ? t('admin.common.yes') : t('admin.common.no')),
  },
  {
    accessorKey: 'last_sync_at',
    header: t('admin.sync.lastSync'),
    meta: { tabular: true },
    cell: ({ row }) => formatDateTime(row.original.last_sync_at, locale.value),
  },
  {
    accessorKey: 'last_success_at',
    header: t('admin.sync.lastSuccess'),
    meta: { tabular: true },
    cell: ({ row }) => formatDateTime(row.original.last_success_at, locale.value),
  },
  {
    accessorKey: 'consecutive_failures',
    header: t('admin.sync.failures'),
    meta: { tabular: true },
    cell: ({ row }) => formatInteger(row.original.consecutive_failures, locale.value),
  },
  {
    accessorKey: 'last_error',
    header: t('admin.sync.lastError'),
    cell: ({ row }) => row.original.last_error ?? '—',
  },
])

function rowActions(row: ExternalSourceOut): DataTableRowAction[] {
  return [
    { id: 'open', label: t('admin.sync.collections'), onSelect: () => (selectedId.value = row.id) },
    { id: 'edit', label: t('admin.action.edit'), onSelect: () => openEdit(row) },
    {
      id: 'sync',
      label: t('admin.action.syncNow'),
      onSelect: () => void onSync(row),
    },
    {
      id: 'toggle',
      label: row.enabled ? t('admin.action.disable') : t('admin.action.enable'),
      onSelect: () => void onToggle(row),
    },
    {
      id: 'delete',
      label: t('admin.action.delete'),
      destructive: true,
      onSelect: () => void onDelete(row),
    },
  ]
}

function openCreate(): void {
  editing.value = null
  testedOk.value = false
  form.name = ''
  form.base_url = ''
  form.username = ''
  form.password = ''
  form.sync_interval_seconds = '3600'
  form.enabled = true
  fieldError.name = ''
  fieldError.base_url = ''
  editorOpen.value = true
}

function openEdit(row: ExternalSourceOut): void {
  editing.value = row
  testedOk.value = true
  form.name = row.name
  form.base_url = row.base_url
  form.username = row.username ?? ''
  form.password = ''
  form.sync_interval_seconds = String(row.sync_interval_seconds)
  form.enabled = row.enabled
  editorOpen.value = true
}

const testMutation = useMutation({
  mutationFn: () =>
    testExternalConnection({
      base_url: form.base_url.trim(),
      username: form.username.trim() || null,
      password: form.password || null,
    }),
  onSuccess: (result) => {
    if (result.ok) {
      testedOk.value = true
      toasts.success(t('admin.sync.testOk', { n: result.calendars.length }))
      return
    }
    testedOk.value = false
    toasts.error(result.error || t('admin.sync.testFail'))
  },
  onError: (error) => {
    testedOk.value = false
    toasts.error(apiErrorMessage(error, t('admin.sync.testFail')))
  },
})

const saveMutation = useMutation({
  mutationFn: async () => {
    const interval = Number(form.sync_interval_seconds)
    if (editing.value) {
      return patchExternalSource(editing.value.id, {
        name: form.name.trim(),
        base_url: form.base_url.trim(),
        username: form.username.trim() || null,
        password: form.password ? form.password : undefined,
        enabled: form.enabled,
        sync_interval_seconds: Number.isNaN(interval) ? undefined : interval,
      })
    }
    return createExternalSource({
      name: form.name.trim(),
      base_url: form.base_url.trim(),
      username: form.username.trim() || null,
      password: form.password || null,
      sync_interval_seconds: Number.isNaN(interval) ? undefined : interval,
    })
  },
  onSuccess: () => {
    toasts.success(editing.value ? t('admin.sync.saved') : t('admin.sync.created'))
    editorOpen.value = false
    invalidate()
  },
  onError: (error) => toasts.error(apiErrorMessage(error, t('common.error.generic'))),
})

const saving = computed(() => saveMutation.isPending.value)
const testing = computed(() => testMutation.isPending.value)

function submit(): void {
  fieldError.name = ''
  fieldError.base_url = ''
  if (!form.name.trim()) {
    fieldError.name = t('admin.sync.nameRequired')
    return
  }
  if (!form.base_url.trim()) {
    fieldError.base_url = t('admin.sync.urlRequired')
    return
  }
  if (!editing.value && !testedOk.value) {
    toasts.error(t('admin.sync.testFirst'))
    return
  }
  saveMutation.mutate()
}

async function onSync(row: ExternalSourceOut): Promise<void> {
  try {
    await enqueueExternalSync(row.id)
    toasts.success(t('admin.sync.synced'))
    invalidate()
  } catch (error) {
    toasts.error(apiErrorMessage(error, t('common.error.generic')))
  }
}

async function onToggle(row: ExternalSourceOut): Promise<void> {
  try {
    await patchExternalSource(row.id, { enabled: !row.enabled })
    invalidate()
  } catch (error) {
    toasts.error(apiErrorMessage(error, t('common.error.generic')))
  }
}

async function onDelete(row: ExternalSourceOut): Promise<void> {
  const ok = await confirm({
    title: t('admin.sync.deleteTitle', { name: row.name }),
    description: t('admin.sync.deleteBody'),
    confirmLabel: t('admin.action.delete'),
    destructive: true,
  })
  if (!ok) return
  try {
    await deleteExternalSource(row.id)
    if (selectedId.value === row.id) selectedId.value = null
    toasts.success(t('admin.sync.deleted'))
    invalidate()
  } catch (error) {
    toasts.error(apiErrorMessage(error, t('common.error.generic')))
  }
}

async function onToggleCollection(id: number, enabled: boolean): Promise<void> {
  if (selectedId.value == null) return
  try {
    await patchExternalCollection(selectedId.value, id, enabled)
    void queryClient.invalidateQueries({
      queryKey: queryKeys.externalSources.collections(selectedId.value),
    })
  } catch (error) {
    toasts.error(apiErrorMessage(error, t('common.error.generic')))
  }
}
</script>

<template>
  <div class="flex flex-col gap-6">
    <div class="flex justify-end">
      <Button type="button" size="sm" @click="openCreate">{{ t('admin.action.addSource') }}</Button>
    </div>
    <ErrorState
      v-if="listError"
      :message="apiErrorMessage(listQuery.error.value, t('common.error.generic'))"
      @retry="listQuery.refetch()"
    />
    <RefreshingFrame v-else :refreshing="listFetching && !listPending">
      <DataTable
        :columns="columns"
        :data="sources"
        :get-row-id="(row) => String(row.id)"
        :get-row-actions="rowActions"
        :loading="listPending"
        :empty-description="t('admin.sync.empty')"
        :empty-action-label="t('admin.action.addSource')"
        @empty-action="openCreate"
      />
    </RefreshingFrame>
    <SyncRunsPanel :source-id="selectedId" :source-name="selected?.name ?? null" />
    <section v-if="selected">
      <h2 class="text-content text-base font-medium">
        {{ t('admin.sync.collections') }} · {{ selected.name }}
      </h2>
      <div class="mt-3">
        <DataTable
          :columns="collectionColumns"
          :data="collectionItems"
          :get-row-id="(row) => String(row.id)"
          :loading="collectionsPending"
          :empty-description="t('admin.sync.collectionsEmpty')"
          :empty-action-label="t('admin.common.emptyRefresh')"
          @empty-action="collectionsQuery.refetch()"
        />
      </div>
    </section>
    <Dialog v-model:open="editorOpen">
      <DialogContent class="z-overlay sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>
            {{
              editing
                ? t('admin.sync.editTitle', { name: editing.name })
                : t('admin.sync.createTitle')
            }}
          </DialogTitle>
          <DialogDescription>{{ t('admin.sync.title') }}</DialogDescription>
        </DialogHeader>
        <div class="flex flex-col gap-3">
          <div class="flex flex-col gap-1">
            <Label for="sync-name">{{ t('admin.common.name') }}</Label>
            <Input id="sync-name" v-model="form.name" :aria-invalid="Boolean(fieldError.name)" />
            <p v-if="fieldError.name" class="text-danger text-xs">{{ fieldError.name }}</p>
          </div>
          <div class="flex flex-col gap-1">
            <Label for="sync-url">{{ t('admin.sync.baseUrl') }}</Label>
            <Input
              id="sync-url"
              v-model="form.base_url"
              :aria-invalid="Boolean(fieldError.base_url)"
            />
            <p v-if="fieldError.base_url" class="text-danger text-xs">{{ fieldError.base_url }}</p>
          </div>
          <div class="flex flex-col gap-1">
            <Label for="sync-username">{{ t('admin.common.username') }}</Label>
            <Input id="sync-username" v-model="form.username" />
          </div>
          <div class="flex flex-col gap-1">
            <Label for="sync-password">{{ t('admin.sync.password') }}</Label>
            <Input id="sync-password" v-model="form.password" type="password" />
            <p v-if="editing" class="text-content-muted text-xs">
              {{ t('admin.sync.passwordKeep') }}
            </p>
          </div>
          <div class="flex flex-col gap-1">
            <Label for="sync-interval">{{ t('admin.sync.interval') }}</Label>
            <Input id="sync-interval" v-model="form.sync_interval_seconds" type="number" />
          </div>
          <label v-if="editing" class="inline-flex items-center gap-2 text-sm">
            <Checkbox
              :model-value="form.enabled"
              @update:model-value="form.enabled = $event === true"
            />
            {{ t('admin.sync.enabled') }}
          </label>
        </div>
        <DialogFooter>
          <Button
            type="button"
            variant="outline"
            :disabled="testing"
            @click="testMutation.mutate()"
          >
            {{ t('admin.action.testConnection') }}
          </Button>
          <Button type="button" :disabled="saving" @click="submit">
            {{ t('common.action.save') }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  </div>
</template>
