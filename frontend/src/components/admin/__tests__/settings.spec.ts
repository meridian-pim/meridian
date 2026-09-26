import { nextTick } from 'vue'
import { mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { describe, expect, it } from 'vitest'

import type { AdminSettingOut } from '@/api/admin'
import SettingRow from '@/components/admin/SettingRow.vue'
import { groupSettings, isSettingOverridden, needsApplyPrompt, restoreDefaultWrite } from '@/components/admin/settings'
import { createQueryClient } from '@/lib/query'

function setting(over: Partial<AdminSettingOut> = {}): AdminSettingOut {
  return {
    key: 'dav.debug_log',
    group: 'dav',
    value: false,
    default: false,
    type: 'bool',
    allowed_values: null,
    minimum: null,
    maximum: null,
    description: 'log',
    notes: '',
    restart_required: false,
    on_change: 'none',
    overridden: false,
    takes_effect_immediately: true,
    secret: false,
    ...over,
  }
}

function mountRow(row: AdminSettingOut) {
  return mount(SettingRow, {
    props: { setting: row },
    global: { plugins: [[VueQueryPlugin, { queryClient: createQueryClient() }]] },
  })
}

describe('settings override logic', () => {
  it('overridden 或值不等于默认时显示已覆盖', () => {
    expect(isSettingOverridden(setting())).toBe(false)
    expect(isSettingOverridden(setting({ overridden: true }))).toBe(true)
    expect(isSettingOverridden(setting({ value: true, default: false }))).toBe(true)
  })

  it('on_change 不是 none 才询问立即应用', () => {
    expect(needsApplyPrompt(setting())).toBe(false)
    expect(needsApplyPrompt(setting({ on_change: 'reconfigure_logging' }))).toBe(true)
  })

  it('恢复默认写 unset: true', () => {
    expect(restoreDefaultWrite('dav.debug_log')).toEqual({ key: 'dav.debug_log', unset: true })
  })

  it('按 group 分组', () => {
    const groups = groupSettings([
      setting({ key: 'a.one', group: 'a' }),
      setting({ key: 'b.one', group: 'b' }),
      setting({ key: 'a.two', group: 'a' }),
    ])
    expect(groups.map((group) => group.group)).toEqual(['a', 'b'])
    expect(groups[0]?.items).toHaveLength(2)
  })

  it('已覆盖时渲染徽章和恢复默认', async () => {
    const wrapper = mountRow(setting({ value: true, default: false, overridden: true }))
    await nextTick()
    expect(wrapper.text()).toContain('已覆盖')
    expect(wrapper.text()).toContain('恢复默认')
    await wrapper.findAll('button').find((btn) => btn.text().includes('恢复默认'))?.trigger('click')
    expect(wrapper.emitted('restore')).toHaveLength(1)
    wrapper.unmount()
  })

  it('等于默认时不显示恢复默认', async () => {
    const wrapper = mountRow(setting())
    await nextTick()
    expect(wrapper.text()).not.toContain('已覆盖')
    expect(wrapper.text()).not.toContain('恢复默认')
    wrapper.unmount()
  })
})
