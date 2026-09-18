<script setup lang="ts">
import { computed, ref } from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'
import { ChevronDown, ListFilter } from '@lucide/vue'

import { isApiError } from '@/api/client'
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
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from '@/components/ui/sheet'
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

const view = defineModel<TaskView>('view', { default: 'today' })
const calendarIds = defineModel<number[]>('calendarIds', { default: () => [] })
const tags = defineModel<string[]>('tags', { default: () => [] })
const priorities = defineModel<PriorityBand[]>('priorities', { default: () => [] })
const overdue = defineModel<boolean>('overdue', { default: false })
const sortKeys = defineModel<TaskSortKey[]>('sortKeys', { default: () => [] })

const { t } = useI18n()
const filtersOpen = ref(false)
const filtersExpanded = ref(false)

const calendarsQuery = useQuery({
  queryKey: queryKeys.collections.calendar,
  queryFn: ({ signal }) => fetchCalendars(signal),
})
const tagsQuery = useQuery({
  queryKey: queryKeys.tags.all,
  queryFn: ({ signal }) => fetchTags(signal),
})

const calendars = computed(() => calendarsQuery.data.value?.items ?? [])
const tagItems = computed(() => tagsQuery.data.value?.items ?? [])
const showOverdue = computed(() => view.value === 'today' || view.value === 'all')

function onView(value: string | number): void {
  if (typeof value !== 'string' || !(TASK_VIEWS as readonly string[]).includes(value)) return
  const next = value as TaskView
  view.value = next
  if (next !== 'today' && next !== 'all') overdue.value = false
}

function toggleCalendar(id: number, checked: boolean): void {
  const next = new Set(calendarIds.value)
  if (checked) next.add(id)
  else next.delete(id)
  calendarIds.value = [...next].sort((a, b) => a - b)
}

function toggleTag(name: string, checked: boolean): void {
  const next = new Set(tags.value)
  if (checked) next.add(name)
  else next.delete(name)
  tags.value = [...next].sort((a, b) => a.localeCompare(b))
}

function togglePriority(band: PriorityBand, checked: boolean): void {
  const next = new Set(priorities.value)
  if (checked) next.add(band)
  else next.delete(band)
  priorities.value = PRIORITY_BANDS.filter((item) => next.has(item))
}

function clearCalendars(): void {
  calendarIds.value = []
}

function clearTags(): void {
  tags.value = []
}

function clearPriorities(): void {
  priorities.value = []
}

function clearFilters(): void {
  calendarIds.value = []
  tags.value = []
  priorities.value = []
  overdue.value = false
}

const hasFilters = computed(
  () =>
    calendarIds.value.length > 0 ||
    tags.value.length > 0 ||
    priorities.value.length > 0 ||
    overdue.value,
)

function priorityBandLabel(band: PriorityBand): string {
  if (band === 'none') return t('app.tasks.filter.priorityUnset')
  return t(`app.tasks.priority.${band}`)
}

const calendarLabel = computed(() => {
  const selected = calendarIds.value
  if (selected.length === 0) return t('app.tasks.filter.calendarAll')
  if (selected.length === 1) {
    return calendars.value.find((item) => item.id === selected[0])?.name ?? t('app.tasks.filter.calendar')
  }
  return t('app.tasks.filter.calendarCount', { n: selected.length })
})

const tagLabel = computed(() => {
  const selected = tags.value
  if (selected.length === 0) return t('app.tasks.filter.tagAll')
  if (selected.length === 1) return `#${selected[0]}`
  return t('app.tasks.filter.tagCount', { n: selected.length })
})

const priorityLabel = computed(() => {
  const selected = priorities.value
  if (selected.length === 0) return t('app.tasks.filter.priorityAll')
  const only = selected[0]
  if (selected.length === 1 && only) return priorityBandLabel(only)
  return t('app.tasks.filter.priorityCount', { n: selected.length })
})

const unusedSortFields = computed(() =>
  TASK_SORT_FIELDS.filter((field) => !sortKeys.value.some((key) => key.field === field)),
)

const sortLabel = computed(() => {
  if (sortKeys.value.length === 0) return t('app.tasks.sort.default')
  return sortKeys.value.map((key) => t(`app.tasks.sort.${key.field}`)).join(' → ')
})

