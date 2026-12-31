<script setup lang="ts">
import { readOnly } from '@/lib/offlineAccess'
import { useQuickSource } from '@/components/shell/quickContext'
import { computed, ref, watch } from 'vue'
import { useElementSize } from '@vueuse/core'
import { keepPreviousData, useInfiniteQuery, useQuery, useQueryClient } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import { ListFilter, UserPlus } from '@lucide/vue'

import { fetchAddressbooks, isReadonlyCollection } from '@/api/collections'
import {
  deleteContact,
  fetchContact,
  fetchContacts,
  restoreContact,
  type ContactListItemOut,
} from '@/api/contacts'
import { cursorPagination, flattenPages, isApiError } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import { fetchTags } from '@/api/tags'
import ContactDetail from '@/components/contacts/ContactDetail.vue'
import ContactEditor from '@/components/contacts/ContactEditor.vue'
import ContactsList from '@/components/contacts/ContactsList.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import FilterPopover from '@/components/common/FilterPopover.vue'
import ListSkeleton from '@/components/common/ListSkeleton.vue'
import MultiSelectFilter, {
  type MultiSelectOption,
} from '@/components/common/MultiSelectFilter.vue'
import RefreshingFrame from '@/components/common/RefreshingFrame.vue'
import ResponsiveDetailPanel from '@/components/common/ResponsiveDetailPanel.vue'
import HistoryDrawer from '@/components/history/HistoryDrawer.vue'
import ContentToolbar from '@/components/shell/ContentToolbar.vue'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { DrawerHeader } from '@/components/ui/drawer'
import { Input } from '@/components/ui/input'
import { useHotkeys } from '@/composables/useHotkeys'
import { usePoliteAppend } from '@/composables/usePoliteAppend'
import { useToast } from '@/composables/useToast'
import { useUnsavedGuard } from '@/composables/useUnsavedGuard'
import { isPlaceholderRefreshing } from '@/lib/query'
import { useAddressbookFilterStore } from '@/stores/addressbookFilter'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const toasts = useToast()
const queryClient = useQueryClient()
const filter = useAddressbookFilterStore()
const layoutRef = ref<HTMLElement | null>(null)
const { width: layoutWidth } = useElementSize(layoutRef)
const useSplitDetail = computed(() => layoutWidth.value >= 1200)

const searchDraft = ref(typeof route.query.q === 'string' ? route.query.q : '')
const filtersOpen = ref(false)
const tagDraft = ref<string[]>([])
const editorOpen = ref(false)
const editorMode = ref<'create' | 'edit'>('create')
const editorRef = ref<{
  requestClose: () => Promise<boolean>
  beginCreate: () => Promise<boolean>
  isDirty: () => boolean
  save: () => Promise<boolean>
} | null>(null)
const historyOpen = ref(false)
const historyId = ref<number | ''>('')
const editorEpoch = ref(0)

const { confirmLeave } = useUnsavedGuard({
  isDirty: () => editorOpen.value && (editorRef.value?.isDirty() ?? false),
  save: async () => editorRef.value?.save() ?? false,
})

const searchParam = computed(() =>
  typeof route.query.q === 'string' && route.query.q.trim() ? route.query.q.trim() : undefined,
)

const selectedId = computed(() => {
  const raw = route.params.id
  const value = Array.isArray(raw) ? raw[0] : raw
  if (!value) return null
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : null
})

const tagFilters = computed(() => {
  const raw = route.query.tag
  if (typeof raw === 'string') return raw ? [raw] : []
  if (!Array.isArray(raw)) return []
  return [
    ...new Set(raw.filter((item): item is string => typeof item === 'string' && item.length > 0)),
  ]
})
const filtersActive = computed(() => Boolean(searchParam.value) || tagFilters.value.length > 0)

const addressbooksQuery = useQuery({
  queryKey: queryKeys.collections.addressbook,
  queryFn: ({ signal }) => fetchAddressbooks(signal),
})

