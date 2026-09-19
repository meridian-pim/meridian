import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'

import MarkdownEditor from '@/components/form/MarkdownEditor.vue'

class MockVditor {
  static instances: MockVditor[] = []
  options: { input?: (value: string) => void; after?: () => void; theme?: string; preview?: { theme?: { current?: string } } }
  value: string
  destroyed = false
  enabled = true
  themeArgs: unknown[][] = []

  constructor(
    _el: HTMLElement,
    options: {
      value?: string
      input?: (value: string) => void
      after?: () => void
      theme?: string
      preview?: { theme?: { current?: string } }
    },
  ) {
    this.options = options
    this.value = options.value ?? ''
    MockVditor.instances.push(this)
    options.after?.()
  }

  getValue() {
    return this.value
  }
  setValue(markdown: string) {
    this.value = markdown
  }
  setTheme(...args: unknown[]) {
    this.themeArgs.push(args)
  }
  disabled() {
    this.enabled = false
  }
  enable() {
    this.enabled = true
  }
  destroy() {
    this.destroyed = true
  }
}

vi.mock('@/lib/markdown/loadVditor', () => ({
  loadVditor: () => Promise.resolve(MockVditor),
}))

describe('MarkdownEditor', () => {
  it('输入回写 model，销毁时 destroy', async () => {
    MockVditor.instances = []
    const wrapper = mount(MarkdownEditor, {
      props: { modelValue: 'hello' },
    })
    await flushPromises()
    const instance = MockVditor.instances[0]
    expect(instance).toBeTruthy()
    instance?.options.input?.('**hi**')
    await flushPromises()
    expect(wrapper.emitted('update:modelValue')?.at(-1)).toEqual(['**hi**'])
    wrapper.unmount()
    expect(instance?.destroyed).toBe(true)
  })

  it('html.dark 时 setTheme 带内容主题', async () => {
    MockVditor.instances = []
    document.documentElement.classList.add('dark')
    const wrapper = mount(MarkdownEditor, { props: { modelValue: '' } })
    await flushPromises()
    const instance = MockVditor.instances[0]
    expect(instance?.options.theme).toBe('dark')
    expect(instance?.options.preview?.theme?.current).toBe('dark')
    document.documentElement.classList.remove('dark')
    await flushPromises()
    expect(instance?.themeArgs.at(-1)?.slice(0, 2)).toEqual(['classic', 'light'])
    wrapper.unmount()
  })
})
