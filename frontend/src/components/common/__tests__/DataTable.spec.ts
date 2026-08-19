import { nextTick } from 'vue'
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import DataTable from '@/components/common/DataTable.vue'

const columns = [
  { accessorKey: 'name', header: 'Name' },
  { accessorKey: 'at', header: 'Time', meta: { tabular: true } },
]

describe('DataTable', () => {
  it('空数据走 EmptyState，不渲染页码', async () => {
    const wrapper = mount(DataTable, {
      props: {
        columns,
        data: [],
        emptyDescription: '这一周没有安排',
        emptyActionLabel: '新建事件',
      },
    })
    await nextTick()
    expect(wrapper.text()).toContain('这一周没有安排')
    expect(wrapper.text()).toContain('新建事件')
    expect(wrapper.text()).not.toContain('上一页')
    expect(wrapper.text()).not.toContain('下一页')
    expect(wrapper.find('table').exists()).toBe(false)
  })

  it('有下一页时显示加载更多并触发 load-more', async () => {
    const wrapper = mount(DataTable, {
      props: {
        columns,
        data: [{ id: '1', name: 'alpha', at: '09:00' }],
        hasMore: true,
        emptyDescription: '空',
        emptyActionLabel: '建',
        getRowId: (row) => String(row.id),
      },
    })
    await nextTick()
    expect(wrapper.text()).toContain('alpha')
    const loadMore = wrapper.findAll('button').find((btn) => btn.text().includes('加载更多'))
    expect(loadMore).toBeTruthy()
    await loadMore?.trigger('click')
    expect(wrapper.emitted('load-more')).toHaveLength(1)
  })
})
