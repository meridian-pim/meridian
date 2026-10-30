<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'
import { ChevronDown } from '@lucide/vue'

import { fetchTags } from '@/api/tags'
import { queryKeys } from '@/api/queryKeys'
import {
  SEARCH_KINDS,
  isFirstPartySearchKind,
  isPluginSearchKind,
  type SearchPriorityOp,
  type SearchStatus,
  type SearchUrlKind,
} from '@/components/search/urlState'
import { PRIORITY_BANDS, type PriorityBand } from '@/components/tasks/priority'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Input } from '@/components/ui/input'
import { orderTagNames } from '@/lib/tags'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'

const props = withDefaults(
  defineProps<{
    pluginKinds?: readonly string[]
  }>(),
  { pluginKinds: () => [] },
)

const kinds = defineModel<SearchUrlKind[]>('kinds', { default: () => [] })
const tags = defineModel<string[]>('tags', { default: () => [] })
const after = defineModel<string>('after', { default: '' })
const before = defineModel<string>('before', { default: '' })
const status = defineModel<SearchStatus>('status', { default: '' })
const priorityOp = defineModel<SearchPriorityOp>('priorityOp', { default: 'eq' })
const priorityBand = defineModel<PriorityBand | ''>('priorityBand', { default: '' })
const priorityBandTo = defineModel<PriorityBand | ''>('priorityBandTo', { default: '' })

const { t } = useI18n()

const tagsQuery = useQuery({
  queryKey: queryKeys.tags.all,
  queryFn: ({ signal }) => fetchTags(signal),
})

const tagItems = computed(() => tagsQuery.data.value?.items ?? [])
const tagsOpen = ref(false)
const tagQuery = ref('')

watch(tagsOpen, (open) => {
  if (!open) tagQuery.value = ''
})

const visibleTags = computed(() => {
  const q = tagQuery.value.trim().toLowerCase()
  const selected = new Set(tags.value)
  const hit = (name: string, display: string) =>
    !q || name.toLowerCase().includes(q) || display.toLowerCase().includes(q)
  return tagItems.value.filter(
    (item) => selected.has(item.name) || hit(item.name, item.display_name),
  )
})

const catalog = computed(() => {
  const extra: string[] = []
  const seen = new Set<string>(SEARCH_KINDS)
  for (const kind of props.pluginKinds) {
    if (!isPluginSearchKind(kind) || seen.has(kind)) continue
    seen.add(kind)
    extra.push(kind)
  }
  return [...SEARCH_KINDS, ...extra]
})

function isKindOn(kind: string): boolean {
  return kinds.value.length === 0 || kinds.value.includes(kind)
}

function toggleKind(kind: string): void {
  const current = kinds.value
  if (current.length === 1 && current[0] === kind) {
    kinds.value = []
    return
  }
  kinds.value = catalog.value.filter((item) => item === kind)
}

function kindLabel(kind: string): string {
  if (isFirstPartySearchKind(kind)) return t(`app.search.kind.${kind}`)
  return t('app.search.pluginKind', { kind })
}

function toggleTag(name: string, checked: boolean): void {
  const next = new Set(tags.value)
  if (checked) next.add(name)
  else next.delete(name)
  tags.value = [...next].sort((a, b) => a.localeCompare(b))
}

function onTagChecked(name: string, checked: boolean | 'indeterminate'): void {
  toggleTag(name, checked === true)
}

function clearTags(): void {
  tags.value = []
}

function asString(value: unknown): string {
  return typeof value === 'string' ? value : String(value ?? '')
}

function onPriorityOp(value: unknown): void {
  const next = asString(value)
  if (next !== 'eq' && next !== 'gt' && next !== 'lt' && next !== 'range') return
  priorityOp.value = next
  if (next !== 'range') priorityBandTo.value = ''
}

function onPriorityBand(value: unknown): void {
  const next = asString(value)
  priorityBand.value = next === 'all' || !next ? '' : (next as PriorityBand)
}

function onPriorityBandTo(value: unknown): void {
  const next = asString(value)
  priorityBandTo.value = next === 'all' || !next ? '' : (next as PriorityBand)
}

const tagLabel = computed(() => {
  if (tags.value.length === 0) return t('app.search.allTags')
  const ordered = orderTagNames(
    tags.value,
    tagItems.value.map((item) => item.name),
  )
  return ordered.map((tag) => `#${tag}`).join(', ')
})

const PRIORITY_OPS: { value: SearchPriorityOp; key: string }[] = [
  { value: 'eq', key: 'priorityOpEq' },
  { value: 'gt', key: 'priorityOpGt' },
  { value: 'lt', key: 'priorityOpLt' },
  { value: 'range', key: 'priorityOpRange' },
]
</script>

