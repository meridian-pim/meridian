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
  return wrapper.get('[role="group"][aria-label="按类型筛选"]').findAll('button')
}

function pressedFlags(wrapper: ReturnType<typeof mount>): boolean[] {
  return kindButtons(wrapper).map((button) => button.attributes('aria-pressed') === 'true')
}

async function mountFilters(initial: string[] = [], pluginKinds: string[] = []) {
  const kinds = ref<string[]>([...initial])
  const queryClient = createQueryClient()
  queryClient.setDefaultOptions({ queries: { retry: false } })
  const wrapper = mount(
    {
      components: { SearchFilters },
      setup() {
        return { kinds, pluginKinds }
      },
      template: '<SearchFilters v-model:kinds="kinds" :plugin-kinds="pluginKinds" />',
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

async function mountFiltersWithTags(initialTags: string[] = []) {
  const kinds = ref<SearchKind[]>([])
  const tags = ref<string[]>([...initialTags])
  const queryClient = createQueryClient()
  queryClient.setDefaultOptions({ queries: { retry: false } })
  const wrapper = mount(
    {
      components: { SearchFilters },
      setup() {
        return { kinds, tags }
      },
      template: '<SearchFilters v-model:kinds="kinds" v-model:tags="tags" />',
    },
    {
      attachTo: document.body,
      global: {
        plugins: [[VueQueryPlugin, { queryClient }]],
        stubs: { teleport: false },
      },
    },
  )
  await flushPromises()
  return { wrapper, tags }
}

function tag(name: string, display_name = name) {
  return { name, display_name, color: null, counts: { event: 0, task: 0, contact: 0 } }
}

const sampleTags = [
  tag('work', '工作'),
  tag('home', '家'),
  tag('urgent', '紧急'),
  tag('project-alpha', 'Alpha'),
]

function tagTrigger(wrapper: ReturnType<typeof mount>) {
  const button = wrapper.findAll('button').find((item) => {
    const text = item.text()
    return text.includes('全部标签') || text.startsWith('#')
  })
  if (!button) throw new Error('tag trigger not found')
  return button
}

function checkboxLabels(): string[] {
  return [...document.querySelectorAll('[data-slot="dropdown-menu-checkbox-item"]')].map((item) =>
    (item.textContent ?? '').replace(/\s+/g, ' ').trim(),
  )
}

async function filterTags(value: string) {
  const input = document.querySelector('input[type=search]') as HTMLInputElement | null
  if (!input) throw new Error('tag search input not found')
  input.value = value
  input.dispatchEvent(new Event('input', { bubbles: true }))
  await flushPromises()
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

  it('默认空 kinds 时四个芯片都是选中态', async () => {
    const { wrapper, kinds } = await mountFilters([])
    expect(kinds.value).toEqual([])
    expect(kindButtons(wrapper)).toHaveLength(4)
    expect(pressedFlags(wrapper)).toEqual([true, true, true, true])
    expect(wrapper.get('[data-testid="search-filters"]').text()).toContain('类型')
    expect(wrapper.get('[data-testid="search-filters"]').text()).toContain('标签')
    expect(wrapper.get('[data-testid="search-filters"]').text()).toContain('时间')
    expect(wrapper.get('[data-testid="search-filters"]').text()).toContain('状态')
    expect(wrapper.get('[data-testid="search-filters"]').text()).toContain('优先级')
    wrapper.unmount()
  })

  it('全选时点事件变成只要事件', async () => {
    const { wrapper, kinds } = await mountFilters([])
    await chip(wrapper, '事件').trigger('click')
    expect(kinds.value).toEqual(['event'])
    expect(pressedFlags(wrapper)).toEqual([true, false, false, false])
    wrapper.unmount()
  })

  it('再点已独占的事件回到全部', async () => {
    const { wrapper, kinds } = await mountFilters(['event'])
    expect(pressedFlags(wrapper)).toEqual([true, false, false, false])
    await chip(wrapper, '事件').trigger('click')
    expect(kinds.value).toEqual([])
    expect(pressedFlags(wrapper)).toEqual([true, true, true, true])
    wrapper.unmount()
  })

  it('遗留多种类时点联系人跳到只要联系人', async () => {
    const { wrapper, kinds } = await mountFilters(['event', 'task'])
    expect(pressedFlags(wrapper)).toEqual([true, true, false, false])
    await chip(wrapper, '联系人').trigger('click')
    expect(kinds.value).toEqual(['contact'])
    expect(pressedFlags(wrapper)).toEqual([false, false, true, false])
    wrapper.unmount()
  })

  it('服务端宣告的插件 kind 会出现芯片', async () => {
    const { wrapper, kinds } = await mountFilters([], ['plugin_probe_ping'])
    expect(kindButtons(wrapper)).toHaveLength(5)
    await chip(wrapper, 'plugin_probe_ping').trigger('click')
    expect(kinds.value).toEqual(['plugin_probe_ping'])
    expect(pressedFlags(wrapper)).toEqual([false, false, false, false, true])
    wrapper.unmount()
  })
})

describe('SearchFilters tag dropdown filter', () => {
  beforeEach(() => {
    fetchTagsMock.mockReset()
    fetchTagsMock.mockResolvedValue({ items: sampleTags, next_cursor: null })
  })

  it('输入过滤词后只显示匹配 display_name 或 name 的标签', async () => {
    const { wrapper } = await mountFiltersWithTags()
    await tagTrigger(wrapper).trigger('click')
    await flushPromises()
    expect(checkboxLabels()).toEqual(['#工作', '#家', '#紧急', '#Alpha'])

    await filterTags('alpha')
    expect(checkboxLabels()).toEqual(['#Alpha'])

    await filterTags('工作')
    expect(checkboxLabels()).toEqual(['#工作'])

    await filterTags('work')
    expect(checkboxLabels()).toEqual(['#工作'])
    wrapper.unmount()
  })

  it('已选但不匹配过滤词的标签仍在列表顶部', async () => {
    const { wrapper } = await mountFiltersWithTags(['home'])
    await tagTrigger(wrapper).trigger('click')
    await flushPromises()

    await filterTags('alpha')
    expect(checkboxLabels()).toEqual(['#家', '#Alpha'])
    wrapper.unmount()
  })
})

describe('SearchFilters status', () => {
  beforeEach(() => {
    fetchTagsMock.mockReset()
    fetchTagsMock.mockResolvedValue({ items: [], next_cursor: null })
  })

  it('clicking done updates status', async () => {
    const kinds = ref<SearchKind[]>([])
    const status = ref<'' | 'todo' | 'done'>('')
    const queryClient = createQueryClient()
    queryClient.setDefaultOptions({ queries: { retry: false } })
    const wrapper = mount(
      {
        components: { SearchFilters },
        setup() {
          return { kinds, status }
        },
        template: '<SearchFilters v-model:kinds="kinds" v-model:status="status" />',
      },
      {
        global: {
          plugins: [[VueQueryPlugin, { queryClient }]],
        },
      },
    )
    await flushPromises()
    const done = wrapper.findAll('button').find((button) => button.text() === '已完成')
    expect(done).toBeDefined()
    await done!.trigger('click')
    expect(status.value).toBe('done')
    wrapper.unmount()
  })
})
