import { flushPromises, mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { createTimeRecord, fetchRunningTimeRecords, type TimeRecordOut } from '@/api/time'
import StartTimerButton from '@/components/time/StartTimerButton.vue'
import { createQueryClient } from '@/lib/query'

vi.mock('@/api/time', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/time')>()
  return {
    ...actual,
    fetchRunningTimeRecords: vi.fn(),
    createTimeRecord: vi.fn(),
    patchTimeRecord: vi.fn(),
  }
})

vi.mock('@/composables/useTimeReminders', () => ({
  ensureNotificationPermission: vi.fn(async () => true),
}))

const fetchRunning = vi.mocked(fetchRunningTimeRecords)
const create = vi.mocked(createTimeRecord)

describe('StartTimerButton', () => {
  beforeEach(() => {
    fetchRunning.mockReset()
    create.mockReset()
    fetchRunning.mockResolvedValue([])
    create.mockResolvedValue({
      id: 1,
      description: 'Homework',
      started_at: '2026-08-22T00:00:00+00:00',
      ended_at: null,
      linked_resource_id: 9,
      linked_component_type: 'VTODO',
      linked_summary: 'Homework',
      planned_end_at: null,
      goal_polarity: null,
      target_ended_at: null,
      reminded_at: null,
      overrun_reminded_at: null,
      created_at: '2026-08-22T00:00:00+00:00',
      updated_at: '2026-08-22T00:00:00+00:00',
    } satisfies TimeRecordOut)
  })

  it('idle start button opens dialog then creates on confirm', async () => {
    const wrapper = mount(StartTimerButton, {
      props: { resourceId: 9, description: 'Homework' },
      attachTo: document.body,
      global: {
        plugins: [createPinia(), [VueQueryPlugin, { queryClient: createQueryClient() }]],
        stubs: { teleport: false },
      },
    })
    await flushPromises()
    const button = wrapper.get('button')
    expect(button.attributes('disabled')).toBeUndefined()
    await button.trigger('click')
    await flushPromises()
    expect(create).not.toHaveBeenCalled()

    const confirm = document.querySelector(
      '[data-testid="start-timer-confirm"]',
    ) as HTMLButtonElement | null
    expect(confirm).toBeTruthy()
    confirm!.click()
    await flushPromises()
    expect(create).toHaveBeenCalledWith({
      description: 'Homework',
      linked_resource_id: 9,
      goal_polarity: null,
    })
    wrapper.unmount()
  })

  it('prefills shorter + countdown from plannedDurationMs', async () => {
    const wrapper = mount(StartTimerButton, {
      props: {
        resourceId: 9,
        description: 'Meeting',
        plannedDurationMs: 30 * 60_000,
      },
      attachTo: document.body,
      global: {
        plugins: [createPinia(), [VueQueryPlugin, { queryClient: createQueryClient() }]],
        stubs: { teleport: false },
      },
    })
    await flushPromises()
    await wrapper.get('button').trigger('click')
    await flushPromises()

    const polarity = document.querySelector('#start-timer-polarity') as HTMLSelectElement | null
    expect(polarity?.value).toBe('shorter')
    const minutes = document.querySelector('#start-timer-minutes') as HTMLInputElement | null
    expect(Number(minutes?.value)).toBe(30)

    const confirm = document.querySelector(
      '[data-testid="start-timer-confirm"]',
    ) as HTMLButtonElement | null
    expect(confirm).toBeTruthy()
    confirm!.click()
    await flushPromises()
    expect(create).toHaveBeenCalledWith({
      description: 'Meeting',
      linked_resource_id: 9,
      goal_polarity: 'shorter',
      target_duration_ms: 30 * 60_000,
    })
    wrapper.unmount()
  })
})
