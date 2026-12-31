<script setup lang="ts">
import { computed, h, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useInfiniteQuery } from '@tanstack/vue-query'
import { useRoute, useRouter } from 'vue-router'

import {
  fetchAdminDavRequests,
  type AdminDavRequestsQuery,
  type DavRequestLogOut,
} from '@/api/admin'
import { cursorPagination, flattenPages } from '@/api/client'
import { apiErrorMessage } from '@/components/admin/errors'
import { formatDateTime, formatDurationMs, formatUnknown } from '@/components/admin/format'
import {
  davRequestLogListKey,
  davRequestLogRangeInvalid,
  davStatusClass,
  datetimeLocalToIso,
  isDavDebugForbidden,
  isoToDatetimeLocal,
  parseDavRequestLogQuery,
  serializeDavRequestLogQuery,
  type DavRequestLogFilters,
} from '@/components/admin/debug'
import DavRequestBody from '@/components/admin/DavRequestBody.vue'
import type { DataTableColumnDef } from '@/components/common/dataTable'
import DataTable from '@/components/common/DataTable.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import RefreshingFrame from '@/components/common/RefreshingFrame.vue'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

const props = defineProps<{
  enabled: boolean
}>()

const emit = defineEmits<{
  debugOff: []
}>()

const { t, locale } = useI18n()
const route = useRoute()
const router = useRouter()

const filters = computed(() => parseDavRequestLogQuery(route.query))
const rangeInvalid = computed(() => davRequestLogRangeInvalid(filters.value))

const listEnabled = computed(() => props.enabled && !rangeInvalid.value)

const query = computed<AdminDavRequestsQuery>(() => {
  const next: AdminDavRequestsQuery = {}
  const current = filters.value
  if (current.user_id != null) next.user_id = current.user_id
  if (current.method) next.method = current.method
  if (current.status_code != null) next.status_code = current.status_code
  if (current.path) next.path = current.path
  if (current.since) next.since = current.since
  if (current.until) next.until = current.until
  return next
})

const logQuery = useInfiniteQuery({
  queryKey: computed(() => davRequestLogListKey(filters.value)),
  queryFn: ({ pageParam, signal }) =>
    fetchAdminDavRequests({ ...query.value, cursor: pageParam }, signal),
  ...cursorPagination<DavRequestLogOut>(),
  enabled: listEnabled,
})

watch(
  () => logQuery.error.value,
  (error) => {
    if (isDavDebugForbidden(error)) emit('debugOff')
  },
  { immediate: true },
)

const rows = computed(() => flattenPages(logQuery.data.value?.pages))
const forbidden = computed(() => isDavDebugForbidden(logQuery.error.value))
const listError = computed(() => logQuery.isError.value && !forbidden.value)
const listPending = computed(() => logQuery.isPending.value)
const listFetching = computed(() => logQuery.isFetching.value)
const listHasMore = computed(() => Boolean(logQuery.hasNextPage.value))
const listLoadingMore = computed(() => logQuery.isFetchingNextPage.value)

/** 详情只活在这个 ref 里；关掉面板即丢掉正文。 */
const selected = ref<DavRequestLogOut | null>(null)

function replaceFilters(patch: Partial<DavRequestLogFilters>): void {
  const next = serializeDavRequestLogQuery({ ...filters.value, ...patch })
  void router.replace({ query: next })
}

function onTextFilter(key: 'method' | 'path', raw: string | number): void {
  const value = String(raw).trim()
  replaceFilters({ [key]: value || undefined })
}

function onIntFilter(key: 'user_id' | 'status_code', raw: string | number): void {
  const text = String(raw).trim()
  if (text === '') {
    replaceFilters({ [key]: undefined })
    return
  }
  const n = Number(text)
  if (!Number.isInteger(n)) return
  replaceFilters({ [key]: n })
}

function onTimeFilter(key: 'since' | 'until', raw: string | number): void {
  replaceFilters({ [key]: datetimeLocalToIso(String(raw)) })
}

function closeDetail(open: boolean): void {
  if (!open) selected.value = null
}

