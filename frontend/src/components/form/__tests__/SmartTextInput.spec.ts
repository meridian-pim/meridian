import { nextTick } from 'vue'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { fetchSearch } from '@/api/search'
import type { SearchHitOut } from '@/api/search'
import { fetchTags } from '@/api/tags'
import SmartTextInput from '@/components/form/SmartTextInput.vue'
import { createQueryClient } from '@/lib/query'

vi.mock('@/api/tags', () => ({
  fetchTags: vi.fn(),
}))

vi.mock('@/api/search', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/search')>()
  return { ...actual, fetchSearch: vi.fn() }
})

const fetchTagsMock = vi.mocked(fetchTags)
const fetchSearchMock = vi.mocked(fetchSearch)

function searchHit(
  overrides: Partial<SearchHitOut> & Pick<SearchHitOut, 'kind' | 'id'>,
): SearchHitOut {
  return {
    collection_id: 1,
    uid: 'uid',
    summary: 'Standup',
    snippet: null,
    score: 1,
    instance_start: null,
    extra: {},
    overlay: 'none',
    overlay_hidden: false,
    ...overrides,
  }
}

function mountInput(props: Record<string, unknown> = {}) {
  return mount(SmartTextInput, {
    attachTo: document.body,
    props: { modelValue: '', ...props },
    global: {
      plugins: [[VueQueryPlugin, { queryClient: createQueryClient() }]],
      stubs: { teleport: false },
    },
  })
}

async function typeQuery(wrapper: VueWrapper, value: string): Promise<HTMLInputElement> {
  const input = wrapper.get('input').element as HTMLInputElement
  input.focus()
  await wrapper.get('input').setValue(value)
  input.setSelectionRange(value.length, value.length)
  await wrapper.get('input').trigger('keyup')
  await nextTick()
  await flushPromises()
  return input
}

function listbox(): HTMLElement | null {
  return document.querySelector('[role="listbox"]')
}

