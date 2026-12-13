<script setup lang="ts" generic="TData extends Record<string, any>">
import { computed, ref, toRef, watch } from 'vue'
import { FlexRender, useTable } from '@tanstack/vue-table'
import { ChevronLeft, ChevronRight, MoreHorizontal } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import EmptyState from '@/components/common/EmptyState.vue'
import TableSkeleton from '@/components/common/TableSkeleton.vue'
import {
  dataTableFeatures,
  type DataTableColumnDef,
  type DataTableRowAction,
} from '@/components/common/dataTable'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { cn } from '@/lib/utils'
import { usePoliteAppend } from '@/composables/usePoliteAppend'

const props = withDefaults(
  defineProps<{
    columns: DataTableColumnDef<TData>[]
    data: TData[]
    getRowId?: (row: TData, index: number) => string
    getRowActions?: (row: TData) => DataTableRowAction[]
    searchable?: boolean
    hasMore?: boolean
    loadingMore?: boolean
    loading?: boolean
    emptyDescription: string
    emptyActionLabel?: string
    emptyKbd?: string
  }>(),
  {
    searchable: true,
  },
)

const emit = defineEmits<{
  'load-more': []
  emptyAction: []
}>()

const { t } = useI18n()

const searchText = ref('')
const pageSize = ref(20)
const currentPage = ref(1)
const pageInput = ref('1')
const pendingPage = ref<number | null>(null)
let loadRequested = false
let sawLoading = false
let requestStartLength = 0

function getAccessorValue(row: TData, key: string): unknown {
  return key.split('.').reduce<unknown>((value, part) => {
    if (value == null || typeof value !== 'object') return undefined
    return (value as Record<string, unknown>)[part]
  }, row)
}

const accessorKeys = computed(() =>
  props.columns.flatMap((column) => {
    const key = (column as { accessorKey?: unknown }).accessorKey
    return typeof key === 'string' ? [key] : []
  }),
)

