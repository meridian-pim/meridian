<script setup lang="ts">
import { computed, h, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useInfiniteQuery, useMutation, useQueryClient } from '@tanstack/vue-query'

import {
  createOwnedAddressbook,
  createOwnedCalendar,
  deleteAdminCollection,
  enqueueAdminJob,
  fetchAdminCollections,
  patchOwnedAddressbook,
  patchOwnedCalendar,
  restoreAdminCollection,
  type AdminCollectionOut,
} from '@/api/admin'
import { cursorPagination, flattenPages } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import CopyButton from '@/components/admin/CopyButton.vue'
import { apiErrorMessage } from '@/components/admin/errors'
import { formatDateTime } from '@/components/admin/format'
import type { DataTableColumnDef, DataTableRowAction } from '@/components/common/dataTable'
import DataTable from '@/components/common/DataTable.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import RefreshingFrame from '@/components/common/RefreshingFrame.vue'
import { Badge } from '@/components/ui/badge'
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
import { useAuthStore } from '@/stores/auth'

const { t, locale } = useI18n()
const toasts = useToast()
const auth = useAuthStore()
const queryClient = useQueryClient()
const includeDeleted = ref(false)
const editorOpen = ref(false)
const editing = ref<AdminCollectionOut | null>(null)
const form = reactive({ name: '', color: '', type: 'calendar' })

const listQuery = useInfiniteQuery({
  queryKey: computed(() => queryKeys.admin.collections.list({ includeDeleted: includeDeleted.value })),
  queryFn: ({ pageParam, signal }) =>
    fetchAdminCollections({ cursor: pageParam, include_deleted: includeDeleted.value }, signal),
  ...cursorPagination<AdminCollectionOut>(),
})

const rows = computed(() => flattenPages(listQuery.data.value?.pages))
const listPending = computed(() => listQuery.isPending.value)
const listError = computed(() => listQuery.isError.value)
const listFetching = computed(() => listQuery.isFetching.value)
const listHasMore = computed(() => Boolean(listQuery.hasNextPage.value))
const listLoadingMore = computed(() => listQuery.isFetchingNextPage.value)

function canMutate(row: AdminCollectionOut): boolean {
  return (
    row.user_id === auth.user?.id &&
    row.source_type === 'local' &&
    row.writable &&
    row.deleted_at == null
  )
}

function canSoftDelete(row: AdminCollectionOut): boolean {
  if (row.deleted_at != null) return false
  if (row.writable || row.source_type === 'external') return true
  return row.source_type === 'generated' && row.slug !== 'highlights'
}

function isDeleted(row: AdminCollectionOut): boolean {
  return row.deleted_at != null
}

function invalidate(): void {
  void queryClient.invalidateQueries({ queryKey: queryKeys.admin.collections.all })
}

