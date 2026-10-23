import { defineComponent, h } from 'vue'
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import AlarmManager from '@/components/form/AlarmManager.vue'

const DialogStub = defineComponent({
  props: { open: { type: Boolean, default: false } },
  setup(props, { slots }) {
    return () => props.open ? h('div', { role: 'dialog' }, slots.default?.()) : null
  },
})

const ContentStub = defineComponent({
  setup(_, { slots }) {
    return () => h('div', slots.default?.())
  },
})

describe('AlarmManager', () => {
  it('allows adding a second reminder and applying a preset before saving', async () => {
    const wrapper = mount(AlarmManager, {
      props: {
        modelValue: [{ trigger_type: 'relative', offset_minutes: -15, related: 'START' }],
        timezone: 'Asia/Shanghai',
      },
      global: {
        stubs: {
          Dialog: DialogStub,
          DialogContent: ContentStub,
          DialogHeader: ContentStub,
          DialogFooter: ContentStub,
          DialogTitle: ContentStub,
          DialogDescription: ContentStub,
        },
      },
    })

    await wrapper.get('button').trigger('click')
    const dialog = wrapper.get('[role="dialog"]')
    const add = dialog.findAll('button').find((button) => button.text().includes('新建提醒'))
    expect(add).toBeTruthy()
    await add?.trigger('click')
    const preset = dialog.findAll('button').find((button) => button.text().includes('提前 60 分钟'))
    expect(preset).toBeTruthy()
    await preset?.trigger('click')
    const save = dialog.findAll('button').find((button) => button.text() === '保存')
    await save?.trigger('click')

    expect(wrapper.emitted('update:modelValue')?.at(-1)).toEqual([
      [
        { trigger_type: 'relative', offset_minutes: -15, related: 'START' },
        { trigger_type: 'relative', offset_minutes: -60, related: 'START' },
      ],
    ])
    wrapper.unmount()
  })
})
