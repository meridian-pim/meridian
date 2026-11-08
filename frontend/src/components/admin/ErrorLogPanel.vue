<script setup lang="ts">
import { computed, h, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useInfiniteQuery } from '@tanstack/vue-query'

import {
  fetchAdminErrorLogs,
  type AdminErrorLogsQuery,
  type ErrorLogLevel,
  type ErrorLogOut,
  type ErrorLogSource,
} from '@/api/admin'
import { cursorPagination, flattenPages } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import CopyButton from '@/components/admin/CopyButton.vue'
import { datetimeLocalToIso, isoToDatetimeLocal } from '@/components/admin/debug'
import { apiErrorMessage } from '@/components/admin/errors'
import { formatDateTime, formatUnknown } from '@/components/admin/format'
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
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'

const LEVELS: ErrorLogLevel[] = ['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL']
const SOURCES: ErrorLogSource[] = ['system', 'plugin']

const { t, locale } = useI18n()

const levelFilter = ref('all')
const sourceFilter = ref('all')
const pluginId = ref('')
const since = ref<string | undefined>(initialSince())
const until = ref<string | undefined>()
const q = ref('')

const selected = ref<ErrorLogOut | null>(null)

function initialSince(): string {
  const date = new Date()
  date.setDate(date.getDate() - 2)
  return date.toISOString()
}

const rangeInvalid = computed(() => {
  if (!since.value || !until.value) return false
  const a = Date.parse(since.value)
  const b = Date.parse(until.value)
  if (Number.isNaN(a) || Number.isNaN(b)) return false
  return b <= a
})

const filters = computed<AdminErrorLogsQuery>(() => {
  const query: AdminErrorLogsQuery = {}
  if (levelFilter.value !== 'all') query.level = levelFilter.value as ErrorLogLevel
  if (sourceFilter.value !== 'all') query.source = sourceFilter.value as ErrorLogSource
  const plugin = pluginId.value.trim()
  if (plugin) query.plugin_id = plugin
  if (since.value) query.since = since.value
  if (until.value) query.until = until.value
  const search = q.value.trim()
  if (search) query.q = search
  return query
})

const listEnabled = computed(() => !rangeInvalid.value)

const listQuery = useInfiniteQuery({
  queryKey: computed(() => queryKeys.admin.errorLogs.list({ ...filters.value })),
  queryFn: ({ pageParam, signal }) =>
    fetchAdminErrorLogs({ ...filters.value, cursor: pageParam }, signal),
  ...cursorPagination<ErrorLogOut>(),
  enabled: listEnabled,
})

const rows = computed(() => flattenPages(listQuery.data.value?.pages))
const listPending = computed(() => listQuery.isPending.value)
const listError = computed(() => listQuery.isError.value)
const listFetching = computed(() => listQuery.isFetching.value)
const listHasMore = computed(() => Boolean(listQuery.hasNextPage.value))
const listLoadingMore = computed(() => listQuery.isFetchingNextPage.value)

function onTimeFilter(key: 'since' | 'until', raw: string | number): void {
  const iso = datetimeLocalToIso(String(raw))
  if (key === 'since') since.value = iso
  else until.value = iso
}

function closeDetail(open: boolean): void {
  if (!open) selected.value = null
}

function formatJson(value: unknown): string {
  return JSON.stringify(value, null, 2)
}

function levelClass(level: ErrorLogLevel): string {
  if (level === 'CRITICAL' || level === 'ERROR') return 'text-danger'
  if (level === 'WARNING') return 'text-warning'
  return 'text-content-muted'
}

const columns = computed<DataTableColumnDef<ErrorLogOut>[]>(() => [
  {
    accessorKey: 'created_at',
    header: t('admin.common.time'),
    meta: { tabular: true },
    cell: ({ row }) => formatDateTime(row.original.created_at, locale.value),
  },
  {
    accessorKey: 'level',
    header: t('admin.logs.level'),
    cell: ({ row }) => h('span', { class: levelClass(row.original.level) }, row.original.level),
  },
  {
    accessorKey: 'source',
    header: t('admin.common.source'),
    cell: ({ row }) => t(`admin.logs.sourceValue.${row.original.source}`),
  },
  {
    accessorKey: 'plugin_id',
    header: t('admin.logs.pluginId'),
    cell: ({ row }) => formatUnknown(row.original.plugin_id, '—'),
  },
  {
    accessorKey: 'logger_name',
    header: t('admin.logs.logger'),
    cell: ({ row }) =>
      h(
        'span',
        { class: 'block max-w-40 truncate font-mono text-xs', title: row.original.logger_name },
        row.original.logger_name,
      ),
  },
  {
    accessorKey: 'event',
    header: t('admin.logs.event'),
    cell: ({ row }) =>
      h(
        'span',
        { class: 'block max-w-40 truncate', title: row.original.event },
        row.original.event,
      ),
  },
  {
    accessorKey: 'message',
    header: t('admin.logs.message'),
    cell: ({ row }) =>
      h(
        'span',
        { class: 'block max-w-72 truncate', title: row.original.message },
        row.original.message,
      ),
  },
  {
    id: 'detail',
    cell: ({ row }) =>
      h(Button, { size: 'xs', onClick: () => (selected.value = row.original) }, () =>
        t('admin.logs.viewDetail'),
      ),
  },
])
</script>

