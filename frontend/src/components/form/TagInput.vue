<script setup lang="ts">
import { computed, nextTick, ref, useId } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'
import { Hash, Plus } from '@lucide/vue'

import { fetchTags } from '@/api/tags'
import { queryKeys } from '@/api/queryKeys'
import {
  TagsInput,
  TagsInputInput,
  TagsInputItem,
  TagsInputItemDelete,
  TagsInputItemText,
} from '@/components/ui/tags-input'
import { Label } from '@/components/ui/label'
import { Popover, PopoverAnchor, PopoverContent } from '@/components/ui/popover'
import { useTagColors } from '@/composables/useTagColors'
import { extractHashtags, normalizeTagName, orderTagNames, tagBadgeStyle } from '@/lib/tags'

const tags = defineModel<string[]>({ default: () => [] })

const { t } = useI18n()
const draft = ref('')
const listOpen = ref(false)
const selectedIndex = ref(0)
const fieldRef = ref<HTMLElement | null>(null)
const suppressClose = ref(false)
const inputId = useId()
const listboxId = useId()

const tagsQuery = useQuery({
  queryKey: queryKeys.tags.all,
  queryFn: ({ signal }) => fetchTags(signal),
})
const { colorFor } = useTagColors()

const taken = computed(() => new Set(tags.value.map(normalizeTagName)))
const orderedTags = computed(() =>
  orderTagNames(
    tags.value,
    (tagsQuery.data.value?.items ?? []).map((tag) => tag.name),
  ),
)

