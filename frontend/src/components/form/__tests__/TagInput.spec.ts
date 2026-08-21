import { nextTick } from 'vue'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'

import { fetchTags } from '@/api/tags'
import TagInput from '@/components/form/TagInput.vue'
import { createQueryClient } from '@/lib/query'

vi.mock('@/api/tags', () => ({
  fetchTags: vi.fn(),
}))

const fetchTagsMock = vi.mocked(fetchTags)

describe('TagInput', () => {
  it('能从建议里新建还不存在的标签', async () => {
    fetchTagsMock.mockResolvedValue({
      items: [
        {
          name: 'work',
          display_name: 'Work',
          color: null,
          counts: { event: 1, task: 0, contact: 0 },
        },
      ],
      next_cursor: null,
    })
    const wrapper = mount(TagInput, {
      props: { modelValue: [] },
      global: {
        plugins: [[VueQueryPlugin, { queryClient: createQueryClient() }]],
      },
    })
    await nextTick()
    const input = wrapper.get('input')
    await input.setValue('Focus')
    await input.trigger('input')
    await nextTick()
    const create = wrapper.findAll('button').find((btn) => btn.text().includes('新建标签'))
    expect(create).toBeTruthy()
    await create!.trigger('mousedown')
    expect(wrapper.emitted('update:modelValue')?.at(-1)?.[0]).toEqual(['Focus'])
    wrapper.unmount()
  })
})
