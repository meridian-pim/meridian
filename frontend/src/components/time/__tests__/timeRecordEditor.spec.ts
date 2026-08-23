import { nextTick } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'

import type { TimeRecordOut } from '@/api/time'
import TimeRecordEditor from '@/components/time/TimeRecordEditor.vue'
import { resolveUnsaved } from '@/composables/useConfirm'
import { createQueryClient } from '@/lib/query'
import { useAuthStore } from '@/stores/auth'

type Exposed = {
  maybeClose: () => Promise<boolean>
  isDirty: () => boolean
}

function record(over: Partial<TimeRecordOut> = {}): TimeRecordOut {
  return {
    id: 1,
    description: 'Read',
    started_at: '2026-08-23T01:00:00+00:00',
    ended_at: '2026-08-23T02:00:00+00:00',
    linked_resource_id: null,
    linked_component_type: null,
    linked_summary: null,
    planned_end_at: null,
    reminded_at: null,
    overrun_reminded_at: null,
    ...over,
  }
}

describe('TimeRecordEditor maybeClose', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    useAuthStore().user = {
      id: 1,
      username: 'u',
      display_name: 'U',
      email: null,
      is_admin: false,
      default_tzid: 'UTC',
      week_start: 1,
    }
  })

  it('只读详情不脏；改字段后取消则不关', async () => {
    const wrapper = mount(TimeRecordEditor, {
      props: { record: record(), editing: false },
      attachTo: document.body,
      global: {
        plugins: [[VueQueryPlugin, { queryClient: createQueryClient() }]],
        stubs: { teleport: false },
      },
    })
    await flushPromises()
    const exposed = wrapper.vm as unknown as Exposed
    expect(exposed.isDirty()).toBe(false)

    await wrapper.setProps({ editing: true })
    await flushPromises()
    await nextTick()
    expect(exposed.isDirty()).toBe(false)
    const input = document.querySelector('#time-desc') as HTMLInputElement | null
    expect(input).toBeTruthy()
    input!.value = 'Edited'
    input!.dispatchEvent(new Event('input', { bubbles: true }))
    await nextTick()
    expect(exposed.isDirty()).toBe(true)

    const pending = exposed.maybeClose()
    await nextTick()
    resolveUnsaved('cancel')
    await expect(pending).resolves.toBe(false)
    expect(wrapper.emitted('close')).toBeFalsy()
    wrapper.unmount()
  })
})
