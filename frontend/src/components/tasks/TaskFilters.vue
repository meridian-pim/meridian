<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'
import { ChevronDown, ListFilter, X } from '@lucide/vue'

import { fetchCalendars } from '@/api/collections'
import { queryKeys } from '@/api/queryKeys'
import { fetchTags } from '@/api/tags'
import {
  createTaskSortPreset,
  deleteTaskSortPreset,
  fetchTaskSortPresets,
  patchTaskSortPreset,
  type TaskSortPresetOut,
} from '@/api/taskSortPresets'
import FilterPopover from '@/components/common/FilterPopover.vue'
import MultiSelectFilter, {
  type MultiSelectOption,
} from '@/components/common/MultiSelectFilter.vue'
import HiddenOverlays from '@/components/overlay/HiddenOverlays.vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { PRIORITY_BANDS, type PriorityBand } from '@/components/tasks/priority'
import {
  TASK_SORT_FIELDS,
  type TaskSortDir,
  type TaskSortField,
  type TaskSortKey,
} from '@/components/tasks/sort'
import { TASK_VIEWS, type TaskView } from '@/components/tasks/urlState'
import { useToast } from '@/composables/useToast'

type FilterDraft = {
  q: string
  calendarIds: number[]
  tags: string[]
  priorities: PriorityBand[]
  overdue: boolean
  startAfter: string
  startBefore: string
  dueAfter: string
  dueBefore: string
}

const props = withDefaults(
  defineProps<{
    view: TaskView
    calendarIds: number[]
    tags: string[]
    priorities: PriorityBand[]
    overdue: boolean
    q?: string
    startAfter?: string
    startBefore?: string
    dueAfter?: string
    dueBefore?: string
    sortKeys?: TaskSortKey[]
  }>(),
  { sortKeys: () => [] },
)

const emit = defineEmits<{
  'update:view': [value: TaskView]
  'apply-filters': [value: FilterDraft]
  'update:sort-keys': [value: TaskSortKey[]]
  'select-preset': [payload: { keys: TaskSortKey[]; presetId: number }]
}>()

const { t } = useI18n()
const queryClient = useQueryClient()
const toasts = useToast()
const filtersOpen = ref(false)
const hiddenOpen = ref(false)
const presetName = ref('')
const draft = ref<FilterDraft>(readCurrent())

function readCurrent(): FilterDraft {
  return {
    q: props.q ?? '',
    calendarIds: [...props.calendarIds],
    tags: [...props.tags],
    priorities: [...props.priorities],
    overdue: props.overdue,
    startAfter: props.startAfter ?? '',
    startBefore: props.startBefore ?? '',
    dueAfter: props.dueAfter ?? '',
    dueBefore: props.dueBefore ?? '',
  }
}

watch(filtersOpen, (open) => {
  if (open) draft.value = readCurrent()
})

const calendarsQuery = useQuery({
  queryKey: queryKeys.collections.calendar,
  queryFn: ({ signal }) => fetchCalendars(signal),
})
const tagsQuery = useQuery({
  queryKey: queryKeys.tags.all,
  queryFn: ({ signal }) => fetchTags(signal),
})
const presetsQuery = useQuery({
  queryKey: queryKeys.taskSortPresets.all,
  queryFn: ({ signal }) => fetchTaskSortPresets(signal),
})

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
const priorityOptions = computed<MultiSelectOption<PriorityBand>[]>(() =>
  PRIORITY_BANDS.map((value) => ({ value, label: t(`app.tasks.priority.${value}`) })),
)
const presets = computed(() => presetsQuery.data.value?.items ?? [])
const showOverdue = computed(() => props.view === 'today' || props.view === 'all')
const hasFilters = computed(
  () =>
    (props.q ?? '').length > 0 ||
    props.calendarIds.length > 0 ||
    props.tags.length > 0 ||
    props.priorities.length > 0 ||
    props.overdue ||
    (props.startAfter ?? '') !== '' ||
    (props.startBefore ?? '') !== '' ||
    (props.dueAfter ?? '') !== '' ||
    (props.dueBefore ?? '') !== '',
)
const unusedSortFields = computed(() =>
  TASK_SORT_FIELDS.filter((field) => !props.sortKeys.some((key) => key.field === field)),
)
const sortLabel = computed(() => {
  if (props.sortKeys.length === 0) return t('app.tasks.sort.default')
  return props.sortKeys.map((key) => t(`app.tasks.sort.${key.field}`)).join(' → ')
})

function onView(value: string | number): void {
  if (typeof value === 'string' && (TASK_VIEWS as readonly string[]).includes(value)) {
    emit('update:view', value as TaskView)
  }
}

