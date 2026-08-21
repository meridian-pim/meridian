<script setup lang="ts">
import { computed, nextTick, ref, useAttrs, useId } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { CalendarDays, Hash, ListTodo, Plus, Tags, UserRound, X } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import { queryKeys } from '@/api/queryKeys'
import { fetchSearch, type SearchHitOut } from '@/api/search'
import { fetchTags } from '@/api/tags'
import { Badge } from '@/components/ui/badge'
import { Input } from '@/components/ui/input'
import { Popover, PopoverAnchor, PopoverContent } from '@/components/ui/popover'
import { Textarea } from '@/components/ui/textarea'
import { normalizeTagName } from '@/lib/tags'

type TriggerKind = 'tag' | 'mention'

interface ActiveTrigger {
  kind: TriggerKind
  start: number
  end: number
  query: string
}

interface Suggestion {
  key: string
  kind: TriggerKind
  label: string
  description?: string
  value: string
  id?: number
  collectionId?: number
  resourceKind?: 'event' | 'task' | 'contact'
  isNew?: boolean
}

defineOptions({ inheritAttrs: false })

const props = withDefaults(
  defineProps<{
    multiline?: boolean
    selectedTags?: string[]
    showSelectedTags?: boolean
  }>(),
  {
    multiline: false,
    selectedTags: () => [],
    showSelectedTags: false,
  },
)

const model = defineModel<string>({ default: '' })
const emit = defineEmits<{
  tag: [name: string]
  'remove-tag': [name: string]
}>()

const attrs = useAttrs()
const { t } = useI18n()
const listboxId = useId()
const active = ref<ActiveTrigger | null>(null)
const selectedIndex = ref(0)
const dismissedTriggerKey = ref('')
const activeElement = ref<HTMLInputElement | HTMLTextAreaElement | null>(null)
const rootRef = ref<HTMLElement | null>(null)

const fieldAttrs = computed(() => {
  const rest = { ...attrs }
  delete rest.onBlur
  return rest
})

const tagsQuery = useQuery({
  queryKey: queryKeys.tags.all,
  queryFn: ({ signal }) => fetchTags(signal),
})

const mentionQuery = computed(() =>
  active.value?.kind === 'mention' ? active.value.query.trim() : '',
)
const mentionsQuery = useQuery({
  queryKey: computed(() => ['smart-input', 'mentions', mentionQuery.value] as const),
  queryFn: ({ signal }) =>
    fetchSearch(
      {
        q: mentionQuery.value || undefined,
        kinds: ['event', 'task', 'contact'],
        limit: 12,
      },
      signal,
    ),
  enabled: computed(() => active.value?.kind === 'mention'),
})

const triggerSignature = computed(() => {
  const item = active.value
  return item ? `${item.kind}:${item.start}:${item.query}` : ''
})

const triggerKey = computed(() => {
  const item = active.value
  return item ? `${item.kind}:${item.start}` : ''
})

const suggestions = computed<Suggestion[]>(() => {
  const trigger = active.value
  if (!trigger || triggerKey.value === dismissedTriggerKey.value) return []

  if (trigger.kind === 'tag') {
    const query = normalizeTagName(trigger.query)
    const selected = new Set(props.selectedTags.map(normalizeTagName))
    const items = (tagsQuery.data.value?.items ?? [])
      .filter((tag) => {
        if (selected.has(tag.name)) return false
        return !query || tag.name.includes(query) || tag.display_name.toLowerCase().includes(query)
      })
      .slice(0, 8)
      .map<Suggestion>((tag) => ({
        key: `tag:${tag.name}`,
        kind: 'tag',
        label: `#${tag.display_name}`,
        description:
          tag.counts.event || tag.counts.task || tag.counts.contact
            ? `${tag.counts.event + tag.counts.task + tag.counts.contact}`
            : undefined,
        value: tag.display_name,
      }))
    if (query && !(tagsQuery.data.value?.items ?? []).some((tag) => tag.name === query)) {
      items.push({
        key: `tag:new:${query}`,
        kind: 'tag',
        label: `#${trigger.query.trim()}`,
        description: t('form.smart.newTag'),
        value: trigger.query.trim(),
        isNew: true,
      })
    }
    return items
  }

  const seen = new Set<string>()
  const results: Suggestion[] = []
  for (const item of mentionsQuery.data.value?.items ?? []) {
    if (item.kind !== 'event' && item.kind !== 'task' && item.kind !== 'contact') continue
    const key = `${item.kind}:${item.collection_id}:${item.id}`
    if (seen.has(key)) continue
    seen.add(key)
    results.push(mentionSuggestion(item))
    if (results.length >= 12) break
  }
  return results
})