const query = computed(() => normalizeTagName(draft.value.replace(/^#/, '')))

const catalogMatches = computed(() => {
  const q = query.value
  return (tagsQuery.data.value?.items ?? []).filter((tag) => {
    if (taken.value.has(tag.name)) return false
    if (!q) return true
    return tag.name.includes(q) || tag.display_name.toLowerCase().includes(q)
  })
})

const canCreate = computed(() => {
  const raw = draft.value.replace(/^#/, '').trim()
  if (!raw) return false
  const normalized = normalizeTagName(raw)
  if (taken.value.has(normalized)) return false
  return !(tagsQuery.data.value?.items ?? []).some((tag) => tag.name === normalized)
})

interface Suggestion {
  key: string
  label: string
  value: string
  isNew?: boolean
}

const suggestions = computed<Suggestion[]>(() => {
  const items: Suggestion[] = catalogMatches.value.slice(0, 8).map((tag) => ({
    key: `tag:${tag.name}`,
    label: `#${tag.display_name}`,
    value: tag.display_name,
  }))
  if (canCreate.value) {
    const raw = draft.value.replace(/^#/, '').trim()
    items.push({
      key: `new:${normalizeTagName(raw)}`,
      label: `#${raw}`,
      value: raw,
      isNew: true,
    })
  }
  return items
})

const open = computed(() => listOpen.value && suggestions.value.length > 0)

function commitTags(next: readonly unknown[]): void {
  const seen = new Set<string>()
  const out: string[] = []
  for (const raw of next) {
    const name = String(raw ?? '')
      .replace(/^#/, '')
      .trim()
    const normalized = normalizeTagName(name)
    if (!normalized || seen.has(normalized)) continue
    seen.add(normalized)
    out.push(name)
  }
  tags.value = out
}

function addTag(raw: string): void {
  const { tags: trailing } = extractHashtags(`#${raw.replace(/^#/, '').trim()}`)
  const name = trailing[0] ?? raw.replace(/^#/, '').trim()
  commitTags([...tags.value, name])
  draft.value = ''
  selectedIndex.value = 0
  void nextTick(() => {
    const input = document.getElementById(inputId)
    if (input instanceof HTMLInputElement) input.value = ''
  })
}

function onInput(event: Event): void {
  const target = event.target
  draft.value = target instanceof HTMLInputElement ? target.value : ''
  listOpen.value = true
  selectedIndex.value = 0
}

function onFocus(): void {
  listOpen.value = true
}

function onOpenChange(next: boolean): void {
  if (!next && suppressClose.value) return
  listOpen.value = next
}

function isEventInsideField(event: Event): boolean {
  const detail = 'detail' in event ? event.detail : null
  const original =
    detail && typeof detail === 'object' && 'originalEvent' in detail
      ? (detail as { originalEvent: Event }).originalEvent
      : event
  const target = original.target
  return target instanceof Node && !!fieldRef.value?.contains(target)
}

function onFieldPointerDown(): void {
  suppressClose.value = true
  window.setTimeout(() => {
    suppressClose.value = false
  }, 0)
}

function onDismissOutside(event: Event): void {
  if (isEventInsideField(event)) event.preventDefault()
}

function applySuggestion(item: Suggestion): void {
  addTag(item.value)
  listOpen.value = false
}

function onKeydown(event: KeyboardEvent): void {
  if (event.key === 'Escape' && open.value) {
    event.preventDefault()
    listOpen.value = false
    return
  }
  if (!open.value) return
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault()
    const direction = event.key === 'ArrowDown' ? 1 : -1
    selectedIndex.value =
      (selectedIndex.value + direction + suggestions.value.length) % suggestions.value.length
    return
  }
  if (event.key === 'Enter' && !event.isComposing) {
    const item = suggestions.value[selectedIndex.value]
    if (!item) return
    event.preventDefault()
    event.stopPropagation()
    applySuggestion(item)
  }
}
</script>

<template>
  <div class="flex flex-col gap-1">
    <Label :for="inputId">{{ t('form.tags.label') }}</Label>
    <Popover :open="open" :modal="false" @update:open="onOpenChange">
      <PopoverAnchor as-child>
        <div ref="fieldRef" class="w-full" @pointerdown.stop="onFieldPointerDown">
          <TagsInput
            :model-value="orderedTags"
            class="min-h-9 w-full"
            @update:model-value="commitTags"
          >
            <TagsInputItem
              v-for="tag in orderedTags"
              :key="normalizeTagName(tag)"
              :value="tag"
              :style="tagBadgeStyle(colorFor(tag))"
            >
              <TagsInputItemText>#{{ tag }}</TagsInputItemText>
              <TagsInputItemDelete :aria-label="t('form.tags.remove', { name: tag })" />
            </TagsInputItem>
            <TagsInputInput
              :id="inputId"
              :placeholder="t('form.tags.placeholder')"
              :aria-label="t('form.tags.label')"
              role="combobox"
              aria-autocomplete="list"
              :aria-expanded="open"
              :aria-controls="open ? listboxId : undefined"
              :aria-activedescendant="open ? `${listboxId}-${selectedIndex}` : undefined"
              @input="onInput"
              @focus="onFocus"
              @keydown="onKeydown"
            />
          </TagsInput>
        </div>
      </PopoverAnchor>
      <PopoverContent
        class="bg-surface text-content border-border-subtle w-(--reka-popover-trigger-width) max-h-64 overflow-y-auto p-1 shadow-overlay"
        align="start"
        @open-auto-focus.prevent
        @close-auto-focus.prevent
        @pointer-down-outside="onDismissOutside"
        @focus-outside="onDismissOutside"
        @interact-outside="onDismissOutside"
      >
        <div :id="listboxId" role="listbox">
          <button
            v-for="(item, index) in suggestions"
            :id="`${listboxId}-${index}`"
            :key="item.key"
            type="button"
            tabindex="-1"
            class="flex w-full items-center gap-2 rounded-sm px-2 py-1.5 text-left text-sm"
            :class="
              index === selectedIndex ? 'bg-surface-sunken text-content' : 'text-content-muted'
            "
            role="option"
            :aria-selected="index === selectedIndex"
            @mouseenter="selectedIndex = index"
            @mousedown.prevent="applySuggestion(item)"
          >
            <Plus v-if="item.isNew" class="size-4 shrink-0" />
            <Hash v-else class="size-4 shrink-0" />
            <span class="min-w-0 flex-1 truncate">{{ item.label }}</span>
            <span v-if="item.isNew" class="text-content-muted shrink-0 text-xs">{{
              t('form.smart.newTag')
            }}</span>
          </button>
        </div>
      </PopoverContent>
    </Popover>
  </div>
</template>
