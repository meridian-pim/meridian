<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useInfiniteQuery, useQuery } from '@tanstack/vue-query'
import { useDebounceFn } from '@vueuse/core'
import { Search } from '@lucide/vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import { isApiError } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import { fetchTags } from '@/api/tags'
import { fetchSearch, fetchSearchKinds, type SearchHitOut, type SearchOut } from '@/api/search'
import EmptyState from '@/components/common/EmptyState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import ListSkeleton from '@/components/common/ListSkeleton.vue'
import RefreshingFrame from '@/components/common/RefreshingFrame.vue'
import SearchFilters from '@/components/search/SearchFilters.vue'
import SearchResults from '@/components/search/SearchResults.vue'
import {
  isFirstPartySearchKind,
  parseSearchQuery,
  priorityBandToMinMax,
  searchRangeIso,
  serializeSearchQuery,
  type SearchUrlState,
} from '@/components/search/urlState'
import { useAuthStore } from '@/stores/auth'
import ContentToolbar from '@/components/shell/ContentToolbar.vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Spinner } from '@/components/ui/spinner'
import { useHotkeys } from '@/composables/useHotkeys'
import { usePoliteAppend } from '@/composables/usePoliteAppend'
import { isPlaceholderRefreshing, keepPreviousDataWhen } from '@/lib/query'
import { orderTagNames } from '@/lib/tags'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const timeZone = computed(() => auth.user?.default_tzid ?? 'UTC')

const urlState = computed(() => parseSearchQuery(route.query))
const draft = ref(urlState.value.q)

const kindsQuery = useQuery({
  queryKey: queryKeys.search.kinds,
  queryFn: ({ signal }) => fetchSearchKinds(signal),
})
const tagsQuery = useQuery({
  queryKey: queryKeys.tags.all,
  queryFn: ({ signal }) => fetchTags(signal),
})
const pluginKinds = computed(() => kindsQuery.data.value?.plugin_kinds ?? [])
const tagOrder = computed(() => tagsQuery.data.value?.items.map((tag) => tag.name) ?? [])

watch(
  () => urlState.value.q,
  (q) => {
    if (q !== draft.value) draft.value = q
  },
)

function replaceState(patch: Partial<SearchUrlState>): void {
  const next: SearchUrlState = { ...urlState.value, ...patch }
  void router.replace({ query: serializeSearchQuery(next) })
}

const applyDraft = useDebounceFn((value: string) => {
  replaceState({ q: value.trim() })
}, 300)

watch(draft, (value) => {
  applyDraft(value)
})

function statusParam(status: SearchUrlState['status']): 'NEEDS-ACTION' | 'COMPLETED' | undefined {
  if (status === 'todo') return 'NEEDS-ACTION'
  if (status === 'done') return 'COMPLETED'
  return undefined
}

const priorityRange = computed(() =>
  priorityBandToMinMax(
    urlState.value.priorityOp,
    urlState.value.priorityBand,
    urlState.value.priorityBandTo,
  ),
)

const hasSearchCriteria = computed(
  () =>
    urlState.value.q.length > 0 ||
    urlState.value.tags.length > 0 ||
    urlState.value.kinds.length > 0 ||
    urlState.value.after.length > 0 ||
    urlState.value.before.length > 0 ||
    urlState.value.status !== '' ||
    priorityRange.value != null,
)

const searchKey = computed(() =>
  queryKeys.search.query({
    q: urlState.value.q,
    ...(urlState.value.kinds.length > 0 ? { kinds: urlState.value.kinds } : {}),
    ...(urlState.value.tags.length > 0 ? { tags: urlState.value.tags } : {}),
    ...(urlState.value.after ? { after: urlState.value.after } : {}),
    ...(urlState.value.before ? { before: urlState.value.before } : {}),
    ...(urlState.value.status ? { status: urlState.value.status } : {}),
    ...(urlState.value.priorityBand
      ? {
          priorityOp: urlState.value.priorityOp,
          priorityBand: urlState.value.priorityBand,
          ...(urlState.value.priorityBandTo
            ? { priorityBandTo: urlState.value.priorityBandTo }
            : {}),
        }
      : {}),
  }),
)

function searchQueryQ(queryKey: readonly unknown[]): string | undefined {
  const params = queryKey[1]
  if (params && typeof params === 'object' && 'q' in params && typeof params.q === 'string') {
    return params.q
  }
  return undefined
}

const searchQuery = useInfiniteQuery({
  queryKey: searchKey,
  enabled: hasSearchCriteria,
  queryFn: ({ pageParam, signal }) =>
    fetchSearch(
      {
        ...(urlState.value.q ? { q: urlState.value.q } : {}),
        ...(urlState.value.kinds.length > 0 ? { kinds: [...urlState.value.kinds] } : {}),
        ...(urlState.value.tags.length > 0 ? { tags_any: [...urlState.value.tags] } : {}),
        ...searchRangeIso(urlState.value.after, urlState.value.before, timeZone.value),
        ...(statusParam(urlState.value.status)
          ? { status: statusParam(urlState.value.status) }
          : {}),
        ...(priorityRange.value ?? {}),
        cursor: pageParam,
      },
      signal,
    ),
  initialPageParam: undefined as string | undefined,
  getNextPageParam: (lastPage: SearchOut) => lastPage.next_cursor ?? undefined,
  placeholderData: keepPreviousDataWhen(
    (previousQueryKey) => searchQueryQ(previousQueryKey) === urlState.value.q,
  ),
})

