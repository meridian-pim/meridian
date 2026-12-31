import { flushPromises, mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia } from 'pinia'
import { defineComponent, h } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  createMyCredential,
  fetchMyCredentials,
  fetchMyTokenUsage,
  patchMyCredentialShowOriginal,
  revokeMyCredential,
  rotateMyToken,
} from '@/api/meCredentials'
import MyCredentialPanel from '@/components/settings/MyCredentialPanel.vue'
import { confirm } from '@/composables/useConfirm'
import { createQueryClient } from '@/lib/query'

vi.mock('@/api/meCredentials', () => ({
  createMyCredential: vi.fn(),
  fetchMyCredentials: vi.fn(),
  fetchMyTokenUsage: vi.fn(),
  revokeMyCredential: vi.fn(),
  rotateMyToken: vi.fn(),
  patchMyCredentialShowOriginal: vi.fn(),
}))
vi.mock('@/composables/useConfirm', () => ({ confirm: vi.fn() }))
const success = vi.hoisted(() => vi.fn())
vi.mock('@/composables/useToast', () => ({
  useToast: () => ({ success, error: vi.fn() }),
}))

const token = {
  id: 7,
  public_id: '0007',
  key_version: 1,
  label: 'Old token',
  prefix: 'mra_7_',
  scopes: ['demo.status.read'],
  created_at: '2026-01-01T00:00:00Z',
  last_used_at: '2026-01-02T00:00:00Z',
  last_used_ip: '192.0.2.1',
  last_used_user_agent: 'client/1',
  last_used_route: 'GET /demo',
  expires_at: null,
  revoked_at: null,
}
const permissions = [
  {
    plugin_id: '@host',
    key: 'calendar.read',
    scope: 'host:calendar.read',
    title: 'read',
    description: '',
  },
  {
    plugin_id: '@host',
    key: 'calendar.delete',
    scope: 'host:calendar.delete',
    title: 'delete',
    description: '',
  },
  {
    plugin_id: 'demo',
    key: 'status.read',
    scope: 'demo.status.read',
    title: 'Status',
    description: 'Read status',
  },
]
// 表格行操作直接点击；表单和一次性密钥对话框使用真实组件。
const Table = defineComponent({
  props: ['data', 'getRowActions'],
  setup(props) {
    return () =>
      h(
        'div',
        props.data.flatMap((row: typeof token) =>
          props
            .getRowActions(row)
            .map((action: { id: string; label: string; onSelect: () => void }) =>
              h(
                'button',
                { 'data-action': `${row.id}-${action.id}`, onClick: action.onSelect },
                action.label,
              ),
            ),
        ),
      )
  },
})
async function panel(kind: 'dav' | 'mcp' | 'pluginApi' = 'pluginApi') {
  const wrapper = mount(MyCredentialPanel, {
    props: { kind, permissions },
    global: {
      plugins: [createPinia(), [VueQueryPlugin, { queryClient: createQueryClient() }]],
      stubs: { DataTable: Table, teleport: false },
    },
    attachTo: document.body,
  })
  await flushPromises()
  return wrapper
}
function buttonByText(wrapper: ReturnType<typeof mount>, label: string) {
  const button = wrapper.findAll('button').find((item) => item.text().trim() === label)
  if (!button) throw new Error(`Button not found: ${label}`)
  return button
}
async function clickDialogButton(label: string) {
  const buttons = [...document.querySelectorAll('[role="dialog"] button')]
  const button = buttons.find((item) => item.textContent?.trim() === label) as
    HTMLButtonElement | undefined
  if (!button) throw new Error(`Dialog button not found: ${label}`)
  button.click()
  await flushPromises()
}
describe('personal access token panel', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    vi.mocked(fetchMyCredentials).mockResolvedValue({ items: [token], next_cursor: null })
  })
  it.each(['dav', 'mcp'] as const)(
    'explains the %s view and confirms a successful switch',
    async (kind) => {
      const row = { ...token, show_original: false }
      vi.mocked(fetchMyCredentials).mockResolvedValue({ items: [row], next_cursor: null })
      vi.mocked(patchMyCredentialShowOriginal).mockResolvedValue({ ...row, show_original: true })
      const wrapper = await panel(kind)
      expect(wrapper.text()).toContain('无法修改只读日历')
      await wrapper.get('[data-action="7-toggle-original"]').trigger('click')
      await flushPromises()
      expect(patchMyCredentialShowOriginal).toHaveBeenCalledWith(kind, '0007', true)
      expect(success).toHaveBeenCalledWith('此凭据已切换到原文视图')
      wrapper.unmount()
    },
  )
  it('confirms rotation and displays the replacement secret once', async () => {
    vi.mocked(confirm).mockResolvedValueOnce(false).mockResolvedValueOnce(true)
    vi.mocked(rotateMyToken).mockResolvedValue({ ...token, key_version: 2, token: 'new-secret' })
    const wrapper = await panel()
    await wrapper.get('[data-action="7-rotate"]').trigger('click')
    await flushPromises()
    expect(confirm).toHaveBeenCalledWith(expect.objectContaining({ destructive: false }))
    expect(rotateMyToken).not.toHaveBeenCalled()
    await wrapper.get('[data-action="7-rotate"]').trigger('click')
    await flushPromises()
    expect(rotateMyToken).toHaveBeenCalledWith('pluginApi', '0007', 1)
    expect(document.querySelector('[data-testid="one-time-secret"]')?.textContent?.trim()).toBe(
      'new-secret',
    )
    await clickDialogButton('我已保存，关闭')
    await flushPromises()
    expect(document.body.textContent).not.toContain('new-secret')
    wrapper.unmount()
  })
  it('shows recent usage and latest metadata', async () => {
    vi.mocked(fetchMyTokenUsage).mockResolvedValue({
      items: [
        {
          created_at: '2026-01-02T00:00:00Z',
          ip: '192.0.2.2',
          user_agent: null,
          route: 'GET /items/{id}',
        },
      ],
    })
    const wrapper = await panel()
    await wrapper.get('[data-action="7-usage"]').trigger('click')
    await flushPromises()
    expect(fetchMyTokenUsage).toHaveBeenCalledWith('0007')
    expect(document.body.textContent).toContain('192.0.2.1')
    expect(document.body.textContent).toContain('192.0.2.2')
    expect(document.body.textContent).toContain('GET /items/{id}')
    wrapper.unmount()
  })
  it('accepts only the visible serial suffix and requires explicit revocation', async () => {
    vi.mocked(revokeMyCredential).mockResolvedValue(undefined)
    const wrapper = await panel()
    await wrapper.get('[data-action="7-revoke"]').trigger('click')
    await flushPromises()
    await clickDialogButton('取消')
    await wrapper.get('[data-action="7-revoke"]').trigger('click')
    await flushPromises()
    await clickDialogButton('继续撤销')
    const input = document.querySelector<HTMLInputElement>('[role="dialog"] input')!
    for (const value of ['123', 'yes', '0008', '7', '０００７ ']) {
      input.value = value
      input.dispatchEvent(new Event('input', { bubbles: true }))
      await flushPromises()
      expect(revokeMyCredential).not.toHaveBeenCalled()
      await clickDialogButton('确认撤销')
    }
    expect(revokeMyCredential).toHaveBeenCalledTimes(1)
    expect(revokeMyCredential).toHaveBeenCalledWith('pluginApi', '0007', 1)
    wrapper.unmount()
  })
  it('starts without scopes and submits only explicitly selected permissions', async () => {
    vi.mocked(createMyCredential).mockResolvedValue({ ...token, token: 'issued-secret' })
    const wrapper = await panel()
    await buttonByText(wrapper, '创建凭据').trigger('click')
    await flushPromises()
    const input = document.querySelector<HTMLInputElement>('#my-credential-label')!
    input.value = 'My PAT'
    input.dispatchEvent(new Event('input'))
    await clickDialogButton('创建凭据')
    expect(createMyCredential).not.toHaveBeenCalled()
    expect(document.body.textContent).toContain('至少选择一项权限')
    const scopeLabel = [...document.querySelectorAll('label')].find((item) =>
      item.textContent?.includes('host:calendar.delete'),
    )!
    ;(scopeLabel.querySelector('button[role="checkbox"]') as HTMLButtonElement).click()
    await flushPromises()
    await clickDialogButton('创建凭据')
    expect(createMyCredential).toHaveBeenCalledWith(
      'pluginApi',
      expect.objectContaining({ label: 'My PAT', scopes: ['host:calendar.delete'] }),
    )
    expect(document.querySelector('[data-testid="one-time-secret"]')?.textContent?.trim()).toBe(
      'issued-secret',
    )
    wrapper.unmount()
  })
  it('serializes rotation and blocks another until the secret is closed', async () => {
    let complete!: (value: typeof token & { token: string }) => void
    vi.mocked(confirm).mockResolvedValue(true)
    vi.mocked(rotateMyToken).mockReturnValue(
      new Promise((resolve) => {
        complete = resolve
      }),
    )
    const wrapper = await panel()
    await wrapper.get('[data-action="7-rotate"]').trigger('click')
    await flushPromises()
    await wrapper.get('[data-action="7-rotate"]').trigger('click')
    expect(rotateMyToken).toHaveBeenCalledTimes(1)
    complete({ ...token, token: 'first-secret' })
    await flushPromises()
    await wrapper.get('[data-action="7-rotate"]').trigger('click')
    expect(rotateMyToken).toHaveBeenCalledTimes(1)
    expect(document.body.textContent).toContain('first-secret')
    await clickDialogButton('我已保存，关闭')
    wrapper.unmount()
  })

  it('clears a visible secret as soon as another tab changes session', async () => {
    vi.mocked(confirm).mockResolvedValue(true)
    vi.mocked(rotateMyToken).mockResolvedValue({ ...token, token: 'private-secret' })
    const wrapper = await panel()
    await wrapper.get('[data-action="7-rotate"]').trigger('click')
    await flushPromises()
    expect(document.body.textContent).toContain('private-secret')
    window.dispatchEvent(
      new StorageEvent('storage', { key: 'meridian.session.changed', newValue: 'changed' }),
    )
    await flushPromises()
    expect(document.body.textContent).not.toContain('private-secret')
    wrapper.unmount()
  })

  it('closes the issue form and discards selections when the plugin changes', async () => {
    const wrapper = await panel()
    await wrapper.setProps({ issueOnly: true, presetPluginId: 'demo' })
    await buttonByText(wrapper, '为此插件创建个人访问令牌').trigger('click')
    await flushPromises()
    expect(document.body.textContent).toContain('demo.status.read')
    await wrapper.setProps({
      presetPluginId: 'other',
      permissions: [
        {
          plugin_id: 'other',
          key: 'status.read',
          scope: 'other.status.read',
          title: 'Other',
          description: '',
        },
      ],
    })
    await flushPromises()
    expect(document.querySelector('#my-credential-label')).toBeNull()
    await buttonByText(wrapper, '为此插件创建个人访问令牌').trigger('click')
    await flushPromises()
    expect(document.body.textContent).toContain('other.status.read')
    expect(document.body.textContent).not.toContain('demo.status.read')
    wrapper.unmount()
  })
  it('blocks creation in another credential panel while rotation is pending or visible', async () => {
    let complete!: (value: typeof token & { token: string }) => void
    vi.mocked(confirm).mockResolvedValue(true)
    vi.mocked(rotateMyToken).mockReturnValue(
      new Promise((resolve) => {
        complete = resolve
      }),
    )
    const first = await panel()
    const second = await panel()
    await first.get('[data-action="7-rotate"]').trigger('click')
    await flushPromises()
    expect(buttonByText(second, '创建凭据').attributes('disabled')).toBeDefined()
    await second.get('[data-action="7-revoke"]').trigger('click')
    await flushPromises()
    expect(confirm).toHaveBeenCalledTimes(1)
    expect(revokeMyCredential).not.toHaveBeenCalled()
    complete({ ...token, token: 'held-secret' })
    await flushPromises()
    expect(buttonByText(second, '创建凭据').attributes('disabled')).toBeDefined()
    await clickDialogButton('我已保存，关闭')
    expect(buttonByText(second, '创建凭据').attributes('disabled')).toBeUndefined()
    first.unmount()
    second.unmount()
  })

  it('removes scopes that disappeared while the issue form was open', async () => {
    const wrapper = await panel()
    await wrapper.setProps({
      issueOnly: true,
      presetPluginId: 'demo',
      permissions: [permissions[2]!],
    })
    await buttonByText(wrapper, '为此插件创建个人访问令牌').trigger('click')
    await flushPromises()
    const input = document.querySelector<HTMLInputElement>('#my-credential-label')!
    input.value = 'test'
    input.dispatchEvent(new Event('input'))
    await wrapper.setProps({
      permissions: [
        {
          plugin_id: 'demo',
          key: 'other.read',
          scope: 'demo.other.read',
          title: 'Other',
          description: '',
        },
      ],
    })
    await clickDialogButton('创建凭据')
    expect(createMyCredential).not.toHaveBeenCalled()
    expect(document.body.textContent).toContain('至少选择一项权限')
    wrapper.unmount()
  })
})