function applyFilters(): void {
  emit('apply-filters', {
    ...draft.value,
    q: draft.value.q.trim(),
    calendarIds: [...draft.value.calendarIds].sort((a, b) => a - b),
    tags: [...draft.value.tags].sort((a, b) => a.localeCompare(b)),
    priorities: PRIORITY_BANDS.filter((band) => draft.value.priorities.includes(band)),
  })
}

function clearFilters(): void {
  draft.value = {
    q: '',
    calendarIds: [],
    tags: [],
    priorities: [],
    overdue: false,
    startAfter: '',
    startBefore: '',
    dueAfter: '',
    dueBefore: '',
  }
  applyFilters()
}

function manageHidden(): void {
  filtersOpen.value = false
  hiddenOpen.value = true
}

function onCancel(): void {
  draft.value = readCurrent()
}

function addSortKey(field: TaskSortField): void {
  if (props.sortKeys.some((key) => key.field === field)) return
  emit('update:sort-keys', [...props.sortKeys, { field, dir: 'asc' }])
}

function setSortDir(index: number, dir: TaskSortDir): void {
  emit(
    'update:sort-keys',
    props.sortKeys.map((key, i) => (i === index ? { ...key, dir } : key)),
  )
}

function removeSortKey(index: number): void {
  emit(
    'update:sort-keys',
    props.sortKeys.filter((_, i) => i !== index),
  )
}

function resetSort(): void {
  emit('update:sort-keys', [])
}

function asKeys(keys: TaskSortPresetOut['keys']): TaskSortKey[] {
  return keys as TaskSortKey[]
}

function applyPreset(preset: TaskSortPresetOut): void {
  emit('select-preset', { keys: asKeys(preset.keys), presetId: preset.id })
}

function toastError(error: unknown): void {
  toasts.error(error instanceof Error ? error.message : t('common.error.generic'))
}

async function savePreset(): Promise<void> {
  const name = presetName.value.trim()
  if (!name) return
  try {
    const created = await createTaskSortPreset({ name, keys: props.sortKeys, is_default: false })
    presetName.value = ''
    await queryClient.invalidateQueries({ queryKey: queryKeys.taskSortPresets.all })
    applyPreset(created)
    toasts.success(t('app.tasks.sort.saved'))
  } catch (error) {
    toastError(error)
  }
}

async function setDefault(id: number): Promise<void> {
  try {
    await patchTaskSortPreset(id, { is_default: true })
    await queryClient.invalidateQueries({ queryKey: queryKeys.taskSortPresets.all })
  } catch (error) {
    toastError(error)
  }
}

async function removePreset(id: number): Promise<void> {
  try {
    await deleteTaskSortPreset(id)
    await queryClient.invalidateQueries({ queryKey: queryKeys.taskSortPresets.all })
    toasts.success(t('app.tasks.sort.deleted'))
  } catch (error) {
    toastError(error)
  }
}
</script>