<template>
  <div class="flex min-w-0 flex-col gap-2" data-testid="search-filters">
    <div class="flex min-w-0 flex-wrap items-center gap-2">
      <span class="text-content-muted shrink-0 text-xs font-medium">
        {{ t('app.search.filterGroup.kind') }}
      </span>
      <div
        class="flex flex-wrap items-center gap-1"
        role="group"
        :aria-label="t('app.search.kindFilter')"
      >
        <Button
          v-for="kind in catalog"
          :key="kind"
          type="button"
          size="sm"
          :variant="isKindOn(kind) ? 'default' : 'outline'"
          :aria-pressed="isKindOn(kind)"
          @click="toggleKind(kind)"
        >
          {{ kindLabel(kind) }}
        </Button>
      </div>
    </div>

    <div class="flex min-w-0 flex-wrap items-center gap-2">
      <span class="text-content-muted shrink-0 text-xs font-medium">
        {{ t('app.search.filterGroup.tags') }}
      </span>
      <DropdownMenu v-model:open="tagsOpen">
        <DropdownMenuTrigger as-child>
          <Button type="button" size="sm" variant="outline" class="max-w-48 shrink-0">
            <span class="truncate">{{ tagLabel }}</span>
            <ChevronDown class="size-4" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent class="w-56" align="end">
          <div class="p-1" @click.stop>
            <Input
              v-model="tagQuery"
              type="search"
              :placeholder="t('app.search.tagSearch')"
              :aria-label="t('app.search.tagFilter')"
              @keydown.stop
              @click.stop
            />
          </div>
          <DropdownMenuCheckboxItem
            v-for="item in visibleTags"
            :key="item.name"
            :model-value="tags.includes(item.name)"
            @update:model-value="onTagChecked(item.name, $event)"
          >
            #{{ item.display_name }}
          </DropdownMenuCheckboxItem>
          <DropdownMenuSeparator v-if="tags.length > 0" />
          <DropdownMenuItem v-if="tags.length > 0" @select="clearTags">
            {{ t('common.action.clear') }}
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </div>

    <div class="flex min-w-0 flex-wrap items-center gap-2">
      <span class="text-content-muted shrink-0 text-xs font-medium">
        {{ t('app.search.filterGroup.time') }}
      </span>
      <label class="flex items-center gap-1 text-sm">
        <span class="text-content-muted shrink-0">{{ t('app.search.after') }}</span>
        <Input v-model="after" type="date" class="h-8 w-[9.75rem]" />
      </label>
      <label class="flex items-center gap-1 text-sm">
        <span class="text-content-muted shrink-0">{{ t('app.search.before') }}</span>
        <Input v-model="before" type="date" class="h-8 w-[9.75rem]" />
      </label>
    </div>

    <div class="flex min-w-0 flex-wrap items-center gap-2">
      <span class="text-content-muted shrink-0 text-xs font-medium">
        {{ t('app.search.filterGroup.status') }}
      </span>
      <div
        class="flex flex-wrap items-center gap-1"
        role="group"
        :aria-label="t('app.search.status')"
      >
        <Button
          type="button"
          size="sm"
          :variant="status === '' ? 'default' : 'outline'"
          :aria-pressed="status === ''"
          @click="status = ''"
        >
          {{ t('app.search.statusAll') }}
        </Button>
        <Button
          type="button"
          size="sm"
          :variant="status === 'todo' ? 'default' : 'outline'"
          :aria-pressed="status === 'todo'"
          @click="status = 'todo'"
        >
          {{ t('app.search.statusTodo') }}
        </Button>
        <Button
          type="button"
          size="sm"
          :variant="status === 'done' ? 'default' : 'outline'"
          :aria-pressed="status === 'done'"
          @click="status = 'done'"
        >
          {{ t('app.search.statusDone') }}
        </Button>
      </div>
    </div>

    <div class="flex min-w-0 flex-wrap items-center gap-2">
      <span class="text-content-muted shrink-0 text-xs font-medium">
        {{ t('app.search.filterGroup.priority') }}
      </span>
      <Select :model-value="priorityOp" @update:model-value="onPriorityOp">
        <SelectTrigger size="sm" :aria-label="t('app.search.priority')">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem v-for="item in PRIORITY_OPS" :key="item.value" :value="item.value">
            {{ t(`app.search.${item.key}`) }}
          </SelectItem>
        </SelectContent>
      </Select>
      <Select :model-value="priorityBand || 'all'" @update:model-value="onPriorityBand">
        <SelectTrigger size="sm" :aria-label="t('app.search.priority')">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="all">{{ t('app.search.priorityAll') }}</SelectItem>
          <SelectItem v-for="band in PRIORITY_BANDS" :key="band" :value="band">
            {{ t(`app.tasks.priority.${band}`) }}
          </SelectItem>
        </SelectContent>
      </Select>
      <Select
        v-if="priorityOp === 'range'"
        :model-value="priorityBandTo || 'all'"
        @update:model-value="onPriorityBandTo"
      >
        <SelectTrigger size="sm" :aria-label="t('app.search.priorityTo')">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="all">{{ t('app.search.priorityAll') }}</SelectItem>
          <SelectItem v-for="band in PRIORITY_BANDS" :key="band" :value="band">
            {{ t(`app.tasks.priority.${band}`) }}
          </SelectItem>
        </SelectContent>
      </Select>
    </div>
  </div>
</template>
