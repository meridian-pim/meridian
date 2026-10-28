import { nextTick } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { createTimeRecord, type TimeRecordOut } from '@/api/time'
import TimeRecordEditor from '@/components/time/TimeRecordEditor.vue'
import { resolveUnsaved } from '@/composables/useConfirm'
import { createQueryClient } from '@/lib/query'
import { useAuthStore } from '@/stores/auth'

vi.mock('@/api/time', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/time')>()
  return {
    ...actual,
    createTimeRecord: vi.fn(),
    patchTimeRecord: vi.fn(),
  }
})

const create = vi.mocked(createTimeRecord)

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
    goal_polarity: null,
    target_ended_at: null,
    reminded_at: null,
    overrun_reminded_at: null,
    created_at: '2026-08-23T01:00:00+00:00',
    updated_at: '2026-08-23T02:00:00+00:00',
    ...over,
  }
}

describe('TimeRecordEditor maybeClose', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    create.mockReset()
    useAuthStore().user = {
      id: 1,
      username: 'u',
      display_name: 'U',
      email: null,
      is_admin: false,
      default_tzid: 'UTC',
      week_start: 1,
      calendar_overlap_mode: 'overlay',
    }
  })

  it('只读详情不脏；改字段后取消则不关', async () => {
    const wrapper = mount(TimeRecordEditor, {
      props: { record: record(), draft: null, editing: false, split: false },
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

  it('只有 draft 时打开不 POST，点保存才 createTimeRecord', async () => {
    create.mockResolvedValue(record({ description: '' }))
    const wrapper = mount(TimeRecordEditor, {
      props: {
        record: null,
        draft: { started_at: '2026-08-23T01:00:00+00:00', ended_at: '2026-08-23T02:00:00+00:00' },
        editing: true,
        split: false,
      },
      attachTo: document.body,
      global: {
        plugins: [[VueQueryPlugin, { queryClient: createQueryClient() }]],
        stubs: { teleport: false },
      },
    })
    await flushPromises()
    expect(create).not.toHaveBeenCalled()
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(create).toHaveBeenCalledTimes(1)
    expect(create).toHaveBeenCalledWith({
      description: '',
      started_at: expect.any(String),
      ended_at: expect.any(String),
      goal_polarity: null,
      target_ended_at: null,
    })
    expect(wrapper.emitted('close')).toBeTruthy()
    wrapper.unmount()
  })
})
