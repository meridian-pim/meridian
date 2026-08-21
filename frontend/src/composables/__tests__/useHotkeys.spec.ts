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

  it('Escape 返回 false 时不 preventDefault', async () => {
    const escape = vi.fn(() => false)
    const Comp = defineComponent({
      setup() {
        useHotkeys({ escape })
        return () => h('div')
      },
    })
    const wrapper = mount(Comp, { attachTo: document.body })
    await nextTick()
    const event = dispatch('Escape')
    expect(escape).toHaveBeenCalledTimes(1)
    expect(event.defaultPrevented).toBe(false)
    wrapper.unmount()
  })

  it('没人处理 Escape 时不 preventDefault', async () => {
    const Comp = defineComponent({
      setup() {
        useHotkeys({ create: () => undefined })
        return () => h('div')
      },
    })
    const wrapper = mount(Comp, { attachTo: document.body })
    await nextTick()
    const event = dispatch('Escape')
    expect(event.defaultPrevented).toBe(false)
    wrapper.unmount()
  })

  it('Escape 先跑外壳，外壳没处理再跑页面', async () => {
    const order: string[] = []
    const Comp = defineComponent({
      setup() {
        useHotkeys(
          {
            escape: () => {
              order.push('shell')
              return false
            },
          },
          { asDefault: true },
        )
        useHotkeys({
          escape: () => {
            order.push('page')
            return true
          },
        })
        return () => h('div')
      },
    })
    const wrapper = mount(Comp, { attachTo: document.body })
    await nextTick()
    const event = dispatch('Escape')
    expect(order).toEqual(['shell', 'page'])
    expect(event.defaultPrevented).toBe(true)
    wrapper.unmount()
  })

  it('外壳处理了 Escape 则页面不再跑', async () => {
    const page = vi.fn(() => true)
    const Comp = defineComponent({
      setup() {
        useHotkeys(
          {
            escape: () => {
              return true
            },
          },
          { asDefault: true },
        )
        useHotkeys({ escape: page })
        return () => h('div')
      },
    })
    const wrapper = mount(Comp, { attachTo: document.body })
    await nextTick()
    const event = dispatch('Escape')
    expect(page).not.toHaveBeenCalled()
    expect(event.defaultPrevented).toBe(true)
    wrapper.unmount()
  })

  it('有 Dialog 时把 Esc 留给弹层，不 preventDefault', async () => {
    const page = vi.fn(() => true)
    const dialog = document.createElement('div')
    dialog.setAttribute('data-slot', 'dialog-content')
    document.body.append(dialog)
    const Comp = defineComponent({
      setup() {
        useHotkeys({ escape: page })
        return () => h('div')
      },
    })
    const wrapper = mount(Comp, { attachTo: document.body })
    await nextTick()
    const event = dispatch('Escape')
    expect(page).not.toHaveBeenCalled()
    expect(event.defaultPrevented).toBe(false)
    dialog.remove()
    wrapper.unmount()
  })

  it('有 Dialog 时不触发 create', async () => {
    const create = vi.fn()
    const dialog = document.createElement('div')
    dialog.setAttribute('data-slot', 'dialog-content')
    document.body.append(dialog)
    const Comp = defineComponent({
      setup() {
        useHotkeys({ create })
        return () => h('div')
      },
    })
    const wrapper = mount(Comp, { attachTo: document.body })
    await nextTick()
    dispatch('c')
    expect(create).not.toHaveBeenCalled()
    dialog.remove()
    wrapper.unmount()
  })
})
