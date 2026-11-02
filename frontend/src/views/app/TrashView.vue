<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  keepPreviousData,
  useInfiniteQuery,
  useMutation,
  useQueryClient,
} from '@tanstack/vue-query'
import { Search, Trash2 } from '@lucide/vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import { ApiError, cursorPagination, flattenPages } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import { fetchTrash, restoreTrashEntry, type TrashEntryKind, type TrashEntryOut } from '@/api/trash'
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

type TrashFilters = {
  types: TrashEntryKind[]
  q: string
  deletedAfter: string
  deletedBefore: string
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
  const rawOrder = first(route.query.order)
  return {
    types: [...new Set(types)],
    q: first(route.query.q).trim(),
    deletedAfter: /^\d{4}-\d{2}-\d{2}$/.test(first(route.query.deleted_after))
      ? first(route.query.deleted_after)
      : '',
    deletedBefore: /^\d{4}-\d{2}-\d{2}$/.test(first(route.query.deleted_before))
      ? first(route.query.deleted_before)
      : '',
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
    filters.value.types.length > 0 ||
    filters.value.q !== '' ||
    filters.value.deletedAfter !== '' ||
    filters.value.deletedBefore !== '',
)
const hasFilters = computed(() => hasFilterCriteria.value || filters.value.order !== 'desc')

function applyFilters(next: TrashFilters): void {
  void router.replace({
    query: {
      ...route.query,
      type: undefined,
      types: next.types.length > 0 ? next.types : undefined,
      q: next.q.trim() || undefined,
      deleted_after: next.deletedAfter || undefined,
      deleted_before: next.deletedBefore || undefined,
      order: next.order === 'desc' ? undefined : next.order,
    },
  })
}

function clearFilters(): void {
  draft.value = { types: [], q: '', deletedAfter: '', deletedBefore: '', order: 'desc' }
  applyFilters(draft.value)
}

function applyDraft(): void {
  applyFilters({ ...draft.value, types: [...draft.value.types] })
}

function cancelDraft(): void {
  draft.value = { ...filters.value, types: [...filters.value.types] }
}

const listKey = computed(() => queryKeys.trash.list(filters.value))

const listQuery = useInfiniteQuery({
  queryKey: listKey,
  queryFn: ({ pageParam, signal }) =>
    fetchTrash(
      {
        ...(filters.value.types.length > 0 ? { types: filters.value.types } : {}),
        ...(filters.value.q ? { q: filters.value.q } : {}),
        ...(filters.value.deletedAfter ? { deleted_after: filters.value.deletedAfter } : {}),
        ...(filters.value.deletedBefore ? { deleted_before: filters.value.deletedBefore } : {}),
        order: filters.value.order,
        cursor: pageParam,
      },
      signal,
    ),
  placeholderData: keepPreviousData,
  ...cursorPagination<TrashEntryOut>(),
})

const items = computed(() => flattenPages(listQuery.data.value?.pages))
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
      toasts.conflict(t('common.error.conflict'), {
        label: t('common.action.reload'),
        onClick: () => void queryClient.invalidateQueries({ queryKey: queryKeys.trash.all }),
      })
      return
    }
    toasts.error(error instanceof ApiError ? error.message : t('common.error.generic'))
  },
})

async function onRestore(entry: TrashEntryOut): Promise<void> {
  const title = entry.title?.trim() || t('app.trash.untitled')
  const ok = await confirm({
    title: t('app.trash.restoreTitle', { title }),
    description: t('app.trash.restoreBody'),
    confirmLabel: t('common.action.restore'),
    destructive: false,
  })
  if (ok) restoreMutation.mutate(entry)
}
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col">
    <ContentToolbar class="overflow-visible">
      <FilterPopover
        v-model:open="filtersOpen"
        :title="t('app.trash.filterTitle')"
        :active="hasFilters"
        can-clear
        @apply="applyDraft"
        @cancel="cancelDraft"
        @clear="clearFilters"
      >
        <template #trigger>
          <Button type="button" size="sm" variant="outline" class="relative">
            <Search class="mr-2 size-4" />
            {{ t('app.trash.filterTitle') }}
            <span
              v-if="hasFilters"
              class="bg-danger absolute -top-0.5 -right-0.5 size-1.5 rounded-full"
            />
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
          <div class="grid grid-cols-2 gap-2">
            <label class="grid gap-1.5 text-sm">
              <span>{{ t('app.filters.deletedFrom') }}</span>
              <Input v-model="draft.deletedAfter" type="date" />
            </label>
            <label class="grid gap-1.5 text-sm">
              <span>{{ t('app.filters.deletedTo') }}</span>
              <Input v-model="draft.deletedBefore" type="date" />
            </label>
          </div>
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
    </ContentToolbar>

    <div class="min-h-0 flex-1 overflow-y-auto">
      <ListSkeleton v-if="pending" />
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
          <TrashList :items="items" @restore="onRestore" />
          <div v-if="hasMore" class="flex justify-center py-4">
            <Button
              type="button"
              variant="outline"
              :disabled="loadingMore"
              :aria-busy="loadingMore"
              @click="() => listQuery.fetchNextPage()"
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
