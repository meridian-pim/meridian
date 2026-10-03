import { mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { describe, expect, it } from 'vitest'

import OverlayInfoSheet from '@/components/overlay/OverlayInfoSheet.vue'

const passthrough = (name: string) =>
  defineComponent({
    name,
    setup(_, { slots }) {
      return () => h('div', { 'data-stub': name }, slots.default?.())
    },
  })

function mountSheet(props: Record<string, unknown> = {}) {
  return mount(OverlayInfoSheet, {
    props: {
      open: true,
      i18nPrefix: 'app.calendar' as const,
      overlay: 'none' as const,
      current: {},
      ...props,
    },
    global: {
      stubs: {
        Sheet: passthrough('Sheet'),
        SheetContent: defineComponent({
          name: 'SheetContent',
          setup(_, { slots, attrs }) {
            return () =>
              h('div', { 'data-testid': attrs['data-testid'] ?? 'overlay-info-sheet' }, slots.default?.())
          },
        }),
        SheetHeader: passthrough('SheetHeader'),
        SheetTitle: passthrough('SheetTitle'),
        SheetFooter: passthrough('SheetFooter'),
      },
    },
  })
}

describe('OverlayInfoSheet', () => {
  it('shows current vs original and emits clear', async () => {
    const wrapper = mountSheet({
      overlay: 'patch',
      current: {
        summary: 'Patched',
        location: 'Here',
        status: 'Confirmed',
        description: 'New desc',
      },
      rawData:
        'BEGIN:VEVENT\nSUMMARY:Original\nLOCATION:There\nSTATUS:TENTATIVE\nDESCRIPTION:Old\nEND:VEVENT',
    })

    expect(wrapper.text()).toContain('Patched')
    expect(wrapper.text()).toContain('Original')
    expect(wrapper.text()).toContain('There')

    await wrapper.get('[data-testid="clear-overlay"]').trigger('click')
    expect(wrapper.emitted('clearOverlay')).toBeTruthy()
    wrapper.unmount()
  })

  it('overlay-add shows no-original copy', () => {
    const wrapper = mountSheet({
      overlay: 'add',
      current: { summary: 'Only overlay' },
      rawData: 'BEGIN:VEVENT\nSUMMARY:Only overlay\nEND:VEVENT',
    })
    expect(wrapper.text()).toMatch(/仅覆盖层|no remote original/i)
    wrapper.unmount()
  })
})
