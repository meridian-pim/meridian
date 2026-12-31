import { readOnly } from '@/lib/offlineAccess'
import { flushPromises, mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'

import { fetchCalendars } from '@/api/collections'
import {
  clearPluginConfiguration,
  fetchAdminPluginSettings,
  fetchAdminPlugins,
  fetchPlugins,
  fetchPluginSettings,
  patchAdminPluginEnabled,
  patchAdminPluginSettings,
  patchPluginEnabled,
  patchPluginSettings,
  syncPlugin,
  type PluginSettingOut,
  type PluginSummaryOut,
} from '@/api/plugins'
import { queryKeys } from '@/api/queryKeys'
import { nextSettingDrafts, visiblePluginSettings } from '@/components/plugins/pluginSettings'
import UserPluginSyncButton from '@/components/plugins/UserPluginSyncButton.vue'
import { resolveUnsaved, unsavedState } from '@/composables/useConfirm'
import { i18n } from '@/i18n'
import { createQueryClient } from '@/lib/query'
import { adminRoutes } from '@/router/admin.routes'
import { appRoutes } from '@/router/app.routes'
import PluginSettingsView from '@/views/admin/PluginSettingsView.vue'
import PluginsView from '@/views/admin/PluginsView.vue'
import SettingsView from '@/views/app/SettingsView.vue'
import AppPluginsView from '@/views/app/PluginsView.vue'
import AppPluginSettingsView from '@/views/app/PluginSettingsView.vue'

vi.mock('@/api/plugins', () => ({
  clearPluginConfiguration: vi.fn(),
  runAdminPlugin: vi.fn(),
  fetchAdminPlugins: vi.fn(),
  patchAdminPluginEnabled: vi.fn(),
  fetchAdminPluginSettings: vi.fn(),
  patchAdminPluginSettings: vi.fn(),
  fetchPlugins: vi.fn(),
  fetchPluginSettings: vi.fn(),
  patchPluginEnabled: vi.fn(),
  patchPluginSettings: vi.fn(),
  syncPlugin: vi.fn(),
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
const patchPluginEnabledMock = vi.mocked(patchPluginEnabled)
const patchPluginSettingsMock = vi.mocked(patchPluginSettings)
const syncPluginMock = vi.mocked(syncPlugin)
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
    can_sync: false,
    forced: false,
    requires_authorization: false,
    can_run_admin: false,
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

  it('区分加载失败和移除，清除仅针对已移除插件', async () => {
    fetchAdminPluginsMock.mockResolvedValue({
      items: [],
      removed: [{ id: 'old', name: 'Old', version: '1.0.0' }],
      unavailable: { broken: '版本不兼容' },
    })
    const router = createRouter({ history: createMemoryHistory(), routes: [adminRoutes] })
    await router.push({ name: 'admin-plugins' })
    const wrapper = mount(PluginsView, {
      global: {
        plugins: [createPinia(), router, [VueQueryPlugin, { queryClient: createQueryClient() }]],
      },
    })
    await vi.waitFor(() => expect(wrapper.text()).toContain('版本不兼容'))
    const selector = '[data-testid="removed-plugins"] button'
    expect(wrapper.find(selector).exists()).toBe(false)
    await wrapper.get('a[href$="?view=removed"]').trigger('click')
    await vi.waitFor(() => expect(wrapper.findAll(selector)).toHaveLength(1))
    expect(wrapper.text()).not.toContain('版本不兼容')
    await wrapper.get(selector).trigger('click')
    await flushPromises()
    expect(clearPluginConfiguration).toHaveBeenCalledWith('old')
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
    await wrapper.get('[role="switch"][aria-label="Demo Plugin · 启用"]').trigger('click')
    await flushPromises()
    expect(patchAdminPluginEnabledMock).toHaveBeenCalledWith('demo', { enabled: false })
    wrapper.unmount()
  })

  it('保存一项设置，不弹出立即应用，且不把 enabled 当成描述符行', async () => {
    const plugin = summary({ can_run_admin: true })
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
    const run = wrapper.findAll('button').find((button) => button.text() === '执行管理操作')!
    expect(run.attributes('disabled')).toBeUndefined()
    await input.setValue('new-token')
    expect(run.attributes('disabled')).toBeDefined()
    expect(wrapper.text()).toContain('请先保存设置')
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
    patchPluginEnabledMock.mockReset()
    patchPluginSettingsMock.mockReset()
    syncPluginMock.mockReset()
    toastSuccess.mockReset()
    toastError.mockReset()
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
    const queryClient = createQueryClient()
    const wrapper = mount(AppPluginsView, {
      global: {
        plugins: [pinia, router, [VueQueryPlugin, { queryClient }]],
      },
    })
    await flushPromises()
    return { wrapper, router, queryClient }
  }

  async function mountUserDetail(
    items: PluginSummaryOut[],
    id: string,
    settings: PluginSettingOut[] = [],
  ) {
    fetchPluginsMock.mockResolvedValue({ items })
    fetchPluginSettingsMock.mockResolvedValue({ items: settings })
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

  it('断网前打开的列表立即锁定启停和同步，恢复后不重放', async () => {
    const plugin = summary({
      enabled: true,
      forced: false,
      can_sync: true,
      requires_authorization: false,
    })
    const { wrapper } = await mountUserList([plugin])
    try {
      const toggle = wrapper.get('[role="switch"]')
      const sync = wrapper.get('button[aria-label^="立即同步"]')
      expect(toggle.attributes('disabled')).toBeUndefined()
      expect(sync.attributes('disabled')).toBeUndefined()
      readOnly.value = true
      await flushPromises()
      expect(toggle.attributes('disabled')).toBeDefined()
      expect(sync.attributes('disabled')).toBeDefined()
      await toggle.trigger('click')
      await sync.trigger('click')
      readOnly.value = false
      await flushPromises()
      expect(toggle.attributes('disabled')).toBeUndefined()
      expect(sync.attributes('disabled')).toBeUndefined()
      expect(patchPluginEnabledMock).not.toHaveBeenCalled()
      expect(syncPluginMock).not.toHaveBeenCalled()
    } finally {
      readOnly.value = false
      wrapper.unmount()
    }
  })

  it('强制启用保留个人设置入口，列表和详情禁用开关', async () => {
    const plugin = summary({
      enabled: true,
      forced: true,
      requires_authorization: true,
      can_sync: true,
    })
    const list = await mountUserList([plugin])
    await vi.waitFor(() =>
      expect(list.wrapper.get('[role="switch"]').attributes('disabled')).toBeDefined(),
    )
    expect(list.wrapper.text()).toContain('待本人授权')
    expect(list.wrapper.get('a[href="/app/settings/plugins/demo"]').text()).toContain(plugin.name)
    list.wrapper.unmount()
    const detail = await mountUserDetail([plugin], plugin.id)
    await vi.waitFor(() =>
      expect(detail.wrapper.get('[role="switch"]').attributes('disabled')).toBeDefined(),
    )
    detail.wrapper.unmount()
  })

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
    expect(list.wrapper.get('a[href="/app/settings/plugins/kitchen"]').text()).toContain(
      'Kitchen Sink',
    )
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
      expect(listEmpty.wrapper.text()).toContain('管理员尚未启用任何插件')
    })
    expect(listEmpty.wrapper.text()).not.toContain('Kitchen Sink')
    listEmpty.wrapper.unmount()
  })

  it('设置和插件页面的同步入口显示中英文标题', async () => {
    const originalLocale = i18n.global.locale.value
    try {
      for (const [locale, label] of [
        ['zh-CN', '离线访问'],
        ['en-US', 'Offline access'],
      ] as const) {
        i18n.global.locale.value = locale
        const settings = await mountSettings([])
        expect(settings.wrapper.get('a[href="/app/settings/sync"]').text()).toBe(label)
        settings.wrapper.unmount()
        const plugins = await mountUserList([])
        expect(plugins.wrapper.get('a[href="/app/settings/sync"]').text()).toBe(label)
        plugins.wrapper.unmount()
      }
    } finally {
      i18n.global.locale.value = originalLocale
    }
  })

  it('无用户描述符的插件可以在列表中启用并手动同步', async () => {
    const plugin = summary({ enabled: false, has_user_settings: false, can_sync: true })
    const enabled = { ...plugin, enabled: true }
    patchPluginEnabledMock.mockResolvedValue(enabled)
    let completeSync!: (summary: PluginSummaryOut) => void
    syncPluginMock.mockReturnValue(
      new Promise<PluginSummaryOut>((resolve) => {
        completeSync = resolve
      }),
    )
    const { wrapper } = await mountUserList([plugin])
    await vi.waitFor(() => expect(wrapper.find('[role="switch"]').exists()).toBe(true))
    const toggle = wrapper.get('[role="switch"]')
    const button = wrapper.get('button[aria-label="立即同步「Demo Plugin」"]')
    expect(toggle.attributes('aria-checked')).toBe('false')
    expect(button.attributes('disabled')).toBeDefined()
    expect(wrapper.find('a[href="/app/settings/plugins/demo"]').exists()).toBe(true)

    await toggle.trigger('click')
    await vi.waitFor(() => expect(toggle.attributes('aria-checked')).toBe('true'))
    expect(patchPluginEnabledMock).toHaveBeenCalledWith('demo', { enabled: true })
    expect(patchAdminPluginEnabledMock).not.toHaveBeenCalled()
    expect(button.attributes('disabled')).toBeUndefined()

    await button.trigger('click')
    await vi.waitFor(() => expect(button.text()).toContain('正在同步'))
    expect(toggle.attributes('disabled')).toBeDefined()
    expect(button.attributes('disabled')).toBeDefined()
    completeSync({
      ...enabled,
      run_state: {
        last_attempt_at: '2026-12-22T00:00:00Z',
        last_success_at: '2026-12-22T00:00:00Z',
        error_code: null,
        counts: { created: 2 },
      },
    })
    await vi.waitFor(() => expect(toastSuccess).toHaveBeenCalledWith('同步完成'))
    expect(syncPluginMock).toHaveBeenCalledExactlyOnceWith('demo')
    wrapper.unmount()
  })

  it('成功保存后清空凭据草稿，后续只提交新地址', async () => {
    const secret = setting({ key: 'sdk_home_credential', secret: true, value: null, default: null })
    const endpoint = setting({ key: 'sdk_home_endpoint', value: 'old' })
    patchPluginSettingsMock.mockResolvedValue({ items: [secret, endpoint] })
    const { wrapper } = await mountUserDetail([summary()], 'demo', [secret, endpoint])
    await vi.waitFor(() => expect(wrapper.find('input[type="password"]').exists()).toBe(true))
    const input = wrapper.get<HTMLInputElement>('input[type="password"]')
    const save = wrapper.findAll('button').find((button) => button.text() === '保存')!
    await input.setValue('a')
    expect(input.element.value).toBe('a')
    await input.setValue('abc')
    await save.trigger('click')
    await flushPromises()
    expect(patchPluginSettingsMock).toHaveBeenNthCalledWith(1, 'demo', {
      items: [{ key: secret.key, value: 'abc', unset: false }],
    })
    expect(input.element.value).toBe('')
    expect(save.attributes('disabled')).toBeDefined()
    await wrapper.get('input[type="text"]').setValue('new')
    await save.trigger('click')
    await flushPromises()
    expect(patchPluginSettingsMock).toHaveBeenNthCalledWith(2, 'demo', {
      items: [{ key: endpoint.key, value: 'new', unset: false }],
    })
    wrapper.unmount()
  })

  it('个人停用不阻止修改现有插件设置', async () => {
    const plugin = summary({ enabled: false, can_sync: true })
    patchPluginSettingsMock.mockResolvedValue({ items: [setting({ value: 'new-token' })] })
    const { wrapper } = await mountUserDetail([plugin], plugin.id, [setting()])
    await vi.waitFor(() => expect(wrapper.find('input[type="text"]').exists()).toBe(true))
    expect(wrapper.get('[role="switch"]').attributes('aria-checked')).toBe('false')
    expect(
      wrapper.get('button[aria-label="立即同步「Demo Plugin」"]').attributes('disabled'),
    ).toBeDefined()
    await wrapper.get('input[type="text"]').setValue('new-token')
    await wrapper
      .findAll('button')
      .find((button) => button.text() === '保存')!
      .trigger('click')
    await flushPromises()
    expect(patchPluginSettingsMock).toHaveBeenCalledWith('demo', {
      items: [{ key: 'api_token', value: 'new-token', unset: false }],
    })
    wrapper.unmount()
  })

  it('切换个人开关后失效旧搜索结果、搜索类型和可授权权限', async () => {
    const plugin = summary()
    patchPluginEnabledMock.mockResolvedValue({ ...plugin, enabled: false })
    const { wrapper, queryClient } = await mountUserList([plugin])
    const keys = [
      queryKeys.search.kinds,
      queryKeys.search.query({ q: 'plugin hit' }),
      queryKeys.search.palette('plugin hit'),
      queryKeys.meCredentials.pluginApiPermissions,
    ]
    for (const key of keys) queryClient.setQueryData(key, [])

    await vi.waitFor(() => expect(wrapper.find('[role="switch"]').exists()).toBe(true))
    await wrapper.get('[role="switch"]').trigger('click')

    await vi.waitFor(() => {
      for (const key of keys) {
        expect(queryClient.getQueryState(key)?.isInvalidated).toBe(true)
      }
    })
    wrapper.unmount()
  })

  it('未保存或保存中的插件设置阻止同步，成功保存后恢复', async () => {
    const plugin = summary({ can_sync: true })
    const settings = [setting()]
    let completeSave!: (result: { items: PluginSettingOut[] }) => void
    patchPluginSettingsMock.mockReturnValue(
      new Promise((resolve) => {
        completeSave = resolve
      }),
    )
    syncPluginMock.mockResolvedValue(plugin)
    const { wrapper } = await mountUserDetail([plugin], plugin.id, settings)
    await vi.waitFor(() => expect(wrapper.find('input[type="text"]').exists()).toBe(true))
    const input = wrapper.get('input[type="text"]')
    const sync = wrapper.get('button[aria-label="立即同步「Demo Plugin」"]')
    expect(sync.attributes('disabled')).toBeUndefined()

    await input.setValue('new-token')
    expect(sync.attributes('disabled')).toBeDefined()
    expect(wrapper.text()).toContain('请先保存插件设置')
    await sync.trigger('click')
    expect(syncPluginMock).not.toHaveBeenCalled()

    await wrapper
      .findAll('button')
      .find((button) => button.text() === '保存')!
      .trigger('click')
    await vi.waitFor(() => expect(patchPluginSettingsMock).toHaveBeenCalledTimes(1))
    expect(sync.attributes('disabled')).toBeDefined()
    await sync.trigger('click')
    expect(syncPluginMock).not.toHaveBeenCalled()

    completeSave({ items: [setting({ value: 'new-token' })] })
    await vi.waitFor(() => expect(sync.attributes('disabled')).toBeUndefined())
    await sync.trigger('click')
    await vi.waitFor(() => expect(syncPluginMock).toHaveBeenCalledExactlyOnceWith('demo'))
    wrapper.unmount()
  })

  it('保存中放弃草稿并返回列表时，只阻止该插件同步', async () => {
    const plugin = summary({ can_sync: true })
    const other = summary({ id: 'other', name: 'Other Plugin', can_sync: true })
    fetchPluginsMock.mockResolvedValue({ items: [plugin, other] })
    fetchPluginSettingsMock.mockResolvedValue({ items: [setting()] })
    syncPluginMock.mockResolvedValue(plugin)
    let completeSave!: (result: { items: PluginSettingOut[] }) => void
    patchPluginSettingsMock.mockReturnValue(
      new Promise((resolve) => {
        completeSave = resolve
      }),
    )
    const pinia = createPinia()
    setActivePinia(pinia)
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: appRoutes.path, component: RouterView, children: appRoutes.children ?? [] }],
    })
    const detailRoute = { name: 'app-plugin-settings-detail', params: { id: plugin.id } }
    await router.push(detailRoute)
    await router.isReady()
    const wrapper = mount(RouterView, {
      global: {
        plugins: [pinia, router, [VueQueryPlugin, { queryClient: createQueryClient() }]],
      },
    })

    try {
      await vi.waitFor(() => expect(wrapper.find('input[type="text"]').exists()).toBe(true))
      await wrapper.get('input[type="text"]').setValue('new-token')
      await wrapper
        .findAll('button')
        .find((button) => button.text() === '保存')!
        .trigger('click')
      await vi.waitFor(() => expect(patchPluginSettingsMock).toHaveBeenCalledTimes(1))

      const leave = router.push({ name: 'app-plugin-settings' })
      await vi.waitFor(() => expect(unsavedState.open).toBe(true))
      resolveUnsaved('discard')
      await leave

      const button = 'button[aria-label="立即同步「Demo Plugin」"]'
      const otherButton = 'button[aria-label="立即同步「Other Plugin」"]'
      const demo = () =>
        wrapper
          .findAllComponents(UserPluginSyncButton)
          .find((control) => control.props('pluginName') === plugin.name)!
      expect(wrapper.get(button).attributes('disabled')).toBeDefined()
      expect(wrapper.get(otherButton).attributes('disabled')).toBeUndefined()
      demo().vm.$emit('sync')
      expect(syncPluginMock).not.toHaveBeenCalled()

      await router.push(detailRoute)
      expect(wrapper.get(button).attributes('disabled')).toBeDefined()
      await router.push({ name: 'app-plugin-settings' })

      completeSave({ items: [setting({ value: 'new-token' })] })
      await vi.waitFor(() => expect(wrapper.get(button).attributes('disabled')).toBeUndefined())
      await wrapper.get(button).trigger('click')
      await vi.waitFor(() => expect(syncPluginMock).toHaveBeenCalledExactlyOnceWith(plugin.id))
    } finally {
      resolveUnsaved('cancel')
      wrapper.unmount()
    }
  })

  it('详情展示最近运行、计数和失败原因', async () => {
    const plugin = summary({
      has_user_settings: false,
      can_sync: true,
      run_state: {
        last_attempt_at: '2026-12-22T00:00:00Z',
        last_success_at: '2026-12-22T00:00:00Z',
        error_code: null,
        counts: { created: 2, updated: 0 },
      },
    })
    const { wrapper } = await mountUserDetail([plugin], plugin.id)
    await vi.waitFor(() => expect(wrapper.text()).toContain('最近尝试'))
    expect(wrapper.text()).toContain('最近成功')
    expect(wrapper.text()).toContain('created 2')
    expect(wrapper.text()).toContain('updated 0')
    expect(fetchPluginSettingsMock).not.toHaveBeenCalled()
    syncPluginMock.mockResolvedValue({
      ...plugin,
      run_state: {
        last_attempt_at: '2026-12-22T01:00:00Z',
        last_success_at: '2026-12-22T00:00:00Z',
        error_code: 'provider_unavailable',
        counts: null,
      },
    })
    await wrapper.get('button[aria-label="立即同步「Demo Plugin」"]').trigger('click')
    await vi.waitFor(() => {
      expect(wrapper.text()).toContain('最近一次同步失败（provider_unavailable）')
    })
    expect(wrapper.text()).not.toContain('created 2')
    expect(toastError).toHaveBeenCalledWith('同步失败')
    wrapper.unmount()
  })
})
