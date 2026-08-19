import { nextTick } from 'vue'
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import EmptyState from '@/components/common/EmptyState.vue'
import ErrorState from '@/components/common/ErrorState.vue'

describe('EmptyState', () => {
  it('包含说明、主操作和可选快捷键，动作用可访问名字', async () => {
    const wrapper = mount(EmptyState, {
      props: {
        description: '这一周没有安排',
        actionLabel: '新建事件',
        kbd: 'c',
      },
    })
    await nextTick()
    expect(wrapper.text()).toContain('这一周没有安排')
    const action = wrapper.get('button')
    expect(action.text()).toBe('新建事件')
    expect(wrapper.get('kbd').text()).toBe('c')
    await action.trigger('click')
    expect(wrapper.emitted('action')).toHaveLength(1)
  })
})

describe('ErrorState', () => {
  it('显示后端消息和重试', async () => {
    const wrapper = mount(ErrorState, {
      props: { message: '集合不存在' },
    })
    const retry = wrapper.get('button')
    expect(retry.text()).toBe('重试')
    expect(wrapper.attributes('role')).toBe('alert')
    await retry.trigger('click')
    expect(wrapper.emitted('retry')).toHaveLength(1)
  })
})
