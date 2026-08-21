import { nextTick } from 'vue'
import { mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia } from 'pinia'
import { describe, expect, it } from 'vitest'

import type { Collection } from '@/api/collections'
import TaskQuickAdd from '@/components/tasks/TaskQuickAdd.vue'
import { createQueryClient } from '@/lib/query'

function calendar(overrides: Partial<Collection> = {}): Collection {
  return {
    id: 1,
    type: 'calendar',
    slug: 'personal',
    name: 'Personal',
    description: null,
    color: null,
    display_order: 0,
    source_type: 'local',
    supported_components: ['VTODO'],
    calendar_timezone: 'Asia/Shanghai',
    writable: true,
    etag: '"c"',
    sync_seq: 1,
    dav_url: '/dav/calendars/u/personal/',
    compat_url: '/caldav/u/personal/',
    resource_count: 0,
    ...overrides,
  }
}

function mountQuickAdd(props: Record<string, unknown> = {}) {
  return mount(TaskQuickAdd, {
    props: {
      calendars: [calendar()],
      submitting: false,
      ...props,
    },
    global: {
      plugins: [createPinia(), [VueQueryPlugin, { queryClient: createQueryClient() }]],
    },
  })
}

function titleInput(wrapper: ReturnType<typeof mountQuickAdd>) {
  return wrapper.get('input:not([type="date"])')
}

describe('TaskQuickAdd', () => {
  it('does not clear the title after submit', async () => {
    const wrapper = mountQuickAdd()
    await titleInput(wrapper).setValue('买菜')
    await wrapper.get('form').trigger('submit')
    await nextTick()
    expect((titleInput(wrapper).element as HTMLInputElement).value).toBe('买菜')
    wrapper.unmount()
  })

  it('clears the title after reset()', async () => {
    const wrapper = mountQuickAdd()
    await titleInput(wrapper).setValue('买菜')
    ;(wrapper.vm as unknown as { reset: () => void }).reset()
    await nextTick()
    expect((titleInput(wrapper).element as HTMLInputElement).value).toBe('')
    wrapper.unmount()
  })

  it('uses preferredCalendarId in the submit payload when that calendar is writable', async () => {
    const wrapper = mountQuickAdd({
      calendars: [calendar(), calendar({ id: 2, slug: 'work', name: 'Work' })],
      preferredCalendarId: 2,
    })
    await titleInput(wrapper).setValue('买菜')
    await wrapper.get('form').trigger('submit')
    expect(wrapper.emitted('submit')?.[0]?.[0]).toMatchObject({ summary: '买菜', calendarId: 2 })
    wrapper.unmount()
  })

  it('shows a calendar select when there are two writable calendars', async () => {
    const wrapper = mountQuickAdd({
      calendars: [calendar(), calendar({ id: 2, slug: 'work', name: 'Work' })],
    })
    await nextTick()
    expect(wrapper.get('[data-slot="select-trigger"]').attributes('aria-label')).toBe('日历')
    wrapper.unmount()
  })
})
