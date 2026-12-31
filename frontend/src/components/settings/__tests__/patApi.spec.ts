import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '@/api/client'
import { fetchMyTokenUsage, rotateMyToken } from '@/api/meCredentials'

vi.mock('@/api/client', () => ({ api: { get: vi.fn(), post: vi.fn() } }))

describe('personal access token API', () => {
  beforeEach(() => vi.clearAllMocks())

  it('loads usage directly from the server', async () => {
    vi.mocked(api.get).mockResolvedValue({ items: [] })
    await fetchMyTokenUsage(42)
    expect(api.get).toHaveBeenCalledWith('/me/plugin-api-tokens/42/usage', { networkOnly: true })
  })

  it('rotates the selected token without a request body', async () => {
    vi.mocked(api.post).mockResolvedValue({ token: 'one-time' })
    await rotateMyToken('pluginApi', '9007199254740993', 2)
    expect(api.post).toHaveBeenCalledWith(
      '/me/plugin-api-tokens/9007199254740993/rotate',
      undefined,
      { ifMatch: '"2"', networkOnly: true },
    )
  })
})