const columns = computed<DataTableColumnDef<DavRequestLogOut>[]>(() => [
  { accessorKey: 'method', header: t('admin.debug.method') },
  {
    accessorKey: 'path',
    header: t('admin.debug.path'),
    cell: ({ row }) =>
      h('span', { class: 'block max-w-72 truncate', title: row.original.path }, row.original.path),
  },
  {
    accessorKey: 'depth',
    header: t('admin.debug.depth'),
    cell: ({ row }) => formatUnknown(row.original.depth, '—'),
  },
  {
    accessorKey: 'status_code',
    header: t('admin.debug.status'),
    meta: { tabular: true },
    cell: ({ row }) =>
      h(
        'span',
        { class: `${davStatusClass(row.original.status_code)} tabular-nums` },
        String(row.original.status_code),
      ),
  },
  {
    accessorKey: 'duration_ms',
    header: t('admin.debug.duration'),
    meta: { tabular: true },
    cell: ({ row }) => formatDurationMs(row.original.duration_ms, locale.value),
  },
  {
    accessorKey: 'user_agent',
    header: t('admin.debug.userAgent'),
    cell: ({ row }) =>
      h(
        'span',
        { class: 'block max-w-56 truncate', title: row.original.user_agent ?? undefined },
        formatUnknown(row.original.user_agent, t('admin.common.unknown')),
      ),
  },
  {
    accessorKey: 'created_at',
    header: t('admin.common.time'),
    meta: { tabular: true },
    cell: ({ row }) => formatDateTime(row.original.created_at, locale.value),
  },
  {
    id: 'detail',
    cell: ({ row }) =>
      h(
        Button,
        { size: 'sm', variant: 'outline', onClick: () => (selected.value = row.original) },
        () => t('admin.debug.viewDetail'),
      ),
  },
])
</script>

<template>
  <div>
    <h2 class="text-content text-base font-medium">{{ t('admin.debug.logTitle') }}</h2>
    <div class="mt-3 mb-3 flex flex-wrap gap-3">
      <div class="flex flex-col gap-1">
        <Label for="dav-log-method">{{ t('admin.debug.method') }}</Label>
        <Input
          id="dav-log-method"
          :model-value="filters.method ?? ''"
          class="w-32"
          @update:model-value="onTextFilter('method', $event)"
        />
      </div>
      <div class="flex flex-col gap-1">
        <Label for="dav-log-path">{{ t('admin.debug.path') }}</Label>
        <Input
          id="dav-log-path"
          :model-value="filters.path ?? ''"
          class="w-56"
          @update:model-value="onTextFilter('path', $event)"
        />
      </div>
      <div class="flex flex-col gap-1">
        <Label for="dav-log-status">{{ t('admin.debug.status') }}</Label>
        <Input
          id="dav-log-status"
          type="number"
          :model-value="filters.status_code ?? ''"
          class="w-24"
          @update:model-value="onIntFilter('status_code', $event)"
        />
      </div>
      <div class="flex flex-col gap-1">
        <Label for="dav-log-user">{{ t('admin.debug.userId') }}</Label>
        <Input
          id="dav-log-user"
          type="number"
          :model-value="filters.user_id ?? ''"
          class="w-24"
          @update:model-value="onIntFilter('user_id', $event)"
        />
      </div>
      <div class="flex flex-col gap-1">
        <Label for="dav-log-since">{{ t('admin.debug.since') }}</Label>
        <Input
          id="dav-log-since"
          type="datetime-local"
          :model-value="isoToDatetimeLocal(filters.since)"
          @update:model-value="onTimeFilter('since', $event)"
        />
      </div>
      <div class="flex flex-col gap-1">
        <Label for="dav-log-until">{{ t('admin.debug.until') }}</Label>
        <Input
          id="dav-log-until"
          type="datetime-local"
          :model-value="isoToDatetimeLocal(filters.until)"
          @update:model-value="onTimeFilter('until', $event)"
        />
      </div>
    </div>
    <p v-if="rangeInvalid" class="text-danger mb-3 text-xs">
      {{ t('admin.debug.untilAfterSince') }}
    </p>
    <ErrorState
      v-else-if="listError"
      :message="apiErrorMessage(logQuery.error.value, t('common.error.generic'))"
      @retry="logQuery.refetch()"
    />
    <RefreshingFrame v-else-if="!forbidden" :refreshing="listFetching && !listPending">
      <DataTable
        :columns="columns"
        :data="rows"
        :get-row-id="(row) => String(row.id)"
        :has-more="listHasMore"
        :loading-more="listLoadingMore"
        :loading="listPending && listEnabled"
        :empty-description="t('admin.debug.empty')"
        :empty-action-label="t('admin.common.emptyRefresh')"
        @load-more="logQuery.fetchNextPage()"
        @empty-action="logQuery.refetch()"
      />
    </RefreshingFrame>
    <Dialog :open="selected != null" @update:open="closeDetail">
      <DialogContent class="sm:max-w-3xl max-h-[90dvh] overflow-y-auto">
        <DialogHeader v-if="selected">
          <DialogTitle>{{ selected.method }} {{ selected.path }}</DialogTitle>
          <DialogDescription>
            {{ selected.status_code }} · {{ formatDurationMs(selected.duration_ms, locale) }} ·
            {{ formatDateTime(selected.created_at, locale) }}
          </DialogDescription>
        </DialogHeader>
        <template v-if="selected">
          <p class="text-content-muted text-sm">{{ t('admin.debug.privacy') }}</p>
          <DavRequestBody :body="selected.request_body" :label="t('admin.debug.requestBody')" />
          <DavRequestBody :body="selected.response_body" :label="t('admin.debug.responseBody')" />
        </template>
      </DialogContent>
    </Dialog>
  </div>
</template>
