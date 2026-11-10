import { nextTick } from 'vue'
import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import AppShell from '@/components/shell/AppShell.vue'
import AppTopbar from '@/components/shell/AppTopbar.vue'
import CreateFab from '@/components/shell/CreateFab.vue'
import { APP_FOOTER_NAV, APP_PRIMARY_NAV, MOBILE_TAB_NAV } from '@/components/shell/nav'
import ShellSidebarProvider from '@/components/shell/ShellSidebarProvider.vue'
import AppLayout from '@/layouts/AppLayout.vue'
import { confirm } from '@/composables/useConfirm'
import { resetHotkeysForTests } from '@/composables/useHotkeys'
import { syncStatus } from '@/composables/useLiveInvalidation'
import { createQueryClient } from '@/lib/query'
import { appRoutes } from '@/router/app.routes'
import { useUiStore } from '@/stores/ui'

function mockMobile(): void {
  window.matchMedia = vi.fn((query: string) => ({
    matches: query.includes('max-width: 767px'),
    media: query,
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })) as unknown as typeof window.matchMedia
}

describe('ConfirmDialog', () => {
  it('命令式调用，取消在左、确认按钮是动词', async () => {
    const wrapper = mount(ConfirmDialog, {
      attachTo: document.body,
      global: { stubs: { teleport: false } },
    })
    const result = confirm({
      title: '删除这个集合？',
      description: '此操作不可撤销',
      confirmLabel: '删除',
      destructive: true,
    })
    await nextTick()
    const body = document.body.textContent ?? ''
    expect(body).toContain('删除这个集合？')
    expect(body).toContain('此操作不可撤销')
    const dialog = document.querySelector('[data-slot="alert-dialog-content"]')
    const buttons = [...(dialog?.querySelectorAll('button') ?? [])]
    expect(buttons[0]?.textContent).toContain('取消')
    expect(buttons[1]?.textContent).toBe('删除')
    buttons[0]?.click()
    await nextTick()
    await expect(result).resolves.toBe(false)
    wrapper.unmount()
  })
})

describe('AppLayout mobile sidebar', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    mockMobile()
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('汉堡按钮能打开侧栏（可访问名字）', async () => {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [appRoutes],
    })
    await router.push('/app')
    await router.isReady()
    const pinia = createPinia()
    setActivePinia(pinia)
    const queryClient = createQueryClient()
    const wrapper = mount(AppLayout, {
      attachTo: document.body,
      global: {
        plugins: [pinia, router, [VueQueryPlugin, { queryClient }]],
        stubs: { teleport: false },
      },
    })
    await nextTick()
    const ui = useUiStore()
    expect(ui.sidebarCollapsed).toBe(false)

    const toggle = wrapper
      .findAll('button')
      .find((btn) => btn.attributes('aria-label') === '打开侧边栏')
    const theme = wrapper
      .findAll('button')
      .find((btn) => btn.attributes('aria-label') === '跟随系统')
    const search = wrapper
      .findAll('button')
      .find((btn) => btn.attributes('aria-label') === '打开命令面板')
    const user = wrapper
      .findAll('button')
      .find((btn) => btn.attributes('aria-label') === '用户菜单')
    expect(toggle).toBeTruthy()
    expect(theme).toBeTruthy()
    expect(search).toBeTruthy()
    expect(user).toBeTruthy()
    expect(wrapper.text()).toContain('跳到主内容')
    await toggle?.trigger('click')
    await nextTick()
    const tabNav = wrapper.get('[aria-label="主导航"]')
    expect(tabNav.text()).toContain('今日')
    expect(tabNav.text()).toContain('日历')
    expect(tabNav.text()).toContain('更多')
    expect(tabNav.text()).not.toContain('搜索')
    const sidebar = document.querySelector('[data-slot="sidebar"]')
    expect(sidebar?.textContent).toContain('今日')
    expect(sidebar?.textContent).toContain('高级搜索')
    wrapper.unmount()
  })
})

describe('AppLayout calendar collections', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('待办页侧栏也有日历勾选列表', async () => {
    window.matchMedia = vi.fn((query: string) => ({
      matches: query.includes('min-width: 768px'),
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })) as unknown as typeof window.matchMedia
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [appRoutes],
    })
    await router.push('/app/tasks')
    await router.isReady()
    const pinia = createPinia()
    setActivePinia(pinia)
    const queryClient = createQueryClient()
    const wrapper = mount(AppLayout, {
      attachTo: document.body,
      global: {
        plugins: [pinia, router, [VueQueryPlugin, { queryClient }]],
        stubs: { teleport: false },
      },
    })
    await nextTick()
    const sidebar = document.querySelector('[data-slot="sidebar"]')
    expect(sidebar?.textContent).toContain('我的日历')
    expect(sidebar?.querySelector('[data-testid="collections-select-all"]')).toBeTruthy()
    wrapper.unmount()
  })

  it('联系人页侧栏是通讯录勾选列表', async () => {
    window.matchMedia = vi.fn((query: string) => ({
      matches: query.includes('min-width: 768px'),
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })) as unknown as typeof window.matchMedia
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [appRoutes],
    })
    await router.push('/app/contacts')
    await router.isReady()
    const pinia = createPinia()
    setActivePinia(pinia)
    const queryClient = createQueryClient()
    const wrapper = mount(AppLayout, {
      attachTo: document.body,
      global: {
        plugins: [pinia, router, [VueQueryPlugin, { queryClient }]],
        stubs: { teleport: false },
      },
    })
    await nextTick()
    const sidebar = document.querySelector('[data-slot="sidebar"]')
    expect(sidebar?.textContent).toContain('我的通讯录')
    expect(sidebar?.textContent).not.toContain('我的日历')
    expect(sidebar?.querySelector('[data-testid="collections-select-all"]')).toBeTruthy()
    wrapper.unmount()
  })
})

