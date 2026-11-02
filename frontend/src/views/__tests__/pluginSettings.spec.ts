import { flushPromises, mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { fetchCalendars } from '@/api/collections'
import {
  fetchAdminPluginSettings,
  fetchAdminPlugins,
  fetchPlugins,
  fetchPluginSettings,
  patchAdminPluginEnabled,
  patchAdminPluginSettings,
  type PluginSettingOut,
  type PluginSummaryOut,
} from '@/api/plugins'
import { nextSettingDrafts, visiblePluginSettings } from '@/components/plugins/pluginSettings'
import { Switch } from '@/components/ui/switch'
import { createQueryClient } from '@/lib/query'
import { adminRoutes } from '@/router/admin.routes'
import { appRoutes } from '@/router/app.routes'
import PluginSettingsView from '@/views/admin/PluginSettingsView.vue'
import PluginsView from '@/views/admin/PluginsView.vue'
import SettingsView from '@/views/app/SettingsView.vue'
import AppPluginsView from '@/views/app/PluginsView.vue'
import AppPluginSettingsView from '@/views/app/PluginSettingsView.vue'

vi.mock('@/api/plugins', () => ({
  fetchAdminPlugins: vi.fn(),
  patchAdminPluginEnabled: vi.fn(),
  fetchAdminPluginSettings: vi.fn(),
  patchAdminPluginSettings: vi.fn(),
  fetchPlugins: vi.fn(),
  fetchPluginSettings: vi.fn(),
  patchPluginSettings: vi.fn(),
}))

vi.mock('@/api/collections', () => ({
  fetchCalendars: vi.fn(),
  fetchAddressbooks: vi.fn(),
  createCalendar: vi.fn(),
  createAddressbook: vi.fn(),
  isReadonlyCollection: vi.fn(),
}))

vi.mock('@/composables/useConfirm', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/composables/useConfirm')>()
  return { ...actual, confirm: vi.fn().mockResolvedValue(true) }
})

const { toastError, toastSuccess } = vi.hoisted(() => ({
  toastError: vi.fn(),
  toastSuccess: vi.fn(),
}))

vi.mock('@/composables/useToast', () => ({
  useToast: () => ({
    success: toastSuccess,
    error: toastError,
    warning: vi.fn(),
    info: vi.fn(),
    conflict: vi.fn(),
    undo: vi.fn(),
  }),
  showNetworkErrorToast: vi.fn(),
}))

const fetchAdminPluginsMock = vi.mocked(fetchAdminPlugins)
const patchAdminPluginEnabledMock = vi.mocked(patchAdminPluginEnabled)
const fetchAdminPluginSettingsMock = vi.mocked(fetchAdminPluginSettings)
const patchAdminPluginSettingsMock = vi.mocked(patchAdminPluginSettings)
const fetchPluginsMock = vi.mocked(fetchPlugins)
const fetchPluginSettingsMock = vi.mocked(fetchPluginSettings)
const fetchCalendarsMock = vi.mocked(fetchCalendars)

function summary(over: Partial<PluginSummaryOut> = {}): PluginSummaryOut {
  return {
    id: 'demo',
    name: 'Demo Plugin',
    version: '1.0.0',
    origin: 'in-tree',
    enabled: true,
    has_user_settings: true,
    has_admin_settings: true,
    ...over,
  }
}

function setting(over: Partial<PluginSettingOut> = {}): PluginSettingOut {
  return {
    key: 'api_token',
    value: 'old-token',
    default: '',
    type: 'str',
    allowed_values: null,
    minimum: null,
    maximum: null,
    collection_kind: null,
    collection_writable_only: false,
    description: 'token',
    notes: '',
    overridden: true,
    secret: false,
    ...over,
  }
}

describe('nextSettingDrafts', () => {
  it('保存其它行时保留未保存的显隐开关', () => {
    const previous = { write_local: false as const, name: '' }
    const drafts = { write_local: true as const, name: 'Ada' }
    const saved = [
      setting({ key: 'write_local', type: 'bool', value: false, default: false }),
      setting({ key: 'name', type: 'str', value: 'Ada', default: '' }),
    ]
    const merged = nextSettingDrafts(saved, drafts, previous)
    expect(merged.drafts.write_local).toBe(true)
    expect(merged.drafts.name).toBe('Ada')
  })

  it('这一行的服务器值变了就采用服务器值', () => {
    const merged = nextSettingDrafts(
      [setting({ key: 'write_local', type: 'bool', value: true, default: false })],
      { write_local: true },
      { write_local: false },
    )
    expect(merged.drafts.write_local).toBe(true)
    expect(merged.server.write_local).toBe(true)
  })
})

describe('visiblePluginSettings', () => {
  it('管理侧表单去掉宿主 enabled 键', () => {
    const items = [setting({ key: 'enabled', type: 'bool', value: true }), setting()]
    expect(visiblePluginSettings(items, 'admin').map((item) => item.key)).toEqual(['api_token'])
    expect(visiblePluginSettings(items, 'user').map((item) => item.key)).toEqual([
      'enabled',
      'api_token',
    ])
  })
})

