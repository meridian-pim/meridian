import { flushPromises, mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { ApiError, setUnauthorizedHandler } from '@/api/client'
import { changeMyPassword, updateMe } from '@/api/me'
import SettingsPasswordForm from '@/components/settings/SettingsPasswordForm.vue'
import SettingsProfileForm from '@/components/settings/SettingsProfileForm.vue'
import { weekPreviewOrder } from '@/components/settings/weekStart'
import { createQueryClient } from '@/lib/query'
import { useAuthStore } from '@/stores/auth'
import SettingsView from '@/views/app/SettingsView.vue'

vi.mock('@/api/me', () => ({
  updateMe: vi.fn(),
  changeMyPassword: vi.fn(),
}))

vi.mock('@/api/plugins', () => ({
  fetchPlugins: vi.fn().mockResolvedValue({ items: [] }),
}))

const toastConflict = vi.hoisted(() => vi.fn())
const toastError = vi.hoisted(() => vi.fn())
const toastSuccess = vi.hoisted(() => vi.fn())

vi.mock('@/composables/useToast', () => ({
  useToast: () => ({
    success: toastSuccess,
    error: toastError,
    warning: vi.fn(),
    info: vi.fn(),
    conflict: toastConflict,
    undo: vi.fn(),
  }),
  showNetworkErrorToast: vi.fn(),
}))

const changePasswordMock = vi.mocked(changeMyPassword)
const updateMeMock = vi.mocked(updateMe)

const user = {
  id: 1,
  username: 'loong',
  display_name: 'Loong',
  email: null,
  is_admin: false,
  default_tzid: 'Asia/Shanghai',
  week_start: 1,
  calendar_overlap_mode: 'overlay' as const,
  time_reminder_lead_minutes: 10,
}

const session = { user, csrf_token: 'csrf-after-password' }

describe('weekPreviewOrder', () => {
  it('ISO 周日开始时预览从周日排', () => {
    expect(weekPreviewOrder(7)).toEqual(['sun', 'mon', 'tue', 'wed', 'thu', 'fri', 'sat'])
  })

  it('ISO 周一时预览从周一开始', () => {
    expect(weekPreviewOrder(1)).toEqual(['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'])
  })
})

describe('password change stays signed in', () => {
  beforeEach(() => {
    changePasswordMock.mockReset()
    changePasswordMock.mockResolvedValue(session)
    setUnauthorizedHandler(null)
  })

  afterEach(() => {
    setUnauthorizedHandler(null)
  })

  it('改密码后用响应刷新 auth store，不跳登录页、不二次读取 /auth/me', async () => {
    const pinia = createPinia()
    setActivePinia(pinia)
    const auth = useAuthStore()
    auth.applySession({ user: { ...user, display_name: 'Before' }, csrf_token: 'old' })

    const fetchMe = vi.spyOn(auth, 'fetchMe')
    const logout = vi.spyOn(auth, 'logout')
    const clear = vi.spyOn(auth, 'clear')

    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/app/settings', name: 'app-settings', component: SettingsPasswordForm },
        { path: '/login', name: 'login', component: { template: '<div>login</div>' } },
      ],
    })
    await router.push({ name: 'app-settings' })
    await router.isReady()

    let redirectedToLogin = false
    setUnauthorizedHandler(() => {
      auth.clear()
      redirectedToLogin = true
      void router.replace({ name: 'login' })
    })

    const wrapper = mount(SettingsPasswordForm, {
      global: { plugins: [pinia, router] },
    })

    await wrapper.get('#settings-current-password').setValue('old-secret')
    await wrapper.get('#settings-new-password').setValue('new-secret')
    await wrapper.get('#settings-confirm-password').setValue('new-secret')
    await wrapper.get('[data-password-form]').trigger('submit')
    await flushPromises()

    expect(changePasswordMock).toHaveBeenCalledWith({
      current_password: 'old-secret',
      new_password: 'new-secret',
    })
    expect(fetchMe).not.toHaveBeenCalled()
    expect(logout).not.toHaveBeenCalled()
    expect(clear).not.toHaveBeenCalled()
    expect(redirectedToLogin).toBe(false)
    expect(auth.isAuthenticated).toBe(true)
    expect(auth.user?.display_name).toBe('Loong')
    expect(router.currentRoute.value.name).toBe('app-settings')
    wrapper.unmount()
  })
})

