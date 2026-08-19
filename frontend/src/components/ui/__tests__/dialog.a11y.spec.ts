import { defineComponent, nextTick, ref } from 'vue'
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog'

describe('Dialog a11y', () => {
  it('关闭按钮用可访问名字「关闭」，关掉后焦点回到触发按钮', async () => {
    const Host = defineComponent({
      components: { Button, Dialog, DialogContent, DialogDescription, DialogTitle, DialogTrigger },
      setup() {
        const open = ref(false)
        return { open }
      },
      template: `
        <Dialog v-model:open="open">
          <DialogTrigger as-child>
            <Button type="button">打开编辑</Button>
          </DialogTrigger>
          <DialogContent>
            <DialogTitle>编辑事件</DialogTitle>
            <DialogDescription>改标题或时间</DialogDescription>
          </DialogContent>
        </Dialog>
      `,
    })

    const wrapper = mount(Host, {
      attachTo: document.body,
      global: { stubs: { teleport: false } },
    })

    const trigger = wrapper.get('button')
    expect(trigger.text()).toBe('打开编辑')
    ;(trigger.element as HTMLButtonElement).focus()
    await trigger.trigger('click')
    await nextTick()
    await nextTick()

    const dialog = document.querySelector('[data-slot="dialog-content"]')
    expect(dialog).toBeTruthy()
    expect(dialog?.textContent).toContain('编辑事件')
    expect(dialog?.textContent).toContain('改标题或时间')

    const close = document.querySelector('[data-slot="dialog-close"]')
    expect(close).toBeTruthy()
    expect(close?.textContent).toContain('关闭')

    await (close as HTMLElement).click()
    await nextTick()
    await nextTick()

    expect(document.querySelector('[data-slot="dialog-content"]')).toBeNull()
    expect(document.activeElement).toBe(trigger.element)
    wrapper.unmount()
  })
})