function mergeHits(picker: (page: SearchOut) => SearchHitOut[]): SearchHitOut[] {
  return (searchQuery.data.value?.pages ?? []).flatMap(picker)
}

const events = computed(() => mergeHits((page) => page.events))
const tasks = computed(() => mergeHits((page) => page.tasks))
const contacts = computed(() => mergeHits((page) => page.contacts))
const timeRecords = computed(() => mergeHits((page) => page.time_records ?? []))
const pluginHits = computed(() =>
  (searchQuery.data.value?.pages ?? []).flatMap((page) => page.plugin_hits ?? []),
)
const hasHits = computed(
  () =>
    events.value.length +
      tasks.value.length +
      contacts.value.length +
      timeRecords.value.length +
      pluginHits.value.length >
    0,
)
const searchDescription = computed(() => {
  if (urlState.value.q) return urlState.value.q
  if (urlState.value.tags.length > 0) {
    return orderTagNames(urlState.value.tags, tagOrder.value)
      .map((tag) => `#${tag}`)
      .join(' ')
  }
  return urlState.value.kinds
    .map((kind) => (isFirstPartySearchKind(kind) ? t(`app.search.kind.${kind}`) : kind))
    .join(' ')
})

const errorMessage = computed(() => {
  if (!searchQuery.isError.value) return null
  const err = searchQuery.error.value
  return isApiError(err) ? err.message : t('common.error.generic')
})

const hitCount = computed(
  () =>
    events.value.length +
    tasks.value.length +
    contacts.value.length +
    timeRecords.value.length +
    pluginHits.value.length,
)
const skeletonRows = ref(8)
watch(hitCount, (count) => {
  if (count > 0) skeletonRows.value = Math.min(count, 12)
})

const pending = computed(
  () => hasSearchCriteria.value && searchQuery.isPending.value && !hasHits.value,
)
const refreshing = computed(() => isPlaceholderRefreshing(searchQuery) && hasHits.value)
const hasMore = computed(() => Boolean(searchQuery.hasNextPage.value))
const loadingMore = computed(() => searchQuery.isFetchingNextPage.value)
const appendMessage = usePoliteAppend(hitCount, loadingMore)

const inputRef = ref<{ $el: HTMLInputElement } | null>(null)

function focusInput(): void {
  const el = inputRef.value?.$el
  if (el instanceof HTMLElement) el.focus()
}

function clearSearch(): void {
  draft.value = ''
  replaceState({
    q: '',
    tags: [],
    kinds: [],
    after: '',
    before: '',
    status: '',
    priorityOp: 'eq',
    priorityBand: '',
    priorityBandTo: '',
  })
}

useHotkeys({ commandSlash: () => focusInput() })

onMounted(() => {
  focusInput()
})
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col">
    <ContentToolbar
      class="h-auto min-h-(--toolbar-height) flex-col items-stretch gap-2 overflow-visible py-2"
    >
      <div class="flex min-w-0 items-center gap-2">
        <Search class="text-content-muted size-4 shrink-0" />
        <Input
          ref="inputRef"
          v-model="draft"
          class="h-8 min-w-0 flex-1"
          :placeholder="t('app.search.placeholder')"
          :aria-label="t('app.search.title')"
          type="search"
          name="q"
          autocomplete="off"
          autofocus
        />
      </div>
      <SearchFilters
        :kinds="urlState.kinds"
        :plugin-kinds="pluginKinds"
        :tags="urlState.tags"
        :after="urlState.after"
        :before="urlState.before"
        :status="urlState.status"
        :priority-op="urlState.priorityOp"
        :priority-band="urlState.priorityBand"
        :priority-band-to="urlState.priorityBandTo"
        @update:kinds="replaceState({ kinds: $event })"
        @update:tags="replaceState({ tags: $event })"
        @update:after="replaceState({ after: $event })"
        @update:before="replaceState({ before: $event })"
        @update:status="replaceState({ status: $event })"
        @update:priority-op="replaceState({ priorityOp: $event })"
        @update:priority-band="replaceState({ priorityBand: $event })"
        @update:priority-band-to="replaceState({ priorityBandTo: $event })"
      />
    </ContentToolbar>

    <div class="min-h-0 flex-1 overflow-y-auto">
      <EmptyState
        v-if="!hasSearchCriteria"
        :description="t('app.search.emptyIdle')"
        :action-label="t('app.search.emptyIdleAction')"
        kbd="/"
        @action="focusInput"
      />
      <ListSkeleton v-else-if="pending" :rows="skeletonRows" />
      <ErrorState
        v-else-if="errorMessage && !hasHits"
        :message="errorMessage"
        @retry="() => searchQuery.refetch()"
      />
      <RefreshingFrame v-else :refreshing="refreshing">
        <EmptyState
          v-if="!hasHits"
          :description="t('app.search.noResults')"
          :search-query="t('common.empty.searchQuery', { query: searchDescription })"
          :search-syntax="t('common.empty.searchSyntax')"
          :action-label="t('common.action.clear')"
          @action="clearSearch"
        />
        <div v-else>
          <p class="sr-only" aria-live="polite">{{ appendMessage }}</p>
          <SearchResults
            :events="events"
            :tasks="tasks"
            :contacts="contacts"
            :time-records="timeRecords"
            :plugin-hits="pluginHits"
          />
          <div v-if="hasMore" class="flex justify-center py-4">
            <Button
              type="button"
              variant="outline"
              :disabled="loadingMore"
              :aria-busy="loadingMore"
              @click="() => searchQuery.fetchNextPage()"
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
