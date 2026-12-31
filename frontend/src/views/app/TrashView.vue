<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useInfiniteQuery, useMutation, useQueryClient } from '@tanstack/vue-query'
import { Search, Trash2 } from '@lucide/vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import { ApiError, cursorPagination, flattenPages } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import { fetchTrash, restoreTrashEntry, type TrashEntryKind, type TrashEntryOut } from '@/api/trash'
import DateRangeFilter from '@/components/common/DateRangeFilter.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import FilterPopover from '@/components/common/FilterPopover.vue'
import MultiSelectFilter, {
  type MultiSelectOption,
} from '@/components/common/MultiSelectFilter.vue'
import ListSkeleton from '@/components/common/ListSkeleton.vue'
import RefreshingFrame from '@/components/common/RefreshingFrame.vue'
import ContentToolbar from '@/components/shell/ContentToolbar.vue'
import { isTrashKind, TRASH_KINDS } from '@/components/trash/kinds'
import TrashList from '@/components/trash/TrashList.vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Spinner } from '@/components/ui/spinner'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { useConfirm } from '@/composables/useConfirm'
import { usePoliteAppend } from '@/composables/usePoliteAppend'
import { useToast } from '@/composables/useToast'

import { invalidRange, useDateRange, validDay, type DateRange } from '@/composables/useDateRange'
import { readOnly } from '@/lib/offlineAccess'

type TrashFilters = {
  types: TrashEntryKind[]
  q: string
  range: DateRange
  order: 'desc' | 'asc'
}

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const queryClient = useQueryClient()
const toasts = useToast()
const { confirm } = useConfirm()

function values(value: unknown): string[] {
  if (typeof value === 'string') return value ? [value] : []
  if (!Array.isArray(value)) return []
  return value.filter((item): item is string => typeof item === 'string' && item.length > 0)
}

function first(value: unknown): string {
  return values(value)[0] ?? ''
}

const filters = computed<TrashFilters>(() => {
  const legacyType = first(route.query.type)
  const rawTypes = values(route.query.types)
  const types = (rawTypes.length > 0 ? rawTypes : legacyType ? [legacyType] : []).filter(
    isTrashKind,
  )
  const from = validDay(first(route.query.deleted_after))
  const to = validDay(first(route.query.deleted_before))
  const rawOrder = first(route.query.order)
  return {
    types: [...new Set(types)],
    q: first(route.query.q).trim(),
    range: {
      mode:
        from || to || route.query.range === 'custom'
          ? 'custom'
          : route.query.range === 'all'
            ? 'all'
            : 'week',
      from,
      to,
    },
    order: rawOrder === 'asc' ? 'asc' : 'desc',
  }
})

const typeOptions = computed<MultiSelectOption<TrashEntryKind>[]>(() =>
  TRASH_KINDS.map((value) => ({ value, label: t(`app.trash.kind.${value}`) })),
)
const filtersOpen = ref(false)
const draft = ref<TrashFilters>({ ...filters.value, types: [...filters.value.types] })

watch(filtersOpen, (open) => {
  if (open) draft.value = { ...filters.value, types: [...filters.value.types] }
})

const hasFilterCriteria = computed(
  () =>
    filters.value.types.length > 0 || filters.value.q !== '' || filters.value.range.mode !== 'all',
)
const hasFilters = computed(
  () => filters.value.q !== '' || filters.value.types.length > 0 || filters.value.order !== 'desc',
)

function applyFilters(next: TrashFilters): void {
  void router.replace({
    query: {
      ...route.query,
      type: undefined,
      types: next.types.length > 0 ? next.types : undefined,
      q: next.q.trim() || undefined,
      range: next.range.mode === 'week' ? undefined : next.range.mode,
      deleted_after: next.range.from || undefined,
      deleted_before: next.range.to || undefined,
      order: next.order === 'desc' ? undefined : next.order,
    },
  })
}

function clearFilters(): void {
  draft.value = { types: [], q: '', range: { mode: 'all', from: '', to: '' }, order: 'desc' }
  applyFilters(draft.value)
}

function applyDraft(): void {
  applyFilters({ ...draft.value, types: [...draft.value.types] })
}

function cancelDraft(): void {
  draft.value = { ...filters.value, types: [...filters.value.types] }
}

const { days, zone } = useDateRange(() => filters.value.range)
const params = computed(() => ({
  types: filters.value.types.length ? filters.value.types : undefined,
  q: filters.value.q || undefined,
  deleted_after: days.value.from || undefined,
  deleted_before: days.value.to || undefined,
  order: filters.value.order,
}))

const listQuery = useInfiniteQuery({
  queryKey: computed(() => queryKeys.trash.list({ ...params.value, zone: zone.value })),
  queryFn: ({ pageParam, signal }) => fetchTrash({ ...params.value, cursor: pageParam }, signal),
  enabled: computed(() => !invalidRange(filters.value.range)),
  gcTime: 0,
  ...cursorPagination<TrashEntryOut>(),
})

