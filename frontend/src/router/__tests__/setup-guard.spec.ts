import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { getNeedsSetup } from '@/api/setup'
import { router } from '@/router'

vi.mock('@/api/setup', () => ({
  getNeedsSetup: vi.fn(),
}))

const mockedNeedsSetup = vi.mocked(getNeedsSetup)

describe('setup 路由守卫', () => {
  beforeEach(async () => {
    setActivePinia(createPinia())
    mockedNeedsSetup.mockReset()
    mockedNeedsSetup.mockResolvedValue(false)
    await router.replace('/forbidden')
  })

  it('需要向导时把 /login 送到 /setup', async () => {
    mockedNeedsSetup.mockResolvedValue(true)
    await router.push('/login')
    expect(router.currentRoute.value.name).toBe('setup')
  })

  it('已经初始化时访问 /setup 送到 /login', async () => {
    mockedNeedsSetup.mockResolvedValue(false)
    await router.push('/setup')
    expect(router.currentRoute.value.name).toBe('login')
  })
})
