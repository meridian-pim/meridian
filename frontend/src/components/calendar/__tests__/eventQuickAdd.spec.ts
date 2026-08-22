import { nextTick } from 'vue'
import { mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { describe, expect, it } from 'vitest'

import EventQuickAdd from '@/components/calendar/EventQuickAdd.vue'
import { createQueryClient } from '@/lib/query'

function mountQuickAdd(props: Record<string, unknown> = {}) {
  return mount(EventQuickAdd, {
    props: { submitting: false, ...props },
    global: {
      plugins: [[VueQueryPlugin, { queryClient: createQueryClient() }]],
    },
  })
}

describe('EventQuickAdd', () => {
  it('disables save when the title is empty and shows a field error on submit', async () => {
    const wrapper = mountQuickAdd()
    await nextTick()
    const save = wrapper.get('button[type="submit"]')
    expect(save.attributes('disabled')).toBeDefined()

    await wrapper.get('form').trigger('submit')
    await nextTick()
    expect(wrapper.get('[role="alert"]').text()).toBe('添加标题')
    wrapper.unmount()
  })

  it('enables save after a title is entered', async () => {
    const wrapper = mountQuickAdd()
    await nextTick()
    await wrapper.get('input').setValue('Weekly review')
    await nextTick()
    expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeUndefined()
    wrapper.unmount()
  })

  it('renders the selected range label', async () => {
    const wrapper = mountQuickAdd({ rangeLabel: '8月28日 14:00 – 8月28日 16:00' })
    await nextTick()
    expect(wrapper.get('[data-testid="quick-range-label"]').text()).toContain('14:00')
    expect(wrapper.find('[data-testid="time-preset-morning"]').exists()).toBe(false)
    wrapper.unmount()
  })
})