const filteredRows = computed(() => {
  const search = searchText.value.trim().toLocaleLowerCase()
  if (!props.searchable || search === '') return props.data
  return props.data.filter((row) =>
    accessorKeys.value.some((key) => {
      const value = getAccessorValue(row, key)
      return (
        (typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean') &&
        String(value).toLocaleLowerCase().includes(search)
      )
    }),
  )
})

const pageCount = computed(() => Math.ceil(filteredRows.value.length / pageSize.value))
const displayPageCount = computed(() => Math.max(1, pageCount.value))
const visibleRows = computed(() => {
  const start = (currentPage.value - 1) * pageSize.value
  return filteredRows.value.slice(start, start + pageSize.value)
})
const rangeStart = computed(() =>
  filteredRows.value.length === 0 ? 0 : (currentPage.value - 1) * pageSize.value + 1,
)
const rangeEnd = computed(() =>
  Math.min(currentPage.value * pageSize.value, filteredRows.value.length),
)
const canGoNext = computed(() => currentPage.value < pageCount.value || props.hasMore === true)

function resetPage(): void {
  currentPage.value = 1
  pageInput.value = '1'
  pendingPage.value = null
}

function requestPendingPage(): void {
  const target = pendingPage.value
  if (target == null) return

  const requiredRows = target * pageSize.value
  if (filteredRows.value.length >= requiredRows || !props.hasMore) {
    currentPage.value = Math.min(target, displayPageCount.value)
    pageInput.value = String(currentPage.value)
    pendingPage.value = null
    return
  }

  if (!props.loadingMore && !loadRequested) {
    loadRequested = true
    sawLoading = false
    requestStartLength = props.data.length
    emit('load-more')
  }
}

function goToPage(target: number): void {
  if (!Number.isInteger(target) || target < 1) {
    pageInput.value = String(currentPage.value)
    return
  }
  if (target <= pageCount.value || !props.hasMore) {
    currentPage.value = Math.min(target, displayPageCount.value)
    pageInput.value = String(currentPage.value)
    pendingPage.value = null
    return
  }
  pendingPage.value = target
  pageInput.value = String(target)
  requestPendingPage()
}

function nextPage(): void {
  if (currentPage.value < pageCount.value) {
    currentPage.value += 1
    pageInput.value = String(currentPage.value)
    return
  }
  if (props.hasMore) goToPage(currentPage.value + 1)
}

function changePageSize(value: unknown): void {
  const size = Number(value)
  if (![10, 20, 50, 100].includes(size)) return
  pageSize.value = size
  resetPage()
  if (props.hasMore && filteredRows.value.length < size) {
    pendingPage.value = 1
    requestPendingPage()
  }
}

function jumpToPage(): void {
  goToPage(Number(pageInput.value))
}

watch(searchText, resetPage)
watch(
  () => props.data[0],
  () => resetPage(),
)
watch(
  [
    () => props.loadingMore,
    () => props.data.length,
    () => props.hasMore,
    () => filteredRows.value.length,
  ],
  ([loading]) => {
    if (loadRequested && loading) sawLoading = true
    if (loadRequested && sawLoading && !loading) {
      const receivedRows = props.data.length > requestStartLength
      loadRequested = false
      sawLoading = false
      if (!receivedRows) {
        pendingPage.value = null
        pageInput.value = String(currentPage.value)
        return
      }
    }
    requestPendingPage()
  },
)

const table = useTable({
  features: dataTableFeatures,
  columns: toRef(() => props.columns),
  data: toRef(() => visibleRows.value),
  getRowId: props.getRowId,
})

const headerGroups = computed(() => {
  void props.data
  void props.columns
  return table.getHeaderGroups()
})

const rows = computed(() => {
  void visibleRows.value
  return table.getRowModel().rows
})

const empty = computed(() => !props.loading && props.data.length === 0)

const appendMessage = usePoliteAppend(
  () => props.data.length,
  () => props.loadingMore === true,
)

function isTabular(meta: unknown): boolean {
  return Boolean(meta && typeof meta === 'object' && 'tabular' in meta && meta.tabular)
}
</script>

<template>
  <TableSkeleton v-if="loading && data.length === 0" />
  <EmptyState
    v-else-if="empty"
    :description="emptyDescription"
    :action-label="emptyActionLabel"
    :kbd="emptyKbd"
    @action="emit('emptyAction')"
  />
  <div v-else class="flex min-w-0 flex-col gap-3">
    <p class="sr-only" aria-live="polite">{{ appendMessage }}</p>
    <div v-if="searchable" class="flex flex-wrap items-center gap-3">
      <Input
        :model-value="searchText"
        class="w-full sm:max-w-sm"
        :aria-label="t('table.search')"
        :placeholder="t('table.searchPlaceholder')"
        @update:model-value="searchText = String($event)"
      />
      <span class="text-content-muted text-xs tabular-nums">
        {{ t('table.loadedRows', { count: data.length }) }}
      </span>
    </div>

    <div
      v-if="filteredRows.length === 0"
      class="border-border-subtle text-content-muted rounded-md border px-4 py-8 text-center text-sm"
      role="status"
    >
      {{ searchText.trim() ? t('table.noMatches') : emptyDescription }}
    </div>
    <Table v-else class="text-xs">
      <TableHeader class="bg-surface-sunken sticky top-0 z-sticky">
        <TableRow
          v-for="headerGroup in headerGroups"
          :key="headerGroup.id"
          class="h-10 hover:bg-transparent"
        >
          <TableHead
            v-for="header in headerGroup.headers"
            :key="header.id"
            :class="isTabular(header.column.columnDef.meta) && 'tabular-nums'"
          >
            <FlexRender v-if="!header.isPlaceholder" :header="header" />
          </TableHead>
          <TableHead v-if="getRowActions" class="w-10">
            <span class="sr-only">{{ t('table.actions') }}</span>
          </TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        <TableRow v-for="row in rows" :key="row.id" class="h-10">
          <TableCell
            v-for="cell in row.getAllCells()"
            :key="cell.id"
            :class="cn('text-xs', isTabular(cell.column.columnDef.meta) && 'tabular-nums')"
          >
            <FlexRender :cell="cell" />
          </TableCell>
          <TableCell v-if="getRowActions" class="w-10">
            <DropdownMenu v-if="getRowActions(row.original).length > 0">
              <DropdownMenuTrigger as-child>
                <Button
                  variant="ghost"
                  size="icon"
                  class="size-8"
                  :aria-label="t('table.openActions')"
                >
                  <MoreHorizontal class="size-4" />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                <DropdownMenuItem
                  v-for="action in getRowActions(row.original)"
                  :key="action.id"
                  :disabled="action.disabled"
                  :variant="action.destructive ? 'destructive' : 'default'"
                  @select="action.onSelect"
                >
                  {{ action.label }}
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </TableCell>
        </TableRow>
      </TableBody>
    </Table>

    <div
      class="border-border-subtle flex flex-wrap items-center justify-between gap-3 border-t pt-3"
    >
      <div class="flex flex-wrap items-center gap-3 text-xs">
        <label class="flex items-center gap-2">
          <span>{{ t('table.pageSize') }}</span>
          <Select :model-value="String(pageSize)" @update:model-value="changePageSize">
            <SelectTrigger class="h-8 w-20" :aria-label="t('table.pageSize')">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem v-for="size in [10, 20, 50, 100]" :key="size" :value="String(size)">
                {{ size }}
              </SelectItem>
            </SelectContent>
          </Select>
        </label>
        <span class="text-content-muted tabular-nums">
          {{ t('table.pageSummary', { start: rangeStart, end: rangeEnd, loaded: data.length }) }}
        </span>
      </div>

      <div class="flex items-center gap-2">
        <Button
          type="button"
          variant="outline"
          size="sm"
          :disabled="currentPage <= 1"
          :aria-label="t('table.previousPage')"
          @click="goToPage(currentPage - 1)"
        >
          <ChevronLeft class="size-4" />
        </Button>
        <span class="text-content-muted text-xs tabular-nums">
          {{ t('table.pageOf', { page: currentPage, count: displayPageCount })
          }}{{ hasMore ? '+' : '' }}
        </span>
        <Input
          :model-value="pageInput"
          class="h-8 w-16 text-center tabular-nums"
          type="number"
          min="1"
          :aria-label="t('table.jumpToPage')"
          @update:model-value="pageInput = String($event)"
          @keydown.enter="jumpToPage"
        />
        <Button type="button" variant="outline" size="sm" @click="jumpToPage">
          {{ t('table.jump') }}
        </Button>
        <Button
          type="button"
          variant="outline"
          size="sm"
          :disabled="!canGoNext || loadingMore"
          :aria-busy="loadingMore"
          :aria-label="t('table.nextPage')"
          @click="nextPage"
        >
          <ChevronRight class="size-4" />
        </Button>
        <Button
          v-if="hasMore"
          type="button"
          variant="ghost"
          size="sm"
          :disabled="loadingMore"
          :aria-busy="loadingMore"
          @click="emit('load-more')"
        >
          {{ t('common.action.loadMore') }}
        </Button>
      </div>
    </div>
  </div>
</template>
