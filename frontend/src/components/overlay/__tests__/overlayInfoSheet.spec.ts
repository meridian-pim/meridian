import { flushPromises, mount } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { defineComponent, h } from 'vue'
import { createI18n } from 'vue-i18n'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { api, ApiError } from '@/api/client'
import OverlayInfoSheet from '@/components/overlay/OverlayInfoSheet.vue'
import { confirm } from '@/composables/useConfirm'

vi.mock('@/api/client', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/api/client')>()),
  api: { get: vi.fn(), post: vi.fn(), delete: vi.fn() },
}))
vi.mock('@/composables/useConfirm', () => ({ confirm: vi.fn() }))
const toastUndo = vi.hoisted(() => vi.fn())
vi.mock('@/composables/useToast', () => ({
  useToast: () => ({ undo: toastUndo, success: vi.fn(), error: vi.fn() }),
}))
const passthrough = defineComponent({
  setup(_, { slots, attrs }) {
    return () => h('div', attrs, slots.default?.())
  },
})
const button = defineComponent({
  setup(_, { slots, attrs }) {
    return () => h('button', attrs, slots.default?.())
  },
})
function mountSheet(extra: Record<string, unknown> = {}) {
  return mount(OverlayInfoSheet, {
    props: {
      open: true,
      resourceId: 7,
      collectionId: 42,
      uid: 'personal',
      etag: '"add-v1"',
      recurrenceId: '2026-12-21',
      i18nPrefix: 'app.calendar',
      overlay: 'patch',
      current: { summary: 'Changed', location: null, start: '2026-12-22' },
      ...extra,
    },
    global: {
      plugins: [
        [VueQueryPlugin, { queryClient: new QueryClient() }],
        createI18n({
          legacy: false,
          locale: 'zh',
          messages: { zh: {} },
          missingWarn: false,
          fallbackWarn: false,
        }),
      ],
      stubs: {
        Sheet: passthrough,
        SheetContent: passthrough,
        SheetHeader: passthrough,
        SheetTitle: passthrough,
        SheetFooter: passthrough,
        Button: button,
      },
    },
  })
}
beforeEach(() => {
  vi.resetAllMocks()
  vi.mocked(api.get).mockResolvedValue({
    summary: 'Original',
    etag: '"view-v1"',
    location: 'Room',
    start: '2026-12-21',
    restorable_fields: {
      this: ['summary', 'location', 'dtstart'],
      all: ['summary', 'location', 'dtstart'],
    },
  })
  vi.mocked(api.post).mockResolvedValue({ undo_token: 'token' })
  vi.mocked(confirm).mockResolvedValue(true)
})
describe('OverlayInfoSheet', () => {
  it('compares empty and time values and clears only a selected field and occurrence', async () => {
    const wrapper = mountSheet()
    await flushPromises()
    expect(wrapper.get('[data-testid="overlay-field-location"]').text()).toContain('Room')
    expect(wrapper.get('[data-testid="overlay-field-location"]').text()).toContain('—')
    expect(wrapper.get('[data-testid="overlay-field-start"]').text()).toContain('2026-12-21')
    await wrapper.get('[data-testid="overlay-field-start"] button').trigger('click')
    await flushPromises()
    expect(api.post).toHaveBeenCalledWith(
      '/events/7/overlay/clear',
      { scope: 'this', recurrence_id: '2026-12-21', fields: ['dtstart'] },
      { ifMatch: '"view-v1"' },
    )
    expect(wrapper.emitted('cleared')).toBeTruthy()
    wrapper.unmount()
  })
  it('treats equivalent instants and all-day dates as unchanged', async () => {
    vi.mocked(api.get).mockResolvedValue({ start: '2026-12-21T00:00:00Z' })
    const timed = mountSheet({ current: { start: '2026-12-21T08:00:00+08:00' } })
    await flushPromises()
    expect(timed.get('[data-testid="overlay-field-start"]').find('button').exists()).toBe(false)
    timed.unmount()
    vi.mocked(api.get).mockResolvedValue({ start: '2026-12-21' })
    const allDay = mountSheet({ isAllDay: true, current: { start: '2026-12-21T00:00:00' } })
    await flushPromises()
    expect(allDay.get('[data-testid="overlay-field-start"]').find('button').exists()).toBe(false)
    allDay.unmount()
  })
  it('uses effective instance text and offers only applicable scopes', async () => {
    vi.mocked(api.get).mockResolvedValue({
      summary: 'Original',
      current_text: { summary: 'Instance' },
      etag: '"view-v2"',
      available_scopes: ['all'],
      restorable_fields: { all: ['summary'] },
    })
    const wrapper = mountSheet({ current: { summary: 'Master' } })
    await flushPromises()
    expect(wrapper.get('[data-testid="overlay-field-summary"]').text()).toContain('Instance')
    expect(wrapper.get('[data-testid="overlay-field-summary"]').text()).not.toContain('Master')
    expect(wrapper.findAll('[data-testid="overlay-scope"] option')).toHaveLength(1)
    await wrapper.get('[data-testid="clear-overlay"]').trigger('click')
    await flushPromises()
    expect(api.post).toHaveBeenCalledWith(
      '/events/7/overlay/clear',
      { scope: 'all', recurrence_id: null },
      { ifMatch: '"view-v2"' },
    )
    wrapper.unmount()
  })
  it('offers restoration only for fields in the selected window, including time groups', async () => {
    vi.mocked(api.get).mockResolvedValue({
      summary: 'Original',
      location: 'Old',
      start: '2026-12-21',
      available_scopes: ['this', 'all'],
      restorable_fields: { this: ['location', 'tzid'], all: ['summary', 'location', 'tzid'] },
    })
    const wrapper = mountSheet({
      current: { summary: 'Series change', location: 'New', start: '2026-12-22' },
    })
    await flushPromises()
    expect(wrapper.get('[data-testid="overlay-field-summary"]').find('button').exists()).toBe(false)
    expect(wrapper.get('[data-testid="overlay-field-location"]').find('button').exists()).toBe(true)
    expect(wrapper.get('[data-testid="overlay-field-start"]').find('button').exists()).toBe(true)
    await wrapper.get('[data-testid="overlay-scope"]').setValue('all')
    expect(wrapper.get('[data-testid="overlay-field-summary"]').find('button').exists()).toBe(true)
    wrapper.unmount()
  })

  it('uses the task success message key', async () => {
    const wrapper = mountSheet({ i18nPrefix: 'app.tasks' })
    await flushPromises()
    await wrapper.get('[data-testid="clear-overlay"]').trigger('click')
    await flushPromises()
    expect(toastUndo).toHaveBeenCalledWith('app.tasks.toast.overlayCleared', expect.any(Object))
    wrapper.unmount()
  })

  it('deletes a personal addition without treating it as a restorable patch', async () => {
    const wrapper = mountSheet({ overlay: 'add', resourceId: 'uid:personal' })
    await wrapper.get('[data-testid="clear-overlay"]').trigger('click')
    await flushPromises()
    expect(api.delete).toHaveBeenCalledWith('/calendars/42/overlays/add', {
      query: { uid: 'personal' },
      ifMatch: '"add-v1"',
    })
    expect(api.post).not.toHaveBeenCalled()
    expect(toastUndo).not.toHaveBeenCalled()
    expect(wrapper.emitted('cleared')).toBeTruthy()
    wrapper.unmount()
  })

  it('refreshes a stale comparison and waits for another explicit action', async () => {
    vi.mocked(api.post).mockRejectedValueOnce(new ApiError(412, 'precondition_failed', 'stale'))
    const wrapper = mountSheet()
    await flushPromises()
    await wrapper.get('[data-testid="clear-overlay"]').trigger('click')
    await flushPromises()
    expect(api.get).toHaveBeenCalledTimes(2)
    expect(api.post).toHaveBeenCalledTimes(1)
    expect(wrapper.emitted('cleared')).toBeUndefined()
    wrapper.unmount()
  })

  it('does not clear if confirmation is cancelled', async () => {
    vi.mocked(confirm).mockResolvedValue(false)
    const wrapper = mountSheet()
    await flushPromises()
    await wrapper.get('[data-testid="clear-overlay"]').trigger('click')
    expect(api.post).not.toHaveBeenCalled()
    wrapper.unmount()
  })
})