describe('admin plugin settings', { timeout: 15_000 }, () => {
  beforeEach(() => {
    fetchAdminPluginsMock.mockReset()
    patchAdminPluginEnabledMock.mockReset()
    fetchAdminPluginSettingsMock.mockReset()
    patchAdminPluginSettingsMock.mockReset()
    fetchCalendarsMock.mockReset()
    fetchCalendarsMock.mockResolvedValue({ items: [], next_cursor: null })
    toastSuccess.mockReset()
    toastError.mockReset()
  })

  it('列表空态', async () => {
    fetchAdminPluginsMock.mockResolvedValue({ items: [] })
    setActivePinia(createPinia())
    const router = createRouter({ history: createMemoryHistory(), routes: [adminRoutes] })
    await router.push({ name: 'admin-plugins' })
    await router.isReady()
    const wrapper = mount(PluginsView, {
      global: {
        plugins: [createPinia(), router, [VueQueryPlugin, { queryClient: createQueryClient() }]],
      },
    })
    await vi.waitFor(() => {
      expect(wrapper.text()).toContain('还没有发现任何插件')
    })
    wrapper.unmount()
  })

  it('启用开关走 PATCH /admin/plugins/{id}', async () => {
    const plugin = summary({ enabled: true })
    fetchAdminPluginsMock.mockResolvedValue({ items: [plugin] })
    patchAdminPluginEnabledMock.mockResolvedValue({ ...plugin, enabled: false })
    setActivePinia(createPinia())
    const router = createRouter({ history: createMemoryHistory(), routes: [adminRoutes] })
    await router.push({ name: 'admin-plugins' })
    await router.isReady()
    const wrapper = mount(PluginsView, {
      global: {
        plugins: [createPinia(), router, [VueQueryPlugin, { queryClient: createQueryClient() }]],
      },
    })
    await vi.waitFor(() => {
      expect(wrapper.text()).toContain('Demo Plugin')
    })
    await wrapper
      .get('[data-testid="plugin-enabled-demo"]')
      .getComponent(Switch)
      .vm.$emit('update:modelValue', false)
    await flushPromises()
    expect(patchAdminPluginEnabledMock).toHaveBeenCalledWith('demo', { enabled: false })
    wrapper.unmount()
  })

  it('保存一项设置，不弹出立即应用，且不把 enabled 当成描述符行', async () => {
    const plugin = summary()
    fetchAdminPluginsMock.mockResolvedValue({ items: [plugin] })
    fetchAdminPluginSettingsMock.mockResolvedValue({
      items: [setting({ key: 'enabled', type: 'bool', value: true, default: true }), setting()],
    })
    patchAdminPluginSettingsMock
      .mockResolvedValueOnce({ items: [setting({ value: 'new-token' })] })
      .mockResolvedValueOnce({ items: [setting({ value: 'next-token' })] })
    setActivePinia(createPinia())
    const router = createRouter({ history: createMemoryHistory(), routes: [adminRoutes] })
    await router.push({ name: 'admin-plugin-settings', params: { id: 'demo' } })
    await router.isReady()
    const wrapper = mount(PluginSettingsView, {
      global: {
        plugins: [createPinia(), router, [VueQueryPlugin, { queryClient: createQueryClient() }]],
      },
    })
    await vi.waitFor(() => {
      expect(wrapper.text()).toContain('api_token')
    })
    expect(wrapper.findAll('code').map((node) => node.text())).toEqual(['api_token'])
    const save = wrapper.findAll('button').find((btn) => btn.text() === '保存')
    expect(save).toBeTruthy()
    expect(save!.attributes('disabled')).toBeDefined()
    const input = wrapper.get('input[type="text"]')
    await input.setValue('new-token')
    expect(save!.attributes('disabled')).toBeUndefined()
    await save!.trigger('click')
    await flushPromises()
    expect(patchAdminPluginSettingsMock).toHaveBeenCalledWith('demo', {
      items: [{ key: 'api_token', value: 'new-token', unset: false }],
    })
    expect(save!.attributes('disabled')).toBeDefined()
    await input.setValue('next-token')
    expect(save!.attributes('disabled')).toBeUndefined()
    await save!.trigger('click')
    await flushPromises()
    expect(patchAdminPluginSettingsMock).toHaveBeenNthCalledWith(2, 'demo', {
      items: [{ key: 'api_token', value: 'next-token', unset: false }],
    })
    expect(wrapper.text()).not.toContain('立即应用')
    wrapper.unmount()
  })

  it('集合类型设置行渲染选择器而不是普通输入框', async () => {
    const plugin = summary()
    fetchAdminPluginsMock.mockResolvedValue({ items: [plugin] })
    fetchAdminPluginSettingsMock.mockResolvedValue({
      items: [
        setting({
          key: 'target_calendar',
          type: 'collection',
          collection_kind: 'calendar',
          value: 0,
          default: 0,
          description: '目标日历',
        }),
      ],
    })
    patchAdminPluginSettingsMock.mockResolvedValue({ items: [] })
    setActivePinia(createPinia())
    const router = createRouter({ history: createMemoryHistory(), routes: [adminRoutes] })
    await router.push({ name: 'admin-plugin-settings', params: { id: 'demo' } })
    await router.isReady()
    const wrapper = mount(PluginSettingsView, {
      global: {
        plugins: [createPinia(), router, [VueQueryPlugin, { queryClient: createQueryClient() }]],
      },
    })
    await vi.waitFor(() => {
      expect(wrapper.text()).toContain('target_calendar')
    })
    expect(wrapper.find('input[type="text"]').exists()).toBe(false)
    wrapper.unmount()
  })
})

