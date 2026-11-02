import { ref } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { fetchCalendars } from '@/api/collections'
import { fetchTags } from '@/api/tags'
import SearchFilters from '@/components/search/SearchFilters.vue'
import type { SearchUrlKind, SearchUrlState } from '@/components/search/urlState'
import { createQueryClient } from '@/lib/query'

vi.mock('@/api/collections', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/collections')>()
  return { ...actual, fetchCalendars: vi.fn() }
})

vi.mock('@/api/tags', () => ({
  fetchTags: vi.fn(),
}))

const fetchCalendarsMock = vi.mocked(fetchCalendars)
const fetchTagsMock = vi.mocked(fetchTags)

function searchState(overrides: Partial<SearchUrlState> = {}): SearchUrlState {
  const state: SearchUrlState = {
    q: '',
    kinds: [],
    calendarIds: [],
    tags: [],
    after: '',
    before: '',
    statuses: [],
    priorityBands: [],
    status: '',
    priorityOp: 'eq',
    priorityBand: '',
    priorityBandTo: '',
    ...overrides,
  }
  return {
    ...state,
    kinds: [...state.kinds],
    calendarIds: [...state.calendarIds],
    tags: [...state.tags],
    statuses: [...state.statuses],
    priorityBands: [...state.priorityBands],
  }
}

