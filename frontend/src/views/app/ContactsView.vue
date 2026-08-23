<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useDebounceFn, useElementSize } from '@vueuse/core'
import {
  keepPreviousData,
  useInfiniteQuery,
  useQuery,
  useQueryClient,
} from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import { UserPlus } from '@lucide/vue'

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
import ListSkeleton from '@/components/common/ListSkeleton.vue'
import RefreshingFrame from '@/components/common/RefreshingFrame.vue'
import ResponsiveDetailPanel from '@/components/common/ResponsiveDetailPanel.vue'
import HistoryDrawer from '@/components/history/HistoryDrawer.vue'
import ContentToolbar from '@/components/shell/ContentToolbar.vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { DrawerHeader } from '@/components/ui/drawer'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { useHotkeys } from '@/composables/useHotkeys'
import { usePoliteAppend } from '@/composables/usePoliteAppend'
import { useToast } from '@/composables/useToast'
import { useUnsavedGuard } from '@/composables/useUnsavedGuard'
import { isPlaceholderRefreshing } from '@/lib/query'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const toasts = useToast()
const queryClient = useQueryClient()
const layoutRef = ref<HTMLElement | null>(null)
const { width: layoutWidth } = useElementSize(layoutRef)
const useSplitDetail = computed(() => layoutWidth.value >= 1200)

const searchDraft = ref(typeof route.query.q === 'string' ? route.query.q : '')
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

const addressbookFilter = computed(() => {
  const raw = route.query.addressbook
  const value = Array.isArray(raw) ? raw[0] : raw
  if (!value) return null
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : null
})

const tagFilter = computed(() => {
  const raw = route.query.tag
  return typeof raw === 'string' && raw.length > 0 ? raw : null
})

const listParams = computed(() => ({
  addressbooks: addressbookFilter.value != null ? [addressbookFilter.value] : undefined,
  q: searchParam.value,
  tags_any: tagFilter.value ? [tagFilter.value] : undefined,
}))

const addressbooksQuery = useQuery({
  queryKey: queryKeys.collections.addressbook,
  queryFn: ({ signal }) => fetchAddressbooks(signal),
})

const tagsQuery = useQuery({
  queryKey: queryKeys.tags.all,
  queryFn: ({ signal }) => fetchTags(signal),
})

const listQuery = useInfiniteQuery({
  queryKey: computed(() => queryKeys.contacts.list(listParams.value)),
  queryFn: ({ pageParam, signal }) =>
    fetchContacts({ ...listParams.value, cursor: pageParam as string | undefined }, signal),
  placeholderData: keepPreviousData,
  ...cursorPagination<ContactListItemOut>(),
})

const detailQuery = useQuery({
  queryKey: computed(() => queryKeys.contacts.detail(selectedId.value ?? 0)),
  queryFn: ({ signal }) => fetchContact(selectedId.value ?? 0, signal),
  enabled: computed(() => selectedId.value != null),
  placeholderData: keepPreviousData,
})

const collections = computed(() => addressbooksQuery.data.value?.items ?? [])
const items = computed(() => flattenPages(listQuery.data.value?.pages))
const contactTags = computed(() =>
  (tagsQuery.data.value?.items ?? []).filter((tag) => tag.counts.contact > 0),
)

const listPending = computed(() => listQuery.isPending.value)
const listError = computed(() => listQuery.isError.value)
const listErr = computed(() => listQuery.error.value)
const listRefreshing = computed(() => isPlaceholderRefreshing(listQuery))
const hasNextPage = computed(() => listQuery.hasNextPage.value)
const fetchingNext = computed(() => listQuery.isFetchingNextPage.value)
const appendMessage = usePoliteAppend(() => items.value.length, fetchingNext)
const detailPending = computed(
  () => detailQuery.isPending.value && detailQuery.data.value == null,
)
const detailError = computed(() => detailQuery.isError.value)
const detailErr = computed(() => detailQuery.error.value)
const detailRefreshing = computed(() => isPlaceholderRefreshing(detailQuery))
const detail = computed(() => detailQuery.data.value)

const writableAddressbooks = computed(() =>
  collections.value.filter((item) => !isReadonlyCollection(item)),
)
const defaultAddressbookId = computed(() => {
  const filtered = addressbookFilter.value
  if (filtered != null && writableAddressbooks.value.some((item) => item.id === filtered)) {
    return filtered
  }
  return writableAddressbooks.value[0]?.id ?? null
})

const emptyAddressbookWritable = computed(
  () =>
    addressbookFilter.value != null &&
    writableAddressbooks.value.some((item) => item.id === addressbookFilter.value),
)

