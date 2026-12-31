import { onMounted, onUnmounted, reactive } from 'vue'
import { focusManager, type QueryClient, useQueryClient } from '@tanstack/vue-query'
import { toast } from 'vue-sonner'

import { readOnly, lockWrites } from '@/lib/offlineAccess'
import { api, ApiError } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import type { AuthSession } from '@/api/types'
import { useToast } from '@/composables/useToast'
import { i18n } from '@/i18n'
import { downloadOfflineData } from '@/lib/offlineDownload'
import { markOfflineDataFresh, offlineState, resetOfflineState } from '@/lib/offlineState'
import { clearOfflineSnapshot, readOfflineSnapshot } from '@/lib/offlineStore'
import { clearPageCache, enablePageCache } from '@/lib/pageCache'
import { sessionToken } from '@/lib/sessionGuard'
import { useAuthStore } from '@/stores/auth'
import { useRouter } from 'vue-router'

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
  connection: 'connecting' as 'connecting' | 'connected' | 'disconnected',
  retryAt: null as number | null,
  isSyncing: false,
  lastSyncedAt: null as number | null,
  lastFullSyncedAt: null as number | null,
  lastError: null as string | null,
})

let manualSyncPromise: Promise<void> | undefined
const dirtyKinds = new Set<string>()
let updateLiveConnection: ((paused: boolean) => void) | undefined
let activeSyncCount = 0
let syncGeneration = 0
let reconnectLive: (() => void) | undefined
const RETRY_MS = 5000
const FULL_SYNC_INTERVAL_MS = 60_000
const CONNECTION_TOAST_ID = 'live-connection-error'
const SYNCED_QUERY_ROOTS = new Set([
  'event',
  'events',
  'task',
  'tasks',
  'contact',
  'contacts',
  'time',
  'highlights',
  'collections',
  'tags',
])

/** 立即重新建立实时连接。 */
export function reconnectSync(): void {
  reconnectLive?.()
}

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

