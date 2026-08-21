import { nextTick } from 'vue'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { fetchTags } from '@/api/tags'
import type { Tag } from '@/api/tags'
import TagInput from '@/components/form/TagInput.vue'
import { createQueryClient } from '@/lib/query'

vi.mock('@/api/tags', () => ({
  fetchTags: vi.fn(),
}))

const fetchTagsMock = vi.mocked(fetchTags)

function tag(name: string, displayName = name): Tag {
  return {
    name,
    display_name: displayName,
    color: null,
    counts: { event: 1, task: 0, contact: 0 },
  }
}

const catalog = [tag('work', 'Work'), tag('home', 'Home'), tag('personal', 'Personal')]

function mountTagInput(modelValue: string[] = []): VueWrapper {
  return mount(TagInput, {
    attachTo: document.body,
    props: { modelValue },
    global: {
      plugins: [[VueQueryPlugin, { queryClient: createQueryClient() }]],
      stubs: { teleport: false },
    },
  })
}

function listbox(): HTMLElement | null {
  return document.body.querySelector('[role="listbox"]')
}

function suggestionButtons(): HTMLButtonElement[] {
  return [...document.body.querySelectorAll('[role="option"]')] as HTMLButtonElement[]
}

describe('TagInput', () => {
  let wrapper: VueWrapper | undefined

  afterEach(() => {
    wrapper?.unmount()
    wrapper = undefined
  })

  it('能从建议里新建还不存在的标签', async () => {
    fetchTagsMock.mockResolvedValue({
      items: [tag('work', 'Work')],
      next_cursor: null,
    })
    wrapper = mountTagInput()
    await flushPromises()
    const input = wrapper.get('input')
    await input.setValue('Focus')
    await input.trigger('input')
    await nextTick()
    const create = suggestionButtons().find((btn) => btn.textContent?.includes('新建标签'))
    expect(create).toBeTruthy()
    create!.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }))
    await nextTick()
    expect(wrapper.emitted('update:modelValue')?.at(-1)?.[0]).toEqual(['Focus'])
  })

  it('focus 打开目录后再点输入框不会关掉', async () => {
    fetchTagsMock.mockResolvedValue({ items: catalog, next_cursor: null })
    wrapper = mountTagInput()
    await flushPromises()
    const input = wrapper.get('input')
    await input.trigger('focus')
    await nextTick()
    expect(listbox()).toBeTruthy()
    await new Promise((resolve) => setTimeout(resolve, 0))
    await input.trigger('pointerdown')
    await input.trigger('click')
    await nextTick()
    expect(listbox()).toBeTruthy()
  })

  it('列表打开时方向键移动、Enter 选中高亮建议', async () => {
    fetchTagsMock.mockResolvedValue({ items: catalog, next_cursor: null })
    wrapper = mountTagInput()
    await flushPromises()
    const input = wrapper.get('input')
    await input.trigger('focus')
    await nextTick()
    expect(listbox()).toBeTruthy()
    await input.trigger('keydown', { key: 'ArrowDown' })
    await input.trigger('keydown', { key: 'Enter' })
    await nextTick()
    expect(wrapper.emitted('update:modelValue')?.at(-1)?.[0]).toEqual(['Home'])
    expect(listbox()).toBeFalsy()
  })

  it('Escape 关闭建议列表', async () => {
    fetchTagsMock.mockResolvedValue({ items: catalog, next_cursor: null })
    wrapper = mountTagInput()
    await flushPromises()
    const input = wrapper.get('input')
    await input.trigger('focus')
    await nextTick()
    expect(listbox()).toBeTruthy()
    await input.trigger('keydown', { key: 'Escape' })
    await nextTick()
    expect(listbox()).toBeFalsy()
  })

  it('鼠标按下建议仍会加上标签', async () => {
    fetchTagsMock.mockResolvedValue({ items: catalog, next_cursor: null })
    wrapper = mountTagInput()
    await flushPromises()
    const input = wrapper.get('input')
    await input.trigger('focus')
    await nextTick()
    const work = suggestionButtons().find((btn) => btn.textContent?.includes('#Work'))
    expect(work).toBeTruthy()
    work!.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }))
    await nextTick()
    expect(wrapper.emitted('update:modelValue')?.at(-1)?.[0]).toEqual(['Work'])
  })
})