describe('user plugin settings entry', { timeout: 15_000 }, () => {
  beforeEach(() => {
    fetchPluginsMock.mockReset()
    fetchPluginSettingsMock.mockReset()
  })

  async function mountSettings(items: PluginSummaryOut[]) {
    fetchPluginsMock.mockResolvedValue({ items })
    const pinia = createPinia()
    setActivePinia(pinia)
    const router = createRouter({ history: createMemoryHistory(), routes: [appRoutes] })
    await router.push({ name: 'app-settings' })
    await router.isReady()
    const wrapper = mount(SettingsView, {
      global: {
        plugins: [pinia, router, [VueQueryPlugin, { queryClient: createQueryClient() }]],
        stubs: { TimezonePicker: true },
      },
    })
    await flushPromises()
    return { wrapper, router }
  }

  async function mountUserList(items: PluginSummaryOut[]) {
    fetchPluginsMock.mockResolvedValue({ items })
    const pinia = createPinia()
    setActivePinia(pinia)
    const router = createRouter({ history: createMemoryHistory(), routes: [appRoutes] })
    await router.push({ name: 'app-plugin-settings' })
    await router.isReady()
    const wrapper = mount(AppPluginsView, {
      global: {
        plugins: [pinia, router, [VueQueryPlugin, { queryClient: createQueryClient() }]],
      },
    })
    await flushPromises()
    return { wrapper, router }
  }

  async function mountUserDetail(items: PluginSummaryOut[], id: string) {
    fetchPluginsMock.mockResolvedValue({ items })
    fetchPluginSettingsMock.mockResolvedValue({ items: [] })
    const pinia = createPinia()
    setActivePinia(pinia)
    const router = createRouter({ history: createMemoryHistory(), routes: [appRoutes] })
    await router.push({ name: 'app-plugin-settings-detail', params: { id } })
    await router.isReady()
    const wrapper = mount(AppPluginSettingsView, {
      global: {
        plugins: [pinia, router, [VueQueryPlugin, { queryClient: createQueryClient() }]],
      },
    })
    await flushPromises()
    return { wrapper, router }
  }

  it('设置页提供插件入口，插件列表与详情深链保持可用', async () => {
    const plugin = summary({ id: 'kitchen', name: 'Kitchen Sink' })
    const settings = await mountSettings([plugin])
    await vi.waitFor(() => {
      expect(settings.wrapper.find('a[href="/app/settings/plugins"]').text()).toContain('插件')
    })
    expect(settings.router.currentRoute.value.name).toBe('app-settings-appearance')
    expect(settings.wrapper.text()).not.toContain('Kitchen Sink')
    settings.wrapper.unmount()

    const list = await mountUserList([plugin])
    await vi.waitFor(() => {
      expect(list.wrapper.text()).toContain('Kitchen Sink')
    })
    expect(list.router.currentRoute.value.name).toBe('app-plugin-settings')
    expect(list.wrapper.get('a[href="/app/settings/plugins/kitchen"]').text()).toContain('Kitchen Sink')
    list.wrapper.unmount()

    const detail = await mountUserDetail([plugin], plugin.id)
    await vi.waitFor(() => {
      expect(detail.wrapper.get('h1').text()).toBe('Kitchen Sink')
    })
    expect(detail.router.currentRoute.value.name).toBe('app-plugin-settings-detail')
    detail.wrapper.unmount()

    const settingsEmpty = await mountSettings([])
    expect(settingsEmpty.wrapper.text()).not.toContain('Kitchen Sink')
    expect(settingsEmpty.wrapper.find('a[href="/app/settings/plugins"]').exists()).toBe(true)
    settingsEmpty.wrapper.unmount()

    const listEmpty = await mountUserList([])
    await vi.waitFor(() => {
      expect(listEmpty.wrapper.text()).toContain('没有可配置的插件')
    })
    expect(listEmpty.wrapper.text()).not.toContain('Kitchen Sink')
    listEmpty.wrapper.unmount()
  })
})
