<script setup lang="ts">
import { computed } from 'vue'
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

const kinds = defineModel<SearchKind[]>('kinds', { default: () => [] })
const tags = defineModel<string[]>('tags', { default: () => [] })

const { t } = useI18n()

const tagsQuery = useQuery({
  queryKey: queryKeys.tags.all,
  queryFn: ({ signal }) => fetchTags(signal),
})

const tagItems = computed(() => tagsQuery.data.value?.items ?? [])

function isKindOn(kind: SearchKind): boolean {
  return kinds.value.length === 0 || kinds.value.includes(kind)
}

function toggleKind(kind: SearchKind): void {
  const current = new Set(kinds.value)
  if (current.size === 0) {
    for (const item of SEARCH_KINDS) {
      if (item !== kind) current.add(item)
    }
    kinds.value = [...current]
    return
  }
  if (current.has(kind)) current.delete(kind)
  else current.add(kind)
  kinds.value = current.size === SEARCH_KINDS.length ? [] : SEARCH_KINDS.filter((item) => current.has(item))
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
        :variant="isKindOn(kind) && kinds.length > 0 ? 'default' : 'outline'"
        :aria-pressed="isKindOn(kind) && kinds.length > 0 ? true : kinds.length === 0 ? false : false"
        @click="toggleKind(kind)"
      >
        {{ t(`app.search.kind.${kind}`) }}
      </Button>
    </div>
    <DropdownMenu>
      <DropdownMenuTrigger as-child>
        <Button type="button" size="sm" variant="outline" class="max-w-48 shrink-0">
          <span class="truncate">{{ tagLabel }}</span>
          <ChevronDown class="size-4" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent class="w-56" align="end">
        <DropdownMenuCheckboxItem
          v-for="item in tagItems"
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
