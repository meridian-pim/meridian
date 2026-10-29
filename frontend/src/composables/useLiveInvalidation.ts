import { onMounted, onUnmounted, reactive } from 'vue'
import { focusManager, type QueryClient, useQueryClient } from '@tanstack/vue-query'

import { ApiError } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import { useToast } from '@/composables/useToast'

interface LiveNotification {
  id: string
  type: string
  title: string
  body: string
  tag?: string
}

/** 当前标签页的同步状态，不写入浏览器存储。 */
export const syncStatus = reactive({
  paused: false,
  isSyncing: false,
  lastSyncedAt: null as number | null,
  lastError: null as string | null,
})

let manualSyncPromise: Promise<void> | undefined
const dirtyKinds = new Set<string>()
let updateLiveConnection: ((paused: boolean) => void) | undefined
let activeSyncCount = 0

function beginSync(): void {
  activeSyncCount += 1
  syncStatus.isSyncing = true
}

function endSync(): void {
  activeSyncCount = Math.max(0, activeSyncCount - 1)
  syncStatus.isSyncing = activeSyncCount > 0
}

function describeSyncError(error: unknown): string {
  if (error instanceof ApiError) {
    const status = error.status ? `HTTP ${error.status}` : error.code
    return `${status}: ${error.message}`
  }
  if (error instanceof Error) return `${error.name}: ${error.message}`
  return String(error)
}

/** 暂停或恢复当前标签页的自动同步；刷新页面后会恢复默认状态。 */
export function setSyncPaused(paused: boolean): void {
  if (syncStatus.paused === paused) return
  syncStatus.paused = paused
  focusManager.setFocused(paused ? false : undefined)
  updateLiveConnection?.(paused)
}

/** 手动刷新当前查询缓存，并记录本次同步时间或错误信息。 */
export function refreshSync(queryClient: QueryClient): Promise<void> {
  if (manualSyncPromise) return manualSyncPromise.then(() => refreshSync(queryClient))

  beginSync()
  syncStatus.lastError = null
  dirtyKinds.clear()
  manualSyncPromise = queryClient
    .invalidateQueries({}, { throwOnError: true })
    .then(() => {
      syncStatus.lastSyncedAt = Date.now()
    })
    .catch((error: unknown) => {
      syncStatus.lastError = describeSyncError(error)
    })
    .finally(() => {
      endSync()
      manualSyncPromise = undefined
    })

  return manualSyncPromise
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

/** 将服务端实时变更类型映射到需要刷新的查询缓存。 */
export function queryKeysForLiveKind(kind: string): readonly (readonly unknown[])[] {
  const mapped = KEYS[kind]
  if (mapped) return mapped
  if (kind.startsWith('plugin_')) return PLUGIN_KEYS
  return []
}

/** 订阅服务端实时变更，并在页面可见时刷新对应查询缓存。 */
export function useLiveInvalidation(): void {
  const queryClient = useQueryClient()
  const toasts = useToast()
  let source: EventSource | null = null
  let flushing = false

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

  function disconnect(): void {
    source?.close()
    source = null
  }

  function connect(): void {
    if (syncStatus.paused || source || typeof EventSource === 'undefined') return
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
  }

  function onPauseChange(paused: boolean): void {
    if (paused) disconnect()
    else connect()
  }

  async function flush(): Promise<void> {
    if (syncStatus.paused || flushing || dirtyKinds.size === 0) return

    const kinds = [...dirtyKinds]
    dirtyKinds.clear()
    flushing = true
    beginSync()
    try {
      await Promise.all(
        kinds.flatMap((kind) =>
          queryKeysForLiveKind(kind).map((queryKey) =>
            queryClient.invalidateQueries({ queryKey }, { throwOnError: true }),
          ),
        ),
      )
      syncStatus.lastSyncedAt = Date.now()
      syncStatus.lastError = null
    } catch (error) {
      syncStatus.lastError = describeSyncError(error)
    } finally {
      endSync()
      flushing = false
      if (!syncStatus.paused && dirtyKinds.size > 0) void flush()
    }
  }

  function onKinds(kinds: readonly string[]): void {
    for (const kind of kinds) dirtyKinds.add(kind)
    if (document.visibilityState === 'visible') flush()
  }

  function onVisible(): void {
    if (document.visibilityState === 'visible') flush()
  }

  onMounted(() => {
    requestBrowserPermission()
    updateLiveConnection = onPauseChange
    connect()
    document.addEventListener('visibilitychange', onVisible)
  })

  onUnmounted(() => {
    if (updateLiveConnection === onPauseChange) updateLiveConnection = undefined
    disconnect()
    document.removeEventListener('visibilitychange', onVisible)
  })
}