/** 标记所有查询过期并刷新当前使用的查询。 */
export function refreshSync(queryClient: QueryClient, repeatIfRunning = false): Promise<void> {
  const generation = syncGeneration
  if (manualSyncPromise)
    return repeatIfRunning
      ? manualSyncPromise.then(() => {
          if (generation === syncGeneration) return refreshSync(queryClient)
        })
      : manualSyncPromise

  beginSync()
  syncStatus.lastError = null
  const fallbacks = offlineState.fallbackCount
  const auth = useAuthStore()
  const initialUser = auth.user
  const initialSessionToken = sessionToken()
  manualSyncPromise = (async () => {
    if (initialUser) {
      const session = await api.get<AuthSession>('/auth/me', {
        expectedUser: initialUser.id,
        networkOnly: true,
      })
      if (auth.user !== initialUser) throw new Error('账号或同步设置已变化，请重新同步')
      if (session.user.id !== initialUser.id) {
        auth.clear()
        throw new Error('会话已变化')
      }
      if (readOnly.value) {
        auth.applySession(session)
        readOnly.value = false
      }
      const previousSettings = JSON.stringify(initialUser.sync_settings)
      if (previousSettings !== JSON.stringify(session.user.sync_settings)) {
        auth.applySession(session)
        if (
          !session.user.sync_settings?.data_cache ||
          (initialUser.sync_settings?.contact_details &&
            !session.user.sync_settings.contact_details)
        ) {
          await clearOfflineSnapshot(initialUser.id)
          resetOfflineState()
          await queryClient.resetQueries()
        }
        if (!session.user.sync_settings?.page_cache) await clearPageCache()
        else await enablePageCache()
      }
    }
    if (generation !== syncGeneration || initialSessionToken !== sessionToken()) return
    offlineState.preferCache = false
    await queryClient.invalidateQueries({}, { throwOnError: true })
    // 只重放明确保证从 queryKey 读取参数的非活跃查询；其他查询保持过期，待打开页面时刷新。
    const fixedKeys = [
      queryKeys.tags.all,
      queryKeys.collections.calendar,
      queryKeys.collections.addressbook,
      queryKeys.time.running,
      queryKeys.time.paused,
      queryKeys.taskSortPresets.all,
      queryKeys.icsSubscriptions.all,
    ].map((key) => JSON.stringify(key))
    const inactive = queryClient.getQueryCache().findAll({
      type: 'inactive',
      predicate: (query) =>
        query.meta?.syncReplaySafe === true ||
        fixedKeys.includes(JSON.stringify(query.queryKey)) ||
        SYNCED_QUERY_ROOTS.has(String(query.queryKey[0])),
    })
    // 限制同时重放的查询数量；已删除的详情应从缓存移除，而不是永久阻止同步。
    for (let offset = 0; offset < inactive.length; offset += 4) {
      await Promise.all(
        inactive.slice(offset, offset + 4).map(async (query) => {
          try {
            if (
              generation !== syncGeneration ||
              sessionToken() !== initialSessionToken ||
              auth.user?.id !== initialUser?.id
            )
              throw new Error('会话已变化，请重新同步')
            if (queryClient.getQueryCache().get(query.queryHash) !== query) return
            // 隐藏的区块仍可能保有数据；普通 refetchQueries 会跳过其 disabled observer。
            // 未曾获取的数据不应绕过 enabled 条件主动请求。
            if (!query.isActive() && query.state.dataUpdatedAt > 0 && query.options.queryFn) {
              await query.fetch(undefined, { cancelRefetch: true })
            }
          } catch (error) {
            if (
              error instanceof ApiError &&
              error.status === 404 &&
              ['event', 'task', 'contact'].includes(String(query.queryKey[0]))
            ) {
              queryClient.removeQueries({ queryKey: query.queryKey, exact: true, type: 'inactive' })
              return
            }
            throw error
          }
        }),
      )
    }
    if (offlineState.fallbackCount !== fallbacks || readOnly.value) return
    const user = auth.user
    if (user?.sync_settings?.data_cache && user.sync_settings.page_cache) {
      if (auth.user?.id !== user.id) return
      await enablePageCache()
      if (auth.user?.id !== user.id || !auth.user.sync_settings?.data_cache) return
      await downloadOfflineData(user, user.sync_settings, AbortSignal.timeout(120000))
      if (auth.user?.id !== user.id || !auth.user.sync_settings?.data_cache) return
      const snapshot = await readOfflineSnapshot(user.id)
      if (
        generation !== syncGeneration ||
        sessionToken() !== initialSessionToken ||
        auth.user?.id !== user.id
      )
        return
      offlineState.snapshot = snapshot
    }
    if (
      generation !== syncGeneration ||
      sessionToken() !== initialSessionToken ||
      auth.user?.id !== initialUser?.id
    )
      return
    syncStatus.lastSyncedAt = Date.now()
    // 只有全部已访问的主要数据都已刷新，且没有并发查询时才记录全量时间。
    const incomplete = queryClient
      .getQueryCache()
      .getAll()
      .some(
        (query) =>
          SYNCED_QUERY_ROOTS.has(String(query.queryKey[0])) &&
          query.state.dataUpdatedAt > 0 &&
          (query.state.isInvalidated || query.state.fetchStatus !== 'idle'),
      )
    if (!incomplete) syncStatus.lastFullSyncedAt = syncStatus.lastSyncedAt
    markOfflineDataFresh()
  })()
    .catch((error: unknown) => {
      if (generation === syncGeneration && sessionToken() === initialSessionToken) {
        if (readOnly.value && offlineState.snapshot) offlineState.preferCache = true
        syncStatus.lastError = describeSyncError(error)
      }
    })
    .finally(() => {
      if (generation === syncGeneration) {
        endSync()
        manualSyncPromise = undefined
      }
    })

  return manualSyncPromise
}

