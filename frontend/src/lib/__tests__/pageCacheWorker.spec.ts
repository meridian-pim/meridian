import { runInNewContext } from 'node:vm'

import { describe, expect, it, vi } from 'vitest'

import { renderPageCacheWorker } from '../../../vite-offline'

function createWorker() {
  const listeners = new Map<string, (event: never) => void>()
  const cacheMatch = vi.fn()
  const cacheOpen = vi.fn(async () => ({ match: cacheMatch }))
  const networkFetch = vi.fn()
  const source = renderPageCacheWorker('meridian-pages-test', ['/app/', '/assets/app.js'])
  runInNewContext(source, {
    URL,
    self: {
      location: { origin: 'https://meridian.test' },
      addEventListener: (name: string, listener: (event: never) => void) =>
        listeners.set(name, listener),
    },
    caches: { open: cacheOpen },
    fetch: networkFetch,
  })
  function dispatch(path: string) {
    const listener = listeners.get('fetch')
    if (!listener) throw new Error('缺少 fetch 处理器')
    const request = { url: `https://meridian.test${path}`, method: 'GET', mode: 'cors' }
    const respondWith = vi.fn()
    listener({ request, respondWith } as never)
    return { request, respondWith }
  }
  return { cacheMatch, cacheOpen, networkFetch, dispatch }
}

describe('页面缓存 Service Worker', () => {
  it('静态资源命中缓存时不访问网络', async () => {
    const worker = createWorker()
    const cached = { source: 'cache' }
    worker.cacheMatch.mockResolvedValue(cached)
    const { request, respondWith } = worker.dispatch('/assets/app.js')
    expect(await respondWith.mock.calls[0]![0]).toBe(cached)
    expect(worker.cacheMatch).toHaveBeenCalledWith(request)
    expect(worker.networkFetch).not.toHaveBeenCalled()
  })

  it('静态资源未命中时回源', async () => {
    const worker = createWorker()
    const network = { source: 'network' }
    worker.cacheMatch.mockResolvedValue(undefined)
    worker.networkFetch.mockResolvedValue(network)
    const { request, respondWith } = worker.dispatch('/assets/new.js')
    expect(await respondWith.mock.calls[0]![0]).toBe(network)
    expect(worker.networkFetch).toHaveBeenCalledWith(request)
  })

  it('API 请求不被缓存处理器拦截', () => {
    const worker = createWorker()
    const { respondWith } = worker.dispatch('/api/v1/tasks')
    expect(respondWith).not.toHaveBeenCalled()
    expect(worker.cacheOpen).not.toHaveBeenCalled()
    expect(worker.networkFetch).not.toHaveBeenCalled()
  })
})