const tagsQuery = useQuery({
  queryKey: queryKeys.tags.all,
  queryFn: ({ signal }) => fetchTags(signal),
})

const collections = computed(() => addressbooksQuery.data.value?.items ?? [])
const visibleIds = computed(() =>
  collections.value.filter((item) => filter.isVisible(item.id)).map((item) => item.id),
)
const someHidden = computed(() => collections.value.some((item) => !filter.isVisible(item.id)))
const allHidden = computed(() => collections.value.length > 0 && visibleIds.value.length === 0)

const listParams = computed(() => ({
  addressbooks: someHidden.value ? visibleIds.value : undefined,
  q: searchParam.value,
  tags_any: tagFilters.value.length > 0 ? [...tagFilters.value] : undefined,
}))

const listQuery = useInfiniteQuery({
  queryKey: computed(() => queryKeys.contacts.list(listParams.value)),
  meta: { syncReplaySafe: true },
  queryFn: ({ queryKey, pageParam, signal }) =>
    fetchContacts({ ...queryKey[1], cursor: pageParam as string | undefined }, signal),
  enabled: computed(() => !allHidden.value),
  placeholderData: keepPreviousData,
  ...cursorPagination<ContactListItemOut>(),
})

const detailQuery = useQuery({
  queryKey: computed(() => queryKeys.contacts.detail(selectedId.value ?? 0)),
  meta: { syncReplaySafe: true },
  queryFn: ({ queryKey, signal }) => fetchContact(queryKey[1], signal),
  enabled: computed(() => selectedId.value != null),
  placeholderData: keepPreviousData,
})

const items = computed(() => (allHidden.value ? [] : flattenPages(listQuery.data.value?.pages)))
const contactTags = computed(() =>
  (tagsQuery.data.value?.items ?? []).filter((tag) => tag.counts.contact > 0),
)
const tagOptions = computed<MultiSelectOption<string>[]>(() =>
  contactTags.value.map((tag) => ({
    value: tag.name,
    label: `#${tag.display_name}`,
    searchText: tag.name,
  })),
)

const listPending = computed(() => listQuery.isPending.value)
const listError = computed(() => listQuery.isError.value)
const listErr = computed(() => listQuery.error.value)
const listRefreshing = computed(() => isPlaceholderRefreshing(listQuery))
const hasNextPage = computed(() => listQuery.hasNextPage.value)
const fetchingNext = computed(() => listQuery.isFetchingNextPage.value)
const appendMessage = usePoliteAppend(() => items.value.length, fetchingNext)
const detailPending = computed(() => detailQuery.isPending.value && detailQuery.data.value == null)
const detailError = computed(() => detailQuery.isError.value)
const detailErr = computed(() => detailQuery.error.value)
const detailRefreshing = computed(() => isPlaceholderRefreshing(detailQuery))
const detail = computed(() => detailQuery.data.value)

watch(filtersOpen, (open) => {
  if (open) {
    searchDraft.value = searchParam.value ?? ''
    tagDraft.value = [...tagFilters.value]
  }
})

const writableAddressbooks = computed(() =>
  collections.value.filter((item) => !isReadonlyCollection(item)),
)
const defaultAddressbookId = computed(
  () => writableAddressbooks.value.find((item) => filter.isVisible(item.id))?.id ?? null,
)

const selectedCollection = computed(() => {
  const collectionId = detailQuery.data.value?.collection_id
  if (collectionId == null) return undefined
  return collections.value.find((item) => item.id === collectionId)
})

function replaceQuery(patch: Record<string, string | string[] | undefined>): void {
  const next = { ...route.query }
  for (const [key, value] of Object.entries(patch)) {
    if (value == null || value === '' || (Array.isArray(value) && value.length === 0)) {
      delete next[key]
    } else next[key] = value
  }
  void router.replace({ query: next })
}