describe('SmartTextInput', () => {
  let wrapper: VueWrapper | undefined

  beforeEach(() => {
    fetchTagsMock.mockReset()
    fetchSearchMock.mockReset()
    fetchTagsMock.mockResolvedValue({
      items: [
        {
          name: 'work',
          display_name: 'Work',
          color: null,
          counts: { event: 1, task: 0, contact: 0 },
        },
        {
          name: 'workshop',
          display_name: 'Workshop',
          color: null,
          counts: { event: 0, task: 1, contact: 0 },
        },
      ],
      next_cursor: null,
    })
    fetchSearchMock.mockResolvedValue({
      events: [],
      tasks: [],
      contacts: [],
      time_records: [],
      items: [],
      next_cursor: null,
    })
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = undefined
  })

  it('输入 # 与已有标签后显示建议，失焦和 Escape 会关闭', async () => {
    wrapper = mountInput()
    await flushPromises()
    const input = await typeQuery(wrapper, '#wor')
    await vi.waitFor(() => expect(listbox()).toBeTruthy())
    expect(listbox()?.textContent).toContain('#Work')

    await wrapper.get('input').trigger('blur')
    await nextTick()
    expect(listbox()).toBeNull()

    input.focus()
    await wrapper.get('input').trigger('focus')
    await flushPromises()
    await vi.waitFor(() => expect(listbox()).toBeTruthy())

    await wrapper.get('input').trigger('keydown', { key: 'Escape' })
    await nextTick()
    expect(listbox()).toBeNull()
  })

  it('建议列表 portal 到 document.body，并接上 aria-activedescendant', async () => {
    wrapper = mountInput()
    await flushPromises()
    await typeQuery(wrapper, '#work')
    await vi.waitFor(() => expect(listbox()).toBeTruthy())

    const box = listbox()
    expect(box).toBeTruthy()
    expect(document.body.contains(box)).toBe(true)
    expect(wrapper.element.contains(box)).toBe(false)

    const combobox = wrapper.get('[role="combobox"]')
    expect(combobox.attributes('aria-expanded')).toBe('true')
    const activeId = combobox.attributes('aria-activedescendant')
    expect(activeId).toBeTruthy()
    const option = document.getElementById(activeId!)
    expect(option).toBeTruthy()
    expect(option?.getAttribute('role')).toBe('option')
    expect(box?.contains(option)).toBe(true)
  })

  it('方向键加 Enter 选中标签并去掉 # 片段', async () => {
    wrapper = mountInput()
    await flushPromises()
    await typeQuery(wrapper, '#wor')
    await vi.waitFor(() => expect(listbox()).toBeTruthy())

    const input = wrapper.get('input')
    await input.trigger('keydown', { key: 'ArrowDown' })
    await input.trigger('keydown', { key: 'Enter' })
    await nextTick()

    expect(wrapper.emitted('tag')?.at(-1)?.[0]).toBe('Workshop')
    expect(wrapper.emitted('update:modelValue')?.at(-1)?.[0]).toBe('')
    expect(listbox()).toBeNull()
  })

  it('已选标签徽章可点 × 发出 remove-tag', async () => {
    wrapper = mountInput({
      showSelectedTags: true,
      selectedTags: ['Work'],
    })
    await flushPromises()
    const remove = wrapper.get('button[aria-label="移除标签 Work"]')
    await remove.trigger('click')
    expect(wrapper.emitted('remove-tag')?.at(-1)?.[0]).toBe('Work')
  })

  it('选中提及时写入 @label (event.collection.id) 格式', async () => {
    fetchSearchMock.mockResolvedValue({
      events: [],
      tasks: [],
      contacts: [],
      time_records: [],
      items: [searchHit({ kind: 'event', id: 42, collection_id: 7, summary: 'Standup' })],
      next_cursor: null,
    })
    wrapper = mountInput()
    await flushPromises()
    await typeQuery(wrapper, '@Stand')
    await vi.waitFor(() => expect(fetchSearchMock).toHaveBeenCalled())
    await flushPromises()
    await vi.waitFor(() => expect(listbox()?.textContent).toContain('Standup'))

    await wrapper.get('input').trigger('keydown', { key: 'Enter' })
    await nextTick()
    expect(wrapper.emitted('update:modelValue')?.at(-1)?.[0]).toBe('@Standup (event.7.42) ')
  })

  it('中文中间的 # / @ 也能出建议', async () => {
    fetchSearchMock.mockResolvedValue({
      events: [],
      tasks: [],
      contacts: [],
      time_records: [],
      items: [searchHit({ kind: 'event', id: 42, collection_id: 7, summary: 'Standup' })],
      next_cursor: null,
    })
    wrapper = mountInput()
    await flushPromises()
    await typeQuery(wrapper, '会议#wo')
    await vi.waitFor(() => expect(listbox()).toBeTruthy())
    expect(listbox()?.textContent).toContain('#Work')

    await wrapper.get('input').trigger('keydown', { key: 'Escape' })
    await nextTick()
    expect(listbox()).toBeNull()

    await typeQuery(wrapper, '找@Stand')
    await vi.waitFor(() => expect(listbox()?.textContent).toContain('Standup'))
  })

  it('ArrowRight 取消后再打 # 会再次出建议', async () => {
    wrapper = mountInput()
    await flushPromises()
    await typeQuery(wrapper, '#wo')
    await vi.waitFor(() => expect(listbox()).toBeTruthy())

    await wrapper.get('input').trigger('keydown', { key: 'ArrowRight' })
    await nextTick()
    expect(listbox()).toBeNull()

    await typeQuery(wrapper, '')
    expect(listbox()).toBeNull()
    await typeQuery(wrapper, '#wo')
    await vi.waitFor(() => expect(listbox()).toBeTruthy())
    expect(listbox()?.textContent).toContain('#Work')
  })

  it('删掉后在同一位置重打 # 会再次出建议', async () => {
    wrapper = mountInput()
    await flushPromises()
    await typeQuery(wrapper, '会议#wo')
    await vi.waitFor(() => expect(listbox()).toBeTruthy())

    await wrapper.get('input').trigger('keydown', { key: 'ArrowRight' })
    await nextTick()
    expect(listbox()).toBeNull()

    await typeQuery(wrapper, '会议')
    expect(listbox()).toBeNull()
    await typeQuery(wrapper, '会议#wo')
    await vi.waitFor(() => expect(listbox()).toBeTruthy())
    expect(listbox()?.textContent).toContain('#Work')
  })
})
