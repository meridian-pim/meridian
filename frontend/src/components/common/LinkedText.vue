<script setup lang="ts">
import { computed } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import type { RouteLocationRaw } from 'vue-router'

import { queryKeys } from '@/api/queryKeys'
import { fetchTags } from '@/api/tags'
import { parseLinkedText } from '@/lib/linkedText'

type Segment =
  | { key: string; kind: 'text'; text: string }
  | { key: string; kind: 'tag'; text: string; known: boolean; to: RouteLocationRaw }
  | { key: string; kind: 'mention'; text: string; to: RouteLocationRaw }

const props = defineProps<{
  text: string | null | undefined
  resourceKind: 'event' | 'task' | 'contact'
  multiline?: boolean
}>()

const tagsQuery = useQuery({
  queryKey: queryKeys.tags.all,
  queryFn: ({ signal }) => fetchTags(signal),
})

const knownTags = computed(
  () => new Set((tagsQuery.data.value?.items ?? []).map((tag) => tag.name)),
)

function tagRoute(tag: string): RouteLocationRaw {
  if (props.resourceKind === 'task') {
    return { name: 'app-tasks', query: { view: 'all', tag } }
  }
  if (props.resourceKind === 'contact') {
    return { name: 'app-contacts', query: { tag } }
  }
  return { name: 'app-search', query: { kind: 'event', tag } }
}

function mentionRoute(
  kind: 'event' | 'task' | 'contact',
  collectionId: number,
  id: number,
): RouteLocationRaw {
  if (kind === 'event') {
    return { name: 'app-calendar', query: { id: String(id), calendar: String(collectionId) } }
  }
  if (kind === 'task') return { name: 'app-tasks', query: { id: String(id) } }
  return { name: 'app-contacts', params: { id: String(id) } }
}

const segments = computed<Segment[]>(() => {
  const result: Segment[] = []
  for (const [index, segment] of parseLinkedText(props.text ?? '').entries()) {
    if (segment.kind === 'text') {
      result.push({ key: `text:${index}`, kind: 'text', text: segment.text })
      continue
    }
    if (
      segment.kind === 'mention' &&
      segment.mentionKind &&
      segment.collectionId != null &&
      segment.id != null
    ) {
      result.push({
        key: `mention:${index}:${segment.mentionKind}:${segment.collectionId}:${segment.id}`,
        kind: 'mention',
        text: segment.text,
        to: mentionRoute(segment.mentionKind, segment.collectionId, segment.id),
      })
      continue
    }
    const normalized = segment.tag ?? ''
    result.push({
      key: `tag:${index}:${normalized}`,
      kind: 'tag',
      text: segment.text,
      known: knownTags.value.has(normalized),
      to: tagRoute(normalized),
    })
  }
  return result
})
</script>

<template>
  <span :class="multiline && 'whitespace-pre-wrap break-words'">
    <template v-for="segment in segments" :key="segment.key">
      <span v-if="segment.kind === 'text'">{{ segment.text }}</span>
      <RouterLink
        v-else-if="segment.kind === 'mention'"
        :to="segment.to"
        class="text-brand bg-brand/10 rounded px-1 font-medium hover:underline"
      >{{ segment.text }}</RouterLink>
      <RouterLink
        v-else-if="segment.known"
        :to="segment.to"
        class="text-brand bg-brand/10 rounded px-1 font-medium hover:underline"
      >{{ segment.text }}</RouterLink>
      <span v-else>{{ segment.text }}</span>
    </template>
  </span>
</template>
