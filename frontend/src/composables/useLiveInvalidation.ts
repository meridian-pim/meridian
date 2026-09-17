import { onMounted, onUnmounted } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'

import { queryKeys } from '@/api/queryKeys'

const KEYS: Record<string, readonly (readonly unknown[])[]> = {
  events: [queryKeys.events.all, ['event']],
  tasks: [queryKeys.tasks.all, ['task']],
  contacts: [queryKeys.contacts.all, ['contact']],
  collections: [queryKeys.collections.all],
  time: [queryKeys.time.all],
  tags: [queryKeys.tags.all],
}

const PLUGIN_KEYS: readonly (readonly unknown[])[] = [
  queryKeys.plugins.all,
  queryKeys.admin.plugins.all,
]

export function queryKeysForLiveKind(kind: string): readonly (readonly unknown[])[] {
  const mapped = KEYS[kind]
  if (mapped) return mapped
  if (kind.startsWith('plugin_')) return PLUGIN_KEYS
  return []
}

export function useLiveInvalidation(): void {
  const queryClient = useQueryClient()
  const dirty = new Set<string>()
  let source: EventSource | null = null

  function flush(): void {
    for (const kind of dirty) {
      for (const key of queryKeysForLiveKind(kind)) {
        void queryClient.invalidateQueries({ queryKey: key })
      }
    }
    dirty.clear()
  }

  function onKinds(kinds: readonly string[]): void {
    for (const kind of kinds) dirty.add(kind)
    if (document.visibilityState === 'visible') flush()
  }

  function onVisible(): void {
    if (document.visibilityState === 'visible') flush()
  }

  onMounted(() => {
    if (typeof EventSource === 'undefined') return
    source = new EventSource('/api/v1/live')
    source.onmessage = (event) => {
      try {
        const payload = JSON.parse(event.data) as { kinds?: string[] }
        if (payload.kinds?.length) onKinds(payload.kinds)
      } catch {
        /* heartbeat */
      }
    }
    document.addEventListener('visibilitychange', onVisible)
  })

  onUnmounted(() => {
    source?.close()
    document.removeEventListener('visibilitychange', onVisible)
  })
}
