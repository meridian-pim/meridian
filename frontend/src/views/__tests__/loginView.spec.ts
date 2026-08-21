import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { ApiError } from '@/api/client'
import { useAuthStore } from '@/stores/auth'
import LoginView from '@/views/LoginView.vue'

describe('LoginView', () => {
  it('认证失败只标密码无效', async () => {
    const pinia = createPinia()
    setActivePinia(pinia)
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/login', name: 'login', component: LoginView },
        { path: '/app', name: 'app', component: { template: '<div />' } },
      ],
    })
    await router.push('/login')
    await router.isReady()
    const auth = useAuthStore()
    vi.spyOn(auth, 'login').mockRejectedValue(
      new ApiError(401, 'authentication_failed', '用户名或密码错误'),
    )

    const wrapper = mount(LoginView, { global: { plugins: [pinia, router] } })
    await wrapper.get('#login-username').setValue('loong')
    await wrapper.get('#login-password').setValue('wrong')
    await wrapper.get('form').trigger('submit')
    await flushPromises()

    expect(wrapper.get('#login-password').attributes('aria-invalid')).toBe('true')
    expect(wrapper.get('#login-username').attributes('aria-invalid')).not.toBe('true')
    expect(wrapper.get('[role="alert"]').text()).toBe('用户名或密码错误')
    wrapper.unmount()
  })
})