function addSortKey(field: TaskSortField): void {
  if (sortKeys.value.some((key) => key.field === field)) return
  sortKeys.value = [...sortKeys.value, { field, dir: 'asc' }]
}

function setSortDir(index: number, dir: TaskSortDir): void {
  sortKeys.value = sortKeys.value.map((key, i) => (i === index ? { ...key, dir } : key))
}

function removeSortKey(index: number): void {
  sortKeys.value = sortKeys.value.filter((_, i) => i !== index)
}

function resetSort(): void {
  sortKeys.value = []
}

const emit = defineEmits<{
  selectPreset: [payload: { keys: TaskSortKey[]; presetId: number }]
}>()

const queryClient = useQueryClient()
const toasts = useToast()
const presetName = ref('')

const presetsQuery = useQuery({
  queryKey: queryKeys.taskSortPresets.all,
  queryFn: ({ signal }) => fetchTaskSortPresets(signal),
})
const presets = computed(() => presetsQuery.data.value?.items ?? [])

function asKeys(keys: TaskSortPresetOut['keys']): TaskSortKey[] {
  return keys as TaskSortKey[]
}

function applyPreset(preset: TaskSortPresetOut): void {
  emit('selectPreset', { keys: asKeys(preset.keys), presetId: preset.id })
}

function toastError(error: unknown): void {
  toasts.error(isApiError(error) ? error.message : t('common.error.generic'))
}