const columns = computed<DataTableColumnDef<AdminCollectionOut>[]>(() => [
  {
    accessorKey: 'name',
    header: t('admin.common.name'),
    cell: ({ row }) => {
      const item = row.original
      if (!isDeleted(item)) return item.name
      return h('span', { class: 'text-content-muted inline-flex items-center gap-2' }, [
        h('span', { class: 'line-through' }, item.name),
        h(Badge, { variant: 'secondary' }, () => t('admin.dav.deletedBadge')),
      ])
    },
  },
  { accessorKey: 'slug', header: t('admin.dav.slug') },
  { accessorKey: 'owner_username', header: t('admin.common.owner') },
  {
    accessorKey: 'type',
    header: t('admin.dav.kind'),
    cell: ({ row }) => t(`admin.dav.${row.original.type}`),
  },
  {
    accessorKey: 'source_type',
    header: t('admin.dav.sourceType'),
    cell: ({ row }) => t(`admin.dav.${row.original.source_type}`),
  },
  { accessorKey: 'resource_count', header: t('admin.dav.resources'), meta: { tabular: true } },
  { accessorKey: 'sync_seq', header: t('admin.dav.syncSeq'), meta: { tabular: true } },
  {
    accessorKey: 'created_at',
    header: t('admin.common.time'),
    meta: { tabular: true },
    cell: ({ row }) => formatDateTime(row.original.created_at, locale.value),
  },
  {
    accessorKey: 'deleted_at',
    header: t('admin.dav.deletedAt'),
    meta: { tabular: true },
    cell: ({ row }) => formatDateTime(row.original.deleted_at, locale.value),
  },
  {
    id: 'copy-dav',
    cell: ({ row }) =>
      h(CopyButton, { value: row.original.dav_url, label: t('admin.dav.copyDav') }),
  },
  {
    id: 'collection-state',
    cell: ({ row }) => {
      const item = row.original
      if (isDeleted(item)) {
        return h(
          Button,
          { size: 'xs', onClick: () => void onRestore(item) },
          () => t('common.action.restore'),
        )
      }
      if (canSoftDelete(item)) {
        return h(
          Button,
          { size: 'xs', variant: 'destructive', onClick: () => void onDelete(item) },
          () => t('admin.action.delete'),
        )
      }
      return null
    },
  },
])

function rowActions(row: AdminCollectionOut): DataTableRowAction[] {
  const actions: DataTableRowAction[] = [
    {
      id: 'copy-compat',
      label: t('admin.dav.copyCompat'),
      onSelect: () => {
        void navigator.clipboard.writeText(row.compat_url)
        toasts.success(t('admin.action.copied'))
      },
    },
    {
      id: 'reindex',
      label: t('admin.action.reindex'),
      onSelect: () => void onReindex(row),
    },
  ]
  if (canMutate(row)) {
    actions.push({
      id: 'edit',
      label: t('admin.action.edit'),
      onSelect: () => openEdit(row),
    })
  }
  return actions
}

async function onReindex(row: AdminCollectionOut): Promise<void> {
  const ok = await confirm({
    title: t('admin.jobs.reindexOneTitle', { name: row.name }),
    description: t('admin.jobs.reindexOneBody'),
    confirmLabel: t('admin.action.reindex'),
  })
  if (!ok) return
  try {
    await enqueueAdminJob({
      name: 'system.reindex',
      payload: { collection_id: row.id },
      dedupe_key: `system.reindex:${row.id}`,
    })
    toasts.success(t('admin.jobs.queued'))
  } catch (error) {
    toasts.error(apiErrorMessage(error, t('common.error.generic')))
  }
}

async function onReindexAll(): Promise<void> {
  const ok = await confirm({
    title: t('admin.jobs.reindexTitle'),
    description: t('admin.jobs.reindexBody'),
    confirmLabel: t('admin.action.reindexAll'),
  })
  if (!ok) return
  try {
    await enqueueAdminJob({ name: 'system.reindex', dedupe_key: 'system.reindex' })
    toasts.success(t('admin.jobs.queued'))
  } catch (error) {
    toasts.error(apiErrorMessage(error, t('common.error.generic')))
  }
}

function openCreate(): void {
  editing.value = null
  form.name = ''
  form.color = ''
  form.type = 'calendar'
  editorOpen.value = true
}

function openEdit(row: AdminCollectionOut): void {
  editing.value = row
  form.name = row.name
  form.color = row.color ?? ''
  form.type = row.type
  editorOpen.value = true
}

const saveMutation = useMutation({
  mutationFn: async () => {
    const name = form.name.trim()
    const color = form.color.trim() || null
    if (editing.value) {
      const id = editing.value.id
      if (editing.value.type === 'calendar') await patchOwnedCalendar(id, { name, color })
      else await patchOwnedAddressbook(id, { name, color })
      return
    }
    if (form.type === 'addressbook') await createOwnedAddressbook({ name, color })
    else await createOwnedCalendar({ name, color })
  },
  onSuccess: () => {
    toasts.success(editing.value ? t('admin.dav.saved') : t('admin.dav.created'))
    editorOpen.value = false
    invalidate()
  },
  onError: (error) => toasts.error(apiErrorMessage(error, t('common.error.generic'))),
})

