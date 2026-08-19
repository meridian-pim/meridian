import { nextTick } from 'vue'
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import ReminderSelector from '@/components/form/ReminderSelector.vue'

describe('ReminderSelector', () => {
  it('complex 时整组禁用、没有清除按钮、有说明', async () => {
    const wrapper = mount(ReminderSelector, {
      props: {
        alarmComplexity: 'complex',
        modelValue: 15,
      },
    })
    await nextTick()
    const trigger = wrapper.get('[data-slot="select-trigger"]')
    expect(trigger.attributes('data-disabled') !== undefined || trigger.attributes('disabled') !== undefined).toBe(
      true,
    )
    expect(wrapper.findAll('button').filter((btn) => btn.text().includes('清除')).length).toBe(0)
    expect(wrapper.text()).toContain('此提醒由其它客户端设置')
  })

  it('0 分钟显示准时提醒而不是无提醒', async () => {
    const wrapper = mount(ReminderSelector, {
      props: {
        alarmComplexity: 'simple',
        modelValue: 0,
      },
    })
    await nextTick()
    const trigger = wrapper.get('[data-slot="select-trigger"]')
    expect(trigger.text()).toContain('准时提醒')
    expect(trigger.text()).not.toContain('无提醒')
  })

  it('simple 且有值时提供清除，点了会变成 null 并标 dirty', async () => {
    const wrapper = mount(ReminderSelector, {
      props: {
        alarmComplexity: 'simple',
        modelValue: 15,
      },
    })
    await nextTick()
    const clear = wrapper.findAll('button').find((btn) => btn.text().includes('清除'))
    expect(clear).toBeTruthy()
    await clear?.trigger('click')
    expect(wrapper.emitted('update:modelValue')?.at(-1)).toEqual([null])
    const exposed = wrapper.vm as unknown as { dirty: { value: boolean } }
    expect(exposed.dirty.value ?? exposed.dirty).toBe(true)
  })
})
