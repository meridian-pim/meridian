<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'
import { fetchSearch } from '@/api/search'
import { fetchTags } from '@/api/tags'
import { queryKeys } from '@/api/queryKeys'
import { Input } from '@/components/ui/input'
import { normalizeTagName } from '@/lib/tags'
import { useProjectCatalog } from '@/components/tasks/projectCatalog'
import type { Kind } from './quickLine'

const props = defineProps<{ kind: Kind; literal: boolean; busy: boolean }>()
const text = defineModel<string>({ required: true })
const emit = defineEmits<{ submit: [again: boolean]; project: [id: number]; tag: [name: string] }>()
const { t } = useI18n()
const root = ref<HTMLElement>()
const field = () => root.value?.querySelector('input')
function focus() {
  field()?.focus()
}
defineExpose({ focus })
const composing = ref(false)
let compositionEnd = -Infinity
const caret = ref(-1)
const index = ref(-1)
function refresh() {
  caret.value = field()?.selectionStart ?? -1
  index.value = -1
}
function update(raw: string | number) {
  if (composing.value) return
  text.value = String(raw)
  refresh()
}
function end(e: CompositionEvent) {
  composing.value = false
  compositionEnd = performance.now()
  update((e.target as HTMLInputElement).value)
}
const token = computed(() => {
  if (
    props.literal ||
    composing.value ||
    caret.value < 0 ||
    /\S/u.test(text.value.charAt(caret.value))
  )
    return undefined
  const m = /(?:^|\s)([+＋#＃@＠])([^\s+＋#＃@＠]*)$/u.exec(text.value.slice(0, caret.value))
  if (!m) return undefined
  const code = m[1]!,
    q = m[2]!
  const mode = /[+＋]/.test(code) ? 'project' : /[#＃]/.test(code) ? 'tag' : 'mention'
  if (mode === 'project' && (props.kind === 'contact' || /^\d/.test(q))) return undefined
  if (mode === 'tag' && props.kind === 'time') return undefined
  return { mode, q, start: caret.value - q.length - 1 }
})
const catalog = useProjectCatalog()
const tags = useQuery({
  queryKey: queryKeys.tags.all,
  queryFn: ({ signal }) => fetchTags(signal),
  enabled: computed(() => token.value?.mode === 'tag'),
})
const mentions = useQuery({
  queryKey: computed(() => ['smart-input', 'mentions', token.value?.q ?? ''] as const),
  enabled: computed(() => token.value?.mode === 'mention'),
  queryFn: ({ signal, queryKey }) =>
    fetchSearch(
      { q: queryKey[2] || undefined, kinds: ['event', 'task', 'contact'], limit: 12 },
      signal,
    ),
})
type Candidate = { label: string; detail: string; insert: string; project?: number; tag?: string }
const choices = computed<Candidate[]>(() => {
  const current = token.value
  if (!current) return []
  const { q, mode } = current
  if (mode === 'project')
    return (catalog.query.data.value?.projects ?? [])
      .filter((p) => p.name.toLowerCase().includes(q.toLowerCase()))
      .slice(0, 8)
      .map((p) => ({ label: '+' + p.name, detail: catalog.label(p), insert: '', project: p.id }))
  if (mode === 'tag') {
    const key = normalizeTagName(q)
    const items = (tags.data.value?.items ?? [])
      .filter((tag) => tag.name.includes(key) || tag.display_name.toLowerCase().includes(key))
      .slice(0, 8)
    const list = items.map((tag) => ({
      label: '#' + tag.display_name,
      detail: '',
      insert: '',
      tag: tag.display_name,
    }))
    if (key && !items.some((tag) => tag.name === key))
      list.push({ label: '#' + q, detail: t('form.smart.newTag'), tag: q, insert: '' })
    return list
  }
  return (mentions.data.value?.items ?? [])
    .filter((item) => ['event', 'task', 'contact'].includes(item.kind))
    .map((item) => {
      const label = item.summary?.trim() || t('form.smart.untitled.' + item.kind)
      const ref = item.kind + '.' + item.collection_id + '.' + item.id
      return {
        label,
        detail: t('form.smart.resource.' + item.kind, {
          collection: item.collection_id,
          id: item.id,
        }),
        insert: '@' + label + ' (' + ref + ') ',
      }
    })
})
watch(choices, () => (index.value = -1))
function pick(item: Candidate) {
  if (!token.value || composing.value) return
  const start = token.value.start
  text.value = text.value.slice(0, start) + item.insert + text.value.slice(caret.value)
  if (item.project) emit('project', item.project)
  if (item.tag) emit('tag', item.tag)
  caret.value = -1
  void nextTick(() => {
    focus()
    field()?.setSelectionRange(start + item.insert.length, start + item.insert.length)
  })
}
function keys(e: KeyboardEvent) {
  if (composing.value || e.isComposing || e.keyCode === 229) return
  if (e.key === 'Enter' && (e.repeat || performance.now() - compositionEnd < 60)) {
    e.preventDefault()
    return
  }
  if (choices.value.length) {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      const n = choices.value.length
      index.value =
        index.value < 0
          ? e.key === 'ArrowDown'
            ? 0
            : n - 1
          : (index.value + (e.key === 'ArrowDown' ? 1 : -1) + n) % n
      void nextTick(() =>
        root.value?.querySelector('[aria-selected=true]')?.scrollIntoView({ block: 'nearest' }),
      )
      return
    }
    if (e.key === 'Escape') {
      e.preventDefault()
      e.stopPropagation()
      caret.value = -1
      return
    }
    if ((e.key === 'Enter' || e.key === 'Tab') && choices.value[index.value]) {
      e.preventDefault()
      pick(choices.value[index.value]!)
      return
    }
  }
  if (e.key === 'Enter') {
    e.preventDefault()
    emit('submit', e.ctrlKey || e.metaKey)
  }
}
</script>
<template>
  <div ref="root" class="min-w-0">
    <Input
      data-testid="quick-line"
      :model-value="text"
      :disabled="busy"
      autocomplete="off"
      class="h-11 md:text-base"
      :aria-label="t('app.quick.' + kind)"
      :placeholder="t('app.quick.hint.' + kind)"
      @compositionstart="composing = true"
      @compositionend="end"
      @update:model-value="update"
      @click="refresh"
      @keyup.left="refresh"
      @keyup.right="refresh"
      @keydown="keys"
    />
    <div
      v-if="choices.length"
      role="listbox"
      class="mt-1 max-h-32 overflow-auto rounded-md border p-1"
    >
      <button
        v-for="(item, i) in choices"
        :key="i"
        type="button"
        role="option"
        :aria-selected="index === i"
        class="flex w-full items-center justify-between gap-2 rounded px-2 py-1.5 text-sm hover:bg-accent aria-selected:bg-accent"
        @click="pick(item)"
      >
        <span class="truncate">{{ item.label }}</span
        ><span class="truncate text-xs text-muted-foreground">{{ item.detail }}</span>
      </button>
    </div>
  </div>
</template>
