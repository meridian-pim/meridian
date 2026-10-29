import { onMounted, onUnmounted } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'

import { queryKeys } from '@/api/queryKeys'
import { useToast } from '@/composables/useToast'

interface LiveNotification {
  id: string
  type: string
  title: string
  body: string
  tag?: string
}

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

/** 根据实时变更类型返回需要失效的查询键。 */
export function queryKeysForLiveKind(kind: string): readonly (readonly unknown[])[] {
  const mapped = KEYS[kind]
  if (mapped) return mapped
  if (kind.startsWith('plugin_')) return PLUGIN_KEYS
  return []
}

/** 建立服务端实时通知连接，并按变更类型失效相关查询。 */
export function useLiveInvalidation(): void {
  const queryClient = useQueryClient()
  const toasts = useToast()
  const dirty = new Set<string>()
  let source: EventSource | null = null

  function showNotification(item: LiveNotification): void {
    const title = item.title.trim()
    const body = item.body.trim()
    if (!title && !body) return
    toasts.warning([title, body].filter(Boolean).join(' · '))
    if (typeof Notification === 'undefined' || Notification.permission !== 'granted') return

    const notification = new Notification(title || 'Meridian', {
      body,
      tag: item.tag ?? item.id,
    })
    notification.onclick = () => window.focus()
  }

  function requestBrowserPermission(): void {
    if (typeof Notification === 'undefined' || Notification.permission !== 'default') return
    void Notification.requestPermission().catch(() => undefined)
  }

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
    requestBrowserPermission()
    if (typeof EventSource === 'undefined') return
    source = new EventSource('/api/v1/live')
    source.onmessage = (event) => {
      try {
        const payload = JSON.parse(event.data) as {
          kinds?: string[]
          notifications?: LiveNotification[]
        }
        if (payload.kinds?.length) onKinds(payload.kinds)
        for (const notification of payload.notifications ?? []) showNotification(notification)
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
