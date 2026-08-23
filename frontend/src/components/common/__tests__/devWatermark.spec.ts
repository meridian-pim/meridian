import { mount, flushPromises } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import DevWatermark from '@/components/common/DevWatermark.vue'

function jsonResponse(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { 'Content-Type': 'application/json' },
  })
}

describe('DevWatermark', () => {
  const fetchMock = vi.fn()

  beforeEach(() => {
    fetchMock.mockReset()
    vi.stubGlobal('fetch', fetchMock)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('DEV_WATERMARK 关闭时不渲染', async () => {
    fetchMock.mockResolvedValue(
      jsonResponse({
        name: 'meridian',
        version: '0.1.0',
        base_url: 'https://meridian.test',
        dev_watermark: false,
      }),
    )
    const wrapper = mount(DevWatermark)
    await flushPromises()
    expect(wrapper.text()).toBe('')
  })

  it('开启后显示版本与系统信息', async () => {
    fetchMock.mockResolvedValue(
      jsonResponse({
        name: 'meridian',
        version: '0.1.0',
        base_url: 'https://meridian.test',
        dev_watermark: true,
        python: '3.13.5',
        platform: 'Linux',
        hostname: 'dev-box',
        git_commit: 'abcdef123456',
      }),
    )
    const wrapper = mount(DevWatermark)
    await flushPromises()
    expect(wrapper.text()).toContain('DEV')
    expect(wrapper.text()).toContain('meridian 0.1.0')
    expect(wrapper.text()).toContain('Python 3.13.5')
    expect(wrapper.text()).toContain('dev-box')
    expect(wrapper.text()).toContain('abcdef1')
  })
})
