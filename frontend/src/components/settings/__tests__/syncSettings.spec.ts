import { flushPromises, mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { updateMe } from '@/api/me'
import SyncSettingsPanel from '@/components/settings/SyncSettingsPanel.vue'
import { refreshSync } from '@/composables/useLiveInvalidation'
import { clearOfflineSnapshot } from '@/lib/offlineStore'
import { clearPageCache, enablePageCache } from '@/lib/pageCache'
import { createQueryClient } from '@/lib/query'
import { useAuthStore } from '@/stores/auth'

vi.mock('@/api/me', () => ({ updateMe: vi.fn() }))
vi.mock('@/lib/pageCache', () => ({
  pagesReady: false,
  enablePageCache: vi.fn(),
  clearPageCache: vi.fn(),
}))
vi.mock('@/lib/offlineStore', () => ({
  activeOfflineUser: vi.fn(),
  announceSessionChange: vi.fn(),
  clearOfflineIdentity: vi.fn(),
  clearOfflineSnapshot: vi.fn(),
  clearOfflineSnapshots: vi.fn(),
}))
vi.mock('@/composables/useLiveInvalidation', () => ({
  refreshSync: vi.fn(),
  syncStatus: { lastError: null },
}))
vi.mock('@/composables/useToast', () => ({
  useToast: () => ({ success: vi.fn(), error: vi.fn() }),
  showNetworkErrorToast: vi.fn(),
}))

const windowRange = { before: 3, after: 5 }
const disabled = {
  page_cache: false,
  data_cache: false,
  events: windowRange,
  tasks: windowRange,
  time_records: windowRange,
  event_details: { before: 1, after: 2 },
  task_details: { before: 1, after: 2 },
  contact_details: false,
}
const enabled = { ...disabled, page_cache: true, data_cache: true }
const user = { id: 1, username: 'e2e', sync_settings: disabled }
const session = (settings: typeof disabled, id = 1) => ({
  user: { ...user, id, sync_settings: settings },
  csrf_token: 'csrf',
})

async function setup(initial = disabled) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const auth = useAuthStore()
  auth.applySession(session(initial) as never)
  const wrapper = mount(SyncSettingsPanel, {
    global: { plugins: [pinia, [VueQueryPlugin, { queryClient: createQueryClient() }]] },
  })
  return { auth, wrapper }
}

async function enableBoth(wrapper: Awaited<ReturnType<typeof setup>>['wrapper']) {
  expect(wrapper.find('#sync-page-cache').exists()).toBe(false)
  await wrapper.get('#sync-data-cache').trigger('click')
}

