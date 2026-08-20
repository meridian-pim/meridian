import { nextTick } from 'vue'
import { mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import {
  fetchAdminDavRequests,
  isDavDebugEnabled,
  DAV_DEBUG_SETTING_KEY,
  type AdminSettingsOut,
  type DavRequestLogOut,
} from '@/api/admin'
import { ApiError } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import DavRequestBody from '@/components/admin/DavRequestBody.vue'
import {
  DAV_BODY_TRUNCATION_MARKER,
  davRequestLogListKey,
  davRequestLogRangeInvalid,
  formatDavBody,
} from '@/components/admin/debug'
import DebugView from '@/views/admin/DebugView.vue'
import { createQueryClient } from '@/lib/query'
import { adminRoutes } from '@/router/admin.routes'

vi.mock('@/api/admin', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/admin')>()
  return {
    ...actual,
    fetchAdminDavRequests: vi.fn(),
  }
})

const fetchLog = vi.mocked(fetchAdminDavRequests)

function settings(items: AdminSettingsOut['items']): AdminSettingsOut {
  return { items, pending_restart: [] }
}

function enabledSetting(): AdminSettingsOut['items'][number] {
  return {
    key: DAV_DEBUG_SETTING_KEY,
    group: 'dav',
    value: true,
    default: false,
    type: 'bool',
    allowed_values: null,
    minimum: null,
    maximum: null,
    description: '',
    notes: '',
    restart_required: false,
    on_change: 'none',
    overridden: true,
    takes_effect_immediately: true,
    secret: false,
  }
}

function disabledSetting(): AdminSettingsOut['items'][number] {
  return { ...enabledSetting(), value: false, overridden: false }
}

function logRow(over: Partial<DavRequestLogOut> = {}): DavRequestLogOut {
  return {
    id: 1,
    user_id: 2,
    method: 'PROPFIND',
    path: '/dav/calendars/loong/',
    depth: '1',
    status_code: 207,
    duration_ms: 12,
    request_body: '<propfind/>',
    response_body: '<multistatus/>',
    user_agent: 'iOS/18',
    created_at: '2026-08-19T03:00:00.000Z',
    ...over,
  }
}