describe('settings profile chrome', () => {
  beforeEach(() => {
    updateMeMock.mockReset()
    toastConflict.mockReset()
    toastError.mockReset()
    toastSuccess.mockReset()
  })

  it('用户名旁说明不可改，外观可选择并同步日程显示模式', async () => {
    const pinia = createPinia()
    setActivePinia(pinia)
    const auth = useAuthStore()
    auth.applySession({ user, csrf_token: 'csrf' })
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        {
          path: '/app/settings/appearance',
          name: 'app-settings-appearance',
          component: SettingsView,
          meta: { settingsSection: 'appearance' },
        },
        {
          path: '/app/settings/reminders',
          name: 'app-settings-reminders',
          component: SettingsView,
          meta: { settingsSection: 'reminders' },
        },
        {
          path: '/app/settings/today',
          name: 'app-settings-today',
          component: SettingsView,
          meta: { settingsSection: 'today' },
        },
        {
          path: '/app/settings/highlights',
          name: 'app-settings-highlights',
          component: SettingsView,
          meta: { settingsSection: 'highlights' },
        },
        {
          path: '/app/settings/sync',
          name: 'app-settings-sync',
          component: SettingsView,
          meta: { settingsSection: 'sync' },
        },
        {
          path: '/app/settings/account',
          name: 'app-settings-account',
          component: SettingsView,
          meta: { settingsSection: 'account' },
        },
        {
          path: '/app/settings/security',
          name: 'app-settings-security',
          component: SettingsView,
          meta: { settingsSection: 'security' },
        },
        { path: '/app/tags', name: 'app-tags', component: { template: '<div />' } },
        { path: '/app/calendars', name: 'app-calendars', component: { template: '<div />' } },
        {
          path: '/app/settings/plugins',
          name: 'app-plugin-settings',
          component: { template: '<div />' },
        },
        {
          path: '/app/settings/plugins/:id',
          name: 'app-plugin-settings-detail',
          component: { template: '<div />' },
        },
      ],
    })
    await router.push({ name: 'app-settings-account' })
    await router.isReady()
    const wrapper = mount(SettingsView, {
      global: {
        plugins: [pinia, router, [VueQueryPlugin, { queryClient: createQueryClient() }]],
        stubs: { TimezonePicker: true },
      },
    })
    expect(wrapper.text()).toContain('登录名不可改')
    expect(wrapper.text()).not.toContain('立即生效')
    await router.push({ name: 'app-settings-appearance' })
    await flushPromises()
    expect(wrapper.text()).toContain('立即生效')

    updateMeMock.mockResolvedValueOnce({
      user: { ...user, calendar_overlap_mode: 'separate' },
      csrf_token: 'csrf',
    })
    const overlapOptions = wrapper
      .get('[data-testid="settings-calendar-overlap-mode"]')
      .findAll('[data-slot="toggle-group-item"]')
    expect(overlapOptions).toHaveLength(3)
    await overlapOptions[1]!.trigger('click')
    await flushPromises()

    expect(updateMeMock).toHaveBeenCalledWith({ calendar_overlap_mode: 'separate' })
    expect(
      auth.user && 'calendar_overlap_mode' in auth.user && auth.user.calendar_overlap_mode,
    ).toBe('separate')
    expect(toastSuccess).toHaveBeenCalledWith('日程显示方式已保存')

    updateMeMock.mockRejectedValueOnce(new ApiError(500, 'internal_error', '保存失败'))
    await overlapOptions[2]!.trigger('click')
    await flushPromises()

    expect(updateMeMock).toHaveBeenLastCalledWith({ calendar_overlap_mode: 'readable' })
    expect(
      auth.user && 'calendar_overlap_mode' in auth.user && auth.user.calendar_overlap_mode,
    ).toBe('separate')
    expect(toastError).toHaveBeenCalledWith('保存失败')
    wrapper.unmount()
  })

  it('冲突稿可以填回', async () => {
    const pinia = createPinia()
    setActivePinia(pinia)
    const auth = useAuthStore()
    auth.applySession({ user, csrf_token: 'csrf' })
    vi.spyOn(auth, 'fetchMe').mockImplementation(async () => {
      auth.applySession({
        user: {
          ...user,
          display_name: 'Server',
          email: 's@e.com',
          default_tzid: 'UTC',
          week_start: 7,
        },
        csrf_token: 'csrf',
      })
      return auth.user
    })
    toastConflict.mockImplementation((_message: string, action: { onClick: () => void }) => {
      action.onClick()
    })
    updateMeMock.mockRejectedValue(new ApiError(412, 'conflict', 'conflict'))

    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/app/settings', name: 'app-settings', component: SettingsProfileForm }],
    })
    await router.push({ name: 'app-settings' })
    await router.isReady()
    const wrapper = mount(SettingsProfileForm, {
      global: { plugins: [pinia, router], stubs: { TimezonePicker: true } },
    })
    await wrapper.get('#settings-display-name').setValue('Mine')
    await wrapper.get('form').trigger('submit')
    await flushPromises()

    expect(wrapper.get('#settings-display-name').element).toMatchObject({ value: 'Server' })
    await wrapper.get('[data-testid="restore-profile-conflict"]').trigger('click')
    expect(wrapper.get('#settings-display-name').element).toMatchObject({ value: 'Mine' })
    wrapper.unmount()
  })
})