describe('app nav placement', () => {
  it('搜索在脚部导航，不进四项主 Tab', () => {
    expect(APP_PRIMARY_NAV.map((item) => item.name)).not.toContain('app-search')
    expect(MOBILE_TAB_NAV.map((item) => item.name)).not.toContain('app-search')
    expect(APP_FOOTER_NAV.map((item) => item.name)).toContain('app-search')
    expect(APP_FOOTER_NAV.map((item) => item.name)).toEqual([
      'app-search',
      'app-tags',
      'app-calendars',
      'app-addressbooks',
      'app-trash',
      'app-automations',
      'app-settings',
    ])
  })
})

describe('mobile more tab', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    mockMobile()
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  async function mountLayout(path: string) {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [appRoutes],
    })
    await router.push(path)
    await router.isReady()
    const pinia = createPinia()
    setActivePinia(pinia)
    const queryClient = createQueryClient()
    const wrapper = mount(AppLayout, {
      attachTo: document.body,
      global: {
        plugins: [pinia, router, [VueQueryPlugin, { queryClient }]],
        stubs: { teleport: false },
      },
    })
    await nextTick()
    return wrapper
  }

  it('次级页「更多」高亮，主 Tab 不高亮', async () => {
    const wrapper = await mountLayout('/app/settings')
    const tabNav = wrapper.get('[aria-label="主导航"]')
    const more = tabNav.findAll('button').find((btn) => btn.text().includes('更多'))
    expect(more?.attributes('aria-current')).toBe('page')
    expect(more?.classes()).toContain('text-brand')
    const today = tabNav.findAll('a').find((a) => a.text().includes('今日'))
    const calendar = tabNav.findAll('a').find((a) => a.text().includes('日历'))
    expect(today?.attributes('aria-current')).toBeUndefined()
    expect(calendar?.attributes('aria-current')).toBeUndefined()
    wrapper.unmount()
  })

  it('命令面板打开时「更多」高亮', async () => {
    const wrapper = await mountLayout('/app')
    useUiStore().commandPaletteOpen = true
    await nextTick()
    const tabNav = wrapper.get('[aria-label="主导航"]')
    const more = tabNav.findAll('button').find((btn) => btn.text().includes('更多'))
    expect(more?.attributes('aria-current')).toBe('page')
    expect(more?.classes()).toContain('text-brand')
    wrapper.unmount()
  })
})

function mockViewport(desktop: boolean): void {
  window.matchMedia = vi.fn((query: string) => ({
    matches: desktop ? query.includes('min-width: 768px') : query.includes('max-width: 767px'),
    media: query,
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })) as unknown as typeof window.matchMedia
}