watch(
  () => route.query.q,
  (value) => {
    const text = typeof value === 'string' ? value : ''
    if (text !== searchDraft.value) searchDraft.value = text
  },
)

watch(
  () => (readOnly.value ? undefined : route.query.new),
  (value) => {
    if (value === '1' || value === 'true') void openCreate()
  },
  { immediate: true },
)

function clearNewQuery(): void {
  if (route.query.new === '1' || route.query.new === 'true') {
    replaceQuery({ new: undefined })
  }
}

async function openCreate(): Promise<void> {
  if (readOnly.value) return
  if (!(await confirmLeave())) {
    clearNewQuery()
    return
  }
  clearNewQuery()
  editorEpoch.value += 1
  editorMode.value = 'create'
  editorOpen.value = true
}

function openEdit(): void {
  if (!detailQuery.data.value) return
  if (selectedCollection.value && isReadonlyCollection(selectedCollection.value)) return
  historyOpen.value = false
  editorMode.value = 'edit'
  editorOpen.value = true
}

const pendingListAction = ref<null | 'edit' | 'delete'>(null)

function runPendingListAction(): void {
  const action = pendingListAction.value
  if (action == null || !detailQuery.data.value) return
  pendingListAction.value = null
  if (action === 'edit') openEdit()
  else void onDelete()
}

async function onListEdit(id: number): Promise<void> {
  if (!(await selectContact(id))) return
  if (detailQuery.data.value?.id === id) {
    openEdit()
    return
  }
  pendingListAction.value = 'edit'
}

async function onListDelete(id: number): Promise<void> {
  if (!(await selectContact(id))) return
  if (detailQuery.data.value?.id === id) {
    void onDelete()
    return
  }
  pendingListAction.value = 'delete'
}

function onListHistory(id: number): void {
  void openHistory(id)
}

async function openHistory(id: number): Promise<void> {
  if (!(await confirmLeave())) return
  historyId.value = id
  closePanel()
  historyOpen.value = true
}

watch(
  () => detailQuery.data.value,
  () => runPendingListAction(),
)

async function selectContact(id: number): Promise<boolean> {
  if (id !== selectedId.value) {
    if (!(await confirmLeave())) return false
    editorOpen.value = false
  }
  void router.replace({
    name: 'app-contacts',
    params: { id: String(id) },
    query: route.query,
  })
  return true
}

function closePanel(): void {
  editorOpen.value = false
  void router.replace({ name: 'app-contacts', params: {}, query: route.query })
}

async function clearSelection(): Promise<void> {
  if (!(await confirmLeave())) return
  closePanel()
}

async function onDetailOpenChange(open: boolean): Promise<void> {
  if (open) return
  if (!(await confirmLeave())) return
  closePanel()
}

function onEditorDismiss(): void {
  closePanel()
}

function toggleTag(name: string): void {
  const next = new Set(tagFilters.value)
  if (next.has(name)) next.delete(name)
  else next.add(name)
  replaceQuery({ tag: [...next] })
}

function applyFilters(): void {
  replaceQuery({ q: searchDraft.value.trim() || undefined, tag: [...tagDraft.value] })
}

function cancelFilters(): void {
  searchDraft.value = searchParam.value ?? ''
  tagDraft.value = [...tagFilters.value]
}

function showAllBooks(): void {
  for (const item of collections.value) filter.setVisible(item.id, true)
}

function clearFilters(): void {
  searchDraft.value = ''
  tagDraft.value = []
  replaceQuery({ q: undefined, tag: undefined })
}

watch(
  [selectedId, items],
  () => {
    const id = selectedId.value
    if (id == null) return
    if (!items.value.some((row) => row.id === id)) return
    document.getElementById(`contact-row-${id}`)?.scrollIntoView({ block: 'nearest' })
  },
  { flush: 'post' },
)

