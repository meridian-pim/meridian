import { afterEach, expect, it, vi } from 'vitest'

import { clearPageCache } from '@/lib/pageCache'

afterEach(() => vi.unstubAllGlobals())

it('清理过程中会话失效时不注销 worker 或删除缓存', async () => {
  let finish!: (items: unknown[]) => void
  const unregister = vi.fn()
  const getRegistrations = vi.fn(
    () =>
      new Promise<unknown[]>((resolve) => {
        finish = resolve
      }),
  )
  const keys = vi.fn().mockResolvedValue(['meridian-pages-test'])
  const deleteCache = vi.fn()
  vi.stubGlobal('navigator', { serviceWorker: { getRegistrations } })
  vi.stubGlobal('caches', { keys, delete: deleteCache })
  let current = true
  const pending = clearPageCache(() => current)
  expect(getRegistrations).toHaveBeenCalledOnce()
  current = false
  finish([{ active: { scriptURL: 'https://example.test/meridian-sw.js' }, unregister }])
  await pending
  expect(unregister).not.toHaveBeenCalled()
  expect(keys).not.toHaveBeenCalled()
  expect(deleteCache).not.toHaveBeenCalled()
})
