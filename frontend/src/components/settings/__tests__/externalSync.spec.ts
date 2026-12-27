import { mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import ExternalSyncPanel from '@/components/settings/ExternalSyncPanel.vue'
import { createQueryClient } from '@/lib/query'
import { appRoutes } from '@/router/app.routes'

describe('个人外部同步', { timeout: 15000 }, () => {
  afterEach(() => vi.unstubAllGlobals())

  it('打开设置、选择 CalDAV 和 ICS 并收起时，只访问个人接口', async () => {
    const requests: string[] = []
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const path = new URL(String(input), 'http://localhost').pathname
      requests.push(path)
      const items = path.endsWith('/external-sources')
        ? [
            {
              id: 5,
              name: 'Work',
              base_url: 'https://example.com',
              enabled: true,
              consecutive_failures: 0,
            },
          ]
        : path.endsWith('/ics-import/subscriptions')
          ? [{ id: 6, name: 'Holidays' }]
          : []
      return Response.json({ items, next_cursor: null })
    })
    vi.stubGlobal('fetch', fetchMock)
    const router = createRouter({ history: createMemoryHistory(), routes: [appRoutes] })
    await router.push('/app/settings/external-sync')
    const wrapper = mount(ExternalSyncPanel, {
      global: {
        plugins: [router, [VueQueryPlugin, { queryClient: createQueryClient() }]],
      },
    })
    await vi.waitFor(() => {
      expect(wrapper.text()).toContain('Work')
      expect(wrapper.text()).toContain('Holidays')
    })
    expect(requests.some((path) => path.endsWith('/runs'))).toBe(false)
    await wrapper.get('button[aria-expanded="false"]').trigger('click')
    await vi.waitFor(() => {
      expect(requests).toContain('/api/v1/external-sources/5/collections')
      expect(requests).toContain('/api/v1/external-sources/5/runs')
    })
    await wrapper.get('button[aria-expanded="true"]').trigger('click')
    await wrapper.get('button[aria-pressed="false"]').trigger('click')
    await vi.waitFor(() => {
      expect(requests).toContain('/api/v1/external-sources/6/runs')
    })
    expect(requests.some((path) => path.includes('/admin/'))).toBe(false)
    expect(requests).not.toContain('/api/v1/external-sources/6/collections')
    wrapper.unmount()
  })
})
