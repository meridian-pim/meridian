import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { clearWidgetBearer, readWidgetBearer } from '@/api/client'
import { useWidgetAuthStore } from '@/stores/widgetAuth'

describe('widgetAuth', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    clearWidgetBearer()
    window.history.replaceState(window.history.state, '', '/widget')
  })

  afterEach(() => {
    clearWidgetBearer()
    window.history.replaceState(window.history.state, '', '/')
  })

  it('hash #token= 写入内存 Bearer，并保留 hash 以便刷新', () => {
    window.history.replaceState(
      window.history.state,
      '',
      '/widget?theme=dark#token=wdg_hash_token&theme=dark',
    )
    const store = useWidgetAuthStore()
    store.ingestFromLocation()

    expect(readWidgetBearer()).toBe('wdg_hash_token')
    expect(window.location.hash).toContain('token=wdg_hash_token')
    expect(window.location.search).toBe('?theme=dark')
    expect(localStorage.getItem('token')).toBeNull()
    expect(store.writable).toBe(false)
  })

  it('query ?token= 写入 Bearer 后从地址栏去掉，hash 不动', () => {
    window.history.replaceState(
      window.history.state,
      '',
      '/widget?token=wdg_query_token&days=7#keep',
    )
    const store = useWidgetAuthStore()
    store.ingestFromLocation()

    expect(readWidgetBearer()).toBe('wdg_query_token')
    expect(window.location.search).toBe('?days=7')
    expect(window.location.hash).toBe('#keep')
    expect(window.location.href).not.toContain('wdg_query_token')
  })

  it('同时有 hash 与 query 时优先 hash，仍去掉 query token', () => {
    window.history.replaceState(
      window.history.state,
      '',
      '/widget?token=wdg_query#token=wdg_hash',
    )
    useWidgetAuthStore().ingestFromLocation()

    expect(readWidgetBearer()).toBe('wdg_hash')
    expect(window.location.search).toBe('')
    expect(window.location.hash).toBe('#token=wdg_hash')
  })
})
