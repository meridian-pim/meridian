import { ref } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { SearchKind } from '@/api/search'
import { fetchTags } from '@/api/tags'
import SearchFilters from '@/components/search/SearchFilters.vue'
import { createQueryClient } from '@/lib/query'

vi.mock('@/api/tags', () => ({
  fetchTags: vi.fn(),
}))

const fetchTagsMock = vi.mocked(fetchTags)

function kindButtons(wrapper: ReturnType<typeof mount>) {
  return wrapper.get('[role="group"]').findAll('button')
}

function pressedFlags(wrapper: ReturnType<typeof mount>): boolean[] {
  return kindButtons(wrapper).map((button) => button.attributes('aria-pressed') === 'true')
}

async function mountFilters(initial: SearchKind[] = []) {
  const kinds = ref<SearchKind[]>([...initial])
  const queryClient = createQueryClient()
  queryClient.setDefaultOptions({ queries: { retry: false } })
  const wrapper = mount(
    {
      components: { SearchFilters },
      setup() {
        return { kinds }
      },
      template: '<SearchFilters v-model:kinds="kinds" />',
    },
    {
      global: {
        plugins: [[VueQueryPlugin, { queryClient }]],
      },
    },
  )
  await flushPromises()
  return { wrapper, kinds }
}

function chip(wrapper: ReturnType<typeof mount>, label: string) {
  const button = kindButtons(wrapper).find((item) => item.text() === label)
  if (!button) throw new Error(`kind chip "${label}" not found`)
  return button
}

describe('SearchFilters kind chips', () => {
  beforeEach(() => {
    fetchTagsMock.mockReset()
    fetchTagsMock.mockResolvedValue({ items: [], next_cursor: null })
  })

  it('默认空 kinds 时三个芯片都是选中态', async () => {
    const { wrapper, kinds } = await mountFilters([])
    expect(kinds.value).toEqual([])
    expect(kindButtons(wrapper)).toHaveLength(3)
    expect(pressedFlags(wrapper)).toEqual([true, true, true])
    wrapper.unmount()
  })

  it('全选时点事件变成只要事件', async () => {
    const { wrapper, kinds } = await mountFilters([])
    await chip(wrapper, '事件').trigger('click')
    expect(kinds.value).toEqual(['event'])
    expect(pressedFlags(wrapper)).toEqual([true, false, false])
    wrapper.unmount()
  })

  it('再点已独占的事件回到全部', async () => {
    const { wrapper, kinds } = await mountFilters(['event'])
    expect(pressedFlags(wrapper)).toEqual([true, false, false])
    await chip(wrapper, '事件').trigger('click')
    expect(kinds.value).toEqual([])
    expect(pressedFlags(wrapper)).toEqual([true, true, true])
    wrapper.unmount()
  })

  it('遗留多种类时点联系人跳到只要联系人', async () => {
    const { wrapper, kinds } = await mountFilters(['event', 'task'])
    expect(pressedFlags(wrapper)).toEqual([true, true, false])
    await chip(wrapper, '联系人').trigger('click')
    expect(kinds.value).toEqual(['contact'])
    expect(pressedFlags(wrapper)).toEqual([false, false, true])
    wrapper.unmount()
  })
})
