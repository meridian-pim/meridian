import { nextTick } from 'vue'
import { mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import {
  fetchAdminCollections,
  fetchAdminDavClients,
  fetchAdminHistory,
  fetchAdminResource,
  type AdminHistoryEntryOut,
  type AdminResourceOut,
} from '@/api/admin'
import HistoryPanel from '@/components/admin/HistoryPanel.vue'
import ResourceViewerDialog from '@/components/admin/ResourceViewerDialog.vue'
import { resourceRawText } from '@/components/admin/resourceRaw'
import { createQueryClient } from '@/lib/query'
import { adminRoutes } from '@/router/admin.routes'
import DavView from '@/views/admin/DavView.vue'

vi.mock('@/api/admin', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/admin')>()
  return {
    ...actual,
    fetchAdminHistory: vi.fn(),
    fetchAdminResource: vi.fn(),
    fetchAdminCollections: vi.fn(),
    fetchAdminDavClients: vi.fn(),
  }
})

const fetchHistory = vi.mocked(fetchAdminHistory)
const fetchResource = vi.mocked(fetchAdminResource)
const fetchCollections = vi.mocked(fetchAdminCollections)
const fetchClients = vi.mocked(fetchAdminDavClients)

const RAW_ICAL = 'BEGIN:VCALENDAR\nBEGIN:VEVENT\nSUMMARY:Lunch\nEND:VEVENT\nEND:VCALENDAR'

function resource(over: Partial<AdminResourceOut> = {}): AdminResourceOut {
  return {
    id: 41,
    collection_id: 1,
    href: 'lunch.ics',
    uid: 'lunch',
    component_type: 'VEVENT',
    content_type: 'text/calendar',
    etag: '"abc"',
    version_count: 3,
    raw_ical: RAW_ICAL,
    raw_vcard: null,
    size_bytes: RAW_ICAL.length,
    source_type: 'local',
    deleted_at: null,
    ...over,
  }
}

function historyRow(over: Partial<AdminHistoryEntryOut> = {}): AdminHistoryEntryOut {
  return {
    id: 9,
    resource_id: 41,
    version_no: 3,
    change_type: 'update',
    source: 'rest',
    actor_type: 'user',
    actor_id: 1,
    client_info: null,
    restored_from: null,
    created_at: '2026-08-19T03:00:00.000Z',
    etag: '"abc"',
    href: 'lunch.ics',
    uid: 'lunch',
    component_type: 'VEVENT',
    kind: 'event',
    collection_id: 1,
    collection_type: 'calendar',
    collection_name: 'Personal',
    owner_user_id: 1,
    owner_username: 'e2e',
    title: 'Lunch',
    deleted: false,
    ...over,
  }
}

describe('resource raw helper', () => {
  it('返回库内原文，不做美化', () => {
    expect(resourceRawText(resource())).toBe(RAW_ICAL)
    expect(resourceRawText(resource({ raw_ical: null, raw_vcard: 'BEGIN:VCARD\nFN:Ada\nEND:VCARD' }))).toBe(
      'BEGIN:VCARD\nFN:Ada\nEND:VCARD',
    )
  })
})

describe('ResourceViewerDialog', { timeout: 15_000 }, () => {
  beforeEach(() => {
    fetchResource.mockReset()
    fetchResource.mockResolvedValue(resource())
  })

  it('打开后按原文渲染，不重新序列化', async () => {
    const queryClient = createQueryClient()
    const wrapper = mount(ResourceViewerDialog, {
      attachTo: document.body,
      props: { open: true, resourceId: 41 },
      global: {
        plugins: [[VueQueryPlugin, { queryClient }]],
        stubs: { teleport: false },
      },
    })
    await vi.waitFor(() => {
      expect(fetchResource).toHaveBeenCalledWith(41, expect.anything())
      const body = document.body.textContent ?? ''
      expect(body).toContain(RAW_ICAL)
      expect(body).toContain('"abc"')
      expect(body).toContain('VEVENT')
    })
    wrapper.unmount()
  })
})

describe('HistoryPanel resource viewer', { timeout: 15_000 }, () => {
  beforeEach(() => {
    fetchHistory.mockReset()
    fetchResource.mockReset()
    fetchHistory.mockResolvedValue({ items: [historyRow()], next_cursor: null })
    fetchResource.mockResolvedValue(resource())
  })

  it('列表渲染时不预取原文，点查看后才请求', async () => {
    const queryClient = createQueryClient()
    const wrapper = mount(HistoryPanel, {
      attachTo: document.body,
      global: {
        plugins: [[VueQueryPlugin, { queryClient }]],
        stubs: { teleport: false },
      },
    })
    await vi.waitFor(() => {
      expect(wrapper.text()).toContain('Lunch')
    })
    expect(fetchResource).not.toHaveBeenCalled()
    const viewBtn = wrapper.findAll('button').find((btn) => btn.text().includes('查看原文'))
    expect(viewBtn).toBeTruthy()
    await viewBtn?.trigger('click')
    await vi.waitFor(() => {
      expect(fetchResource).toHaveBeenCalledTimes(1)
      expect(fetchResource).toHaveBeenCalledWith(41, expect.anything())
      expect(document.body.textContent).toContain(RAW_ICAL)
    })
    wrapper.unmount()
  })
})

describe('DavView resource id opener', { timeout: 15_000 }, () => {
  beforeEach(() => {
    fetchCollections.mockReset()
    fetchClients.mockReset()
    fetchResource.mockReset()
    fetchCollections.mockResolvedValue({ items: [], next_cursor: null })
    fetchClients.mockResolvedValue({ items: [], next_cursor: null })
    fetchResource.mockResolvedValue(resource())
  })

  it('用资源 id 打开查看器', async () => {
    setActivePinia(createPinia())
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [adminRoutes],
    })
    await router.push('/admin/dav')
    await router.isReady()
    const queryClient = createQueryClient()
    const wrapper = mount(DavView, {
      attachTo: document.body,
      global: {
        plugins: [createPinia(), router, [VueQueryPlugin, { queryClient }]],
        stubs: { teleport: false },
      },
    })
    await nextTick()
    expect(fetchResource).not.toHaveBeenCalled()
    const input = wrapper.get('#admin-resource-id')
    await input.setValue('41')
    const openBtn = wrapper.findAll('button').find((btn) => btn.text().includes('查看原文'))
    await openBtn?.trigger('click')
    await vi.waitFor(() => {
      expect(fetchResource).toHaveBeenCalledWith(41, expect.anything())
      expect(document.body.textContent).toContain(RAW_ICAL)
    })
    wrapper.unmount()
  })
})
