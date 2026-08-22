import { nextTick } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { deleteTag, fetchTagOperation, fetchTags, patchTag, type Tag } from '@/api/tags'
import { confirm } from '@/composables/useConfirm'
import { createQueryClient } from '@/lib/query'
import { appRoutes } from '@/router/app.routes'
import TagsView from '@/views/app/TagsView.vue'

vi.mock('@/api/tags', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/tags')>()
  return {
    ...actual,
    fetchTags: vi.fn(),
    patchTag: vi.fn(),
    deleteTag: vi.fn(),
    fetchTagOperation: vi.fn(),
  }
})

vi.mock('@/composables/useConfirm', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/composables/useConfirm')>()
  return { ...actual, confirm: vi.fn() }
})

const fetchTagsMock = vi.mocked(fetchTags)
const patchTagMock = vi.mocked(patchTag)
const deleteTagMock = vi.mocked(deleteTag)
const fetchOpMock = vi.mocked(fetchTagOperation)
const confirmMock = vi.mocked(confirm)

function tag(
  name: string,
  displayName: string,
  counts: Tag['counts'],
  color: string | null = null,
): Tag {
  return { name, display_name: displayName, color, counts }
}

const catalog = [
  tag('work', 'Work', { event: 3, task: 1, contact: 0 }, '#ff8800'),
  tag('home', 'Home', { event: 2, task: 0, contact: 1 }),
]

async function mountView() {
  const pinia = createPinia()
  setActivePinia(pinia)
  const router = createRouter({ history: createMemoryHistory(), routes: [appRoutes] })
  await router.push({ name: 'app-tags' })
  await router.isReady()
  const wrapper = mount(TagsView, {
    attachTo: document.body,
    global: {
      plugins: [pinia, router, [VueQueryPlugin, { queryClient: createQueryClient() }]],
      stubs: { teleport: false },
    },
  })
  await flushPromises()
  return wrapper
}

describe('TagsView', () => {
  beforeEach(() => {
    fetchTagsMock.mockReset()
    patchTagMock.mockReset()
    deleteTagMock.mockReset()
    fetchOpMock.mockReset()
    confirmMock.mockReset()
    confirmMock.mockResolvedValue(true)
    fetchTagsMock.mockResolvedValue({ items: catalog, next_cursor: null })
  })

  it('recolor is immediate and does not warn', async () => {
    patchTagMock.mockResolvedValue({ ...catalog[1]!, color: '#e11d48' })
    const wrapper = await mountView()
    await wrapper.get('[data-name="home"]').get('[data-testid="tag-color"]').trigger('click')
    await flushPromises()
    await nextTick()
    const preset = document.body.querySelector<HTMLButtonElement>('[data-color="#e11d48"]')
    expect(preset).toBeTruthy()
    preset!.click()
    await flushPromises()
    expect(patchTagMock).toHaveBeenCalledWith('home', { color: '#e11d48' })
    expect(confirmMock).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('rename to a colliding normalized name shows a merge warning and both counts', async () => {
    patchTagMock.mockResolvedValue({ id: 9, state: 'pending', processed: 0, total: 0, error: null })
    fetchOpMock.mockResolvedValue({ id: 9, state: 'pending', processed: 0, total: 0, error: null })
    const wrapper = await mountView()
    await wrapper.get('[data-name="home"]').get('[data-testid="tag-rename"]').trigger('click')
    await flushPromises()
    await nextTick()
    const input = document.body.querySelector<HTMLInputElement>('#tag-rename-input')
    expect(input).toBeTruthy()
    input!.value = 'WORK'
    input!.dispatchEvent(new Event('input', { bubbles: true }))
    await flushPromises()
    await nextTick()
    const warning =
      document.body.querySelector('[data-testid="tag-rename-warning"]')?.textContent ?? ''
    expect(warning).toContain('已存在')
    expect(warning).toContain('合并')
    expect(warning).toContain('7')
    document.body
      .querySelector<HTMLFormElement>('[data-testid="tag-rename-dialog"] form')
      ?.requestSubmit()
    await flushPromises()
    expect(patchTagMock).toHaveBeenCalledWith('home', { name: 'WORK' })
    expect(wrapper.get('[data-testid="tag-progress"]').text()).toMatch(/7/)
    wrapper.unmount()
  })

  it('display-only rename is not a merge', async () => {
    const wrapper = await mountView()
    await wrapper.get('[data-name="work"]').get('[data-testid="tag-rename"]').trigger('click')
    await flushPromises()
    await nextTick()
    const input = document.body.querySelector<HTMLInputElement>('#tag-rename-input')
    expect(input).toBeTruthy()
    input!.value = 'WORK'
    input!.dispatchEvent(new Event('input', { bubbles: true }))
    await flushPromises()
    await nextTick()
    const warning =
      document.body.querySelector('[data-testid="tag-rename-warning"]')?.textContent ?? ''
    expect(warning).toContain('4')
    expect(warning).not.toContain('已存在')
    wrapper.unmount()
  })

  it('delete confirms with the cached usage total then polls a 202', async () => {
    deleteTagMock.mockResolvedValue({
      id: 3,
      state: 'pending',
      processed: 0,
      total: 0,
      error: null,
    })
    fetchOpMock.mockResolvedValue({ id: 3, state: 'pending', processed: 0, total: 0, error: null })
    const wrapper = await mountView()
    await wrapper.get('[data-name="work"]').get('[data-testid="tag-delete"]').trigger('click')
    await flushPromises()
    expect(confirmMock).toHaveBeenCalled()
    const arg = confirmMock.mock.calls[0]?.[0] as { description?: string }
    expect(arg.description).toContain('4')
    expect(deleteTagMock).toHaveBeenCalledWith('work')
    expect(wrapper.get('[data-testid="tag-progress"]').text()).toMatch(/约 4|4/)
    wrapper.unmount()
  })
})