const KEYS: Record<string, readonly (readonly unknown[])[]> = {
  events: [queryKeys.events.all, ['event'], queryKeys.highlights.all, queryKeys.time.all],
  tasks: [queryKeys.tasks.all, ['task'], queryKeys.time.all],
  contacts: [queryKeys.contacts.all, ['contact'], queryKeys.highlights.all],
  collections: [
    queryKeys.collections.all,
    queryKeys.events.all,
    queryKeys.tasks.all,
    queryKeys.contacts.all,
    queryKeys.highlights.all,
  ],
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
  const auth = useAuthStore()
  const router = useRouter()
  const generation = syncGeneration
  let source: EventSource | null = null
  let flushing = false
  let retryTimer: number | undefined
  let fullSyncTimer: number | undefined
  let ignoredDisconnect = false
  let checkingSession = false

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
    if (source) {
      source.onopen = null
      source.onmessage = null
      source.onerror = null
      source.close()
    }
    source = null
    if (retryTimer != null) window.clearTimeout(retryTimer)
    retryTimer = undefined
    syncStatus.retryAt = null
  }

  async function checkSessionAfterDisconnect(): Promise<void> {
    if (checkingSession || !auth.isAuthenticated) return
    checkingSession = true
    try {
      if (!(await auth.fetchMe())) {
        await router.replace({ name: 'login' })
      }
    } catch {
      if (generation === syncGeneration) lockWrites()
    } finally {
      checkingSession = false
    }
  }

  function connect(): void {
    if (syncStatus.paused || source) return
    if (typeof EventSource === 'undefined') {
      syncStatus.connection = 'disconnected'
      syncStatus.lastError = i18n.global.t('app.shell.sync.unsupported')
      return
    }
    syncStatus.connection = 'connecting'
    const expectedUser = auth.user?.id
    source = new EventSource(
      expectedUser == null ? '/api/v1/live' : `/api/v1/live?expected_user=${expectedUser}`,
    )
    source.onopen = async () => {
      syncStatus.connection = 'connected'
      syncStatus.retryAt = null
      toast.dismiss(CONNECTION_TOAST_ID)
      ignoredDisconnect = false
      if (checkingSession) return
      if (readOnly.value || auth.offlineSession) {
        try {
          if (!(await auth.fetchMe())) {
            await router.replace({ name: 'login' })
            return
          }
        } catch (error) {
          if (generation === syncGeneration) syncStatus.lastError = describeSyncError(error)
          return
        }
      }
      if (generation === syncGeneration) void refreshSync(queryClient, true)
    }
    source.onerror = () => {
      if (!navigator.onLine) lockWrites()
      disconnect()
      syncStatus.connection = 'disconnected'
      syncStatus.retryAt = Date.now() + RETRY_MS
      if (!ignoredDisconnect && !offlineState.snapshot) {
        toasts.warning(i18n.global.t('app.shell.sync.connectionError'), {
          id: CONNECTION_TOAST_ID,
          duration: Infinity,
          closeButton: true,
          action: {
            label: i18n.global.t('app.shell.sync.ignore'),
            onClick: () => {
              ignoredDisconnect = true
            },
          },
          onDismiss: () => {
            ignoredDisconnect = true
          },
        })
      }
      void checkSessionAfterDisconnect()
      retryTimer = window.setTimeout(connect, RETRY_MS)
    }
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
      if (generation === syncGeneration) syncStatus.lastError = null
    } catch (error) {
      if (generation === syncGeneration) syncStatus.lastError = describeSyncError(error)
    } finally {
      if (generation === syncGeneration) {
        endSync()
        flushing = false
        if (!syncStatus.paused && dirtyKinds.size > 0) void flush()
      }
    }
  }

  function onKinds(kinds: readonly string[]): void {
    for (const kind of kinds) dirtyKinds.add(kind)
    if (document.visibilityState === 'visible') flush()
  }

  function onVisible(): void {
    if (document.visibilityState === 'visible') flush()
  }

  async function recover(): Promise<void> {
    if (!readOnly.value) return
    await checkSessionAfterDisconnect()
    if (generation === syncGeneration && !readOnly.value && auth.isAuthenticated)
      void refreshSync(queryClient)
  }

  onMounted(() => {
    window.addEventListener('online', recover)
    void recover()
    syncStatus.lastSyncedAt = null
    syncStatus.lastFullSyncedAt = null
    syncStatus.lastError = null
    requestBrowserPermission()
    updateLiveConnection = onPauseChange
    reconnectLive = () => {
      disconnect()
      connect()
    }
    if (auth.user?.sync_settings?.page_cache) {
      void enablePageCache().catch((error: unknown) => {
        if (generation === syncGeneration) syncStatus.lastError = describeSyncError(error)
      })
    }
    connect()
    fullSyncTimer = window.setInterval(() => {
      if (!syncStatus.paused && document.visibilityState === 'visible') {
        if (readOnly.value) void recover()
        else void refreshSync(queryClient)
      }
    }, FULL_SYNC_INTERVAL_MS)
    document.addEventListener('visibilitychange', onVisible)
  })

  onUnmounted(() => {
    window.removeEventListener('online', recover)
    syncGeneration += 1
    manualSyncPromise = undefined
    syncStatus.connection = 'connecting'
    dirtyKinds.clear()
    activeSyncCount = 0
    syncStatus.isSyncing = false
    if (syncStatus.paused) {
      syncStatus.paused = false
      focusManager.setFocused(undefined)
    }
    if (updateLiveConnection === onPauseChange) updateLiveConnection = undefined
    reconnectLive = undefined
    if (fullSyncTimer != null) window.clearInterval(fullSyncTimer)
    disconnect()
    syncStatus.lastSyncedAt = null
    syncStatus.lastFullSyncedAt = null
    syncStatus.lastError = null
    toast.dismiss(CONNECTION_TOAST_ID)
    document.removeEventListener('visibilitychange', onVisible)
  })
}
