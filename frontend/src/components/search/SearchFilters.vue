<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'
import { ListFilter, Search } from '@lucide/vue'

import { fetchCalendars } from '@/api/collections'
import { queryKeys } from '@/api/queryKeys'
import { fetchTags } from '@/api/tags'
import FilterPopover from '@/components/common/FilterPopover.vue'
import MultiSelectFilter, {
  type MultiSelectOption,
} from '@/components/common/MultiSelectFilter.vue'
import { PRIORITY_BANDS, type PriorityBand } from '@/components/tasks/priority'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  SEARCH_KINDS,
  isFirstPartySearchKind,
  isPluginSearchKind,
  type SearchUrlKind,
  type SearchUrlState,
} from '@/components/search/urlState'

const props = withDefaults(
  defineProps<{
    state: SearchUrlState
    pluginKinds?: readonly string[]
  }>(),
  { pluginKinds: () => [] },
)

const emit = defineEmits<{ apply: [state: SearchUrlState] }>()
const { t } = useI18n()
const open = ref(false)
const queryInput = ref<{ $el: HTMLInputElement } | null>(null)
const draft = ref<SearchUrlState>(copyState(props.state))

function copyState(state: SearchUrlState): SearchUrlState {
  return {
    ...state,
    kinds: [...state.kinds],
    calendarIds: [...state.calendarIds],
    tags: [...state.tags],
    statuses: [...state.statuses],
    priorityBands: [...state.priorityBands],
  }
}

watch(open, (value) => {
  if (value) draft.value = copyState(props.state)
})

const calendarsQuery = useQuery({
  queryKey: queryKeys.collections.calendar,
  queryFn: ({ signal }) => fetchCalendars(signal),
})
const tagsQuery = useQuery({
  queryKey: queryKeys.tags.all,
  queryFn: ({ signal }) => fetchTags(signal),
})
const catalog = computed(() => {
  const values: string[] = [...SEARCH_KINDS]
  for (const kind of props.pluginKinds) {
    if (isPluginSearchKind(kind) && !values.includes(kind)) values.push(kind)
  }
  return values
})
const kindOptions = computed<MultiSelectOption<SearchUrlKind>[]>(() =>
  catalog.value.map((value) => ({
    value,
    label: isFirstPartySearchKind(value)
      ? t(`app.search.kind.${value}`)
      : t('app.search.pluginKind', { kind: value }),
    searchText: value,
  })),
)
const calendarOptions = computed<MultiSelectOption<number>[]>(() =>
  (calendarsQuery.data.value?.items ?? []).map((item) => ({ value: item.id, label: item.name })),
)
const tagOptions = computed<MultiSelectOption<string>[]>(() =>
  (tagsQuery.data.value?.items ?? []).map((item) => ({
    value: item.name,
    label: `#${item.display_name}`,
    searchText: item.name,
  })),
)
const statusOptions = computed<MultiSelectOption<'todo' | 'done'>[]>(() => [
  { value: 'todo', label: t('app.search.statusTodo') },
  { value: 'done', label: t('app.search.statusDone') },
])
const priorityOptions = computed<MultiSelectOption<PriorityBand>[]>(() =>
  PRIORITY_BANDS.map((value) => ({ value, label: t(`app.tasks.priority.${value}`) })),
)
const hasFilters = computed(
  () =>
    props.state.q !== '' ||
    props.state.kinds.length > 0 ||
    props.state.calendarIds.length > 0 ||
    props.state.tags.length > 0 ||
    props.state.after !== '' ||
    props.state.before !== '' ||
    props.state.statuses.length > 0 ||
    props.state.priorityBands.length > 0 ||
    props.state.status !== '' ||
    props.state.priorityBand !== '',
)

function apply(): void {
  const allKindsSelected = draft.value.kinds.length === catalog.value.length
  emit('apply', {
    ...draft.value,
    q: draft.value.q.trim(),
    kinds: allKindsSelected ? [] : [...draft.value.kinds],
    calendarIds: [...draft.value.calendarIds].sort((a, b) => a - b),
    tags: [...draft.value.tags].sort((a, b) => a.localeCompare(b)),
    statuses: [...draft.value.statuses],
    priorityBands: PRIORITY_BANDS.filter((band) => draft.value.priorityBands.includes(band)),
    status: '',
    priorityOp: 'eq',
    priorityBand: '',
    priorityBandTo: '',
  })
}

function clear(): void {
  draft.value = {
    q: '',
    kinds: [],
    calendarIds: [],
    tags: [],
    after: '',
    before: '',
    statuses: [],
    priorityBands: [],
    status: '',
    priorityOp: 'eq',
    priorityBand: '',
    priorityBandTo: '',
  }
  emit('apply', copyState(draft.value))
}

function cancel(): void {
  draft.value = copyState(props.state)
}

async function focusSearch(): Promise<void> {
  open.value = true
  await nextTick()
  queryInput.value?.$el.focus()
}

defineExpose({ focusSearch })
</script>

<template>
  <FilterPopover
    v-model:open="open"
    :title="t('app.search.title')"
    :active="hasFilters"
    can-clear
    content-class="w-[min(30rem,calc(100vw-1.5rem))]"
    @apply="apply"
    @cancel="cancel"
    @clear="clear"
  >
    <template #trigger>
      <Button type="button" size="sm" variant="outline" class="relative shrink-0">
        <Search class="mr-2 size-4" />
        {{ t('app.search.button') }}
        <ListFilter class="ml-2 size-4 opacity-60" />
        <span
          v-if="hasFilters"
          class="bg-danger absolute -top-0.5 -right-0.5 size-1.5 rounded-full"
        />
      </Button>
    </template>
    <div class="grid gap-3 pb-3">
      <label class="grid gap-1.5 text-sm">
        <span>{{ t('app.filters.text') }}</span>
        <Input
          ref="queryInput"
          v-model="draft.q"
          type="search"
          :placeholder="t('app.search.placeholder')"
          autocomplete="off"
        />
      </label>
      <MultiSelectFilter
        v-model="draft.kinds"
        :options="kindOptions"
        :label="t('app.search.kindFilter')"
        :all-label="t('app.search.allKinds')"
        :searchable="catalog.length > SEARCH_KINDS.length"
      />
      <MultiSelectFilter
        v-model="draft.calendarIds"
        :options="calendarOptions"
        :label="t('app.search.calendarFilter')"
        :all-label="t('app.search.allCalendars')"
        :searchable="true"
      />
      <MultiSelectFilter
        v-model="draft.tags"
        :options="tagOptions"
        :label="t('app.search.tagFilter')"
        :all-label="t('app.search.allTags')"
        :searchable="true"
      />
      <div class="grid grid-cols-2 gap-2">
        <label class="grid gap-1.5 text-sm">
          <span>{{ t('app.search.after') }}</span>
          <Input v-model="draft.after" type="date" />
        </label>
        <label class="grid gap-1.5 text-sm">
          <span>{{ t('app.search.before') }}</span>
          <Input v-model="draft.before" type="date" />
        </label>
      </div>
      <MultiSelectFilter
        v-model="draft.statuses"
        :options="statusOptions"
        :label="t('app.search.status')"
        :all-label="t('app.search.statusAll')"
      />
      <MultiSelectFilter
        v-model="draft.priorityBands"
        :options="priorityOptions"
        :label="t('app.search.priority')"
        :all-label="t('app.search.priorityAll')"
      />
    </div>
  </FilterPopover>
</template>