describe('同步设置保存', () => {
  beforeEach(() => vi.clearAllMocks())

  it('按服务端保存结果保留页面缓存并下载数据', async () => {
    vi.mocked(updateMe).mockResolvedValue(session(enabled) as never)
    const { wrapper } = await setup()
    await enableBoth(wrapper)
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(updateMe).toHaveBeenCalledWith({ sync_settings: enabled })
    expect(enablePageCache).toHaveBeenCalledOnce()
    expect(clearPageCache).not.toHaveBeenCalled()
    expect(clearOfflineSnapshot).toHaveBeenCalledWith(1)
    expect(refreshSync).toHaveBeenCalledOnce()
    wrapper.unmount()
  })

  it('服务端确认关闭页面缓存后才清理缓存', async () => {
    vi.mocked(updateMe).mockResolvedValue(session(disabled) as never)
    const { auth, wrapper } = await setup(enabled)
    await wrapper.get('#sync-data-cache').trigger('click')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(updateMe).toHaveBeenCalledWith({ sync_settings: disabled })
    expect(clearPageCache).toHaveBeenCalledOnce()
    const guard = vi.mocked(clearPageCache).mock.calls[0]![0]!
    expect(guard()).toBe(true)
    auth.applySession(session(enabled, 2) as never)
    expect(guard()).toBe(false)
    expect(refreshSync).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('清理旧快照期间收到较旧设置，不按变化后的草稿删除页面缓存', async () => {
    let finish!: () => void
    vi.mocked(clearOfflineSnapshot).mockImplementationOnce(
      () =>
        new Promise<void>((resolve) => {
          finish = resolve
        }),
    )
    vi.mocked(updateMe).mockResolvedValue(session(enabled) as never)
    const { auth, wrapper } = await setup()
    await enableBoth(wrapper)
    await wrapper.get('form').trigger('submit')
    await vi.waitFor(() => expect(clearOfflineSnapshot).toHaveBeenCalled())
    auth.applySession(session(disabled) as never)
    await flushPromises()
    finish()
    await flushPromises()
    expect(clearPageCache).not.toHaveBeenCalled()
    expect(refreshSync).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('请求期间切换账号时不应用旧账号响应或删除新账号缓存', async () => {
    let finish!: (value: never) => void
    vi.mocked(updateMe).mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          finish = resolve
        }),
    )
    const { auth, wrapper } = await setup()
    await enableBoth(wrapper)
    await wrapper.get('form').trigger('submit')
    await vi.waitFor(() => expect(updateMe).toHaveBeenCalled())
    auth.applySession(session(enabled, 2) as never)
    finish(session(enabled) as never)
    await flushPromises()
    expect(auth.user?.id).toBe(2)
    expect(clearPageCache).not.toHaveBeenCalled()
    expect(clearOfflineSnapshot).not.toHaveBeenCalled()
    expect(refreshSync).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('请求期间同一账号收到更新时不覆盖较新的会话', async () => {
    let finish!: (value: never) => void
    vi.mocked(updateMe).mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          finish = resolve
        }),
    )
    const { auth, wrapper } = await setup()
    await enableBoth(wrapper)
    await wrapper.get('form').trigger('submit')
    await vi.waitFor(() => expect(updateMe).toHaveBeenCalled())
    const newer = { ...enabled, contact_details: true }
    auth.applySession(session(newer) as never)
    finish(session(enabled) as never)
    await flushPromises()
    expect(auth.user?.sync_settings?.contact_details).toBe(true)
    expect(clearPageCache).not.toHaveBeenCalled()
    expect(clearOfflineSnapshot).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('安装期间同步设置改变时不提交旧草稿，且在仍不需要缓存时清理', async () => {
    let finish!: () => void
    vi.mocked(enablePageCache).mockImplementationOnce(
      () =>
        new Promise<void>((resolve) => {
          finish = resolve
        }),
    )
    const { auth, wrapper } = await setup()
    await enableBoth(wrapper)
    await wrapper.get('form').trigger('submit')
    await vi.waitFor(() => expect(enablePageCache).toHaveBeenCalled())
    auth.applySession(session({ ...disabled, contact_details: true }) as never)
    finish()
    await flushPromises()
    expect(updateMe).not.toHaveBeenCalled()
    expect(clearPageCache).toHaveBeenCalledOnce()
    const guard = vi.mocked(clearPageCache).mock.calls[0]![0]!
    expect(guard()).toBe(true)
    auth.applySession(session(enabled, 2) as never)
    expect(guard()).toBe(false)
    wrapper.unmount()
  })

  it('安装期间同账号仅刷新且设置未变时继续保存', async () => {
    let finish!: () => void
    vi.mocked(enablePageCache).mockImplementationOnce(
      () =>
        new Promise<void>((resolve) => {
          finish = resolve
        }),
    )
    vi.mocked(updateMe).mockResolvedValue(session(enabled) as never)
    const { auth, wrapper } = await setup()
    await enableBoth(wrapper)
    await wrapper.get('form').trigger('submit')
    await vi.waitFor(() => expect(enablePageCache).toHaveBeenCalled())
    auth.applySession(session(disabled) as never)
    finish()
    await flushPromises()
    expect(updateMe).toHaveBeenCalledWith({ sync_settings: enabled })
    expect(clearPageCache).not.toHaveBeenCalled()
    expect(refreshSync).toHaveBeenCalledOnce()
    wrapper.unmount()
  })

  it('安装期间切换账号时不提交旧草稿且不清理新账号缓存', async () => {
    let finish!: () => void
    vi.mocked(enablePageCache).mockImplementationOnce(
      () =>
        new Promise<void>((resolve) => {
          finish = resolve
        }),
    )
    const { auth, wrapper } = await setup()
    await enableBoth(wrapper)
    await wrapper.get('form').trigger('submit')
    await vi.waitFor(() => expect(enablePageCache).toHaveBeenCalled())
    auth.applySession(session(enabled, 2) as never)
    finish()
    await flushPromises()
    expect(updateMe).not.toHaveBeenCalled()
    expect(clearPageCache).not.toHaveBeenCalled()
    wrapper.unmount()
  })
})

it('旧页面缓存不会自动开启数据下载', async () => {
  const initial = { ...disabled, page_cache: true }
  vi.mocked(updateMe)
    .mockClear()
    .mockResolvedValue(session(initial) as never)
  vi.mocked(refreshSync).mockClear()
  const { wrapper } = await setup(initial)
  expect(wrapper.get('#sync-data-cache').attributes('aria-checked')).toBe('false')
  await wrapper.get('form').trigger('submit')
  await flushPromises()
  expect(updateMe).toHaveBeenCalledWith({ sync_settings: initial })
  expect(refreshSync).not.toHaveBeenCalled()
  vi.mocked(updateMe).mockResolvedValue(session(disabled) as never)
  const turnOff = wrapper.findAll('button').find((b) => b.text() === '关闭页面缓存')
  expect(turnOff).toBeDefined()
  await turnOff!.trigger('click')
  await flushPromises()
  expect(updateMe).toHaveBeenLastCalledWith({ sync_settings: disabled })
  expect(refreshSync).not.toHaveBeenCalled()
  wrapper.unmount()
})

it('调整下载时段不提前删除上一份完整快照', async () => {
  vi.mocked(clearOfflineSnapshot).mockClear()
  const revised = { ...enabled, tasks: { before: 7, after: 5 } }
  vi.mocked(updateMe).mockResolvedValue(session(revised) as never)
  const { wrapper } = await setup(enabled)
  await wrapper.get('#sync-tasks-before').setValue('7')
  await wrapper.get('form').trigger('submit')
  await flushPromises()
  expect(updateMe).toHaveBeenCalledWith({ sync_settings: revised })
  expect(clearOfflineSnapshot).not.toHaveBeenCalled()
  wrapper.unmount()
})