describe('create menu', () => {
  let wrapper: ReturnType<typeof mount> | undefined

  afterEach(() => {
    wrapper?.unmount()
    wrapper = undefined
    syncStatus.connection = 'connecting'
    syncStatus.retryAt = null
    syncStatus.lastError = null
    vi.restoreAllMocks()
  })

  async function mountChrome(path: string) {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/app', name: 'app-overview', component: { template: '<div />' } },
        { path: '/app/calendar', name: 'app-calendar', component: { template: '<div />' } },
        { path: '/app/tasks', name: 'app-tasks', component: { template: '<div />' } },
        { path: '/app/time', name: 'app-time', component: { template: '<div />' } },
        { path: '/app/contacts', name: 'app-contacts', component: { template: '<div />' } },
      ],
    })
    await router.push(path)
    await router.isReady()
    const pinia = createPinia()
    setActivePinia(pinia)
    const queryClient = createQueryClient()
    wrapper = mount(
      {
        components: { ShellSidebarProvider, AppTopbar, CreateFab },
        template: `
          <ShellSidebarProvider>
            <AppTopbar variant="app" />
            <CreateFab />
          </ShellSidebarProvider>
        `,
      },
      {
        attachTo: document.body,
        global: {
          plugins: [pinia, router, [VueQueryPlugin, { queryClient }]],
          stubs: { teleport: false },
        },
      },
    )
    await nextTick()
    return { router }
  }

  it('桌面打开新建菜单只有一份，点事件合并当前日历 query', async () => {
    mockViewport(true)
    const { router } = await mountChrome('/app/calendar?view=month&date=2026-09-15')
    const ui = useUiStore()
    ui.createMenuOpen = true
    await nextTick()
    const triggers = wrapper!
      .findAll('button')
      .filter((btn) => btn.text().includes('新建') || btn.attributes('aria-label') === '新建')
    expect(triggers).toHaveLength(1)
    expect(triggers[0]?.text()).toContain('新建')
    const items = [...document.querySelectorAll('[role="menuitem"]')]
    expect(items.map((el) => el.textContent?.replace(/\s+/g, '').trim())).toEqual([
      '事件',
      '任务',
      '联系人',
      '开始计时',
    ])
    await (items[0] as HTMLElement).click()
    await vi.waitFor(() =>
      expect(router.currentRoute.value.query).toEqual({
        view: 'month',
        date: '2026-09-15',
        new: '1',
      }),
    )
  })

  it('手机打开新建菜单也只有一份', async () => {
    mockViewport(false)
    await mountChrome('/app')
    const ui = useUiStore()
    ui.createMenuOpen = true
    await nextTick()
    const triggers = wrapper!
      .findAll('button')
      .filter((btn) => btn.text().includes('新建') || btn.attributes('aria-label') === '新建')
    expect(triggers).toHaveLength(1)
    expect(triggers[0]?.text().trim()).toBe('')
    const items = [...document.querySelectorAll('[role="menuitem"]')]
    expect(items.map((el) => el.textContent?.replace(/\s+/g, '').trim())).toEqual([
      '事件',
      '任务',
      '联系人',
      '开始计时',
    ])
  })

  it('连接正常时隐藏错误框，断开时显示错误和重试时间', async () => {
    mockViewport(true)
    await mountChrome('/app')
    syncStatus.connection = 'connected'
    syncStatus.lastError = '暂时无法连接'
    syncStatus.retryAt = Date.now() + 5000
    await wrapper!.get('[aria-label="同步状态和操作"]').trigger('click')
    await nextTick()
    expect(document.querySelector('[data-testid="sync-error"]')).toBeNull()

    syncStatus.connection = 'disconnected'
    await nextTick()
    const error = document.querySelector('[data-testid="sync-error"]')
    expect(error?.textContent).toContain('暂时无法连接')
    expect(error?.textContent).toContain('后重试')
  })
})

describe('AppShell', () => {
  let wrapper: ReturnType<typeof mount> | undefined

  afterEach(() => {
    wrapper?.unmount()
    wrapper = undefined
    resetHotkeysForTests()
    vi.restoreAllMocks()
  })

  async function mountApp(path: string) {
    const page = { template: '<div />' }
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/app', name: 'app-overview', component: page },
        { path: '/app/calendar', name: 'app-calendar', component: page },
        { path: '/app/tasks', name: 'app-tasks', component: page },
        { path: '/app/time', name: 'app-time', component: page },
        { path: '/app/contacts', name: 'app-contacts', component: page },
        { path: '/app/search', name: 'app-search', component: page },
        { path: '/app/tags', name: 'app-tags', component: page },
        { path: '/app/calendars', name: 'app-calendars', component: page },
        { path: '/app/addressbooks', name: 'app-addressbooks', component: page },
        { path: '/app/trash', name: 'app-trash', component: page },
        { path: '/app/automations', name: 'app-automations', component: page },
        { path: '/app/settings', name: 'app-settings', component: page },
      ],
    })
    await router.push(path)
    await router.isReady()
    const pinia = createPinia()
    setActivePinia(pinia)
    const queryClient = createQueryClient()
    wrapper = mount(AppShell, {
      props: { variant: 'app' },
      attachTo: document.body,
      global: {
        plugins: [pinia, router, [VueQueryPlugin, { queryClient }]],
        stubs: { teleport: false },
      },
    })
    await nextTick()
    return { router }
  }

  it('用户侧没有面包屑导航', async () => {
    await mountApp('/app')
    expect(wrapper!.find('[aria-label="面包屑导航"]').exists()).toBe(false)
  })

  it('脚部导航有日历管理和标签管理', async () => {
    mockViewport(true)
    await mountApp('/app')
    const sidebar = document.querySelector('[data-slot="sidebar"]')
    const calendars = sidebar?.querySelector('a[href="/app/calendars"]')
    const tags = sidebar?.querySelector('a[href="/app/tags"]')
    expect(calendars?.textContent).toContain('日历管理')
    expect(tags?.textContent).toContain('标签管理')
  })

  it('t 跳到日历只带 date，不带搜索 q', async () => {
    const { router } = await mountApp('/app/search?q=hello')
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 't', bubbles: true }))
    await vi.waitFor(() => {
      expect(router.currentRoute.value.name).toBe('app-calendar')
      expect(router.currentRoute.value.query).toEqual({ date: expect.any(String) })
    })
  })
})