async function onDelete(): Promise<void> {
  const contact = detailQuery.data.value
  if (!contact) return
  if (selectedCollection.value && isReadonlyCollection(selectedCollection.value)) return
  const id = contact.id
  try {
    await deleteContact(id, contact.etag)
    toasts.undo(t('app.contacts.deleted'), {
      label: t('common.action.undo'),
      onClick: () => {
        void restoreContact(id).then(() =>
          queryClient.invalidateQueries({ queryKey: queryKeys.contacts.all }),
        )
      },
    })
    await queryClient.invalidateQueries({ queryKey: queryKeys.contacts.all })
    if (selectedId.value === id) closePanel()
  } catch (error) {
    toasts.error(isApiError(error) ? error.message : t('common.error.generic'))
  }
}

function onSaved(id: number): void {
  editorMode.value = 'edit'
  void router.replace({
    name: 'app-contacts',
    params: { id: String(id) },
    query: route.query,
  })
}

function onRestored(): void {
  void queryClient.invalidateQueries({ queryKey: queryKeys.contacts.all })
}

useQuickSource(() => ({ book: defaultAddressbookId.value }))
useHotkeys({
  escape: () => {
    if (!(editorOpen.value || selectedId.value != null)) return false
    onDetailOpenChange(false)
    return true
  },
})
</script>

