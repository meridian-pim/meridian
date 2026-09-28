import { nextTick } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { ApiError } from '@/api/client'
import { fetchSearch } from '@/api/search'
import type { SearchHitOut } from '@/api/search'
import CommandPalette from '@/components/shell/CommandPalette.vue'
import { createQueryClient } from '@/lib/query'
import { appRoutes } from '@/router/app.routes'
import { useUiStore } from '@/stores/ui'

vi.mock('@/api/search', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/search')>()
  return { ...actual, fetchSearch: vi.fn() }
})

const fetchSearchMock = vi.mocked(fetchSearch)

function searchHit(
  overrides: Partial<SearchHitOut> & Pick<SearchHitOut, 'kind' | 'id'>,
): SearchHitOut {
  return {
    collection_id: 1,
    uid: 'uid',
    summary: 'Standup',
    snippet: null,
    score: 1,
    instance_start: null,
    extra: {},
    overlay: 'none',
    overlay_hidden: false,
    ...overrides,
  }
}

async function mountPalette(path = '/app') {
  const pinia = createPinia()
  setActivePinia(pinia)
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [appRoutes],
  })
  await router.push(path)
  await router.isReady()
  const queryClient = createQueryClient()
  const wrapper = mount(CommandPalette, {
    attachTo: document.body,
    global: {
      plugins: [pinia, router, [VueQueryPlugin, { queryClient }]],
      stubs: { teleport: false },
    },
  })
  const ui = useUiStore()
  ui.openCommandPalette()
  await nextTick()
  await nextTick()
  return { wrapper, router, ui }
}

async function typeQuery(query: string): Promise<void> {
  const input = document.querySelector('[data-slot="command-input"]') as HTMLInputElement | null
  expect(input).toBeTruthy()
  input!.value = query
  input!.dispatchEvent(new Event('input', { bubbles: true }))
  await nextTick()
}

