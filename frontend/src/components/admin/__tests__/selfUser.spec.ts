import { nextTick } from 'vue'
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import type { AdminUserOut } from '@/api/admin'
import UserEditorDialog from '@/components/admin/UserEditorDialog.vue'
import { adminCount, userGuards } from '@/components/admin/selfUser'

function user(over: Partial<AdminUserOut> = {}): AdminUserOut {
  return {
    id: 1,
    username: 'loong',
    display_name: 'Loong',
    email: null,
    is_admin: true,
    is_active: true,
    default_tzid: 'UTC',
    week_start: 1,
    created_at: '2026-08-19T00:00:00Z',
    dav_credential_count: 0,
    mcp_token_count: 0,
    ...over,
  }
}

describe('self-demotion guards', () => {
  it('当前用户不能自降权、自停用、自删除', () => {
    const current = user()
    const guards = userGuards(current, { currentUserId: 1, soleAdmin: true })
    expect(guards.demote).toBe('selfDemote')
    expect(guards.disable).toBe('selfDisable')
    expect(guards.delete).toBe('selfDelete')
  })

  it('最后一名管理员不能被别人取消或删除', () => {
    const other = user({ id: 2, username: 'ada' })
    const guards = userGuards(other, { currentUserId: 1, soleAdmin: true })
    expect(guards.demote).toBe('lastAdmin')
    expect(guards.disable).toBeNull()
    expect(guards.delete).toBe('lastAdmin')
  })

  it('adminCount 只计启用中的管理员', () => {
    expect(adminCount([user(), user({ id: 2, is_admin: false }), user({ id: 3, is_active: false })])).toBe(1)
  })

  it('编辑自己时管理员与启用勾选是 disabled', async () => {
    const current = user()
    const wrapper = mount(UserEditorDialog, {
      attachTo: document.body,
      props: {
        open: true,
        user: current,
        guardContext: { currentUserId: 1, soleAdmin: true },
      },
      global: { stubs: { teleport: false } },
    })
    await nextTick()
    const admin = document.querySelector('[data-testid="user-is-admin"]')
    const active = document.querySelector('[data-testid="user-is-active"]')
    expect(admin).toBeTruthy()
    expect(active).toBeTruthy()
    expect(admin?.hasAttribute('data-disabled') || admin?.hasAttribute('disabled')).toBe(true)
    expect(active?.hasAttribute('data-disabled') || active?.hasAttribute('disabled')).toBe(true)
    expect(admin?.closest('label')?.getAttribute('title')).toBe('不能取消自己的管理员权限')
    wrapper.unmount()
  })
})
