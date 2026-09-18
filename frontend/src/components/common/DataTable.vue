<script setup lang="ts" generic="TData extends Record<string, any>">
import { computed, toRef } from 'vue'
import { FlexRender, useTable } from '@tanstack/vue-table'
import { MoreHorizontal } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import EmptyState from '@/components/common/EmptyState.vue'
import TableSkeleton from '@/components/common/TableSkeleton.vue'
import {
  dataTableFeatures,
  type DataTableColumnDef,
  type DataTableRowAction,
} from '@/components/common/dataTable'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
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

const props = defineProps<{
  columns: DataTableColumnDef<TData>[]
  data: TData[]
  getRowId?: (row: TData, index: number) => string
  getRowActions?: (row: TData) => DataTableRowAction[]
  hasMore?: boolean
  loadingMore?: boolean
  loading?: boolean
  emptyDescription: string
  emptyActionLabel: string
  emptyKbd?: string
}>()

const emit = defineEmits<{
  'load-more': []
  emptyAction: []
}>()

const { t } = useI18n()

const table = useTable({
  features: dataTableFeatures,
  columns: toRef(() => props.columns),
  data: toRef(() => props.data),
  getRowId: props.getRowId,
})

const headerGroups = computed(() => {
  void props.data
  void props.columns
  return table.getHeaderGroups()
})

const rows = computed(() => {
  void props.data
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
  <div v-else class="flex min-w-0 flex-col">
    <p class="sr-only" aria-live="polite">{{ appendMessage }}</p>
    <Table class="text-xs">
      <TableHeader class="bg-surface-sunken sticky top-0 z-sticky">
        <TableRow v-for="headerGroup in headerGroups" :key="headerGroup.id" class="h-10 hover:bg-transparent">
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
    <div v-if="hasMore" class="flex justify-center py-4">
      <Button
        type="button"
        variant="outline"
        size="sm"
        :disabled="loadingMore"
        :aria-busy="loadingMore"
        @click="emit('load-more')"
      >
        {{ t('common.action.loadMore') }}
      </Button>
    </div>
  </div>
</template>
