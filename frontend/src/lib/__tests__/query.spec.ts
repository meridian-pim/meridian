import { computed, defineComponent, h, ref, type ComputedRef } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { keepPreviousData, onlineManager, useQuery, VueQueryPlugin } from '@tanstack/vue-query'
import { describe, expect, it, vi } from 'vitest'

import { createQueryClient, isPlaceholderRefreshing, keepPreviousDataWhen } from '@/lib/query'

describe('isPlaceholderRefreshing', () => {
  it('仅在 fetching 且占位上一页数据时为 true', () => {
    expect(isPlaceholderRefreshing({ isFetching: true, isPlaceholderData: true })).toBe(true)
    expect(isPlaceholderRefreshing({ isFetching: true, isPlaceholderData: false })).toBe(false)
    expect(isPlaceholderRefreshing({ isFetching: false, isPlaceholderData: true })).toBe(false)
  })
})

describe('keepPreviousDataWhen', () => {
  const keepSameQ = keepPreviousDataWhen<string>(
    (previousQueryKey) => (previousQueryKey[1] as { q?: string }).q === 'alpha',
  )

  it('predicate 为真时保留上一页', () => {
    expect(keepSameQ('hits-a', { queryKey: ['search', { q: 'alpha' }] })).toBe('hits-a')
  })

  it('predicate 为假或没有上一页时丢掉', () => {
    expect(keepSameQ('hits-a', { queryKey: ['search', { q: 'beta' }] })).toBeUndefined()
    expect(keepSameQ(undefined, { queryKey: ['search', { q: 'alpha' }] })).toBeUndefined()
    expect(keepSameQ('hits-a', undefined)).toBeUndefined()
  })
})

describe('vue-query placeholder vs refetch', () => {
  function mountQuery(options: {
    queryFn: (key: readonly unknown[]) => Promise<string>
    queryKey: ComputedRef<readonly unknown[]>
  }) {
    const queryClient = createQueryClient()
    queryClient.setDefaultOptions({
      queries: { retry: false, refetchOnWindowFocus: false, staleTime: 0 },
    })
    const wrapper = mount(
      defineComponent({
        setup() {
          const query = useQuery({
            queryKey: options.queryKey,
            queryFn: ({ queryKey }) => options.queryFn(queryKey),
            placeholderData: keepPreviousData,
          })
          const refreshing = computed(() => isPlaceholderRefreshing(query))
          const label = computed(() => query.data.value ?? '')
          return { query, refreshing, label }
        },
        render() {
          return h('div', this.label)
        },
      }),
      {
        global: {
          plugins: [[VueQueryPlugin, { queryClient }]],
        },
      },
    )
    return { wrapper, queryClient }
  }

  it('换 queryKey 且 keepPreviousData 时就地淡化', async () => {
    const page = ref('a')
    let resolveB: ((value: string) => void) | undefined
    const { wrapper } = mountQuery({
      queryKey: computed(() => ['items', page.value]),
      queryFn: (queryKey) => {
        if (queryKey[1] === 'a') return Promise.resolve('data-a')
        return new Promise<string>((resolve) => {
          resolveB = resolve
        })
      },
    })
    await flushPromises()
    expect(wrapper.vm.refreshing).toBe(false)
    expect(wrapper.text()).toBe('data-a')

    page.value = 'b'
    await flushPromises()
    expect(wrapper.text()).toBe('data-a')
    expect(wrapper.vm.refreshing).toBe(true)

    resolveB?.('data-b')
    await flushPromises()
    expect(wrapper.text()).toBe('data-b')
    expect(wrapper.vm.refreshing).toBe(false)
    wrapper.unmount()
  })

  it('同一 queryKey 的 refetch / invalidate 不淡化', async () => {
    let calls = 0
    let resolveRefetch: ((value: string) => void) | undefined
    const { wrapper, queryClient } = mountQuery({
      queryKey: computed(() => ['items', 'same']),
      queryFn: () => {
        calls += 1
        if (calls === 1) return Promise.resolve('one')
        return new Promise<string>((resolve) => {
          resolveRefetch = resolve
        })
      },
    })
    await flushPromises()
    expect(wrapper.text()).toBe('one')
    expect(wrapper.vm.refreshing).toBe(false)

    void queryClient.invalidateQueries({ queryKey: ['items'] })
    await flushPromises()
    expect(wrapper.vm.query.isFetching.value).toBe(true)
    expect(wrapper.vm.refreshing).toBe(false)
    expect(wrapper.text()).toBe('one')

    resolveRefetch?.('two')
    await flushPromises()
    expect(wrapper.text()).toBe('two')
    wrapper.unmount()
  })
})

describe('离线查询策略', () => {
  it('离线时仍执行查询函数，以便从本地快照读取', async () => {
    const queryClient = createQueryClient()
    const queryFn = vi.fn().mockResolvedValue('cached')
    const wasOnline = onlineManager.isOnline()
    onlineManager.setOnline(false)
    try {
      await expect(
        queryClient.fetchQuery({ queryKey: ['offline-example'], queryFn }),
      ).resolves.toBe('cached')
      expect(queryFn).toHaveBeenCalledOnce()
    } finally {
      queryClient.clear()
      onlineManager.setOnline(wasOnline)
    }
  })
})
