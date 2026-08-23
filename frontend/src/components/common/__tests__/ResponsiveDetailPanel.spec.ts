import { defineComponent, nextTick, ref } from 'vue'
import { mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'

import ResponsiveDetailPanel from '@/components/common/ResponsiveDetailPanel.vue'

async function waitPanelGone(): Promise<void> {
  await vi.waitFor(() => {
    expect(document.querySelector('[data-testid="detail-panel"]')).toBeNull()
  })
}

describe('ResponsiveDetailPanel', () => {
  it('宽屏分屏用 aside，没有遮罩', async () => {
    const wrapper = mount(ResponsiveDetailPanel, {
      props: { open: true, split: true, ariaLabel: '详情' },
      slots: { default: '<p>panel-body</p>' },
      attachTo: document.body,
    })
    await nextTick()
    const panel = wrapper.get('[data-testid="detail-panel"]')
    expect(panel.text()).toContain('panel-body')
    expect(panel.attributes('data-split')).toBe('true')
    expect(panel.attributes('role')).toBeUndefined()
    expect(wrapper.find('[data-testid="detail-overlay"]').exists()).toBe(false)
    expect(document.querySelector('[data-testid="detail-dialog"]')).toBeNull()
    expect(document.querySelector('[data-slot="drawer-content"]')).toBeNull()
    wrapper.unmount()
  })

  it('非分屏是内容区内的右侧抽屉，不盖满视口、不走居中对话框', async () => {
    const wrapper = mount(
      {
        components: { ResponsiveDetailPanel },
        template: `
          <div class="relative flex h-40">
            <ResponsiveDetailPanel open :split="false" aria-label="新建事件">
              <p>panel-body</p>
            </ResponsiveDetailPanel>
          </div>
        `,
      },
      { attachTo: document.body },
    )
    await nextTick()
    const panel = wrapper.get('[data-testid="detail-panel"]')
    expect(panel.text()).toContain('panel-body')
    expect(panel.attributes('data-split')).toBe('false')
    expect(panel.attributes('role')).toBe('dialog')
    expect(panel.classes().join(' ')).toContain('absolute')
    expect(panel.classes().join(' ')).toContain('right-0')
    expect(panel.classes().join(' ')).not.toMatch(/h-dvh/)
    expect(wrapper.find('[data-testid="detail-overlay"]').exists()).toBe(true)
    expect(document.querySelector('[data-testid="detail-dialog"]')).toBeNull()
    expect(document.querySelector('[data-slot="drawer-content"]')).toBeNull()
    wrapper.unmount()
  })

  it('切换分屏不卸掉 slot 树，输入还在', async () => {
    let setups = 0
    const Inner = defineComponent({
      setup() {
        setups += 1
        const text = ref('hello')
        return { text }
      },
      template: '<input v-model="text" data-testid="kept-input" />',
    })
    const wrapper = mount(
      {
        components: { ResponsiveDetailPanel, Inner },
        setup() {
          const split = ref(false)
          return { split }
        },
        template: `
          <div class="relative flex">
            <button type="button" @click="split = !split">toggle</button>
            <ResponsiveDetailPanel :open="true" :split="split" aria-label="详情">
              <Inner />
            </ResponsiveDetailPanel>
          </div>
        `,
      },
      { attachTo: document.body },
    )
    await nextTick()
    const input = wrapper.get('[data-testid="kept-input"]')
    await input.setValue('draft')
    expect(setups).toBe(1)

    await wrapper.get('button').trigger('click')
    await nextTick()
    expect(setups).toBe(1)
    expect(wrapper.get('[data-testid="detail-panel"]').attributes('data-split')).toBe('true')
    expect((wrapper.get('[data-testid="kept-input"]').element as HTMLInputElement).value).toBe(
      'draft',
    )

    await wrapper.get('button').trigger('click')
    await nextTick()
    expect(setups).toBe(1)
    expect(wrapper.get('[data-testid="detail-panel"]').attributes('data-split')).toBe('false')
    expect((wrapper.get('[data-testid="kept-input"]').element as HTMLInputElement).value).toBe(
      'draft',
    )
    wrapper.unmount()
  })

  it('打开时焦点进面板，关闭后回到触发按钮', async () => {
    const trigger = document.createElement('button')
    trigger.type = 'button'
    trigger.textContent = '打开'
    document.body.append(trigger)
    trigger.focus()

    const wrapper = mount(ResponsiveDetailPanel, {
      props: { open: true, split: true, ariaLabel: '详情' },
      slots: { default: '<p>panel-body</p>' },
      attachTo: document.body,
    })
    await nextTick()
    await nextTick()
    expect(document.activeElement).toBe(wrapper.get('[data-testid="detail-panel"]').element)

    await wrapper.setProps({ open: false })
    await waitPanelGone()
    expect(document.activeElement).toBe(trigger)
    trigger.remove()
    wrapper.unmount()
  })

  it('点抽屉遮罩会关', async () => {
    const wrapper = mount(
      {
        components: { ResponsiveDetailPanel },
        setup() {
          const open = ref(true)
          return { open }
        },
        template: `
          <div class="relative flex">
            <ResponsiveDetailPanel v-model:open="open" :split="false" aria-label="详情">
              <p>panel-body</p>
            </ResponsiveDetailPanel>
          </div>
        `,
      },
      { attachTo: document.body },
    )
    await nextTick()
    await wrapper.get('[data-testid="detail-overlay"]').trigger('click')
    await waitPanelGone()
    expect(document.querySelector('[data-testid="detail-panel"]')).toBeNull()
    wrapper.unmount()
  })

  it('关闭时先离场再卸掉', async () => {
    const wrapper = mount(
      {
        components: { ResponsiveDetailPanel },
        setup() {
          const open = ref(true)
          return { open }
        },
        template: `
          <div class="relative flex">
            <ResponsiveDetailPanel v-model:open="open" :split="false" aria-label="详情">
              <p>panel-body</p>
            </ResponsiveDetailPanel>
          </div>
        `,
      },
      { attachTo: document.body },
    )
    await nextTick()
    await wrapper.get('[data-testid="detail-overlay"]').trigger('click')
    await nextTick()
    expect(wrapper.find('[data-testid="detail-panel"]').exists()).toBe(true)
    await waitPanelGone()
    wrapper.unmount()
  })
})