const selectedCollection = computed(() => {
  const collectionId = detailQuery.data.value?.collection_id
  if (collectionId == null) return undefined
  return collections.value.find((item) => item.id === collectionId)
})

const addressbookLabel = computed(() => {
  if (addressbookFilter.value == null) return t('app.contacts.addressbookAll')
  return (
    collections.value.find((item) => item.id === addressbookFilter.value)?.name ??
    t('app.contacts.addressbookAll')
  )
})

function replaceQuery(patch: Record<string, string | undefined>): void {
  const next = { ...route.query }
  for (const [key, value] of Object.entries(patch)) {
    if (value == null || value === '') delete next[key]
    else next[key] = value
  }
  void router.replace({ query: next })
}

const applySearch = useDebounceFn((value: string) => {
  replaceQuery({ q: value.trim() || undefined })
}, 300)

watch(searchDraft, (value) => {
  applySearch(value)
})

watch(
  () => route.query.q,
  (value) => {
    const text = typeof value === 'string' ? value : ''
    if (text !== searchDraft.value) searchDraft.value = text
  },
)

watch(
  () => route.query.new,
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

function onAddressbook(value: unknown): void {
  if (typeof value !== 'string') return
  replaceQuery({ addressbook: value === 'all' ? undefined : value })
}

function toggleTag(name: string): void {
  replaceQuery({ tag: tagFilter.value === name ? undefined : name })
}

function clearFilters(): void {
  searchDraft.value = ''
  replaceQuery({ q: undefined, tag: undefined, addressbook: undefined })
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

useHotkeys({
  create: () => {
    void openCreate()
  },
  escape: () => {
    if (!(editorOpen.value || selectedId.value != null)) return false
    onDetailOpenChange(false)
    return true
  },
})
</script>

<template>
  <div ref="layoutRef" class="flex h-full min-h-0 flex-col">
    <ContentToolbar>
      <Input
        class="h-8 max-w-xs"
        :model-value="searchDraft"
        :placeholder="t('app.contacts.searchPlaceholder')"
        :aria-label="t('app.contacts.searchPlaceholder')"
        @update:model-value="searchDraft = String($event)"
      />
      <Select
        :model-value="addressbookFilter == null ? 'all' : String(addressbookFilter)"
        @update:model-value="onAddressbook"
      >
        <SelectTrigger class="h-8 w-40" :aria-label="t('app.contacts.filterAddressbook')">
          <SelectValue>{{ addressbookLabel }}</SelectValue>
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="all">{{ t('app.contacts.addressbookAll') }}</SelectItem>
          <SelectItem v-for="item in collections" :key="item.id" :value="String(item.id)">
            {{ item.name }}
          </SelectItem>
        </SelectContent>
      </Select>
    </ContentToolbar>

    <div v-if="contactTags.length" class="flex flex-wrap gap-1 px-4 py-2">
      <button
        v-for="tag in contactTags"
        :key="tag.name"
        type="button"
        :aria-pressed="tagFilter === tag.name"
        @click="toggleTag(tag.name)"
      >
        <Badge :variant="tagFilter === tag.name ? 'default' : 'secondary'">
          #{{ tag.display_name }}
        </Badge>
      </button>
    </div>

    <div class="relative flex min-h-0 flex-1">
      <section
        class="flex min-h-0 w-full min-w-0 flex-1 flex-col"
        :aria-label="t('app.contacts.listLabel')"
      >
        <ListSkeleton v-if="listPending" :rows="8" />
        <ErrorState
          v-else-if="listError"
          :message="listErr instanceof Error ? listErr.message : t('common.error.generic')"
          @retry="listQuery.refetch()"
        />
        <EmptyState
          v-else-if="items.length === 0 && (searchParam || tagFilter)"
          :description="t('app.contacts.emptySearch', { query: searchParam || tagFilter })"
          :action-label="t('common.action.clear')"
          @action="clearFilters"
        />
        <EmptyState
          v-else-if="items.length === 0 && addressbookFilter != null && emptyAddressbookWritable"
          :description="t('app.contacts.emptyAddressbook')"
          :action-label="t('app.contacts.emptyAction')"
          kbd="c"
          :icon="UserPlus"
          @action="openCreate"
        />
        <EmptyState
          v-else-if="items.length === 0 && addressbookFilter != null"
          :description="t('app.contacts.emptyAddressbook')"
          :action-label="t('common.action.clear')"
          @action="clearFilters"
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
                :message="detailErr instanceof Error ? detailErr.message : t('common.error.generic')"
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
