import { defineComponent, h } from 'vue'
import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { QueryClient, QueryObserver, VueQueryPlugin } from '@tanstack/vue-query'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { queryKeys } from '@/api/queryKeys'
import { ApiError } from '@/api/client'
import { clearSessionRevision } from '@/lib/sessionGuard'
import {
  queryKeysForLiveKind,
  refreshSync,
  syncStatus,
  useLiveInvalidation,
} from '@/composables/useLiveInvalidation'

describe('queryKeysForLiveKind', () => {
  it('keeps first-party KEYS', () => {
    expect(queryKeysForLiveKind('events')).toEqual([
      queryKeys.events.all,
      ['event'],
      queryKeys.highlights.all,
      queryKeys.time.all,
    ])
    expect(queryKeysForLiveKind('tasks')).toContain(queryKeys.time.all)
    expect(queryKeysForLiveKind('collections')).toContain(queryKeys.events.all)
    expect(queryKeysForLiveKind('contacts')).toContain(queryKeys.highlights.all)
    expect(queryKeysForLiveKind('collections')).toContain(queryKeys.highlights.all)
    expect(queryKeysForLiveKind('tags')).toEqual([queryKeys.tags.all])
  })

  it('maps plugin_ prefix to plugin query keys instead of dropping', () => {
    expect(queryKeysForLiveKind('plugin_probe_tick')).toEqual([
      queryKeys.plugins.all,
      queryKeys.admin.plugins.all,
    ])
  })

  it('returns empty for unknown non-plugin kinds', () => {
    expect(queryKeysForLiveKind('unknown')).toEqual([])
  })
})

