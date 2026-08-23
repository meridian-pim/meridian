import { mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { describe, expect, it, vi } from 'vitest'

import OverviewRow from '@/components/overview/OverviewRow.vue'
import { createQueryClient } from '@/lib/query'

vi.mock('@/api/tags', () => ({
  fetchTags: vi.fn().mockResolvedValue({ items: [], next_cursor: null }),
}))

function mountRow(props: InstanceType<typeof OverviewRow>['$props']) {
  const queryClient = createQueryClient()
  return mount(OverviewRow, {
    props,
    global: { plugins: [[VueQueryPlugin, { queryClient }]] },
  })
}

describe('OverviewRow', () => {
  it('画出时间、标题、标签和日历色', async () => {
    const wrapper = mountRow({
      title: 'Standup',
      when: '09:00',
      color: '#336699',
      tags: ['work'],
    })
    expect(wrapper.text()).toContain('09:00')
    expect(wrapper.text()).toContain('Standup')
    expect(wrapper.text()).toContain('#work')
    const dot = wrapper.get('span.size-2')
    expect(dot.attributes('style')).toMatch(/#336699|rgb\(51,\s*102,\s*153\)/)
    await wrapper.get('button').trigger('click')
    expect(wrapper.emitted('click')).toHaveLength(1)
    wrapper.unmount()
  })

  it('逾期行用 warning 左边、下一项是文字不是徽章', () => {
    const wrapper = mountRow({
      title: 'Pay rent',
      when: '09:00',
      overdue: true,
      badge: '下一项',
    })
    expect(wrapper.get('li').classes().join(' ')).toContain('border-l-warning')
    expect(wrapper.get('.text-brand').text()).toBe('下一项')
    expect(wrapper.find('[data-slot="badge"]').exists()).toBe(false)
    wrapper.unmount()
  })
})
