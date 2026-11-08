import { nextTick } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { completeSetup, fetchSetupStatus } from '@/api/setup'
import { api, ApiError } from '@/api/client'
import SetupView from '@/views/SetupView.vue'

vi.mock('@/api/setup', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/setup')>()
  return {
    ...actual,
    fetchSetupStatus: vi.fn(),
    completeSetup: vi.fn(),
  }
})

const mockedStatus = vi.mocked(fetchSetupStatus)
const mockedComplete = vi.mocked(completeSetup)

describe('SetupView', () => {
  afterEach(() => vi.restoreAllMocks())
  beforeEach(() => {
    setActivePinia(createPinia())
    mockedStatus.mockReset()
    mockedComplete.mockReset()
    mockedStatus.mockResolvedValue({
      needs_setup: true,
      defaults: { tzid: 'UTC', week_start: 1, base_url: 'http://localhost:8000' },
    })
  })

  it('提交后签发会话并进入 /app', async () => {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/setup', name: 'setup', component: SetupView },
        { path: '/app', name: 'app', component: { template: '<div>app</div>' } },
        { path: '/login', name: 'login', component: { template: '<div>login</div>' } },
      ],
    })
    await router.push('/setup')
    await router.isReady()
    const session = {
      user: {
        id: 1,
        username: 'owner',
        display_name: 'Owner',
        email: null,
        is_admin: true,
        default_tzid: 'Asia/Shanghai',
        week_start: 1,
        calendar_overlap_mode: 'overlay' as const,
      },
      csrf_token: 'csrf',
    }
    mockedComplete.mockResolvedValue(session)
    vi.spyOn(api, 'get').mockResolvedValue(session)

    const pinia = createPinia()
    setActivePinia(pinia)
    const wrapper = mount(SetupView, {
      global: {
        plugins: [pinia, router],
        stubs: { TimezonePicker: true },
      },
    })
    await flushPromises()
    await nextTick()

    await wrapper.get('#setup-username').setValue('owner')
    await wrapper.get('#setup-password').setValue('owner-pass')
    await wrapper.get('form').trigger('submit')
    await flushPromises()

    expect(mockedComplete).toHaveBeenCalledOnce()
    const body = mockedComplete.mock.calls[0]?.[0]
    expect(body?.username).toBe('owner')
    expect(body?.password).toBe('owner-pass')
    expect(router.currentRoute.value.path).toBe('/app')
  })

  it('422 只标出错字段', async () => {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/setup', name: 'setup', component: SetupView },
        { path: '/app', name: 'app', component: { template: '<div>app</div>' } },
        { path: '/login', name: 'login', component: { template: '<div>login</div>' } },
      ],
    })
    await router.push('/setup')
    await router.isReady()
    mockedComplete.mockRejectedValue(
      new ApiError(422, 'validation_error', '校验失败', { fields: { username: '已占用' } }),
    )

    const pinia = createPinia()
    setActivePinia(pinia)
    const wrapper = mount(SetupView, {
      global: {
        plugins: [pinia, router],
        stubs: { TimezonePicker: true },
      },
    })
    await flushPromises()
    await nextTick()

    await wrapper.get('#setup-username').setValue('owner')
    await wrapper.get('#setup-password').setValue('owner-pass')
    await wrapper.get('form').trigger('submit')
    await flushPromises()

    expect(wrapper.get('#setup-username').attributes('aria-invalid')).toBe('true')
    expect(wrapper.get('#setup-password').attributes('aria-invalid')).not.toBe('true')
    wrapper.unmount()
  })
})