describe('实时连接', () => {
  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('刷新时重放所有已加载的主要数据，并保留其他查询的过期标记', async () => {
    setActivePinia(createPinia())
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const safe = vi.fn(({ queryKey }: { queryKey: readonly unknown[] }) =>
      Promise.resolve(queryKey[1]),
    )
    const primary = vi.fn(() => Promise.resolve('new'))
    const unsafe = vi.fn(() => Promise.resolve('old'))
    await client.fetchQuery({
      queryKey: ['safe', '原筛选'],
      queryFn: safe,
      meta: { syncReplaySafe: true },
    })
    await client.fetchQuery({ queryKey: ['tasks', { start: 'old' }], queryFn: primary })
    await client.fetchQuery({ queryKey: ['unsafe'], queryFn: unsafe })
    syncStatus.connection = 'connected'

    await refreshSync(client)

    expect(safe).toHaveBeenCalledTimes(2)
    expect(client.getQueryData(['safe', '原筛选'])).toBe('原筛选')
    expect(primary).toHaveBeenCalledTimes(2)
    expect(client.getQueryData(['tasks', { start: 'old' }])).toBe('new')
    expect(unsafe).toHaveBeenCalledTimes(1)
    expect(client.getQueryState(['unsafe'])?.isInvalidated).toBe(true)
    client.clear()
  })

  it('移除已从服务器删除的非活跃详情，继续完成同步', async () => {
    setActivePinia(createPinia())
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const load = vi
      .fn()
      .mockResolvedValueOnce({ id: 1 })
      .mockRejectedValueOnce(new ApiError(404, 'not_found', '已删除'))
    await client.fetchQuery({
      queryKey: ['event', 1],
      queryFn: load,
      meta: { syncReplaySafe: true },
    })
    syncStatus.connection = 'connected'

    await refreshSync(client)

    expect(client.getQueryState(['event', 1])).toBeUndefined()
    expect(syncStatus.lastError).toBeNull()
    client.clear()
  })

  it('刷新已加载但当前被隐藏的查询，不触发从未加载的查询', async () => {
    setActivePinia(createPinia())
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const load = vi.fn().mockResolvedValue('data')
    await client.fetchQuery({ queryKey: ['hidden'], queryFn: load, meta: { syncReplaySafe: true } })
    const hidden = new QueryObserver(client, {
      queryKey: ['hidden'],
      queryFn: load,
      enabled: false,
      meta: { syncReplaySafe: true },
    })
    const neverLoad = vi.fn().mockResolvedValue('data')
    const never = new QueryObserver(client, {
      queryKey: ['never'],
      queryFn: neverLoad,
      enabled: false,
      meta: { syncReplaySafe: true },
    })
    const unsubscribeHidden = hidden.subscribe(() => {})
    const unsubscribeNever = never.subscribe(() => {})
    syncStatus.connection = 'connected'

    await refreshSync(client)

    expect(load).toHaveBeenCalledTimes(2)
    expect(neverLoad).not.toHaveBeenCalled()
    unsubscribeHidden()
    unsubscribeNever()
    client.clear()
  })

  it('会话变化后不再重放旧查询', async () => {
    setActivePinia(createPinia())
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const first = vi
      .fn()
      .mockResolvedValueOnce('old')
      .mockImplementationOnce(async () => {
        clearSessionRevision()
        return 'old'
      })
    const second = vi.fn().mockResolvedValue('old')
    await client.fetchQuery({ queryKey: ['first'], queryFn: first, meta: { syncReplaySafe: true } })
    await client.fetchQuery({
      queryKey: ['second'],
      queryFn: second,
      meta: { syncReplaySafe: true },
    })
    syncStatus.connection = 'connected'

    await refreshSync(client)

    expect(first).toHaveBeenCalledTimes(2)
    expect(second).toHaveBeenCalledTimes(1)
    client.clear()
  })

  it('主要数据仍有过期查询时不更新全量同步时间', async () => {
    setActivePinia(createPinia())
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const eventKey = ['events', { start: 'old' }] as const
    const load = vi
      .fn()
      .mockResolvedValueOnce('initial')
      .mockImplementationOnce(async () => {
        // 重放期间新出现的失效查询不在本次重放清单中，不能计作全量同步。
        client.setQueryData(eventKey, [])
        await client.invalidateQueries({ queryKey: eventKey, refetchType: 'none' })
        return 'refreshed'
      })
    await client.fetchQuery({
      queryKey: ['concurrent'],
      queryFn: load,
      meta: { syncReplaySafe: true },
    })
    syncStatus.connection = 'connected'
    syncStatus.lastFullSyncedAt = 123

    await refreshSync(client)

    expect(client.getQueryState(eventKey)?.isInvalidated).toBe(true)
    expect(syncStatus.lastFullSyncedAt).toBe(123)
    client.clear()
  })

  it('断开后安排重试，重新连接后恢复状态', async () => {
    vi.useFakeTimers()
    const sources: FakeSource[] = []
    class FakeSource {
      onopen: ((event: Event) => void) | null = null
      onerror: ((event: Event) => void) | null = null
      onmessage: ((event: MessageEvent) => void) | null = null
      close = vi.fn()
      constructor() {
        sources.push(this)
      }
    }
    vi.stubGlobal('EventSource', FakeSource)
    const pinia = createPinia()
    setActivePinia(pinia)
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/', component: { render: () => null } }],
    })
    await router.push('/')
    await router.isReady()
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const wrapper = mount(
      defineComponent({
        setup() {
          useLiveInvalidation()
          return () => h('div')
        },
      }),
      {
        global: { plugins: [pinia, router, [VueQueryPlugin, { queryClient }]] },
      },
    )
    expect(syncStatus.connection).toBe('connecting')
    sources[0]?.onerror?.(new Event('error'))
    expect(syncStatus.connection).toBe('disconnected')
    expect(syncStatus.retryAt).not.toBeNull()
    await vi.advanceTimersByTimeAsync(5000)
    expect(sources).toHaveLength(2)
    expect(syncStatus.connection).toBe('connecting')
    sources[1]?.onopen?.(new Event('open'))
    expect(syncStatus.connection).toBe('connected')
    expect(syncStatus.retryAt).toBeNull()
    wrapper.unmount()
    queryClient.clear()
  })
})
