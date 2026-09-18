import { nextTick, ref } from 'vue'
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import SecretOnceDialog from '@/components/admin/SecretOnceDialog.vue'
import {
  issuedSecretFromDav,
  issuedSecretFromMcp,
  issuedSecretFromWidget,
  withoutOneTimeSecret,
  type IssuedSecret,
} from '@/components/admin/secrets'

describe('one-time secrets', () => {
  it('DAV 签发结果带 password，剥掉后列表模型不再有', () => {
    const created = {
      id: 1,
      user_id: 2,
      username: 'loong',
      label: 'iPhone',
      display_id: 'dav_01',
      created_at: '2026-08-19T00:00:00Z',
      last_used_at: null,
      last_user_agent: null,
      revoked_at: null,
      show_original: false,
      password: 'super-secret-dav',
    }
    const issued = issuedSecretFromDav(created)
    expect(issued.kind).toBe('dav')
    expect(issued.secret).toBe('super-secret-dav')
    expect(issued.displayId).toBe('dav_01')
    expect(issued.prefix).toBeUndefined()
    const stripped = withoutOneTimeSecret(created)
    expect('password' in stripped).toBe(false)
    expect(created.password).toBe('super-secret-dav')
  })

  it('MCP 签发结果带 token 和真实 prefix', () => {
    const created = {
      id: 3,
      user_id: 2,
      username: 'loong',
      label: 'Claude',
      prefix: 'mrd_3_',
      created_at: '2026-08-19T00:00:00Z',
      last_used_at: null,
      revoked_at: null,
      show_original: false,
      token: 'mrd_3_secretpart',
    }
    const issued = issuedSecretFromMcp(created)
    expect(issued.kind).toBe('mcp')
    expect(issued.secret).toBe('mrd_3_secretpart')
    expect(issued.prefix).toBe('mrd_3_')
    expect(issued.displayId).toBeUndefined()
    expect('token' in withoutOneTimeSecret(created)).toBe(false)
  })

  it('widget 签发结果带 hash 看板 URL，不把 token 放进 query', () => {
    const created = {
      id: 8,
      user_id: 2,
      username: 'loong',
      label: 'TV',
      prefix: 'wdg_8',
      allowed_cidrs: '',
      created_at: '2026-08-19T00:00:00Z',
      last_used_at: null,
      revoked_at: null,
      token: 'wdg_8_secretpart',
    }
    const issued = issuedSecretFromWidget(created)
    expect(issued.kind).toBe('widget')
    expect(issued.secret).toBe('wdg_8_secretpart')
    expect(issued.boardUrl).toContain('/widget#token=wdg_8_secretpart')
    expect(issued.boardUrl).toContain('theme=dark')
    expect(issued.boardUrl).not.toContain('?token=')
    expect('token' in withoutOneTimeSecret(created)).toBe(false)
  })

  it('对话框关闭后丢掉明文，不再留在 model 里', async () => {
    const issued = ref<IssuedSecret | null>({
      kind: 'dav',
      secret: 'only-once-password',
      label: 'iPhone',
      username: 'loong',
      displayId: 'dav_zz',
    })
    const wrapper = mount(SecretOnceDialog, {
      attachTo: document.body,
      props: { modelValue: issued.value },
      attrs: {
        'onUpdate:modelValue': (value: IssuedSecret | null) => {
          issued.value = value
          void wrapper.setProps({ modelValue: value })
        },
      },
      global: { stubs: { teleport: false } },
    })
    await nextTick()
    expect(document.body.textContent).toContain('only-once-password')
    expect(document.body.textContent).toContain('短标识')
    expect(document.body.textContent).toContain('不是密码前缀')
    expect(document.body.textContent).not.toContain('令牌前缀')
    const close = [...document.querySelectorAll('button')].find((btn) =>
      (btn.textContent ?? '').includes('我已保存，关闭'),
    )
    expect(close).toBeTruthy()
    close?.click()
    await nextTick()
    expect(issued.value).toBeNull()
    expect(document.body.textContent).not.toContain('only-once-password')
    wrapper.unmount()
  })
})
