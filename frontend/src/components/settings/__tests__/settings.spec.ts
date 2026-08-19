import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { setUnauthorizedHandler } from '@/api/client'
import { changeMyPassword } from '@/api/me'
import SettingsPasswordForm from '@/components/settings/SettingsPasswordForm.vue'
import { weekPreviewOrder } from '@/components/settings/weekStart'
import { useAuthStore } from '@/stores/auth'

vi.mock('@/api/me', () => ({
  updateMe: vi.fn(),
  changeMyPassword: vi.fn(),
}))

const changePasswordMock = vi.mocked(changeMyPassword)

const user = {
  id: 1,
  username: 'loong',
  display_name: 'Loong',
  email: null,
  is_admin: false,
  default_tzid: 'Asia/Shanghai',
  week_start: 1,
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
