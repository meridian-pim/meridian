import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import MarkdownBody from '@/components/common/MarkdownBody.vue'

const preview = vi.fn(async (el: HTMLElement, markdown: string, options?: { after?: () => void }) => {
  el.innerHTML = `<p>${markdown}</p>`
  options?.after?.()
})

vi.mock('@/lib/markdown/loadVditor', () => ({
  loadVditor: () => Promise.resolve({ preview }),
}))

async function mountBody(text: string) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: { template: '<div />' } },
      { path: '/app/:pathMatch(.*)*', component: { template: '<div />' } },
    ],
  })
  await router.push('/')
  const wrapper = mount(MarkdownBody, {
    props: { text },
    global: { plugins: [router] },
  })
  await flushPromises()
  return { wrapper, router }
}

describe('MarkdownBody', () => {
  beforeEach(() => {
    preview.mockClear()
  })

  it('渲染前把 mention 换成站内链接', async () => {
    const { wrapper } = await mountBody('见 @Alice (event.1.42)')
    expect(preview).toHaveBeenCalled()
    const markdown = preview.mock.calls[0]?.[1] as string
    expect(markdown).toContain('](/app/calendar?id=42&calendar=1)')
    wrapper.unmount()
  })

  it('标题语法原样交给预览', async () => {
    const { wrapper } = await mountBody('# 会议纪要\n\n正文')
    expect(preview.mock.calls[0]?.[1]).toContain('# 会议纪要')
    wrapper.unmount()
  })

  it('预览后剥掉脚本和事件属性', async () => {
    preview.mockImplementationOnce(async (el: HTMLElement, markdown: string, options?: { after?: () => void }) => {
      el.innerHTML = `<p onclick="alert(1)">${markdown}<script>alert(1)</script></p>`
      options?.after?.()
    })
    const { wrapper } = await mountBody('ok')
    expect(wrapper.element.querySelector('script')).toBeNull()
    expect(wrapper.element.querySelector('p')?.getAttribute('onclick')).toBeNull()
    expect(wrapper.text()).toContain('ok')
    wrapper.unmount()
  })

  it('点击站内 mention 走路由', async () => {
    preview.mockImplementationOnce(async (el: HTMLElement, _markdown: string, options?: { after?: () => void }) => {
      el.innerHTML = '<p><a href="/app/calendar?id=42&calendar=1">@Alice</a></p>'
      options?.after?.()
    })
    const { wrapper, router } = await mountBody('见 @Alice (event.1.42)')
    const push = vi.spyOn(router, 'push')
    await wrapper.get('a').trigger('click')
    expect(push).toHaveBeenCalledWith('/app/calendar?id=42&calendar=1')
    wrapper.unmount()
  })

  it('深色时 preview 选项用 theme.current 而不是 mode', async () => {
    document.documentElement.classList.add('dark')
    const { wrapper } = await mountBody('正文')
    const options = preview.mock.calls[0]?.[2] as { mode?: string; theme?: { current?: string } }
    expect(options.mode).toBeUndefined()
    expect(options.theme?.current).toBe('dark')
    document.documentElement.classList.remove('dark')
    wrapper.unmount()
  })
})
