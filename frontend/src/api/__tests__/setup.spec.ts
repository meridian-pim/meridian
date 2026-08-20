import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '@/api/client'
import { getNeedsSetup, invalidateSetupStatus, markSetupComplete } from '@/api/setup'

vi.mock('@/api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/client')>()
  return {
    ...actual,
    api: {
      ...actual.api,
      get: vi.fn(),
      post: vi.fn(),
    },
  }
})

const mockedApi = vi.mocked(api)

describe('setup status cache', () => {
  beforeEach(() => {
    invalidateSetupStatus()
    mockedApi.get.mockReset()
  })

  afterEach(() => {
    invalidateSetupStatus()
  })

  it('成功后缓存 needs_setup', async () => {
    mockedApi.get.mockResolvedValueOnce({
      needs_setup: true,
      defaults: { tzid: 'UTC', week_start: 1, base_url: 'http://localhost:8000' },
    })
    expect(await getNeedsSetup()).toBe(true)
    expect(await getNeedsSetup()).toBe(true)
    expect(mockedApi.get).toHaveBeenCalledOnce()
  })

  it('探测失败不缓存，下次再问', async () => {
    mockedApi.get.mockRejectedValueOnce(new Error('offline'))
    expect(await getNeedsSetup()).toBe(false)
    mockedApi.get.mockResolvedValueOnce({
      needs_setup: true,
      defaults: { tzid: 'UTC', week_start: 1, base_url: 'http://localhost:8000' },
    })
    expect(await getNeedsSetup()).toBe(true)
    expect(mockedApi.get).toHaveBeenCalledTimes(2)
  })

  it('markSetupComplete 之后不再需要向导', async () => {
    mockedApi.get.mockResolvedValueOnce({
      needs_setup: true,
      defaults: { tzid: 'UTC', week_start: 1, base_url: 'http://localhost:8000' },
    })
    expect(await getNeedsSetup()).toBe(true)
    markSetupComplete()
    expect(await getNeedsSetup()).toBe(false)
    expect(mockedApi.get).toHaveBeenCalledOnce()
  })
})
