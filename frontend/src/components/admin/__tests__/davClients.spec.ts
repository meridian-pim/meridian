import { mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { fetchAdminDavClients, type AdminDavClientOut } from '@/api/admin'
import DavClientsPanel from '@/components/admin/DavClientsPanel.vue'
import { createQueryClient } from '@/lib/query'

vi.mock('@/api/admin', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/admin')>()
  return {
    ...actual,
    fetchAdminDavClients: vi.fn(),
  }
})

const fetchClients = vi.mocked(fetchAdminDavClients)

function client(over: Partial<AdminDavClientOut> = {}): AdminDavClientOut {
  return {
    user_agent: 'Mac OS X/10.15.7 (19H2026) dataaccessd/1.0',
    request_count: 12,
    last_seen_at: '2026-08-19T04:00:00.000Z',
    client_profile: 'apple',
    ...over,
  }
}

describe('DavClientsPanel', { timeout: 15_000 }, () => {
  beforeEach(() => {
    fetchClients.mockReset()
  })

  it('渲染 UA、次数、最后访问和 client_profile', async () => {
    fetchClients.mockResolvedValue({
      items: [
        client(),
        client({
          user_agent: 'KDE DAV Groupware resource',
          request_count: 3,
          client_profile: 'korganizer',
        }),
        client({
          user_agent: '',
          request_count: 1,
          client_profile: 'default',
        }),
        client({
          user_agent: '[other]',
          request_count: 9,
          client_profile: 'default',
        }),
      ],
      next_cursor: null,
    })
    const queryClient = createQueryClient()
    const wrapper = mount(DavClientsPanel, {
      global: {
        plugins: [[VueQueryPlugin, { queryClient }]],
      },
    })
    await vi.waitFor(() => {
      expect(wrapper.text()).toContain('DAV 客户端访问')
      expect(wrapper.text()).toContain('apple')
      expect(wrapper.text()).toContain('korganizer')
      expect(wrapper.text()).toContain('default')
      expect(wrapper.text()).toContain('[other]')
      expect(wrapper.text()).toContain('（空）')
    })
    const table = wrapper.find('[data-slot="table-container"]')
    expect(table.classes().join(' ')).toMatch(/overflow-auto/)
    wrapper.unmount()
  })
})
