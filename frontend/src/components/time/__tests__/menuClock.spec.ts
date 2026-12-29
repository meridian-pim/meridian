import { VueQueryPlugin } from '@tanstack/vue-query'
import { mount, type MountingOptions } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { queryKeys } from '@/api/queryKeys'
import FocusModeButton from '@/components/time/FocusModeButton.vue'
import TimerBar from '@/components/time/TimerBar.vue'
import { createQueryClient } from '@/lib/query'

const started = '2026-09-07T01:00:00Z'
const row = { id: 17, description: '分组', started_at: started, ended_at: null }

function setup(): NonNullable<MountingOptions<object>['global']> {
  vi.useFakeTimers({ toFake: ['Date', 'setInterval', 'clearInterval'] })
  vi.setSystemTime(new Date('2026-09-07T01:59:58Z'))
  const client = createQueryClient()
  client.setQueryData(queryKeys.time.running, [row])
  client.setQueryData(queryKeys.time.paused, [])
  return {
    stubs: { teleport: false },
    plugins: [
      createPinia(),
      createRouter({
        history: createMemoryHistory(),
        routes: [{ path: '/', component: TimerBar }],
      }),
      [VueQueryPlugin, { queryClient: client }],
    ],
  }
}

afterEach(() => {
  vi.useRealTimers()
  document.body.replaceChildren()
})

describe('工时秒钟', () => {
  it('错开半秒打开菜单，跨小时和多次跳秒都与顶栏同步', async () => {
    const global = setup()
    const wrapper = mount(FocusModeButton, { global, attachTo: document.body })
    try {
      await vi.advanceTimersByTimeAsync(530)
      await wrapper.get('[data-testid="focus-mode-button"]').trigger('click')
      await vi.waitFor(() =>
        expect(document.querySelector('[data-testid="record-elapsed"]')).toBeTruthy(),
      )
      const top = wrapper.get('[data-testid="top-timer"]')
      for (const expected of ['59:59', '1:00:00', '1:00:01']) {
        await vi.advanceTimersByTimeAsync(500)
        expect(top.text()).toBe(expected)
        expect(document.querySelector('[data-testid="record-elapsed"]')?.textContent?.trim()).toBe(
          expected,
        )
        await vi.advanceTimersByTimeAsync(500)
      }
    } finally {
      wrapper.unmount()
    }
  })

  it('独立工时页按自己的时钟更新', async () => {
    const wrapper = mount(TimerBar, { global: setup() })
    try {
      const elapsed = wrapper.get('[data-testid="record-elapsed"]')
      expect(elapsed.text()).toBe('1 小时')
      await vi.advanceTimersByTimeAsync(33000)
      expect(elapsed.text()).toBe('1 小时 1 分')
    } finally {
      wrapper.unmount()
    }
  })
})
