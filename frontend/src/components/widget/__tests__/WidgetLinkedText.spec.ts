import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import WidgetLinkedText from '@/components/widget/WidgetLinkedText.vue'

describe('WidgetLinkedText', () => {
  it('#tag 与 @mention 渲染成 chip，没有路由链接', () => {
    const wrapper = mount(WidgetLinkedText, {
      props: { text: 'Meet @Alice (contact.2.9) #ops' },
    })
    expect(wrapper.find('a').exists()).toBe(false)
    expect(wrapper.findComponent({ name: 'RouterLink' }).exists()).toBe(false)
    const chips = wrapper.findAll('span.text-brand')
    expect(chips.map((node) => node.text())).toEqual(['@Alice (contact.2.9)', '#ops'])
  })
})
