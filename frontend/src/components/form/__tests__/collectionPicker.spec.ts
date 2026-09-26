import { VueQueryPlugin } from '@tanstack/vue-query'
import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import type { Collection } from '@/api/collections'
import CollectionPicker from '@/components/form/CollectionPicker.vue'
import { createQueryClient } from '@/lib/query'

const hint = '外部或系统生成的集合不能作为写入目标'

function collection(over: Partial<Collection> = {}): Collection {
  return {
    id: 1,
    type: 'calendar',
    slug: 'work',
    name: 'Work',
    description: null,
    color: null,
    display_order: 0,
    source_type: 'local',
    supported_components: ['VEVENT'],
    calendar_timezone: 'Asia/Shanghai',
    writable: true,
    etag: '"c1"',
    sync_seq: 1,
    dav_url: '/dav/calendars/u/work/',
    compat_url: '/caldav/u/work/',
    resource_count: 0,
    ...over,
  }
}

function mountPicker(collections: Collection[]) {
  return mount(CollectionPicker, {
    props: { kind: 'calendar', collections },
    global: {
      plugins: [[VueQueryPlugin, { queryClient: createQueryClient() }]],
    },
  })
}

describe('CollectionPicker readonly hint', () => {
  it('hides the hint when every collection is writable', () => {
    const wrapper = mountPicker([collection(), collection({ id: 2, slug: 'home', name: 'Home' })])
    expect(wrapper.text()).not.toContain(hint)
    wrapper.unmount()
  })

  it('shows the hint when the list includes a readonly collection', () => {
    const wrapper = mountPicker([
      collection(),
      collection({ id: 2, slug: 'ext', name: 'External', source_type: 'external', writable: false }),
    ])
    expect(wrapper.text()).toContain(hint)
    wrapper.unmount()
  })

  it('allowReadonlyCalendars 用覆盖层提示，不再说不能写入', () => {
    const wrapper = mount(CollectionPicker, {
      props: {
        kind: 'calendar',
        allowReadonlyCalendars: true,
        collections: [
          collection(),
          collection({
            id: 2,
            slug: 'ext',
            name: 'External',
            source_type: 'external',
            writable: false,
          }),
        ],
      },
      global: {
        plugins: [[VueQueryPlugin, { queryClient: createQueryClient() }]],
      },
    })
    expect(wrapper.text()).toContain('选只读日历会把事件加到覆盖层')
    expect(wrapper.text()).not.toContain(hint)
    wrapper.unmount()
  })
})

describe('CollectionPicker writable-only filter', () => {
  it('默认列出 generated 集合', async () => {
    const wrapper = mountPicker([
      collection(),
      collection({ id: 2, slug: 'gen', name: 'Generated', source_type: 'generated', writable: false }),
    ])
    await wrapper.find('button').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Generated')
    wrapper.unmount()
  })

  it('hideNonWritable 为 true 时从列表移除 generated 集合', async () => {
    const wrapper = mount(CollectionPicker, {
      props: {
        kind: 'calendar',
        hideNonWritable: true,
        collections: [
          collection(),
          collection({ id: 2, slug: 'gen', name: 'Generated', source_type: 'generated', writable: false }),
        ],
      },
      global: {
        plugins: [[VueQueryPlugin, { queryClient: createQueryClient() }]],
      },
    })
    await wrapper.find('button').trigger('click')
    await flushPromises()
    expect(wrapper.text()).not.toContain('Generated')
    expect(wrapper.text()).toContain('Work')
    wrapper.unmount()
  })
})