describe('CommandPalette search', () => {
  beforeEach(() => {
    fetchSearchMock.mockReset()
    fetchSearchMock.mockResolvedValue({
      events: [],
      tasks: [],
      contacts: [],
      time_records: [],
      items: [],
      next_cursor: null,
    })
  })

  it('空查询不请求搜索，导航里有搜索页', async () => {
    const { wrapper } = await mountPalette()
    const dialog = document.querySelector('[data-slot="dialog-content"]')
    expect(dialog?.textContent).toContain('高级搜索')
    expect(dialog?.textContent).toContain('今日')
    await new Promise((resolve) => setTimeout(resolve, 350))
    expect(fetchSearchMock).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('打开时带入顶栏查询并请求搜索', async () => {
    const { wrapper, ui } = await mountPalette()
    ui.closeCommandPalette()
    await nextTick()
    ui.openCommandPalette('standup')
    await nextTick()
    await nextTick()
    const input = document.querySelector('[data-slot="command-input"]') as HTMLInputElement | null
    expect(input?.value).toBe('standup')
    await vi.waitFor(() => expect(fetchSearchMock).toHaveBeenCalled())
    expect(fetchSearchMock.mock.calls[0]?.[0]).toMatchObject({ q: 'standup', limit: 12 })
    wrapper.unmount()
  })

  it('已打开后再写入查询会更新到完整词', async () => {
    const { wrapper, ui } = await mountPalette()
    ui.openCommandPalette('h')
    await nextTick()
    ui.openCommandPalette('hello')
    await nextTick()
    await nextTick()
    const input = document.querySelector('[data-slot="command-input"]') as HTMLInputElement | null
    expect(input?.value).toBe('hello')
    await vi.waitFor(() => expect(fetchSearchMock).toHaveBeenCalled())
    expect(fetchSearchMock.mock.calls.at(-1)?.[0]).toMatchObject({ q: 'hello', limit: 12 })
    wrapper.unmount()
  })

  it('输入后按事件/待办/联系人分组，点中走深链', async () => {
    fetchSearchMock.mockResolvedValue({
      events: [searchHit({ kind: 'event', id: 42, instance_start: '2026-08-19T09:00:00+00:00' })],
      tasks: [searchHit({ kind: 'task', id: 9, summary: 'Write notes' })],
      contacts: [searchHit({ kind: 'contact', id: 3, summary: 'Ada' })],
      time_records: [],
      items: [],
      next_cursor: null,
    })
    const { wrapper, router } = await mountPalette()
    await typeQuery('standup')
    await vi.waitFor(() => expect(fetchSearchMock).toHaveBeenCalled())
    await flushPromises()
    expect(fetchSearchMock.mock.calls[0]?.[0]).toMatchObject({ q: 'standup', limit: 12 })
    // 异步挂上的命中须立刻可见，勿依赖再删一字才触发 filter（GitLab #32）
    await vi.waitFor(() => {
      const eventHit = document.querySelector('[data-slot="command-item"][data-kind="event"]')
      expect(eventHit).toBeTruthy()
      const group = eventHit?.closest('[data-slot="command-group"]')
      expect(group?.hasAttribute('hidden')).toBe(false)
    })
    const dialog = document.querySelector('[data-slot="dialog-content"]')
    expect(dialog?.textContent).toContain('Standup')
    expect(dialog?.textContent).toContain('Write notes')
    expect(dialog?.textContent).toContain('Ada')
    expect(dialog?.textContent).toContain('查看全部结果')

    const eventHit = document.querySelector('[data-slot="command-item"][data-kind="event"]')
    expect(eventHit).toBeTruthy()
    await (eventHit as HTMLElement).click()
    await vi.waitFor(() => expect(router.currentRoute.value.name).toBe('app-calendar'), {
      timeout: 5000,
    })
    expect(router.currentRoute.value.query).toMatchObject({
      view: 'day',
      date: '2026-08-19',
      id: '42',
    })
    wrapper.unmount()
  })

  it('无结果时回显关键词，查看全部进入搜索页', async () => {
    const { wrapper, router } = await mountPalette()
    await typeQuery('unicorn-xyz')
    await vi.waitFor(() => expect(fetchSearchMock).toHaveBeenCalled())
    await flushPromises()
    const dialog = document.querySelector('[data-slot="dialog-content"]')
    expect(dialog?.textContent).toContain('没有与「unicorn-xyz」匹配的结果')

    const items = [...document.querySelectorAll('[data-slot="command-item"]')]
    const viewAll = items.find((el) => el.textContent?.includes('查看全部结果'))
    expect(viewAll).toBeTruthy()
    await (viewAll as HTMLElement).click()
    await vi.waitFor(() => expect(router.currentRoute.value.name).toBe('app-search'))
    expect(router.currentRoute.value.query.q).toBe('unicorn-xyz')
    wrapper.unmount()
  })

  it('搜索失败时显示错误并仍可打开搜索页', async () => {
    fetchSearchMock.mockRejectedValue(new ApiError(400, 'invalid_payload', '搜索暂时不可用'))
    const { wrapper, router } = await mountPalette()
    await typeQuery('standup')
    await vi.waitFor(() => expect(document.body.textContent).toContain('搜索暂时不可用'))
    const items = [...document.querySelectorAll('[data-slot="command-item"]')]
    const viewAll = items.find((el) => el.textContent?.includes('查看全部结果'))
    expect(viewAll).toBeTruthy()
    await (viewAll as HTMLElement).click()
    await vi.waitFor(() => expect(router.currentRoute.value.name).toBe('app-search'))
    expect(router.currentRoute.value.query.q).toBe('standup')
    wrapper.unmount()
  })

  it('已在日历页时新建事件合并 view/date', async () => {
    const { wrapper, router } = await mountPalette('/app/calendar?view=month&date=2026-09-15')
    const items = [...document.querySelectorAll('[data-slot="command-item"]')]
    const newEvent = items.find((el) => el.textContent?.includes('事件'))
    expect(newEvent).toBeTruthy()
    await (newEvent as HTMLElement).click()
    await vi.waitFor(() => expect(router.currentRoute.value.query.new).toBe('1'))
    expect(router.currentRoute.value.name).toBe('app-calendar')
    expect(router.currentRoute.value.query).toMatchObject({
      view: 'month',
      date: '2026-09-15',
      new: '1',
    })
    wrapper.unmount()
  })

  it('从搜索页新建事件不把 q 带到日历', async () => {
    const { wrapper, router } = await mountPalette('/app/search?q=hello')
    const items = [...document.querySelectorAll('[data-slot="command-item"]')]
    const newEvent = items.find((el) => el.textContent?.includes('事件'))
    expect(newEvent).toBeTruthy()
    await (newEvent as HTMLElement).click()
    await vi.waitFor(() => expect(router.currentRoute.value.name).toBe('app-calendar'), {
      timeout: 5000,
    })
    expect(router.currentRoute.value.query).toEqual({ new: '1' })
    wrapper.unmount()
  })
})
