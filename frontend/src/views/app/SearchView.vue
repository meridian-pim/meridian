<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useInfiniteQuery, useQuery } from '@tanstack/vue-query'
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
const filtersRef = ref<{ focusSearch: () => Promise<void> } | null>(null)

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

function replaceState(patch: Partial<SearchUrlState>): void {
  const next: SearchUrlState = { ...urlState.value, ...patch }
  void router.replace({ query: serializeSearchQuery(next) })
}

function statusesParam(statuses: SearchUrlState['statuses']): string[] {
  return statuses.map((status) => (status === 'todo' ? 'NEEDS-ACTION' : 'COMPLETED'))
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
    urlState.value.calendarIds.length > 0 ||
    urlState.value.after.length > 0 ||
    urlState.value.before.length > 0 ||
    urlState.value.statuses.length > 0 ||
    urlState.value.priorityBands.length > 0 ||
    urlState.value.status !== '' ||
    priorityRange.value != null,
)

const searchKey = computed(() =>
  queryKeys.search.query({
    q: urlState.value.q,
    ...(urlState.value.kinds.length > 0 ? { kinds: urlState.value.kinds } : {}),
    ...(urlState.value.calendarIds.length > 0 ? { calendars: urlState.value.calendarIds } : {}),
    ...(urlState.value.tags.length > 0 ? { tags: urlState.value.tags } : {}),
    ...(urlState.value.after ? { after: urlState.value.after } : {}),
    ...(urlState.value.before ? { before: urlState.value.before } : {}),
    ...(urlState.value.statuses.length > 0 ? { statuses: urlState.value.statuses } : {}),
    ...(urlState.value.priorityBands.length > 0
      ? { priorityBands: urlState.value.priorityBands }
      : {}),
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
        ...(urlState.value.calendarIds.length > 0
          ? { calendars: [...urlState.value.calendarIds] }
          : {}),
        ...(urlState.value.tags.length > 0 ? { tags_any: [...urlState.value.tags] } : {}),
        ...searchRangeIso(urlState.value.after, urlState.value.before, timeZone.value),
        ...(urlState.value.statuses.length > 0
          ? { statuses: statusesParam(urlState.value.statuses) }
          : {}),
        ...(urlState.value.priorityBands.length > 0
          ? { priority_bands: [...urlState.value.priorityBands] }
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
  void filtersRef.value?.focusSearch()
}

function clearSearch(): void {
  replaceState({
    q: '',
    tags: [],
    calendarIds: [],
    kinds: [],
    after: '',
    before: '',
    statuses: [],
    priorityBands: [],
    status: '',
    priorityOp: 'eq',
    priorityBand: '',
    priorityBandTo: '',
  })
}

useHotkeys({ commandSlash: () => focusInput() })
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col">
    <ContentToolbar class="overflow-visible">
      <SearchFilters
        ref="filtersRef"
        :state="urlState"
        :plugin-kinds="pluginKinds"
        @apply="replaceState"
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
