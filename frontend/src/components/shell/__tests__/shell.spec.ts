import { nextTick } from 'vue'
import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import AppLayout from '@/layouts/AppLayout.vue'
import { confirm } from '@/composables/useConfirm'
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

    const toggle = wrapper.findAll('button').find((btn) => btn.attributes('aria-label') === '打开侧边栏')
    const theme = wrapper.findAll('button').find((btn) => btn.attributes('aria-label') === '切换主题')
    const search = wrapper.findAll('button').find((btn) => btn.attributes('aria-label') === '打开命令面板')
    const user = wrapper.findAll('button').find((btn) => btn.attributes('aria-label') === '用户菜单')
    expect(toggle).toBeTruthy()
    expect(theme).toBeTruthy()
    expect(search).toBeTruthy()
    expect(user).toBeTruthy()
    expect(wrapper.text()).toContain('跳到主内容')
    await toggle?.trigger('click')
    await nextTick()
    const body = document.body.textContent ?? ''
    expect(body).toContain('今日')
    expect(body).toContain('日历')
    wrapper.unmount()
  })
})
