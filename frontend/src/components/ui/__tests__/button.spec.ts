import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import { Button } from '@/components/ui/button'

// 这个用例存在的意义不是测 shadcn 的按钮，而是守住构建管线：
// 别名解析、Vue SFC 编译、cva 变体、Reka UI 依赖任意一环坏了它都会红。
describe('Button', () => {
  it('渲染插槽内容', () => {
    const wrapper = mount(Button, { slots: { default: '保存' } })
    expect(wrapper.text()).toBe('保存')
    expect(wrapper.element.tagName).toBe('BUTTON')
  })

  it('variant 与 size 会落到 class 上', () => {
    const wrapper = mount(Button, {
      props: { variant: 'destructive', size: 'sm' },
      slots: { default: '删除' },
    })
    expect(wrapper.classes().join(' ')).toContain('bg-destructive')
  })
})