function mentionSuggestion(item: SearchHitOut): Suggestion {
  const resourceKind = item.kind as 'event' | 'task' | 'contact'
  const fallback = t(`form.smart.untitled.${resourceKind}`)
  const label = item.summary?.trim() || fallback
  return {
    key: `${resourceKind}:${item.collection_id}:${item.id}`,
    kind: 'mention',
    label,
    description: t(`form.smart.resource.${resourceKind}`, {
      collection: item.collection_id,
      id: item.id,
    }),
    value: label,
    id: item.id,
    collectionId: item.collection_id,
    resourceKind,
  }
}

const open = computed(() => suggestions.value.length > 0)

function detectTrigger(text: string, caret: number): ActiveTrigger | null {
  const before = text.slice(0, caret)
  const tag = /(?:^|\s)#([^\s#@]*)$/u.exec(before)
  if (tag) {
    const raw = tag[0]
    const hashOffset = raw.lastIndexOf('#')
    return { kind: 'tag', start: (tag.index ?? 0) + hashOffset, end: caret, query: tag[1] ?? '' }
  }
  const mention = /(?:^|\s)@([^#@\n]*)$/u.exec(before)
  if (mention) {
    const query = mention[1] ?? ''
    if (/\((?:event|task|contact)\.\d+\.\d+\)(?:\s|$)/.test(query)) return null
    const raw = mention[0]
    const atOffset = raw.lastIndexOf('@')
    return {
      kind: 'mention',
      start: (mention.index ?? 0) + atOffset,
      end: caret,
      query,
    }
  }
  return null
}

function refresh(target?: EventTarget | null): void {
  const element = target instanceof HTMLInputElement || target instanceof HTMLTextAreaElement
    ? target
    : document.activeElement instanceof HTMLInputElement || document.activeElement instanceof HTMLTextAreaElement
      ? document.activeElement
      : null
  if (!element) return
  activeElement.value = element
  const next = detectTrigger(model.value, element.selectionStart ?? model.value.length)
  const prior = triggerSignature.value
  active.value = next
  if (triggerSignature.value !== prior) selectedIndex.value = 0
}

function onUpdate(value: string | number): void {
  model.value = String(value)
  void nextTick(() => refresh())
}

function replaceRange(start: number, end: number, replacement: string): void {
  const before = model.value.slice(0, start)
  const after = model.value.slice(end)
  const separator = !replacement && /\s$/.test(before) && /^\s/.test(after) ? after.slice(1) : after
  model.value = `${before}${replacement}${separator}`
  const caret = before.length + replacement.length
  active.value = null
  void nextTick(() => {
    activeElement.value?.focus()
    activeElement.value?.setSelectionRange(caret, caret)
  })
}

function selectSuggestion(item: Suggestion): void {
  const trigger = active.value
  if (!trigger) return
  if (
    item.kind === 'mention' &&
    item.id != null &&
    item.collectionId != null &&
    item.resourceKind
  ) {
    const reference = `${item.resourceKind}.${item.collectionId}.${item.id}`
    replaceRange(trigger.start, trigger.end, `@${item.value} (${reference}) `)
    return
  }
  replaceRange(trigger.start, trigger.end, '')
  if (item.kind === 'tag') emit('tag', item.value)
}

function dismissList(): void {
  active.value = null
}

function onPopoverOpenChange(next: boolean): void {
  if (!next) dismissList()
}

function originalEventTarget(event: Event): EventTarget | null {
  const detail = 'detail' in event ? event.detail : undefined
  if (detail && typeof detail === 'object' && detail && 'originalEvent' in detail) {
    const original = (detail as { originalEvent?: Event }).originalEvent
    return original?.target ?? event.target
  }
  return event.target
}

function preventDismissInsideRoot(event: Event): void {
  const target = originalEventTarget(event)
  if (target instanceof Node && rootRef.value?.contains(target)) event.preventDefault()
}

function callAttrListener(listener: unknown, event: Event): void {
  if (typeof listener === 'function') {
    listener(event)
    return
  }
  if (Array.isArray(listener)) {
    for (const item of listener) {
      if (typeof item === 'function') item(event)
    }
  }
}

function onFieldBlur(event: FocusEvent): void {
  const next = event.relatedTarget
  if (!(next instanceof Node && rootRef.value?.contains(next))) dismissList()
  callAttrListener(attrs.onBlur, event)
}

function onKeydown(event: KeyboardEvent): void {
  activeElement.value = event.currentTarget instanceof HTMLInputElement || event.currentTarget instanceof HTMLTextAreaElement
    ? event.currentTarget
    : activeElement.value
  if (event.key === 'ArrowRight' && active.value) {
    dismissedTriggerKey.value = triggerKey.value
    active.value = null
    return
  }
  if (event.key === 'Escape' && active.value) {
    event.preventDefault()
    dismissList()
    return
  }
  if (!open.value) return
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault()
    const direction = event.key === 'ArrowDown' ? 1 : -1
    selectedIndex.value = (selectedIndex.value + direction + suggestions.value.length) % suggestions.value.length
    return
  }
  if (event.key === 'Enter' && !event.isComposing) {
    const item = suggestions.value[selectedIndex.value]
    if (!item) return
    event.preventDefault()
    event.stopPropagation()
    selectSuggestion(item)
  }
}

function focus(): void {
  const field = activeElement.value ?? rootRef.value?.querySelector('input, textarea') ?? null
  if (field instanceof HTMLInputElement || field instanceof HTMLTextAreaElement) field.focus()
}

defineExpose({ focus })
</script>

<template>
  <div ref="rootRef" class="relative min-w-0">
    <Popover :open="open" :modal="false" @update:open="onPopoverOpenChange">
      <PopoverAnchor as-child>
        <div class="min-w-0">
          <Textarea
            v-if="multiline"
            v-bind="fieldAttrs"
            :model-value="model"
            role="combobox"
            aria-autocomplete="list"
            :aria-expanded="open"
            :aria-controls="open ? listboxId : undefined"
            :aria-activedescendant="open ? `${listboxId}-${selectedIndex}` : undefined"
            @update:model-value="onUpdate"
            @keydown="onKeydown"
            @click="refresh($event.currentTarget)"
            @keyup="refresh($event.currentTarget)"
            @focus="refresh($event.currentTarget)"
            @blur="onFieldBlur"
          />
          <Input
            v-else
            v-bind="fieldAttrs"
            :model-value="model"
            role="combobox"
            aria-autocomplete="list"
            :aria-expanded="open"
            :aria-controls="open ? listboxId : undefined"
            :aria-activedescendant="open ? `${listboxId}-${selectedIndex}` : undefined"
            @update:model-value="onUpdate"
            @keydown="onKeydown"
            @click="refresh($event.currentTarget)"
            @keyup="refresh($event.currentTarget)"
            @focus="refresh($event.currentTarget)"
            @blur="onFieldBlur"
          />
        </div>
      </PopoverAnchor>
      <PopoverContent
        align="start"
        class="bg-surface text-content border-border-subtle w-(--reka-popover-trigger-width) max-h-64 overflow-y-auto rounded-lg p-1 shadow-overlay"
        @open-auto-focus.prevent
        @close-auto-focus.prevent
        @pointer-down-outside="preventDismissInsideRoot"
        @focus-outside="preventDismissInsideRoot"
        @interact-outside="preventDismissInsideRoot"
      >
        <div :id="listboxId" role="listbox">
          <button
            v-for="(item, index) in suggestions"
            :key="item.key"
            :id="`${listboxId}-${index}`"
            type="button"
            tabindex="-1"
            class="flex w-full items-center gap-2 rounded-md px-2 py-2 text-left text-sm"
            :class="index === selectedIndex ? 'bg-surface-sunken text-content' : 'text-content-muted'"
            role="option"
            :aria-selected="index === selectedIndex"
            @mouseenter="selectedIndex = index"
            @mousedown.prevent="selectSuggestion(item)"
          >
            <Plus v-if="item.isNew" class="size-4 shrink-0" />
            <Hash v-else-if="item.kind === 'tag'" class="size-4 shrink-0" />
            <CalendarDays v-else-if="item.resourceKind === 'event'" class="size-4 shrink-0" />
            <UserRound v-else-if="item.resourceKind === 'contact'" class="size-4 shrink-0" />
            <ListTodo v-else class="size-4 shrink-0" />
            <span class="min-w-0 flex-1 truncate">{{ item.label }}</span>
            <span v-if="item.description" class="text-content-muted shrink-0 text-xs">{{ item.description }}</span>
          </button>
          <p class="text-content-muted px-2 py-1 text-[11px]">{{ t('form.smart.keyboardHint') }}</p>
        </div>
      </PopoverContent>
    </Popover>

    <div v-if="showSelectedTags && selectedTags.length" class="mt-1 flex flex-wrap gap-1">
      <Badge v-for="tag in selectedTags" :key="normalizeTagName(tag)" variant="secondary" class="gap-1">
        <Tags class="size-3" /> #{{ tag }}
        <button
          type="button"
          class="text-content-muted hover:text-content rounded-sm"
          :aria-label="t('form.tags.remove', { name: tag })"
          @click="emit('remove-tag', tag)"
        >
          <X class="size-3" />
        </button>
      </Badge>
    </div>
  </div>
</template>
