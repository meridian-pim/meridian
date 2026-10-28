import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { describe, expect, it } from 'vitest'

import NaturalDateInput from '@/components/form/NaturalDateInput.vue'
import { addDaysYmd, todayInZone } from '@/lib/datetime'
import { useAuthStore } from '@/stores/auth'

function localYmd(value: Date): string {
  return [
    value.getFullYear(),
    String(value.getMonth() + 1).padStart(2, '0'),
    String(value.getDate()).padStart(2, '0'),
  ].join('-')
}

describe('NaturalDateInput timezone presets', () => {
  it('今天 and 明天 use the user timezone, not the browser', async () => {
    const pinia = createPinia()
    setActivePinia(pinia)
    useAuthStore().applySession({
      user: {
        id: 1,
        username: 'loong',
        display_name: 'Loong',
        email: null,
        is_admin: false,
        default_tzid: 'Asia/Tokyo',
        week_start: 1,
        calendar_overlap_mode: 'overlay',
      },
      csrf_token: 'csrf',
    })

    // 15:30 UTC: already 22 Aug in Tokyo, still 21 Aug in Shanghai.
    const now = new Date('2026-08-21T15:30:00.000Z')
    const tokyoToday = todayInZone('Asia/Tokyo', now)
    expect(tokyoToday).toBe('2026-08-22')

    const wrapper = mount(NaturalDateInput, {
      props: { now },
      global: { plugins: [pinia] },
    })

    await wrapper
      .findAll('button')
      .find((btn) => btn.text() === '今天')!
      .trigger('click')
    expect(wrapper.emitted('update:modelValue')?.at(-1)?.[0]).toBe(tokyoToday)
    const browserToday = localYmd(now)
    if (browserToday !== tokyoToday) {
      expect(wrapper.emitted('update:modelValue')?.at(-1)?.[0]).not.toBe(browserToday)
    }

    await wrapper
      .findAll('button')
      .find((btn) => btn.text() === '明天')!
      .trigger('click')
    expect(wrapper.emitted('update:modelValue')?.at(-1)?.[0]).toBe(addDaysYmd(tokyoToday, 1))

    wrapper.unmount()
  })
})