<template>
  <div ref="layoutRef" class="flex h-full min-h-0 flex-col">
    <ContentToolbar class="overflow-visible">
      <FilterPopover
        v-model:open="filtersOpen"
        :title="t('app.contacts.filterTitle')"
        :active="filtersActive"
        can-clear
        @apply="applyFilters"
        @cancel="cancelFilters"
        @clear="clearFilters"
      >
        <template #trigger>
          <Button type="button" size="sm" variant="outline" class="relative">
            <ListFilter class="mr-2 size-4" />
            {{ t('app.contacts.filterTitle') }}
            <span
              v-if="filtersActive"
              class="bg-danger absolute -top-0.5 -right-0.5 size-1.5 rounded-full"
            />
          </Button>
        </template>
        <div class="grid gap-3 pb-3">
          <label class="grid gap-1.5 text-sm">
            <span>{{ t('app.filters.text') }}</span>
            <Input
              v-model="searchDraft"
              type="search"
              :placeholder="t('app.contacts.searchPlaceholder')"
            />
          </label>
          <MultiSelectFilter
            v-model="tagDraft"
            :options="tagOptions"
            :label="t('app.contacts.filterTags')"
            :all-label="t('app.contacts.allTags')"
            :searchable="true"
          />
        </div>
      </FilterPopover>
    </ContentToolbar>

    <div class="relative flex min-h-0 flex-1">
      <section
        class="flex min-h-0 w-full min-w-0 flex-1 flex-col"
        :aria-label="t('app.contacts.listLabel')"
      >
        <EmptyState
          v-if="allHidden"
          :description="t('app.contacts.emptyAddressbook')"
          :action-label="t('common.action.clear')"
          @action="showAllBooks"
        />
        <ListSkeleton v-else-if="listPending" :rows="8" />
        <ErrorState
          v-else-if="listError"
          :message="listErr instanceof Error ? listErr.message : t('common.error.generic')"
          @retry="listQuery.refetch()"
        />
        <EmptyState
          v-else-if="items.length === 0 && filtersActive"
          :description="
            t('app.contacts.emptySearch', {
              query: [searchParam, ...tagFilters.map((tag) => `#${tag}`)].filter(Boolean).join(' '),
            })
          "
          :action-label="t('common.action.clear')"
          @action="clearFilters"
        />
        <EmptyState
          v-else-if="items.length === 0 && someHidden && defaultAddressbookId != null"
          :description="t('app.contacts.emptyAddressbook')"
          :action-label="t('app.contacts.emptyAction')"
          kbd="c"
          :icon="UserPlus"
          @action="openCreate"
        />
        <EmptyState
          v-else-if="items.length === 0 && someHidden"
          :description="t('app.contacts.emptyAddressbook')"
          :action-label="t('common.action.clear')"
          @action="showAllBooks"
        />
        <EmptyState
          v-else-if="items.length === 0"
          :description="t('app.contacts.empty')"
          :action-label="t('app.contacts.emptyAction')"
          kbd="c"
          :icon="UserPlus"
          @action="openCreate"
        />
        <RefreshingFrame v-else :refreshing="listRefreshing">
          <div class="flex min-h-0 flex-1 flex-col">
            <p
              v-if="useSplitDetail && selectedId == null && !editorOpen"
              class="text-content-muted px-4 py-2 text-sm"
            >
              {{ t('app.contacts.selectPrompt') }}
            </p>
            <p class="sr-only" aria-live="polite">{{ appendMessage }}</p>
            <ContactsList
              :items="items"
              :selected-id="selectedId"
              :collections="collections"
              @select="selectContact"
              @edit="onListEdit"
              @delete="onListDelete"
              @history="onListHistory"
            />
            <div v-if="hasNextPage" class="border-border-subtle border-t p-2">
              <Button
                type="button"
                variant="ghost"
                class="w-full"
                :disabled="fetchingNext"
                :aria-busy="fetchingNext"
                @click="listQuery.fetchNextPage()"
              >
                {{ t('common.action.loadMore') }}
              </Button>
            </div>
          </div>
        </RefreshingFrame>
      </section>

      <ResponsiveDetailPanel
        :open="editorOpen || selectedId != null"
        :split="useSplitDetail"
        :aria-label="
          editorOpen
            ? editorMode === 'create'
              ? t('app.contacts.create')
              : t('app.contacts.edit')
            : t('app.contacts.detailsTitle')
        "
        @update:open="onDetailOpenChange"
      >
        <ContactEditor
          v-if="editorOpen"
          :key="editorEpoch"
          ref="editorRef"
          v-model:open="editorOpen"
          :mode="editorMode"
          :contact="editorMode === 'edit' ? detail : null"
          :default-addressbook-id="defaultAddressbookId"
          @saved="onSaved"
          @dismiss="onEditorDismiss"
        />
        <template v-else>
          <div class="flex h-full min-h-0 flex-col">
            <DrawerHeader class="flex-row items-center">
              <h2 class="text-foreground font-semibold">{{ t('app.contacts.detailsTitle') }}</h2>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                class="ml-auto"
                @click="clearSelection"
              >
                {{ t('common.action.close') }}
              </Button>
            </DrawerHeader>
            <div class="flex min-h-0 flex-1 flex-col overflow-hidden">
              <div
                v-if="detailPending"
                class="flex items-center gap-4 px-4 py-4"
                aria-busy="true"
                :aria-label="t('common.loading')"
              >
                <Skeleton class="size-16 shrink-0 rounded-full" />
                <div class="flex min-w-0 flex-1 flex-col gap-2">
                  <Skeleton class="h-5 w-1/3" />
                  <Skeleton class="h-3 w-1/4" />
                  <Skeleton class="h-3 w-1/2" />
                </div>
              </div>
              <ErrorState
                v-else-if="detailError"
                :message="
                  detailErr instanceof Error ? detailErr.message : t('common.error.generic')
                "
                @retry="detailQuery.refetch()"
              />
              <RefreshingFrame
                v-else-if="detail"
                class="min-h-0 flex-1"
                :refreshing="detailRefreshing"
              >
                <ContactDetail
                  :contact="detail"
                  :collection="selectedCollection"
                  @edit="openEdit"
                  @delete="onDelete"
                  @history="selectedId != null && openHistory(selectedId)"
                  @back="clearSelection"
                  @filter-tag="toggleTag"
                />
              </RefreshingFrame>
            </div>
          </div>
        </template>
      </ResponsiveDetailPanel>
    </div>

    <HistoryDrawer
      v-model:open="historyOpen"
      kind="contact"
      :resource-id="historyId || selectedId || ''"
      @restored="onRestored"
    />
  </div>
</template>
