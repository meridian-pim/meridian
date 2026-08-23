<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'
import { ChevronDown } from '@lucide/vue'

import { fetchTags } from '@/api/tags'
import { queryKeys } from '@/api/queryKeys'
import type { SearchKind } from '@/api/search'
import { SEARCH_KINDS } from '@/components/search/urlState'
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

const kinds = defineModel<SearchKind[]>('kinds', { default: () => [] })
const tags = defineModel<string[]>('tags', { default: () => [] })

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
  return [
    ...tagItems.value.filter((item) => selected.has(item.name)),
    ...tagItems.value.filter((item) => !selected.has(item.name) && hit(item.name, item.display_name)),
  ]
})

function isKindOn(kind: SearchKind): boolean {
  return kinds.value.length === 0 || kinds.value.includes(kind)
}

function toggleKind(kind: SearchKind): void {
  const current = kinds.value
  if (current.length === 1 && current[0] === kind) {
    kinds.value = []
    return
  }
  kinds.value = SEARCH_KINDS.filter((item) => item === kind)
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

const tagLabel = computed(() => {
  if (tags.value.length === 0) return t('app.search.allTags')
  return tags.value.map((tag) => `#${tag}`).join(', ')
})
</script>

<template>
  <div class="flex min-w-0 items-center gap-2">
    <div class="flex items-center gap-1" role="group" :aria-label="t('app.search.kindFilter')">
      <Button
        v-for="kind in SEARCH_KINDS"
        :key="kind"
        type="button"
        size="sm"
        :variant="isKindOn(kind) ? 'default' : 'outline'"
        :aria-pressed="isKindOn(kind)"
        @click="toggleKind(kind)"
      >
        {{ t(`app.search.kind.${kind}`) }}
      </Button>
    </div>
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
</template>