<template>
  <div>
    <div class="mb-3 flex flex-wrap gap-3">
      <div class="flex flex-col gap-1">
        <Label for="error-log-level">{{ t('admin.logs.level') }}</Label>
        <Select
          :model-value="levelFilter"
          @update:model-value="levelFilter = String($event ?? 'all')"
        >
          <SelectTrigger id="error-log-level" class="w-36">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">{{ t('admin.logs.allLevels') }}</SelectItem>
            <SelectItem v-for="item in LEVELS" :key="item" :value="item">{{ item }}</SelectItem>
          </SelectContent>
        </Select>
      </div>
      <div class="flex flex-col gap-1">
        <Label for="error-log-source">{{ t('admin.common.source') }}</Label>
        <Select
          :model-value="sourceFilter"
          @update:model-value="sourceFilter = String($event ?? 'all')"
        >
          <SelectTrigger id="error-log-source" class="w-36">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">{{ t('admin.logs.allSources') }}</SelectItem>
            <SelectItem v-for="item in SOURCES" :key="item" :value="item">
              {{ t(`admin.logs.sourceValue.${item}`) }}
            </SelectItem>
          </SelectContent>
        </Select>
      </div>
      <div class="flex flex-col gap-1">
        <Label for="error-log-plugin">{{ t('admin.logs.pluginId') }}</Label>
        <Input
          id="error-log-plugin"
          :model-value="pluginId"
          class="w-40"
          @update:model-value="pluginId = String($event)"
        />
      </div>
      <div class="flex flex-col gap-1">
        <Label for="error-log-since">{{ t('admin.logs.since') }}</Label>
        <Input
          id="error-log-since"
          type="datetime-local"
          :model-value="isoToDatetimeLocal(since)"
          @update:model-value="onTimeFilter('since', $event)"
        />
      </div>
      <div class="flex flex-col gap-1">
        <Label for="error-log-until">{{ t('admin.logs.until') }}</Label>
        <Input
          id="error-log-until"
          type="datetime-local"
          :model-value="isoToDatetimeLocal(until)"
          @update:model-value="onTimeFilter('until', $event)"
        />
      </div>
      <div class="flex flex-col gap-1">
        <Label for="error-log-q">{{ t('admin.logs.search') }}</Label>
        <Input
          id="error-log-q"
          :model-value="q"
          class="w-56"
          :placeholder="t('admin.logs.searchPlaceholder')"
          @update:model-value="q = String($event)"
        />
      </div>
    </div>
    <p v-if="rangeInvalid" class="text-danger mb-3 text-xs">
      {{ t('admin.logs.untilAfterSince') }}
    </p>
    <ErrorState
      v-else-if="listError"
      :message="apiErrorMessage(listQuery.error.value, t('common.error.generic'))"
      @retry="listQuery.refetch()"
    />
    <RefreshingFrame v-else :refreshing="listFetching && !listPending">
      <DataTable
        :columns="columns"
        :data="rows"
        :searchable="false"
        :get-row-id="(row) => String(row.id)"
        :has-more="listHasMore"
        :loading-more="listLoadingMore"
        :loading="listPending && listEnabled"
        :empty-description="t('admin.logs.empty')"
        :empty-action-label="t('admin.common.emptyRefresh')"
        @load-more="listQuery.fetchNextPage()"
        @empty-action="listQuery.refetch()"
      />
    </RefreshingFrame>
    <Dialog :open="selected != null" @update:open="closeDetail">
      <DialogContent class="sm:max-w-3xl max-h-[90dvh] overflow-y-auto">
        <DialogHeader v-if="selected">
          <DialogTitle> {{ selected.level }} · {{ selected.event }} </DialogTitle>
          <DialogDescription>
            {{ formatDateTime(selected.created_at, locale) }} ·
            {{ t(`admin.logs.sourceValue.${selected.source}`) }}
            <template v-if="selected.plugin_id"> · {{ selected.plugin_id }}</template>
          </DialogDescription>
        </DialogHeader>
        <template v-if="selected">
          <section class="flex min-h-0 flex-col gap-2">
            <div class="flex items-center justify-between gap-2">
              <h3 class="text-content text-sm font-medium">{{ t('admin.logs.message') }}</h3>
              <CopyButton :value="selected.message" :label="t('admin.action.copy')" />
            </div>
            <pre
              class="bg-surface-sunken text-content max-h-80 overflow-auto rounded-md p-3 font-mono text-xs whitespace-pre-wrap break-all"
              >{{ selected.message }}</pre>
          </section>
          <section class="mt-4 flex min-h-0 flex-col gap-2">
            <div class="flex items-center justify-between gap-2">
              <h3 class="text-content text-sm font-medium">{{ t('admin.logs.fields') }}</h3>
              <CopyButton :value="formatJson(selected.fields)" :label="t('admin.action.copy')" />
            </div>
            <pre
              class="bg-surface-sunken text-content max-h-80 overflow-auto rounded-md p-3 font-mono text-xs whitespace-pre-wrap break-all"
              >{{ formatJson(selected.fields) }}</pre>
          </section>
          <dl class="text-content-muted mt-4 grid gap-1 text-xs sm:grid-cols-2">
            <div>
              <dt class="inline">{{ t('admin.logs.logger') }}:</dt>
              <dd class="ml-1 inline font-mono">{{ selected.logger_name }}</dd>
            </div>
            <div>
              <dt class="inline">{{ t('admin.logs.requestId') }}:</dt>
              <dd class="ml-1 inline font-mono">
                {{ formatUnknown(selected.request_id, '—') }}
              </dd>
            </div>
            <div>
              <dt class="inline">{{ t('admin.logs.jobName') }}:</dt>
              <dd class="ml-1 inline font-mono">
                {{ formatUnknown(selected.job_name, '—') }}
              </dd>
            </div>
            <div>
              <dt class="inline">{{ t('admin.logs.runId') }}:</dt>
              <dd class="ml-1 inline font-mono">
                {{ selected.run_id != null ? String(selected.run_id) : '—' }}
              </dd>
            </div>
          </dl>
        </template>
      </DialogContent>
    </Dialog>
  </div>
</template>
