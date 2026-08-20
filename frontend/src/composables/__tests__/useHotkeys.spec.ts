import { defineComponent, h, nextTick } from 'vue'
import { mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { resetHotkeysForTests, shouldIgnoreHotkey, useHotkeys } from '@/composables/useHotkeys'

function dispatch(key: string, target: EventTarget = window, init: KeyboardEventInit = {}): KeyboardEvent {
  const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...init })
  target.dispatchEvent(event)
  return event
}

describe('shouldIgnoreHotkey', () => {
  it('输入框里忽略普通键，放行 Escape', () => {
    const input = document.createElement('input')
    document.body.append(input)
    const typing = new KeyboardEvent('keydown', { key: 'c', bubbles: true })
    Object.defineProperty(typing, 'target', { value: input })
    expect(shouldIgnoreHotkey(typing)).toBe(true)

    const escape = new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })
    Object.defineProperty(escape, 'target', { value: input })
    expect(shouldIgnoreHotkey(escape)).toBe(false)
    input.remove()
  })

  it('contenteditable 同样忽略', () => {
    const div = document.createElement('div')
    div.setAttribute('contenteditable', 'true')
    div.contentEditable = 'true'
    document.body.append(div)
    const event = new KeyboardEvent('keydown', { key: 'r', bubbles: true })
    Object.defineProperty(event, 'target', { value: div })
    expect(shouldIgnoreHotkey(event)).toBe(true)
    div.remove()
  })
})

describe('useHotkeys', () => {
  beforeEach(() => {
    resetHotkeysForTests()
  })
  afterEach(() => {
    resetHotkeysForTests()
  })

  it('非输入焦点时触发 create，输入焦点时不触发', async () => {
    const create = vi.fn()
    const escape = vi.fn()
    const Comp = defineComponent({
      setup() {
        useHotkeys({ create, escape })
        return () => h('div', [h('input')])
      },
    })
    const wrapper = mount(Comp, { attachTo: document.body })
    await nextTick()

    dispatch('c')
    expect(create).toHaveBeenCalledTimes(1)

    const input = wrapper.get('input').element
    input.focus()
    dispatch('c')
    expect(create).toHaveBeenCalledTimes(1)

    dispatch('Escape')
    expect(escape).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })
})
