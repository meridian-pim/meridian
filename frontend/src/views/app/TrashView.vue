<script setup lang="ts">
import { computed } from 'vue'
import { keepPreviousData, useInfiniteQuery, useMutation, useQueryClient } from '@tanstack/vue-query'
import { Trash2 } from '@lucide/vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import { ApiError, cursorPagination, flattenPages } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import {
  fetchTrash,
  restoreTrashEntry,
  type TrashEntryKind,
  type TrashEntryOut,
} from '@/api/trash'
import EmptyState from '@/components/common/EmptyState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import ListSkeleton from '@/components/common/ListSkeleton.vue'
import RefreshingFrame from '@/components/common/RefreshingFrame.vue'
import ContentToolbar from '@/components/shell/ContentToolbar.vue'
import { displayTrashTitle, isTrashKind, TRASH_KINDS } from '@/components/trash/kinds'
import TrashList from '@/components/trash/TrashList.vue'
import { Button } from '@/components/ui/button'
import { Spinner } from '@/components/ui/spinner'
import { useConfirm } from '@/composables/useConfirm'
import { usePoliteAppend } from '@/composables/usePoliteAppend'
import { useToast } from '@/composables/useToast'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const queryClient = useQueryClient()
const toasts = useToast()
const { confirm } = useConfirm()

const typeFilter = computed<TrashEntryKind | null>(() => {
  const raw = route.query.type
  const value = Array.isArray(raw) ? raw[0] : raw
  if (typeof value === 'string' && isTrashKind(value)) return value
  return null
})

function setType(next: TrashEntryKind | null): void {
  void router.replace({ query: next ? { type: next } : {} })
}

const listKey = computed(() => queryKeys.trash.list({ type: typeFilter.value }))

const listQuery = useInfiniteQuery({
  queryKey: listKey,
  queryFn: ({ pageParam, signal }) =>
    fetchTrash(
      {
        ...(typeFilter.value ? { type: typeFilter.value } : {}),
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
const appendMessage = usePoliteAppend(
  () => items.value.length,
  loadingMore,
)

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
        onClick: () => {
          void queryClient.invalidateQueries({ queryKey: queryKeys.trash.all })
        },
      })
      return
    }
    toasts.error(error instanceof ApiError ? error.message : t('common.error.generic'))
  },
})

async function onRestore(entry: TrashEntryOut): Promise<void> {
  const title = displayTrashTitle(entry.title, t('app.trash.untitled'))
  const ok = await confirm({
    title: t('app.trash.restoreTitle', { title }),
    description: t('app.trash.restoreBody'),
    confirmLabel: t('common.action.restore'),
    destructive: false,
  })
  if (!ok) return
  restoreMutation.mutate(entry)
}
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col">
    <ContentToolbar>
      <div class="flex min-w-0 items-center gap-1 overflow-x-auto" role="group" :aria-label="t('app.trash.typeFilter')">
        <Button
          type="button"
          size="sm"
          :variant="typeFilter == null ? 'default' : 'outline'"
          @click="setType(null)"
        >
          {{ t('app.trash.allTypes') }}
        </Button>
        <Button
          v-for="kind in TRASH_KINDS"
          :key="kind"
          type="button"
          size="sm"
          :variant="typeFilter === kind ? 'default' : 'outline'"
          @click="setType(kind)"
        >
          {{ t(`app.trash.kind.${kind}`) }}
        </Button>
      </div>
    </ContentToolbar>

    <div class="min-h-0 flex-1 overflow-y-auto">
      <ListSkeleton v-if="pending" />
      <ErrorState v-else-if="errorMessage && items.length === 0" :message="errorMessage" @retry="listQuery.refetch()" />
      <RefreshingFrame v-else :refreshing="refreshing">
        <EmptyState
          v-if="items.length === 0"
          :description="t('app.trash.empty')"
          :action-label="t('app.trash.emptyAction')"
          :icon="Trash2"
          :action-to="{ name: 'app-overview' }"
        />
        <div v-else>
          <p class="sr-only" aria-live="polite">{{ appendMessage }}</p>
          <TrashList :items="items" @restore="onRestore" />
          <div v-if="hasMore" class="flex justify-center py-4">
            <Button type="button" variant="outline" :disabled="loadingMore" :aria-busy="loadingMore" @click="() => listQuery.fetchNextPage()">
              <Spinner v-if="loadingMore" class="size-4" />
              {{ t('common.action.loadMore') }}
            </Button>
          </div>
        </div>
      </RefreshingFrame>
    </div>
  </div>
</template>