async function savePreset(): Promise<void> {
  const name = presetName.value.trim()
  if (!name) return
  try {
    const created = await createTaskSortPreset({
      name,
      keys: sortKeys.value,
      is_default: false,
    })
    presetName.value = ''
    await queryClient.invalidateQueries({ queryKey: queryKeys.taskSortPresets.all })
    emit('selectPreset', { keys: asKeys(created.keys), presetId: created.id })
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
  <div class="flex w-full min-w-0 flex-col gap-2">
    <div class="flex min-w-0 items-center gap-2">
      <Tabs :model-value="view" class="min-w-0 flex-1 gap-0" @update:model-value="onView">
        <TabsList class="h-auto flex-wrap justify-start">
          <TabsTrigger v-for="item in TASK_VIEWS" :key="item" :value="item">
            {{ t(`app.tasks.view.${item}`) }}
          </TabsTrigger>
        </TabsList>
      </Tabs>
      <Button
        type="button"
        size="icon-sm"
        variant="outline"
        class="relative hidden shrink-0 md:inline-flex"
        :aria-expanded="filtersExpanded"
        :aria-label="t('app.tasks.filter.button')"
        @click="filtersExpanded = !filtersExpanded"
      >
        <ListFilter class="size-4" />
        <span
          v-if="hasFilters"
          class="bg-danger absolute -top-0.5 -right-0.5 size-1.5 rounded-full"
        />
      </Button>
      <Sheet v-model:open="filtersOpen">
        <SheetTrigger as-child>
          <Button type="button" size="sm" variant="outline" class="relative md:hidden">
            {{ t('app.tasks.filter.button') }}
            <span
              v-if="hasFilters"
              class="bg-danger absolute -top-0.5 -right-0.5 size-1.5 rounded-full"
            />
          </Button>
        </SheetTrigger>
        <SheetContent class="z-overlay flex flex-col gap-3">
          <SheetHeader>
            <SheetTitle>{{ t('app.tasks.filter.button') }}</SheetTitle>
          </SheetHeader>
          <DropdownMenu>
            <DropdownMenuTrigger as-child>
              <Button type="button" size="sm" variant="outline" class="w-full justify-between">
                <span class="truncate">{{ calendarLabel }}</span>
                <ChevronDown class="size-4 opacity-50" />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem @select="clearCalendars">
                {{ t('app.tasks.filter.calendarAll') }}
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuCheckboxItem
                v-for="item in calendars"
                :key="item.id"
                :model-value="calendarIds.includes(item.id)"
                @update:model-value="toggleCalendar(item.id, $event)"
              >
                {{ item.name }}
              </DropdownMenuCheckboxItem>
            </DropdownMenuContent>
          </DropdownMenu>
          <DropdownMenu>
            <DropdownMenuTrigger as-child>
              <Button type="button" size="sm" variant="outline" class="w-full justify-between">
                <span class="truncate">{{ tagLabel }}</span>
                <ChevronDown class="size-4 opacity-50" />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem @select="clearTags">
                {{ t('app.tasks.filter.tagAll') }}
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuCheckboxItem
                v-for="item in tagItems"
                :key="item.name"
                :model-value="tags.includes(item.name)"
                @update:model-value="toggleTag(item.name, $event)"
              >
                #{{ item.display_name }}
              </DropdownMenuCheckboxItem>
            </DropdownMenuContent>
          </DropdownMenu>
          <DropdownMenu>
            <DropdownMenuTrigger as-child>
              <Button type="button" size="sm" variant="outline" class="w-full justify-between">
                <span class="truncate">{{ priorityLabel }}</span>
                <ChevronDown class="size-4 opacity-50" />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem @select="clearPriorities">
                {{ t('app.tasks.filter.priorityAll') }}
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuCheckboxItem
                v-for="band in PRIORITY_BANDS"
                :key="band"
                :model-value="priorities.includes(band)"
                @update:model-value="togglePriority(band, $event)"
              >
                {{ priorityBandLabel(band) }}
              </DropdownMenuCheckboxItem>
            </DropdownMenuContent>
          </DropdownMenu>
          <DropdownMenu>
            <DropdownMenuTrigger as-child>
              <Button
                type="button"
                size="sm"
                variant="outline"
                class="w-full justify-between"
                :aria-label="t('app.tasks.sort.sort')"
              >
                <span class="truncate">{{ sortLabel }}</span>
                <ChevronDown class="size-4 opacity-50" />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem
                v-for="(key, index) in sortKeys"
                :key="key.field"
                class="justify-between gap-2"
                @select.prevent="setSortDir(index, key.dir === 'asc' ? 'desc' : 'asc')"
              >
                <span>{{ t(`app.tasks.sort.${key.field}`) }} · {{ t(`app.tasks.sort.${key.dir}`) }}</span>
                <button type="button" class="opacity-60" @click.stop="removeSortKey(index)">×</button>
              </DropdownMenuItem>
              <DropdownMenuSeparator v-if="sortKeys.length > 0 && unusedSortFields.length > 0" />
              <DropdownMenuItem
                v-for="field in unusedSortFields"
                :key="field"
                @select.prevent="addSortKey(field)"
              >
                {{ t(`app.tasks.sort.${field}`) }}
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem @select="resetSort">
                {{ t('app.tasks.sort.reset') }}
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuLabel>{{ t('app.tasks.sort.presets') }}</DropdownMenuLabel>
              <DropdownMenuItem
                v-for="preset in presets"
                :key="preset.id"
                class="justify-between gap-2"
                @select.prevent="applyPreset(preset)"
              >
                <span class="truncate">
                  {{ preset.name }}
                  <span v-if="preset.is_default" class="opacity-60">
                    · {{ t('app.tasks.sort.defaultBadge') }}
                  </span>
                </span>
                <span class="flex shrink-0 gap-1">
                  <button type="button" class="opacity-60" @click.stop="setDefault(preset.id)">
                    {{ t('app.tasks.sort.setDefault') }}
                  </button>
                  <button type="button" class="opacity-60" @click.stop="removePreset(preset.id)">×</button>
                </span>
              </DropdownMenuItem>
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
          <Button
            v-if="showOverdue"
            type="button"
            size="sm"
            :variant="overdue ? 'default' : 'outline'"
            :aria-pressed="overdue"
            @click="overdue = !overdue"
          >
            {{ t('app.tasks.filter.overdueOnly') }}
          </Button>
          <Button v-if="hasFilters" type="button" size="sm" variant="ghost" @click="clearFilters">
            {{ t('app.tasks.filter.clear') }}
          </Button>
        </SheetContent>
      </Sheet>
    </div>
    <div v-if="filtersExpanded" class="hidden items-center gap-2 md:flex">
      <DropdownMenu>
        <DropdownMenuTrigger as-child>
          <Button type="button" size="sm" variant="outline" class="h-8 max-w-40">
            <span class="truncate">{{ calendarLabel }}</span>
            <ChevronDown class="size-4 opacity-50" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuItem @select="clearCalendars">
            {{ t('app.tasks.filter.calendarAll') }}
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuCheckboxItem
            v-for="item in calendars"
            :key="item.id"
            :model-value="calendarIds.includes(item.id)"
            @update:model-value="toggleCalendar(item.id, $event)"
          >
            {{ item.name }}
          </DropdownMenuCheckboxItem>
        </DropdownMenuContent>
      </DropdownMenu>
      <DropdownMenu>
        <DropdownMenuTrigger as-child>
          <Button type="button" size="sm" variant="outline" class="h-8 max-w-40">
            <span class="truncate">{{ tagLabel }}</span>
            <ChevronDown class="size-4 opacity-50" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuItem @select="clearTags">
            {{ t('app.tasks.filter.tagAll') }}
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuCheckboxItem
            v-for="item in tagItems"
            :key="item.name"
            :model-value="tags.includes(item.name)"
            @update:model-value="toggleTag(item.name, $event)"
          >
            #{{ item.display_name }}
          </DropdownMenuCheckboxItem>
        </DropdownMenuContent>
      </DropdownMenu>
      <DropdownMenu>
        <DropdownMenuTrigger as-child>
          <Button
            type="button"
            size="sm"
            variant="outline"
            class="h-8 max-w-40"
            data-priority-filter
          >
            <span class="truncate">{{ priorityLabel }}</span>
            <ChevronDown class="size-4 opacity-50" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuItem @select="clearPriorities">
            {{ t('app.tasks.filter.priorityAll') }}
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuCheckboxItem
            v-for="band in PRIORITY_BANDS"
            :key="band"
            :model-value="priorities.includes(band)"
            @update:model-value="togglePriority(band, $event)"
          >
            {{ priorityBandLabel(band) }}
          </DropdownMenuCheckboxItem>
        </DropdownMenuContent>
      </DropdownMenu>
      <DropdownMenu>
        <DropdownMenuTrigger as-child>
          <Button
            type="button"
            size="sm"
            variant="outline"
            class="h-8 max-w-48"
            data-task-sort
            :aria-label="t('app.tasks.sort.sort')"
          >
            <span class="truncate">{{ sortLabel }}</span>
            <ChevronDown class="size-4 opacity-50" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuItem
            v-for="(key, index) in sortKeys"
            :key="key.field"
            class="justify-between gap-2"
            @select.prevent="setSortDir(index, key.dir === 'asc' ? 'desc' : 'asc')"
          >
            <span>{{ t(`app.tasks.sort.${key.field}`) }} · {{ t(`app.tasks.sort.${key.dir}`) }}</span>
            <button type="button" class="opacity-60" @click.stop="removeSortKey(index)">×</button>
          </DropdownMenuItem>
          <DropdownMenuSeparator v-if="sortKeys.length > 0 && unusedSortFields.length > 0" />
          <DropdownMenuItem
            v-for="field in unusedSortFields"
            :key="field"
            @select.prevent="addSortKey(field)"
          >
            {{ t(`app.tasks.sort.${field}`) }}
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem @select="resetSort">
            {{ t('app.tasks.sort.reset') }}
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuLabel>{{ t('app.tasks.sort.presets') }}</DropdownMenuLabel>
          <DropdownMenuItem
            v-for="preset in presets"
            :key="preset.id"
            class="justify-between gap-2"
            @select.prevent="applyPreset(preset)"
          >
            <span class="truncate">
              {{ preset.name }}
              <span v-if="preset.is_default" class="opacity-60">
                · {{ t('app.tasks.sort.defaultBadge') }}
              </span>
            </span>
            <span class="flex shrink-0 gap-1">
              <button type="button" class="opacity-60" @click.stop="setDefault(preset.id)">
                {{ t('app.tasks.sort.setDefault') }}
              </button>
              <button type="button" class="opacity-60" @click.stop="removePreset(preset.id)">×</button>
            </span>
          </DropdownMenuItem>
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
      <Button
        v-if="showOverdue"
        type="button"
        size="sm"
        :variant="overdue ? 'default' : 'outline'"
        :aria-pressed="overdue"
        @click="overdue = !overdue"
      >
        {{ t('app.tasks.filter.overdueOnly') }}
      </Button>
      <Button v-if="hasFilters" type="button" size="sm" variant="ghost" @click="clearFilters">
        {{ t('app.tasks.filter.clear') }}
      </Button>
    </div>
  </div>
</template>
