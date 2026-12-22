import { flushPromises, mount } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { defineComponent, h } from 'vue'
import { createI18n } from 'vue-i18n'
import { describe, expect, it, vi } from 'vitest'

import { api } from '@/api/client'
import HiddenOverlays from '@/components/overlay/HiddenOverlays.vue'

vi.mock('@/api/client', () => ({
  api: { get: vi.fn(), post: vi.fn() },
  ApiError: class extends Error {
    status = 404
  },
}))
vi.mock('@/composables/useConfirm', () => ({ confirm: vi.fn().mockResolvedValue(true) }))
vi.mock('@/composables/useToast', () => ({
  useToast: () => ({ undo: vi.fn(), success: vi.fn(), error: vi.fn() }),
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
describe('HiddenOverlays', () => {
  it('restores the selected hidden row without touching other overlays', async () => {
    vi.mocked(api.get).mockResolvedValue({
      items: [
        {
          id: 23,
          can_restore: true,
          uid: 'x',
          resource_id: 7,
          component_type: 'VEVENT',
          summary: 'Class',
          collection_name: 'Calendar',
          scope: 'this',
          recurrence_id: '2026-12-21',
          range_start: null,
        },
      ],
    })
    vi.mocked(api.post).mockResolvedValue({ undo_token: 'token' })
    const wrapper = mount(HiddenOverlays, {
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
          Button: button,
          Sheet: passthrough,
          SheetContent: passthrough,
          SheetHeader: passthrough,
          SheetTitle: passthrough,
        },
      },
    })
    await wrapper.findAll('button')[0]!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Class')
    await wrapper.findAll('button')[1]!.trigger('click')
    await flushPromises()
    expect(api.post).toHaveBeenCalledWith('/events/overlay/23/restore')
    wrapper.unmount()
  })
  it('disables restoration when an orphan has ambiguous type', async () => {
    vi.mocked(api.get).mockResolvedValue({
      items: [
        {
          id: 24,
          uid: 'orphan',
          resource_id: null,
          component_type: null,
          can_restore: false,
          summary: null,
          collection_name: 'Calendar',
          scope: 'all',
          recurrence_id: null,
          range_start: null,
        },
      ],
    })
    const wrapper = mount(HiddenOverlays, {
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
          Button: button,
          Sheet: passthrough,
          SheetContent: passthrough,
          SheetHeader: passthrough,
          SheetTitle: passthrough,
        },
      },
    })
    await wrapper.findAll('button')[0]!.trigger('click')
    await flushPromises()
    expect(wrapper.findAll('button')[1]!.attributes('disabled')).toBeDefined()
    wrapper.unmount()
  })
})