const items = computed(() => {
  const rows = flattenPages(listQuery.data.value?.pages)
  return [...new Map(rows.map((row) => [row.id, row])).values()]
})
const errorMessage = computed(() => {
  if (!listQuery.isError.value) return null
  const err = listQuery.error.value
  return err instanceof ApiError ? err.message : t('common.error.generic')
})
const pending = computed(() => listQuery.isPending.value && items.value.length === 0)
const refreshing = computed(() => listQuery.isFetching.value && items.value.length > 0)
const hasMore = computed(() => Boolean(listQuery.hasNextPage.value))
const loadingMore = computed(() => listQuery.isFetchingNextPage.value)
const appendMessage = usePoliteAppend(() => items.value.length, loadingMore)

const restoreMutation = useMutation({
  mutationFn: (entry: TrashEntryOut) => restoreTrashEntry(entry.type, entry.id),
  onSuccess: async () => {
    toasts.success(t('app.trash.restored'))
    await queryClient.invalidateQueries({ queryKey: queryKeys.trash.all })
    await queryClient.invalidateQueries({ queryKey: queryKeys.events.all })
    await queryClient.invalidateQueries({ queryKey: queryKeys.tasks.all })
    await queryClient.invalidateQueries({ queryKey: queryKeys.contacts.all })
  },
  onError: (error) => {
    if (error instanceof ApiError && error.isConflict) {
      void queryClient.invalidateQueries({ queryKey: queryKeys.trash.all })
      return
    }
    toasts.error(error instanceof ApiError ? error.message : t('common.error.generic'))
  },
})

async function onRestore(entry: TrashEntryOut): Promise<void> {
  if (readOnly.value || restoreMutation.isPending.value) return
  const title = entry.title?.trim() || t('app.trash.untitled')
  const ok = await confirm({
    title: t('app.trash.restoreTitle', { title }),
    description: t('app.trash.restoreBody'),
    confirmLabel: t('common.action.restore'),
    destructive: false,
  })
  if (ok && !readOnly.value) restoreMutation.mutate(entry)
}
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col">
    <ContentToolbar class="overflow-visible">
      <FilterPopover
        v-model:open="filtersOpen"
        :title="t('app.trash.filterTitle')"
        :active="hasFilters"
        :apply-disabled="invalidRange(draft.range)"
        can-clear
        @apply="applyDraft"
        @cancel="cancelDraft"
        @clear="clearFilters"
      >
        <template #trigger>
          <Button type="button" size="sm" :variant="hasFilters ? 'secondary' : 'outline'">
            <Search />
            {{ t('app.trash.filterTitle') }}
          </Button>
        </template>
        <div class="grid gap-3 pb-3">
          <label class="grid gap-1.5 text-sm">
            <span>{{ t('app.filters.text') }}</span>
            <Input v-model="draft.q" type="search" :placeholder="t('app.search.placeholder')" />
          </label>
          <MultiSelectFilter
            v-model="draft.types"
            :options="typeOptions"
            :label="t('app.trash.typeFilter')"
            :all-label="t('app.trash.allTypes')"
          />
          <DateRangeFilter v-model="draft.range" />
          <label class="grid gap-1.5 text-sm">
            <span>{{ t('app.filters.sort') }}</span>
            <Select v-model="draft.order">
              <SelectTrigger><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="desc">{{ t('app.filters.newest') }}</SelectItem>
                <SelectItem value="asc">{{ t('app.filters.oldest') }}</SelectItem>
              </SelectContent>
            </Select>
          </label>
        </div>
      </FilterPopover>
      <span class="text-content-muted text-sm">{{
        t('app.filters.range.' + filters.range.mode)
      }}</span>
    </ContentToolbar>

    <div class="min-h-0 flex-1 overflow-y-auto">
      <p v-if="invalidRange(filters.range)" role="alert" class="text-danger p-4">
        {{ t('app.filters.range.invalid') }}
      </p>
      <ListSkeleton v-else-if="pending" />
      <ErrorState
        v-else-if="errorMessage && items.length === 0"
        :message="errorMessage"
        @retry="listQuery.refetch()"
      />
      <RefreshingFrame v-else :refreshing="refreshing">
        <EmptyState
          v-if="items.length === 0 && hasFilterCriteria"
          :description="t('app.trash.noFilteredResults')"
          :action-label="t('app.filters.clearAll')"
          :icon="Trash2"
          @action="clearFilters"
        />
        <EmptyState
          v-else-if="items.length === 0"
          :description="t('app.trash.empty')"
          :action-label="t('app.trash.emptyAction')"
          :icon="Trash2"
          :action-to="{ name: 'app-overview' }"
        />
        <div v-else>
          <p class="sr-only" aria-live="polite">{{ appendMessage }}</p>
          <TrashList
            :items="items"
            :restoring="restoreMutation.isPending.value"
            @restore="onRestore"
          />
          <div v-if="hasMore" class="flex justify-center py-4">
            <Button
              type="button"
              variant="outline"
              :disabled="refreshing"
              :aria-busy="loadingMore"
              @click="() => listQuery.fetchNextPage({ cancelRefetch: false })"
            >
              <Spinner v-if="loadingMore" class="size-4" />
              {{ t('common.action.loadMore') }}
            </Button>
          </div>
        </div>
      </RefreshingFrame>
    </div>
  </div>
</template>