const saving = computed(() => saveMutation.isPending.value)

async function onDelete(row: AdminCollectionOut): Promise<void> {
  const generated = row.source_type === 'generated'
  const ok = await confirm({
    title: t('admin.dav.deleteTitle', { name: row.name }),
    description: t(generated ? 'admin.dav.deleteGeneratedBody' : 'admin.dav.deleteBody'),
    confirmLabel: t('admin.action.delete'),
    destructive: true,
  })
  if (!ok) return
  try {
    if (generated) await deleteAdminCollection(row.id, { force: true })
    else await deleteAdminCollection(row.id)
    toasts.success(t('admin.dav.deleted'))
    invalidate()
  } catch (error) {
    toasts.error(apiErrorMessage(error, t('common.error.generic')))
  }
}

async function onRestore(row: AdminCollectionOut): Promise<void> {
  const ok = await confirm({
    title: t('admin.dav.restoreTitle', { name: row.name }),
    description: t('admin.dav.restoreBody'),
    confirmLabel: t('common.action.restore'),
  })
  if (!ok) return
  try {
    await restoreAdminCollection(row.id)
    toasts.success(t('admin.dav.restored'))
    invalidate()
  } catch (error) {
    toasts.error(apiErrorMessage(error, t('common.error.generic')))
  }
}
</script>

<template>
  <div>
    <div class="mb-3 flex flex-wrap items-center justify-between gap-3">
      <label class="inline-flex items-center gap-2 text-sm">
        <Checkbox :model-value="includeDeleted" @update:model-value="includeDeleted = $event === true" />
        {{ t('admin.dav.includeDeleted') }}
      </label>
      <div class="flex gap-2">
        <Button type="button" size="sm" variant="outline" @click="onReindexAll">
          {{ t('admin.action.reindexAll') }}
        </Button>
        <Button type="button" size="sm" @click="openCreate">{{ t('admin.action.createCalendar') }}</Button>
      </div>
    </div>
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
        :empty-description="t('admin.dav.empty')"
        :empty-action-label="t('admin.action.createCalendar')"
        @load-more="listQuery.fetchNextPage()"
        @empty-action="openCreate"
      />
    </RefreshingFrame>
    <Dialog v-model:open="editorOpen">
      <DialogContent class="z-overlay sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>
            {{ editing ? t('admin.dav.editTitle', { name: editing.name }) : t('admin.dav.createTitle') }}
          </DialogTitle>
          <DialogDescription>{{ t('admin.dav.title') }}</DialogDescription>
        </DialogHeader>
        <div class="flex flex-col gap-3">
          <div v-if="!editing" class="flex flex-col gap-1">
            <Label>{{ t('admin.dav.kind') }}</Label>
            <Select :model-value="form.type" @update:model-value="form.type = String($event ?? 'calendar')">
              <SelectTrigger class="w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="calendar">{{ t('admin.dav.calendar') }}</SelectItem>
                <SelectItem value="addressbook">{{ t('admin.dav.addressbook') }}</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div class="flex flex-col gap-1">
            <Label for="collection-name">{{ t('admin.common.name') }}</Label>
            <Input id="collection-name" v-model="form.name" />
          </div>
          <div class="flex flex-col gap-1">
            <Label for="collection-color">{{ t('admin.dav.color') }}</Label>
            <Input id="collection-color" v-model="form.color" />
          </div>
        </div>
        <DialogFooter>
          <Button type="button" variant="outline" @click="editorOpen = false">{{ t('common.action.cancel') }}</Button>
          <Button type="button" :disabled="saving" @click="saveMutation.mutate()">
            {{ t('common.action.save') }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  </div>
</template>
