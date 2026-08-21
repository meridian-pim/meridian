import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { describe, expect, it } from 'vitest'

import RecurrenceEditor from '@/components/form/RecurrenceEditor.vue'

describe('RecurrenceEditor', () => {
  function mountEditor(modelValue: string | null) {
    const pinia = createPinia()
    setActivePinia(pinia)
    return mount(RecurrenceEditor, { props: { modelValue }, global: { plugins: [pinia] } })
  }

  it('间隔、空星期提示、自定义只读', () => {
    const daily = mountEditor('FREQ=DAILY;INTERVAL=2')
    expect((daily.get('[data-slot="input"]').element as HTMLInputElement).value).toBe('2')
    daily.unmount()

    const weekly = mountEditor('FREQ=WEEKLY')
    expect(weekly.text()).toContain('未选星期时，按事件开始日重复')
    weekly.unmount()

    const custom = mountEditor('FREQ=MONTHLY;BYDAY=1MO')
    const raw = custom.get('[data-slot="input"]')
    expect(raw.attributes('readonly') !== undefined || raw.attributes('disabled') !== undefined).toBe(true)
    expect(custom.text()).toContain('此规则由其它客户端设置，这里不能改')
    custom.unmount()
  })
})