<template>
  <div class="flex min-w-0 items-center gap-2">
    <Tabs :model-value="view" class="min-w-0 flex-1 gap-0" @update:model-value="onView">
      <TabsList class="h-auto flex-wrap justify-start">
        <TabsTrigger v-for="item in TASK_VIEWS" :key="item" :value="item">
          {{ t(`app.tasks.view.${item}`) }}
        </TabsTrigger>
      </TabsList>
    </Tabs>
    <FilterPopover
      v-model:open="filtersOpen"
      :title="t('app.tasks.filter.button')"
      :active="hasFilters"
      can-clear
      @apply="applyFilters"
      @cancel="onCancel"
      @clear="clearFilters"
    >
      <template #trigger>
        <Button
          type="button"
          size="icon-sm"
          variant="outline"
          class="relative shrink-0"
          :aria-label="t('app.tasks.filter.button')"
        >
          <ListFilter class="size-4" />
          <span
            v-if="hasFilters"
            class="bg-danger absolute -top-0.5 -right-0.5 size-1.5 rounded-full"
          />
        </Button>
      </template>
      <div class="grid gap-3 pb-3">
        <label class="grid gap-1.5 text-sm">
          <span>{{ t('app.filters.text') }}</span>
          <Input v-model="draft.q" type="search" :placeholder="t('app.tasks.filter.search')" />
        </label>
        <MultiSelectFilter
          v-model="draft.calendarIds"
          :options="calendarOptions"
          :label="t('app.tasks.filter.calendar')"
          :all-label="t('app.tasks.filter.calendarAll')"
          :searchable="true"
        />
        <MultiSelectFilter
          v-model="draft.tags"
          :options="tagOptions"
          :label="t('app.tasks.filter.tag')"
          :all-label="t('app.tasks.filter.tagAll')"
          :searchable="true"
        />
        <MultiSelectFilter
          v-model="draft.priorities"
          :options="priorityOptions"
          :label="t('app.tasks.filter.priority')"
          :all-label="t('app.tasks.filter.priorityAll')"
        />
        <label class="grid gap-1.5 text-sm">
          <span>{{ t('app.filters.startFrom') }}</span>
          <Input v-model="draft.startAfter" type="date" />
        </label>
        <label class="grid gap-1.5 text-sm">
          <span>{{ t('app.filters.startTo') }}</span>
          <Input v-model="draft.startBefore" type="date" />
        </label>
        <label class="grid gap-1.5 text-sm">
          <span>{{ t('app.filters.dueFrom') }}</span>
          <Input v-model="draft.dueAfter" type="date" />
        </label>
        <label class="grid gap-1.5 text-sm">
          <span>{{ t('app.filters.dueTo') }}</span>
          <Input v-model="draft.dueBefore" type="date" />
        </label>
        <Button
          v-if="showOverdue"
          type="button"
          size="sm"
          class="justify-start"
          :variant="draft.overdue ? 'default' : 'outline'"
          :aria-pressed="draft.overdue"
          @click="draft.overdue = !draft.overdue"
        >
          {{ t('app.tasks.filter.overdueOnly') }}
        </Button>
        <Button type="button" variant="outline" size="sm" @click="manageHidden">
          {{ t('app.calendar.overlayInfo.hiddenItems') }}
        </Button>
      </div>
    </FilterPopover>
    <HiddenOverlays v-model:open="hiddenOpen" external-trigger />
    <DropdownMenu>
      <DropdownMenuTrigger as-child>
        <Button type="button" size="sm" variant="outline" class="h-8 max-w-48 min-w-0">
          <span class="truncate">{{ sortLabel }}</span>
          <ChevronDown class="ml-2 size-4 shrink-0 opacity-50" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" class="max-h-[min(70vh,32rem)] overflow-y-auto">
        <div v-for="(key, index) in sortKeys" :key="key.field" class="flex items-center gap-1">
          <DropdownMenuItem
            class="flex-1 justify-between"
            @select.prevent="setSortDir(index, key.dir === 'asc' ? 'desc' : 'asc')"
          >
            <span>{{ t(`app.tasks.sort.${key.field}`) }}</span>
            <span class="text-content-muted">{{ t(`app.tasks.sort.${key.dir}`) }}</span>
          </DropdownMenuItem>
          <DropdownMenuItem
            :aria-label="t('app.tasks.sort.remove', { name: t(`app.tasks.sort.${key.field}`) })"
            @select.prevent="removeSortKey(index)"
            ><X
          /></DropdownMenuItem>
        </div>
        <DropdownMenuSeparator v-if="sortKeys.length > 0 && unusedSortFields.length > 0" />
        <DropdownMenuItem
          v-for="field in unusedSortFields"
          :key="field"
          @select.prevent="addSortKey(field)"
        >
          {{ t(`app.tasks.sort.${field}`) }}
        </DropdownMenuItem>
        <DropdownMenuSeparator />
        <DropdownMenuItem @select="resetSort">{{ t('app.tasks.sort.reset') }}</DropdownMenuItem>
        <DropdownMenuSeparator />
        <DropdownMenuLabel>{{ t('app.tasks.sort.presets') }}</DropdownMenuLabel>
        <div v-for="preset in presets" :key="preset.id" class="flex items-center gap-1">
          <DropdownMenuItem class="min-w-0 flex-1" @select.prevent="applyPreset(preset)">
            <span class="truncate">{{ preset.name }}</span>
            <span v-if="preset.is_default" class="text-content-muted">{{
              t('app.tasks.sort.defaultBadge')
            }}</span>
          </DropdownMenuItem>
          <DropdownMenuItem @select.prevent="setDefault(preset.id)">
            {{ t('app.tasks.sort.setDefault') }}
          </DropdownMenuItem>
          <DropdownMenuItem
            variant="destructive"
            :aria-label="t('app.tasks.sort.remove', { name: preset.name })"
            @select.prevent="removePreset(preset.id)"
            ><X
          /></DropdownMenuItem>
        </div>
        <div class="flex items-center gap-1 px-2 py-1" @pointerdown.stop>
          <Input
            v-model="presetName"
            class="h-7"
            :placeholder="t('app.tasks.sort.presetName')"
            @keydown.enter.prevent="savePreset"
          />
          <Button
            type="button"
            size="sm"
            class="h-7 px-2"
            :disabled="!presetName.trim()"
            @click="savePreset"
          >
            {{ t('app.tasks.sort.savePreset') }}
          </Button>
        </div>
      </DropdownMenuContent>
    </DropdownMenu>
  </div>
</template>