describe('debug view gating', { timeout: 15_000 }, () => {
  it('设置键缺失或 false 都当成关闭', () => {
    expect(isDavDebugEnabled(undefined)).toBe(false)
    expect(isDavDebugEnabled(settings([]))).toBe(false)
    expect(isDavDebugEnabled(settings([{ key: DAV_DEBUG_SETTING_KEY, group: 'dav', value: false } as never]))).toBe(
      false,
    )
    expect(isDavDebugEnabled(settings([enabledSetting()]))).toBe(true)
  })

  beforeEach(() => {
    fetchLog.mockReset()
    fetchLog.mockResolvedValue({ items: [], next_cursor: null })
  })

  async function mountDebug(data: AdminSettingsOut | undefined, path = '/admin/debug') {
    setActivePinia(createPinia())
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [adminRoutes],
    })
    await router.push(path)
    await router.isReady()
    const queryClient = createQueryClient()
    if (data) queryClient.setQueryData(queryKeys.admin.settings, data)
    const wrapper = mount(DebugView, {
      global: {
        plugins: [createPinia(), router, [VueQueryPlugin, { queryClient }]],
      },
    })
    await nextTick()
    return wrapper
  }

  it('键不存在时显示说明页，没有警告横幅', async () => {
    const wrapper = await mountDebug(settings([]))
    expect(wrapper.text()).toContain('调试日志未开启')
    expect(wrapper.text()).toContain('该设置键目前可能尚未注册')
    expect(wrapper.text()).not.toContain('会记录日程与联系人全文。仅在排查问题时开启')
    expect(fetchLog).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('dav.debug_log 为 false 时同样是说明页，且不发请求', async () => {
    const wrapper = await mountDebug(settings([disabledSetting()]))
    expect(wrapper.text()).toContain('调试日志未开启')
    expect(wrapper.text()).not.toContain('dav_request_log')
    expect(wrapper.findAll('h2').some((node) => node.text() === '请求日志')).toBe(false)
    expect(fetchLog).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('开启时显示常驻警告横幅和请求日志', async () => {
    const wrapper = await mountDebug(settings([enabledSetting()]))
    await vi.waitFor(() => {
      expect(wrapper.text()).toContain('调试日志已开启，会记录日程与联系人全文')
      expect(wrapper.text()).toContain('请求日志')
      expect(wrapper.text()).toContain('还没有记录到 DAV 请求')
    })
    expect(fetchLog).toHaveBeenCalled()
    wrapper.unmount()
  })

  it('开启后列表 403 则回落说明页，不当成权限错误', async () => {
    fetchLog.mockRejectedValue(new ApiError(403, 'permission_denied', 'DAV 调试日志未开启'))
    const wrapper = await mountDebug(settings([enabledSetting()]))
    await vi.waitFor(() => {
      expect(wrapper.text()).toContain('调试日志未开启')
      expect(wrapper.text()).toContain('在配置注册表打开 dav.debug_log')
    })
    expect(wrapper.text()).toContain('打开配置注册表')
    expect(wrapper.text()).not.toContain('会记录日程与联系人全文。仅在排查问题时开启')
    expect(wrapper.text()).not.toContain('重试')
    wrapper.unmount()
  })

  it('游标加载更多会追加而不是替换', async () => {
    fetchLog.mockImplementation(async (query) => {
      if (!query?.cursor) {
        return { items: [logRow({ id: 1, path: '/dav/first' })], next_cursor: 'c2' }
      }
      return { items: [logRow({ id: 2, path: '/dav/second' })], next_cursor: null }
    })
    const wrapper = await mountDebug(settings([enabledSetting()]))
    await vi.waitFor(() => {
      expect(wrapper.text()).toContain('/dav/first')
    })
    expect(wrapper.text()).not.toContain('/dav/second')
    const loadMore = wrapper.findAll('button').find((btn) => btn.text().includes('加载更多'))
    expect(loadMore).toBeTruthy()
    await loadMore?.trigger('click')
    await vi.waitFor(() => {
      expect(wrapper.text()).toContain('/dav/first')
      expect(wrapper.text()).toContain('/dav/second')
    })
    wrapper.unmount()
  })
})

describe('DAV body formatting', () => {
  it('截断标记被单独标出，不把半截文档当成完整 XML', () => {
    const formatted = formatDavBody(`<D:propfind xmlns:D="DAV:"><D:prop>${DAV_BODY_TRUNCATION_MARKER}`)
    expect(formatted.truncated).toBe(true)
    expect(formatted.empty).toBe(false)
    expect(formatted.display).not.toContain('[truncated]')
  })

  it('空字符串与缺正文不同：empty=true 且未截断', () => {
    expect(formatDavBody('')).toEqual({ empty: true, truncated: false, xml: false, display: '' })
  })

  it('非 XML（ICS）不抛错，原样以纯文本返回', () => {
    const ics = 'BEGIN:VCALENDAR\nBEGIN:VEVENT\nSUMMARY:Lunch\nEND:VEVENT\nEND:VCALENDAR'
    expect(() => formatDavBody(ics)).not.toThrow()
    const formatted = formatDavBody(ics)
    expect(formatted.xml).toBe(false)
    expect(formatted.display).toBe(ics)
    expect(formatted.truncated).toBe(false)
  })

  it('完整 XML 会缩进，半截标签也不会抛', () => {
    const pretty = formatDavBody('<?xml version="1.0"?><D:propfind xmlns:D="DAV:"><D:prop/></D:propfind>')
    expect(pretty.xml).toBe(true)
    expect(pretty.display).toContain('\n')
    expect(() => formatDavBody('<D:propfind xmlns:D="DAV:"><D:prop')).not.toThrow()
  })

  it('query key 只有筛选字段，不含正文', () => {
    const key = davRequestLogListKey({ method: 'REPORT', path: '/dav' })
    expect(JSON.stringify(key)).not.toContain('request_body')
    expect(JSON.stringify(key)).not.toContain('response_body')
    expect(key[2]).toEqual({ method: 'REPORT', path: '/dav' })
  })

  it('until 不晚于 since 时判定非法，避免发 422', () => {
    expect(
      davRequestLogRangeInvalid({
        since: '2026-08-19T10:00:00.000Z',
        until: '2026-08-19T10:00:00.000Z',
      }),
    ).toBe(true)
    expect(
      davRequestLogRangeInvalid({
        since: '2026-08-19T10:00:00.000Z',
        until: '2026-08-19T11:00:00.000Z',
      }),
    ).toBe(false)
  })
})

describe('DavRequestBody', () => {
  it('截断正文会显示提示', async () => {
    const wrapper = mount(DavRequestBody, {
      props: {
        label: '请求体',
        body: `<D:propfind>${DAV_BODY_TRUNCATION_MARKER}`,
      },
    })
    await nextTick()
    expect(wrapper.text()).toContain('正文已被截断')
    expect(wrapper.text()).toContain('<D:propfind>')
    wrapper.unmount()
  })

  it('非 XML 正文以等宽文本渲染且不抛错', async () => {
    const ics = 'BEGIN:VCARD\nFN:Ada\nEND:VCARD'
    const wrapper = mount(DavRequestBody, {
      props: { label: '请求体', body: ics },
    })
    await nextTick()
    expect(wrapper.text()).toContain('BEGIN:VCARD')
    expect(wrapper.text()).not.toContain('正文已被截断')
    wrapper.unmount()
  })

  it('空字符串显示空占位，不是空白 pre', async () => {
    const wrapper = mount(DavRequestBody, {
      props: { label: '响应体', body: '' },
    })
    await nextTick()
    expect(wrapper.text()).toContain('（空）')
    expect(wrapper.find('pre').exists()).toBe(false)
    wrapper.unmount()
  })
})
