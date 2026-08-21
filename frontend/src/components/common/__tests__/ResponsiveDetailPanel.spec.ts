import { nextTick } from 'vue'
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import ResponsiveDetailPanel from '@/components/common/ResponsiveDetailPanel.vue'

describe('ResponsiveDetailPanel', () => {
  it('宽屏分屏用 aside，不弹对话框', async () => {
    const wrapper = mount(ResponsiveDetailPanel, {
      props: { open: true, split: true, ariaLabel: '详情' },
      slots: { default: '<p>panel-body</p>' },
      attachTo: document.body,
    })
    await nextTick()
    expect(wrapper.get('aside').text()).toContain('panel-body')
    expect(document.querySelector('[data-testid="detail-dialog"]')).toBeNull()
    wrapper.unmount()
  })

  it('非分屏时用居中对话框，不再侧滑', async () => {
    const wrapper = mount(ResponsiveDetailPanel, {
      props: { open: true, split: false, ariaLabel: '新建事件' },
      slots: { default: '<p>panel-body</p>' },
      global: { stubs: { teleport: false } },
      attachTo: document.body,
    })
    await nextTick()
    await nextTick()
    const dialog = document.querySelector('[data-testid="detail-dialog"]')
    expect(dialog).toBeTruthy()
    expect(dialog?.textContent).toContain('panel-body')
    expect(dialog?.textContent).toContain('新建事件')
    expect(document.querySelector('[data-slot="drawer-content"]')).toBeNull()
    wrapper.unmount()
  })
})