async function mountFilters(
  initial: Partial<SearchUrlState> = {},
  pluginKinds: string[] = [],
) {
  const state = ref(searchState(initial))
  const queryClient = createQueryClient()
  queryClient.setDefaultOptions({ queries: { retry: false } })
  const wrapper = mount(
    {
      components: { SearchFilters },
      setup() {
        return {
          pluginKinds,
          state,
          apply(next: SearchUrlState) {
            state.value = next
          },
        }
      },
      template:
        '<SearchFilters :state="state" :plugin-kinds="pluginKinds" @apply="apply" />',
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
  return { wrapper, state }
}

function normalizedText(element: Element): string {
  return (element.textContent ?? '').replace(/\s+/g, ' ').trim()
}

function bodyButtons(label: string): HTMLButtonElement[] {
  return [...document.body.querySelectorAll<HTMLButtonElement>('button')].filter(
    (button) => normalizedText(button) === label,
  )
}

function bodyCheckbox(label: string): HTMLButtonElement {
  const option = [...document.body.querySelectorAll<HTMLButtonElement>('button[role="checkbox"]')].find(
    (button) => normalizedText(button).includes(label),
  )
  if (!option) throw new Error(`filter option "${label}" not found`)
  return option
}

function checkboxLabels(): string[] {
  return [...document.body.querySelectorAll('button[role="checkbox"]')].map(normalizedText)
}

async function openFilters(wrapper: ReturnType<typeof mount>): Promise<void> {
  const trigger = wrapper
    .findAll('button')
    .find((button) => normalizedText(button.element).includes('搜索与筛选'))
  if (!trigger) throw new Error('search filter trigger not found')
  await trigger.trigger('click')
  await flushPromises()
}

async function clickBodyButton(label: string, index = 0): Promise<void> {
  const button = bodyButtons(label)[index]
  if (!button) throw new Error(`button "${label}" not found`)
  button.click()
  await flushPromises()
}

async function chooseOption(label: string): Promise<void> {
  bodyCheckbox(label).click()
  await flushPromises()
}

async function applyFilters(): Promise<void> {
  await clickBodyButton('完成')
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

async function openTagOptions(
  wrapper: ReturnType<typeof mount>,
  triggerLabel = '全部标签',
): Promise<void> {
  await openFilters(wrapper)
  await clickBodyButton(triggerLabel)
}

async function filterTagOptions(value: string): Promise<void> {
  const input = [...document.body.querySelectorAll<HTMLInputElement>('input')].find(
    (candidate) => candidate.type !== 'search' && candidate.type !== 'date',
  )
  if (!input) throw new Error('tag option search input not found')
  input.value = value
  input.dispatchEvent(new Event('input', { bubbles: true }))
  await flushPromises()
}

describe('SearchFilters search and filter popover', () => {
  beforeEach(() => {
    fetchCalendarsMock.mockReset()
    fetchCalendarsMock.mockResolvedValue({ items: [], next_cursor: null })
    fetchTagsMock.mockReset()
    fetchTagsMock.mockResolvedValue({ items: [], next_cursor: null })
  })

  afterEach(() => {
    document.body.innerHTML = ''
  })

  it('把关键词、日期、日历、标签、类型、状态和优先级放在一个弹层中', async () => {
    const { wrapper } = await mountFilters()
    await openFilters(wrapper)

    expect(document.body.querySelector('input[type="search"]')).not.toBeNull()
    expect(document.body.querySelectorAll('input[type="date"]')).toHaveLength(2)
    expect(document.body.textContent).toContain('按类型筛选')
    expect(document.body.textContent).toContain('按日历筛选')
    expect(document.body.textContent).toContain('按标签筛选')
    expect(document.body.textContent).toContain('优先级')
    expect(bodyButtons('全部类型')).toHaveLength(1)
    expect(bodyButtons('清除')).toHaveLength(1)
    expect(bodyButtons('完成')).toHaveLength(1)
    wrapper.unmount()
  })

  it('支持多选类型并通过完成一次应用', async () => {
    const { wrapper, state } = await mountFilters()
    await openFilters(wrapper)
    await clickBodyButton('全部类型')
    expect(checkboxLabels()).toEqual(['事件', '待办', '联系人', '工时'])
    await chooseOption('事件')
    await clickBodyButton('事件')
    await applyFilters()

    expect(state.value.kinds).toEqual(['event'])
    wrapper.unmount()
  })

  it('取消唯一选中的类型后回到全部类型', async () => {
    const { wrapper, state } = await mountFilters({ kinds: ['event'] })
    await openFilters(wrapper)
    await clickBodyButton('事件')
    await chooseOption('事件')
    await clickBodyButton('全部类型')
    await applyFilters()

    expect(state.value.kinds).toEqual([])
    wrapper.unmount()
  })

  it('显示并可选择服务端声明的插件搜索类型', async () => {
    const pluginKind: SearchUrlKind = 'plugin_probe_ping'
    const { wrapper, state } = await mountFilters({}, [pluginKind])
    await openFilters(wrapper)
    await clickBodyButton('全部类型')
    expect(checkboxLabels().some((label) => label.includes(pluginKind))).toBe(true)
    await chooseOption(pluginKind)
    await clickBodyButton(pluginKind)
    await applyFilters()

    expect(state.value.kinds).toEqual([pluginKind])
    wrapper.unmount()
  })
})

describe('SearchFilters tag filter', () => {
  beforeEach(() => {
    fetchCalendarsMock.mockReset()
    fetchCalendarsMock.mockResolvedValue({ items: [], next_cursor: null })
    fetchTagsMock.mockReset()
    fetchTagsMock.mockResolvedValue({ items: sampleTags, next_cursor: null })
  })

  afterEach(() => {
    document.body.innerHTML = ''
  })

  it('可按标签显示名或名称搜索选项', async () => {
    const { wrapper } = await mountFilters()
    await openTagOptions(wrapper)
    expect(checkboxLabels()).toEqual(['#工作', '#家', '#紧急', '#Alpha'])

    await filterTagOptions('alpha')
    expect(checkboxLabels()).toEqual(['#Alpha'])

    await filterTagOptions('工作')
    expect(checkboxLabels()).toEqual(['#工作'])

    await filterTagOptions('work')
    expect(checkboxLabels()).toEqual(['#工作'])
    wrapper.unmount()
  })

  it('搜索隐藏已选标签时仍保留选择并应用', async () => {
    const { wrapper, state } = await mountFilters({ tags: ['home'] })
    await openTagOptions(wrapper, '#家')
    await filterTagOptions('alpha')
    expect(checkboxLabels()).toEqual(['#Alpha'])
    await clickBodyButton('#家')
    await applyFilters()

    expect(state.value.tags).toEqual(['home'])
    wrapper.unmount()
  })
})

describe('SearchFilters status selection', () => {
  beforeEach(() => {
    fetchCalendarsMock.mockReset()
    fetchCalendarsMock.mockResolvedValue({ items: [], next_cursor: null })
    fetchTagsMock.mockReset()
    fetchTagsMock.mockResolvedValue({ items: [], next_cursor: null })
  })

  afterEach(() => {
    document.body.innerHTML = ''
  })

  it('选择已完成状态后点击完成应用', async () => {
    const { wrapper, state } = await mountFilters()
    await openFilters(wrapper)
    await clickBodyButton('全部')
    await chooseOption('已完成')
    await clickBodyButton('已完成')
    await applyFilters()

    expect(state.value.statuses).toEqual(['done'])
    wrapper.unmount()
  })
})
